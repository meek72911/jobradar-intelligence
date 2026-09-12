"""Lane D replay footing (PARKED for full build pending 10 recorded submits).
Records request traffic during a browser run so a future replay engine can
replay the submit HTTP directly. Recording is read-only observation — safe today."""

from __future__ import annotations

from ..core.logging import log


class ReplayRecorder:
    def __init__(self):
        self.requests: list[dict] = []
        self._attached = False

    def attach(self, page):
        """Subscribe to request events. Works with real Playwright pages and test fakes exposing .on()."""
        if self._attached:
            return
        try:
            page.on("request", self._on_request)
            self._attached = True
        except Exception as e:
            log.debug(f"replay attach skipped: {e}")

    def _on_request(self, request):
        try:
            self.requests.append(
                {
                    "method": getattr(request, "method", "?"),
                    "url": str(getattr(request, "url", ""))[:300],
                }
            )
        except Exception as e:
            log.debug(f"replay record skipped: {e}")

    def plan(self) -> dict:
        posts = [r for r in self.requests if r["method"] == "POST"]
        return {
            "requests_seen": len(self.requests),
            "posts": posts,
            "replayable": len(posts) == 1,
        }
