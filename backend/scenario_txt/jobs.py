"""One TXT job per application, independent of the active view."""

import json
import threading
from pathlib import Path
from uuid import uuid4

import httpx
from dazedtl.settings import language_pair
from dazedtl.translation.files import outside_game

from . import library
from .pipeline import _content, run
from .routes import resolve, resolve_one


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
        self.library = library.Library(app)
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

    def probe(self, config, revision):
        with self.app.backend.lock:
            route = resolve_one(self.app.translation.settings, config, revision)
        body = {
            "messages": [
                {"role": "user", "content": 'Return only this JSON object: {"ok":true}'}
            ],
            "response_format": {"type": "json_object"},
        }
        try:
            with httpx.Client(
                timeout=60, trust_env=False, follow_redirects=False
            ) as client:
                data = json.loads(_content(route.request(client, body)))
            if isinstance(data, dict) and data.get("ok") is True:
                return {"message": "JSON test passed"}
        except httpx.HTTPStatusError as exc:
            raise ValueError(
                f"HTTP {exc.response.status_code}. Check URL, key and model."
            ) from None
        except httpx.HTTPError:
            raise ValueError("Could not reach this API.") from None
        except ValueError, KeyError, TypeError, IndexError, AttributeError:
            pass
        raise ValueError("Expected a complete JSON reply. Check model and JSON mode.")

    def start(self, project_id, source, destination, roles, revision, vndb, confirmed):
        if confirmed is not True or self.app.closing:
            raise ValueError("Confirm translation first.")
        routes = resolve(self.app.translation.settings, roles, revision)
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
        path = self.library.path(project_id)
        folder = parent / ("DazedTL-TXT-" + uuid4().hex)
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
                    args=(root, folder, pair["source"], routes, vndb, path),
                )
                self.worker.start()
                return dict(self.info)
        except Exception:
            self.info = idle()
            self.app.txt_analysis.release()
            raise

    def _work(self, root, folder, language, routes, vndb, path):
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
                    memory=library.memory(path, language, root),
                    routes=routes,
                    auto=True,
                    vndb_file=Path(vndb) if vndb else None,
                    progress=progress,
                )
            library.finish(path, language, root, folder)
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
        except httpx.HTTPStatusError as exc:
            result = {
                "state": "failed",
                "stage": f"HTTP {exc.response.status_code}. Check URL, key and model.",
            }
        except httpx.HTTPError:
            result = {
                "state": "failed",
                "stage": "Could not reach the API. Check server and URL.",
            }
        except Exception as exc:  # noqa: BLE001 - report worker failures to the UI and release the job slot
            result = {
                "state": "failed",
                "stage": f"{type(exc).__name__}: {str(exc)[:300]}",
            }
        with self.lock:
            if result["state"] == "failed":
                result["stage"] = self.info["stage"] + " · " + result["stage"]
                for route in routes.values():
                    key = route.headers.get("Authorization", "").removeprefix("Bearer ")
                    if key:
                        result["stage"] = result["stage"].replace(key, "***")
            self.info.update(result)
            self.app.txt_analysis.release()
