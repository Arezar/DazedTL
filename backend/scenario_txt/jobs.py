"""One TXT job per application, independent of the active view."""

import json
import threading
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import httpx
from dazedtl.settings import language_pair
from dazedtl.system import write_json
from dazedtl.translation.files import outside_game

from . import library, scenes
from . import vndb as catalog
from .expenses import Meter, prices
from .pipeline import _content, run
from .routes import ROLES, resolve, resolve_one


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

    def running(self, project_id):
        return self.status(project_id)["state"] in ("running", "stopping")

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
            "max_tokens": 128,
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

    def import_vndb(self, project_id, novel):
        with self.app.backend.lock:
            if not self.app.translation.settings.adapter.allow_providers:
                raise ValueError("VNDB is unavailable in offline mode.")
            path = self.library.path(project_id)
        try:
            with httpx.Client(
                timeout=40, trust_env=False, follow_redirects=False
            ) as client:
                data = catalog.fetch(client, novel.strip())
        except httpx.HTTPStatusError as exc:
            raise ValueError(
                f"VNDB returned HTTP {exc.response.status_code}."
            ) from None
        except httpx.HTTPError:
            raise ValueError("Could not reach VNDB.") from None
        if not data["characters"]:
            raise ValueError("No spoiler-free character entries found for this VN.")
        target = path.with_name(f"vndb-{data['vn']}-{uuid4().hex}.json")
        write_json(target, data)
        info = {
            "path": str(target),
            "novel": data["vn"],
            "count": len(data["characters"]),
        }
        write_json(path.with_name("last-vndb.json"), info)
        return info

    @staticmethod
    def _valid_reference(vndb):
        path = Path(vndb)
        return path.is_absolute() and path.suffix.lower() == ".json" and path.is_file()

    @staticmethod
    def _inputs(source, vndb):
        root = Path(source)
        if not root.is_absolute() or not root.is_dir():
            raise ValueError("Choose the input folder.")
        if vndb and not TxtJobs._valid_reference(vndb):
            raise ValueError("Choose a local VNDB JSON file.")
        return root

    @staticmethod
    def _output(destination, game, root):
        if not Path(destination).is_absolute():
            raise ValueError("Choose the output folder.")
        parent = outside_game(
            str(Path(destination) / "result.json"),
            game,
            (".json",),
            "TXT translation",
        ).parent
        if root is not None and parent.resolve().is_relative_to(root.resolve()):
            raise ValueError("Choose an output folder outside the source.")
        return parent

    def paths(self, project_id, source, destination, vndb):
        """Check saved selections without reading game text or contacting providers."""
        with self.app.backend.lock:
            game = self.library.project(project_id).root
        problems = {}
        root = None
        if source:
            try:
                root = self._inputs(source, "")
            except OSError, ValueError:
                problems["source"] = "source_missing"
        if vndb and not self._valid_reference(vndb):
            problems["vndb"] = "reference_missing"
        if destination:
            try:
                self._output(destination, game, root)
            except OSError, ValueError:
                problems["destination"] = "output_invalid"
        return problems

    def estimate(self, project_id, source, roles, revision, vndb):
        root = self._inputs(source, vndb)
        with self.app.backend.lock:
            path, _, language = self.library.current(project_id)
            if language not in ("Japanese", "English") or [
                r["role"] for r in roles
            ] != list(ROLES):
                raise ValueError(
                    "Choose Japanese or English and configure the five roles."
                )
            meters = {
                r["role"]: Meter(
                    r["role"],
                    r["model"],
                    prices(self.app.translation.settings, r, revision),
                )
                for r in roles
            }
        return scenes.estimate(
            root, language, path, Path(vndb) if vndb else None, meters
        )

    def start(
        self,
        project_id,
        source,
        destination,
        roles,
        revision,
        vndb,
        confirmed,
        scene="",
        signature="",
    ):
        if confirmed is not True or self.app.closing:
            raise ValueError("Confirm translation first.")
        settings = self.app.translation.settings
        if scene:
            if (
                not 2 <= len(roles) <= 4
                or not signature
                or any(r["role"] != "translator" for r in roles)
            ):
                raise ValueError("Select one scene and two to four translation models.")
            configs = dict(zip("ABCD"[: len(roles)], roles, strict=True))
            routes = {k: resolve_one(settings, r, revision) for k, r in configs.items()}
            if len({(r.url, r.model) for r in routes.values()}) != len(routes):
                raise ValueError("Choose distinct models or API addresses.")
        else:
            routes = resolve(settings, roles, revision)
            configs = {r["role"]: r for r in roles}
        routes = {
            k: replace(
                r, meter=Meter(k, r.model, prices(settings, configs[k], revision))
            )
            for k, r in routes.items()
        }
        project = self.library.project(project_id)
        self.app.translation.idle(project_id)
        pair = language_pair.pair(self.app.translation.settings, project.root)
        if pair["target"] != "Russian" or pair["source"] not in ("Japanese", "English"):
            raise ValueError(
                "Choose Japanese or English into Russian in Options first."
            )
        root = self._inputs(source, vndb)
        parent = self._output(destination, project.root, root)
        path = self.library.path(project_id)
        folder = parent / (
            ("DazedTL-Compare-" if scene else "DazedTL-TXT-") + uuid4().hex
        )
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
                    args=(
                        root,
                        folder,
                        pair["source"],
                        routes,
                        vndb,
                        path,
                        scene,
                        signature,
                    ),
                )
                self.worker.start()
                return dict(self.info)
        except Exception:
            self.info = idle()
            self.app.txt_analysis.release()
            raise

    def _work(self, root, folder, language, routes, vndb, path, scene, signature):
        def usage():
            return [r.meter.summary() for r in routes.values() if r.meter]

        def progress(stage):
            with self.lock:
                if self.cancel.is_set() or self.app.closing:
                    raise Stopped
                self.info["usage"] = usage()
                if isinstance(stage, str):
                    self.info["stage"] = stage
                    self.info.pop("progress", None)
                elif isinstance(stage, dict):
                    self.info["progress"] = stage
                else:
                    self.info["requests"] += 1

        try:
            with httpx.Client(
                timeout=180,
                trust_env=False,
                follow_redirects=False,
                event_hooks={"request": [progress]},
            ) as client:
                if scene:
                    report = scenes.compare(
                        root,
                        language,
                        path,
                        Path(vndb) if vndb else None,
                        folder,
                        client,
                        routes,
                        scene,
                        signature,
                        progress,
                        report_progress=progress,
                    )
                    successful = sum(not m["error"] for m in report["models"])
                    result = {
                        "state": "done" if successful else "failed",
                        "stage": f"Comparison · {successful} of {len(routes)} succeeded",
                        "comparison": report,
                    }
                else:
                    run(
                        root,
                        folder,
                        client,
                        source=language,
                        memory=library.memory(path, language, root),
                        limits=library.state(path).get("limits"),
                        routes=routes,
                        auto=True,
                        vndb_file=Path(vndb) if vndb else None,
                        progress=progress,
                        report=progress,
                    )
            if not scene:
                library.finish(path, language, root, folder)
                warnings = json.loads((folder / "warnings.json").read_text("utf8"))
                summary = json.loads((folder / "run.json").read_text("utf8"))["summary"]
                result = {
                    "state": "done",
                    "stage": f"Complete · {summary['lines']} lines · {summary['skipped']} skipped files",
                    "progress": {
                        "file": "",
                        "files": summary["files"],
                        "files_done": summary["files"],
                        "skipped": summary["skipped"],
                        "scenes": summary["scenes"],
                        "scenes_done": summary["scenes"],
                        "lines": summary["lines"],
                        "lines_done": summary["lines"],
                    },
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
        result["usage"] = usage()
        try:
            if folder.is_dir():
                write_json(folder / "usage.json", result["usage"])
        except OSError:
            result["stage"] += " · Could not save usage.json"
        with self.lock:
            if result["state"] == "failed":
                result["stage"] = self.info["stage"] + " · " + result["stage"]
                for route in routes.values():
                    key = route.headers.get("Authorization", "").removeprefix("Bearer ")
                    if key:
                        result["stage"] = result["stage"].replace(key, "***")
            self.info.update(result)
            self.app.txt_analysis.release()
