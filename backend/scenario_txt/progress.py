"""Report completed work, independently of HTTP retries and response sizes."""

from collections import Counter


def files(items, report, skipped):
    """Count a file only after the caller has finished working on it."""
    for done, (name, value) in enumerate(items.items()):
        report(
            {
                "file": name,
                "files": len(items),
                "files_done": done,
                "skipped": skipped(),
            }
        )
        yield name, value
    report(
        {
            "file": "",
            "files": len(items),
            "files_done": len(items),
            "skipped": skipped(),
        }
    )


class SceneProgress:
    """One pass over contiguous, single-scene batches. Reset for each stage."""

    def __init__(self, doc, names, report):
        self.report = report
        self.names = names
        self.sizes = Counter(row["scene"] for row in doc["lines"])
        self.lines = len(doc["lines"])
        self.reset()

    def reset(self):
        self.done = self.scenes_done = self.in_scene = 0

    def batches(self, scene, batches):
        for batch in batches:
            self._send(scene)
            yield batch
            # A failed or interrupted batch never reaches this point.
            self.done += len(batch)
            self.in_scene += len(batch)
            if self.in_scene == self.sizes[scene]:
                self.scenes_done += 1
                self.in_scene = 0
            self._send(scene)

    def _send(self, scene):
        self.report(
            {
                "file": self.names[scene],
                "scenes": len(self.sizes),
                "scenes_done": self.scenes_done,
                "lines": self.lines,
                "lines_done": self.done,
            }
        )


def tracked(batches, scene, tracker):
    return tracker.batches(scene, batches) if tracker else batches
