"""V2 read and control endpoints: repository sessions, memory and runs.

These carry the shared state the report asks for — one active repository with
its branch, commit and runtime readiness, visible from every tab — plus the
Agent Memory controls, so stored knowledge can be inspected and deleted rather
than accumulating invisibly.

Every route is GET for reads and POST with query parameters and an empty body
for actions, matching the existing boundary middleware. Repository bytes are
never written to the private folder: a past session is reconnected by
refetching its pinned commit, so a "verified snapshot" always means bytes that
were verified in this process.
"""
import asyncio
import re
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from codeguard.memory import MemoryStore, project_id
from codeguard.workflow import lifecycle

KEY = re.compile(r"[A-Za-z0-9_-]{16,64}")
SCOPES = ("all", "code", "experiences", "decisions", "runs")

# Paths the server's boundary middleware must allow as POST.
ACTIONS = ("/api/v2/memory/forget", "/api/v2/memory/settings",
           "/api/v2/repositories/activate", "/api/v2/repositories/forget",
           "/api/v2/reindex")


def _store(controller):
    """Memory lives in the same private folder as the audit history.

    Taking the directory from the controller's history store keeps one private
    location per profile and means a test or operator override applies to both.
    """
    try:
        directory = getattr(getattr(controller, "store", None), "directory", None)
        return MemoryStore(Path(controller.root), directory=directory).migrate()
    except Exception:
        return None


def _local_pid(controller):
    return project_id("local", str(Path(controller.root).resolve()))


def _empty_body(request):
    return (not request.headers.get("content-length", "0").strip("0")
            or request.headers.get("content-length", "0") == "0")


