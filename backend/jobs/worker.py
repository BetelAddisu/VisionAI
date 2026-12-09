"""Single-worker job processor.

Handlers are registered against job types. The worker claims one pending job
at a time, runs its handler, and records the outcome. This enforces the
hardware rule: only one heavy AI job executes at once.
"""
from __future__ import annotations

import threading
import time
import traceback
from typing import Any, Callable

from backend.core import ProjectManager
from backend.jobs.queue import JobQueue
from backend.logging import get_logger

log = get_logger("worker")

JobHandler = Callable[[dict[str, Any], Any], None]


class JobWorker:
    def __init__(self, project_manager: ProjectManager) -> None:
        self.project_manager = project_manager
        self._handlers: dict[str, JobHandler] = {}
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._running_project: str | None = None
        # Hardware rule: one heavy job at a time, whichever thread asks.
        self._job_lock = threading.Lock()
        # Uploads are network-bound: they get their own lane so a post doesn't wait
        # hours behind analysis, and analysis doesn't wait behind a slow upload.
        self._net_lock = threading.Lock()
        self._net_thread: threading.Thread | None = None
        self._running_net: str | None = None

    def register(self, job_type: str, handler: JobHandler) -> None:
        self._handlers[job_type] = handler

    def handlers(self) -> dict[str, JobHandler]:
        return dict(self._handlers)

    def process_one(self, project_id: str, lane: str | None = None) -> bool:
        """Claim and run a single pending job. ``lane`` = "heavy" (everything but
        posts), "network" (posts only) or None (any). Returns True if a job ran."""
        if lane == "network":
            with self._net_lock:
                return self._process_one_locked(project_id, lane)
        with self._job_lock:
            return self._process_one_locked(project_id, lane)

    def _process_one_locked(self, project_id: str, lane: str | None = None) -> bool:
        if project_id in self.project_manager.deleting:
            return False
        ctx = self.project_manager.open_project(project_id)
        queue = JobQueue(ctx.repo)
        job = queue.claim_next(project_id,
                               only_type="publish" if lane == "network" else None,
                               exclude_type="publish" if lane == "heavy" else None)
        if not job:
            return False
        if lane == "network":
            self._running_net = project_id
        else:
            self._running_project = project_id
        log.info("job started", extra={
            "job_id": job["id"], "project_id": project_id,
            "action": job["job_type"], "status": "running"})
        handler = self._handlers.get(job["job_type"])
        try:
            if handler is None:
                raise RuntimeError(f"No handler registered for job type {job['job_type']}")
            handler(job, ctx)
            queue.update(job["id"], status="completed", progress=1.0)
            log.info("job completed", extra={
                "job_id": job["id"], "project_id": project_id,
                "action": job["job_type"], "status": "done"})
        except Exception as exc:  # noqa: BLE001
            tb = traceback.format_exc()
            queue.update(job["id"], status="failed", error=str(exc))
            log.error("job failed", extra={
                "job_id": job["id"], "project_id": project_id,
                "action": job["job_type"], "status": "failed", "error": str(exc)})
            log.debug(tb)
        finally:
            if lane == "network":
                self._running_net = None
            else:
                self._running_project = None
        return True

    def drain(self, project_id: str, max_iterations: int = 1000) -> int:
        """Run all pending jobs for a project synchronously. Returns count."""
        count = 0
        for _ in range(max_iterations):
            if not self.process_one(project_id):
                break
            count += 1
        return count

    def start_background(self, project_id: str | None = None,
                         poll_interval: float = 1.0) -> None:
        """Start the single background worker thread. It serves every project
        (one heavy job at a time); ``project_id`` is accepted for backwards
        compatibility and simply checked first."""
        if self._thread and self._thread.is_alive():
            return

        def _project_ids() -> list[str]:
            ids = [p["id"] for p in self.project_manager.list_projects()
                   if p.get("id") and p["id"] not in self.project_manager.deleting]
            if project_id and project_id in ids:
                ids.remove(project_id)
                ids.insert(0, project_id)
            return ids

        def _loop(lane: str) -> None:
            while not self._stop.is_set():
                try:
                    ran = False
                    for pid in _project_ids():
                        if self._stop.is_set():
                            break
                        if self.process_one(pid, lane):
                            ran = True
                            break  # re-check from the top: keeps ordering fair
                    if not ran:
                        time.sleep(poll_interval)
                except Exception as exc:  # noqa: BLE001
                    log.error("worker loop error", extra={"error": str(exc)})
                    time.sleep(poll_interval)

        # Jobs left "running" when the app was closed start again.
        for pid in _project_ids():
            try:
                n = self.project_manager.open_project(pid).repo.requeue_interrupted_jobs()
                if n:
                    log.info("requeued interrupted jobs", extra={"project_id": pid, "count": n})
            except Exception as exc:  # noqa: BLE001
                log.warning("requeue failed", extra={"project_id": pid, "error": str(exc)})

        self._stop.clear()
        self._thread = threading.Thread(target=_loop, args=("heavy",), daemon=True,
                                        name="visionai-worker")
        self._thread.start()
        self._net_thread = threading.Thread(target=_loop, args=("network",), daemon=True,
                                            name="visionai-uploads")
        self._net_thread.start()

    def stop(self) -> None:
        self._stop.set()
        for t in (self._thread, self._net_thread):
            if t:
                t.join(timeout=5.0)

    @property
    def is_running(self) -> bool:
        return self._running_project is not None
