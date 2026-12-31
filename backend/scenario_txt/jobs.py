"""One local TXT job per application, independent of the active view."""

import json
import threading
from pathlib import Path
from uuid import uuid4

import httpx
from dazedtl.settings import language_pair
from dazedtl.translation.files import outside_game

from .pipeline import run


class Stopped(Exception):
    pass


def idle():
    return {
        "state": "idle",
        "stage": "",
        "folder": "",
        "requests": 0,
        "warnings": [],
        "count": 0,
    }


class TxtJobs:
    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.owner = None
        self.cancel = threading.Event()
        self.info = idle()

    def status(self, project_id):
        with self.lock:
            return dict(self.info) if self.owner == project_id else idle()

    def stop(self, project_id):
        with self.lock:
            if self.owner != project_id:
                raise ValueError("No current job for this project.")
            if self.info["state"] == "running":
                self.cancel.set()
                self.info["state"] = "stopping"
            return dict(self.info)

    def start(self, project_id, source, destination, model, port, vndb, confirmed):
        if confirmed is not True or self.app.closing:
            raise ValueError("Confirm local translation first.")
        if not model.strip() or type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Check the local model and port.")
        project = self.app.manual._project(project_id)
        self.app.translation.idle(project_id)
        pair = language_pair.pair(self.app.translation.settings, project.root)
        if pair["target"] != "Russian" or pair["source"] not in ("Japanese", "English"):
            raise ValueError(
                "Choose Japanese or English into Russian in Options first."
            )
        root = Path(source)
        if (
            not root.is_absolute()
            or not root.is_dir()
            or not Path(destination).is_absolute()
        ):
            raise ValueError("Choose the input and output folders.")
        if vndb and (
            not Path(vndb).is_absolute()
            or Path(vndb).suffix.lower() != ".json"
            or not Path(vndb).is_file()
        ):
            raise ValueError("Choose a local VNDB JSON file.")
        parent = outside_game(
            str(Path(destination) / "result.json"),
            project.root,
            (".json",),
            "TXT translation",
        ).parent
        if parent.resolve().is_relative_to(root.resolve()):
            raise ValueError("Choose an output folder outside the source.")
        folder = parent / ("DazedTL-Qwen-" + uuid4().hex)
        if not self.app.txt_analysis.acquire(blocking=False):
            raise ValueError("Another TXT job is running.")
        try:
            with self.lock:
                self.cancel.clear()
                self.owner = project_id
                self.info = dict(
                    idle(), state="running", stage="Starting", folder=str(folder)
                )
                self.worker = threading.Thread(
                    target=self._work,
                    daemon=True,
                    args=(root, folder, pair["source"], model.strip(), port, vndb),
                )
                self.worker.start()
                return dict(self.info)
        except Exception:
            self.info = idle()
            self.app.txt_analysis.release()
            raise

    def _work(self, root, folder, language, model, port, vndb):
        def progress(stage):
            with self.lock:
                if self.cancel.is_set() or self.app.closing:
                    raise Stopped
                if isinstance(stage, str):
                    self.info["stage"] = stage
                else:
                    self.info["requests"] += 1

        try:
            with httpx.Client(
                timeout=180,
                trust_env=False,
                follow_redirects=False,
                event_hooks={"request": [progress]},
            ) as client:
                run(
                    root,
                    folder,
                    client,
                    source=language,
                    qwen_only=model,
                    qwen_port=port,
                    auto=True,
                    vndb_file=Path(vndb) if vndb else None,
                    progress=progress,
                )
            warnings = json.loads((folder / "warnings.json").read_text("utf8"))
            summary = json.loads((folder / "run.json").read_text("utf8"))["summary"]
            result = {
                "state": "done",
                "stage": f"Complete · {summary['lines']} lines · {summary['skipped']} skipped files",
                "count": len(warnings),
                "warnings": warnings[:30],
            }
        except Stopped:
            result = {"state": "stopped", "stage": "Stopped"}
        except httpx.HTTPError:
            result = {
                "state": "failed",
                "stage": "Check the local server, model and port.",
            }
        except Exception as exc:  # noqa: BLE001 - report worker failures to the UI and release the job slot
            result = {
                "state": "failed",
                "stage": f"{type(exc).__name__}: {str(exc)[:300]}",
            }
        with self.lock:
            self.info.update(result)
            self.app.txt_analysis.release()