def attach_workspace(app, key, host, origin, busy, controller, registry,
                     *, guard=None):
    """Mount the V2 workspace routes. `registry` is the live import registry."""

    def sessions_payload():
        store = _store(controller)
        live = {}
        for handle, item in registry.items():
            live[handle] = dict(
                key=handle, live=True,
                label=getattr(item, "repo", "") or "repository",
                commit=getattr(item, "commit", "") or "",
                scope="archive" if getattr(item, "archive", None) is not None
                else "source-only",
                blocked=(item.report or {}).get("blocked") if
                getattr(item, "report", None) else None)
        rows = []
        if store is not None:
            try:
                for row in store.sessions(limit=25):
                    rows.append(dict(
                        key=row["session_key"], live=row["session_key"] in live,
                        label=row["label"], kind=row["kind"],
                        branch=row["branch"], commit=row["commit_sha"],
                        scope=row["scope"], files=row["file_count"],
                        bytes=row["byte_count"], runtime=row["runtime"],
                        last_seen=row["last_seen_at"], expires=row["expires_at"]))
            except Exception:
                rows = []
        known = {row["key"] for row in rows}
        rows.extend(entry for handle, entry in live.items() if handle not in known)
        rows.sort(key=lambda row: (not row.get("live"),
                                   -(row.get("last_seen") or 0)))
        return rows

    @app.get("/api/v2/readiness")
    def readiness():
        """What the global header shows on every page."""
        store = _store(controller)
        active = None
        for handle, item in registry.items():
            active = dict(key=handle, label=getattr(item, "repo", ""),
                          commit=getattr(item, "commit", ""),
                          scope="archive" if getattr(item, "archive", None)
                          is not None else "source-only")
        runtime = "unknown"
        try:
            from dashboard.import_agent import pins
            pins()
            runtime = "pinned runtime approved"
        except Exception:
            runtime = "no approved runtime: static analysis and staging only"
        memory_ok = store is not None
        return dict(active=active, sessions=len(registry), runtime=runtime,
                    cloud=guard is not None, memory=memory_ok,
                    lifecycle=dict(states=list(lifecycle.STATES),
                                   labels=lifecycle.LABELS),
                    stops={code: s.as_dict()
                           for code, s in lifecycle.STOPS.items()})

    @app.get("/api/v2/repositories")
    def repositories():
        return dict(sessions=sessions_payload())

    @app.post("/api/v2/repositories/forget")
    async def forget_repository(handle: str, request: Request):
        if not KEY.fullmatch(handle) or not _empty_body(request):
            return Response(status_code=400)
        store = _store(controller)
        removed = False
        if store is not None:
            try:
                removed = store.forget_session(handle)
            except Exception:
                removed = False
        registry.pop(handle, None)
        return dict(forgotten=removed, sessions=sessions_payload())

    @app.get("/api/v2/memory")
    def memory(project: str = ""):
        store = _store(controller)
        if store is None:
            return JSONResponse(
                {"error": "Memory storage is unavailable. Check the private "
                          "application folder permissions."}, status_code=503)
        pid = project if re.fullmatch(r"[0-9a-f]{32}", project or "") \
            else _local_pid(controller)
        try:
            return dict(projects=store.projects(), active=pid,
                        detail=store.inspect(pid),
                        decisions=store.decisions(pid, limit=25),
                        experiences=store.experiences(pid, limit=25),
                        runs=store.runs(pid, limit=25),
                        resumable=store.resumable(pid),
                        commits=store.indexed_commits(pid))
        except Exception:
            return JSONResponse({"error": "Memory could not be read."},
                                status_code=503)

    @app.post("/api/v2/memory/forget")
    async def forget(scope: str, request: Request, project: str = ""):
        """Delete stored knowledge. The user is the only caller of this."""
        if scope not in SCOPES or not _empty_body(request):
            return Response(status_code=400)
        store = _store(controller)
        if store is None:
            return Response(status_code=503)
        pid = project if re.fullmatch(r"[0-9a-f]{32}", project or "") \
            else _local_pid(controller)
        try:
            removed = store.forget(pid, scope=scope)
        except Exception:
            return JSONResponse({"error": "Deletion failed."}, status_code=503)
        return dict(scope=scope, removed=removed)

    @app.post("/api/v2/memory/settings")
    async def settings(request: Request, project: str = "", retention: int = 0,
                       remember_code: int = -1, remember_experiences: int = -1):
        if not _empty_body(request) or not (0 <= retention <= 3650):
            return Response(status_code=400)
        store = _store(controller)
        if store is None:
            return Response(status_code=503)
        pid = project if re.fullmatch(r"[0-9a-f]{32}", project or "") \
            else _local_pid(controller)
        try:
            store.ensure_project(pid, "local", str(Path(controller.root).name))
            return store.update_settings(
                pid, retention_days=retention or None,
                remember_code=None if remember_code < 0 else bool(remember_code),
                remember_experiences=None if remember_experiences < 0
                else bool(remember_experiences))
        except Exception:
            return JSONResponse({"error": "Settings could not be saved."},
                                status_code=503)

    @app.get("/api/v2/runs")
    def runs(project: str = "", run: str = ""):
        store = _store(controller)
        if store is None:
            return JSONResponse({"error": "Memory storage is unavailable."},
                                status_code=503)
        pid = project if re.fullmatch(r"[0-9a-f]{32}", project or "") \
            else _local_pid(controller)
        try:
            if run:
                if not re.fullmatch(r"[0-9a-f]{32}", run):
                    return Response(status_code=400)
                detail = store.get_run(run)
                if detail is None:
                    return Response(status_code=404)
                return detail
            return dict(runs=store.runs(pid, limit=50))
        except Exception:
            return JSONResponse({"error": "Run history could not be read."},
                                status_code=503)

    @app.post("/api/v2/reindex")
    async def reindex(handle: str, request: Request):
        """Rebuild a session's code index after its source changed."""
        if not KEY.fullmatch(handle) or not _empty_body(request):
            return Response(status_code=400)
        item = registry.get(handle)
        if item is None:
            return JSONResponse(
                {"error": "That repository session is no longer live. Reconnect "
                          "it from the Repositories tab."}, status_code=409)
        if not busy.acquire(blocking=False):
            return Response(status_code=409)

        def work():
            try:
                from codeguard.intelligence import index_sources, source_digest
                from dashboard import multi_scan
                archive = getattr(item, "archive", None)
                files = (multi_scan.archive_sources(archive) if archive is not None
                         else dict(getattr(item, "verified_sources", {}) or {}))
                entries, report = index_sources(files)
                store = _store(controller)
                if store is None:
                    return {"error": "Memory storage is unavailable."}
                pid = project_id("github", getattr(item, "repo", "repository"))
                store.ensure_project(pid, "github", getattr(item, "repo", ""))
                store.save_session(
                    session_key=handle, pid=pid,
                    branch=getattr(item, "branch", "") or "",
                    commit_sha=getattr(item, "commit", ""),
                    scope="archive" if archive is not None else "source-only",
                    snapshot_sha256=source_digest(files), file_count=len(files),
                    byte_count=sum(len(v) for v in files.values() if v),
                    runtime="archive" if archive is not None else "source-only")
                counts = store.index_commit(pid=pid,
                                            commit_sha=getattr(item, "commit", ""),
                                            files=entries)
                return dict(indexed=report, stored=counts, project=pid)
            except Exception:
                return {"error": "Indexing failed. Check source limits and the "
                                 "private application folder."}
            finally:
                busy.release()

        result = await asyncio.to_thread(work)
        if "error" in result:
            return JSONResponse(result, status_code=503)
        return result

    return sessions_payload
