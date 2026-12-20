"""CodeGuard local dashboard. Run from the trusted checkout as a module."""
import asyncio
import os
import platform
import re
import secrets
import threading
import time
from dataclasses import asdict, replace
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Literal

from codeguard.verification.session_summary import summary as proof_summary
from codeguard.modules.code_intelligence import inspect_code
from codeguard.modules.repository_doctor import inspect_repository
from codeguard.security.inventory import identity, label
from codeguard.core.context import canonicalize_root
from codeguard.core.orchestrator import Orchestrator, Outcome
from codeguard.modules.safe_fix import run_fix
from codeguard.modules.sandbox_guard import run_sandbox
from codeguard.modules.agent_core import run_agent
from codeguard.modules.smart_terminal import answer as repository_advice
from codeguard.llm import Settings
from codeguard.modules.command_guard import CommandGuard

HOST = "127.0.0.1:8765"
ORIGIN = "http://" + HOST
DIST = Path(__file__).parent / "dist"
TEMPLATES = {"status": ("git", "status"), "branch": ("git", "branch", "--show-current")}


class Turn(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    mode: Literal["repo", "ask", "do", "status", "branch", "clear", "agent", "sandbox", "fix", "autofix"]
    language: Literal["English", "Hindi", "Hinglish"] = "English"
    text: str = Field(max_length=1800, default="")
    cloud: bool = False
    chat: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    share_history: bool = False

    @model_validator(mode="after")
    def check_scope(self):
        if self.mode in ("fix", "autofix"):
            if self.chat is not None or self.share_history or self.cloud:
                raise ValueError("Only fresh in-turn consent is supported")
            return self
        if self.mode == "repo":
            if self.cloud or self.chat or self.share_history or len(self.text) > 256:
                raise ValueError("Local repository question only")
            return self
        if self.mode == "sandbox":
            if self.cloud or self.chat or self.share_history:
                raise ValueError("Local snippet only")
            return self
        if len(self.text) > 256 and not (self.mode == "ask" and self.chat):
            raise ValueError("Only developer questions may use longer input.")
        if self.mode not in ("ask", "clear") and (self.chat or self.share_history):
            raise ValueError("Chat context is not executable.")
        return self


def cloud_guard():
    try:
        env = os.environ
        if env.get("CODEGUARD_LLM_API_KEY"):
            return CommandGuard(Settings(
                cloud=True, max_calls=10, model=env["CODEGUARD_LLM_MODEL"],
                input_rate=int(env["CODEGUARD_LLM_INPUT_RATE"]),
                output_rate=int(env["CODEGUARD_LLM_OUTPUT_RATE"])))
    except (KeyError, ValueError, OverflowError):
        pass
    return None


def snapshot(controller, cloud):
    try:
        rows = []
        for session, events in controller.history(limit=50):
            entries = [e.model_dump(include={"kind", "operation", "decision", "rule_id",
                       "duration_ms", "status", "timestamp", "usage"}, exclude_none=True)
                       for e in events]
            rows.append(dict(id=session.session_id, status=session.status,
                             time=session.created_at, events=entries))
    except Exception:
        rows = None
    try:
        policy = controller.policy()
    except Exception:
        policy = None
    return dict(project=label(controller.root), system=platform.system(),
                python=platform.python_version(), rows=rows, policy=policy, cloud=cloud)


def create_app(controller, key, guard=None):
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    busy = threading.Lock()
    from dashboard.import_agent import attach
    register, registry = attach(app, key, HOST, ORIGIN, busy, guard, controller)
    from dashboard.workspace_api import attach_workspace, ACTIONS as V2_ACTIONS
    attach_workspace(app, key, HOST, ORIGIN, busy, controller, registry, guard=guard)
    conversations = {}
    try:
        scan_root = canonicalize_root(controller.root)
        expected = identity(scan_root)
    except (OSError, ValueError):
        expected = None

    def ask(req):
        # No controller.run_action, preview callback or executable input on this path.
        if req.chat and not req.share_history:
            return Outcome("DENIED", reason="Consent required for developer chat.")
        store = controller.store
        try:
            store.migrate()
            sid = store.start_session()
        except Exception:
            return Outcome("INCONCLUSIVE", reason="Cannot start usage audit. Check history.")
        result = Outcome("INCONCLUSIVE", reason="Answer unavailable. Check history.")
        pairs = conversations.get(req.chat, [])
        try:
            if req.chat:
                result = guard.explain(req.text, pairs, audit=(store, sid))
            else:
                result = guard.ask(req.text, audit=(store, sid))
        except Exception:
            pass
        status = {"SUCCESS": "COMPLETED", "DENIED": "DENIED",
                  "BUDGET_EXHAUSTED": "BUDGET_EXHAUSTED",
                  "INCONCLUSIVE": "INCONCLUSIVE"}.get(result.status, "FAILED")
        try:
            store.finish_session(sid, status)
        except Exception:
            return Outcome("INCONCLUSIVE", reason="Audit closure uncertain. Check history.")
        if req.chat and result.status == "SUCCESS":
            if len(conversations) >= 10 and req.chat not in conversations:
                conversations.pop(next(iter(conversations)))
            conversations[req.chat] = (pairs + [(req.text, result.stdout)])[-3:]
        return replace(result, session_id=sid)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        h = request.headers
        if (h.get("host") != HOST or h.get("origin", ORIGIN) != ORIGIN
                or (request.method != "GET" and not (
                    request.method == "POST" and request.url.path in ("/api/inventory", "/api/code-intelligence", "/api/agent-proof", "/api/github-import") + V2_ACTIONS
                    and h.get("origin") == ORIGIN))):
            return Response(status_code=403)
        if request.url.path.startswith("/api/") and not secrets.compare_digest(
                h.get("authorization", "").encode(), ("Bearer " + key).encode()):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; connect-src 'self' ws://" + HOST +
            "; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})
        return response

    @app.post("/api/code-intelligence")
    @app.post("/api/inventory")
    async def inventory(request: Request):
        if request.url.query or request.headers.get("content-length", "0") != "0":
            return Response(status_code=400)
        async for chunk in request.stream():
            if chunk:
                return Response(status_code=400)
        if expected is None:
            return Response(status_code=403)

        def scan():
            if not busy.acquire(blocking=False):
                return Response(status_code=409)
            try:
                if request.url.path == "/api/code-intelligence":
                    return inspect_code(scan_root, expected)
                return inspect_repository(scan_root, expected)
            except (ValueError, OSError):
                return Response(status_code=403)
            except Exception:
                return Response(status_code=500)
            finally:
                busy.release()

        return await asyncio.to_thread(scan)

    @app.post("/api/agent-proof")
    async def agent_proof(request: Request):
        # Keep the session handle out of URLs and access logs.
        ids = request.headers.getlist("x-codeguard-session")
        if (len(ids) != 1 or not re.fullmatch(r"[0-9a-f]{32}", ids[0])
                or request.url.query or request.headers.get("content-length", "0") != "0"):
            return Response(status_code=400)
        async for chunk in request.stream():
            if chunk:
                return Response(status_code=400)

        def check():
            if not busy.acquire(blocking=False):
                return Response(status_code=409)
            try:
                if expected is None or controller.root != scan_root or identity(scan_root) != expected:
                    return Response(status_code=403)
                report = proof_summary(controller, ids[0])
                if controller.root != scan_root or identity(scan_root) != expected:
                    return Response(status_code=403)
                return report
            except Exception:
                return Response(status_code=503)
            finally:
                busy.release()

        return await asyncio.to_thread(check)

    @app.get("/api/state")
    def state():
        return snapshot(controller, guard is not None)

    @app.websocket("/turn")
    async def turn(ws: WebSocket):
        if ws.headers.get("host") != HOST or ws.headers.get("origin") != ORIGIN:
            await ws.close()
            return
        await ws.accept()
        loop = asyncio.get_running_loop()

        async def review(preview, deadline):
            ticket = secrets.token_urlsafe(24)
            await ws.send_json(dict(preview=preview, ticket=ticket))
            reply = await asyncio.wait_for(ws.receive_json(), 60)
            return time.monotonic() < deadline and reply == {"approve": ticket}

        def confirm(preview):
            task = asyncio.run_coroutine_threadsafe(review(preview, time.monotonic()+60), loop)
            try:
                return task.result(timeout=61) is True
            except Exception:
                task.cancel()
                return False

        def activity(phase, detail, done, total):
            frame = dict(activity=phase, detail=detail, done=done, total=total)
            future = asyncio.run_coroutine_threadsafe(ws.send_json(frame), loop)
            try:
                future.result(timeout=3)
            except Exception:
                future.cancel()
                raise

        def process(req):
            if not busy.acquire(blocking=False):
                return Outcome("CONFLICT", reason="Another request is active.")
            try:
                if req.mode == "repo":
                    if expected is None:
                        return Outcome("DENIED", reason="Active repository unavailable.")
                    return repository_advice(req.text, scan_root, expected, explicit=True)
                if req.mode == "clear":
                    conversations.pop(req.chat, None)
                    return Outcome("SUCCESS", reason="Conversation cleared.")
                if req.mode in ("fix", "autofix"):
                    return run_fix(req.text, req.language, controller, guard,
                                   automatic=req.mode == "autofix", confirm=confirm, emit=activity)
                if req.mode == "sandbox":
                    return run_sandbox(req.text, controller, confirm=confirm, emit=activity)
                if req.mode == "agent":
                    return run_agent(req.text, controller, confirm=confirm, emit=activity)
                if req.mode in TEMPLATES:
                    argv = TEMPLATES[req.mode]

                    def prepare(store, sid):
                        prompt = " ".join(argv) + " | Read-only Git query. May reveal names."
                        if confirm(prompt + "\nProject: " + ascii(str(controller.root))):
                            return argv
                        return Outcome("APPROVAL_DECLINED", sid, "No confirmation.")

                    return controller.run_action(None, prepare=prepare)
                if not req.cloud or guard is None:
                    return Outcome("DENIED", reason="Cloud consent and configuration required.")
                if req.mode == "ask":
                    return ask(req)
                return guard.do(req.text, controller, confirm=confirm)
            finally:
                busy.release()

        try:
            token = await asyncio.wait_for(ws.receive_text(), 5)
            if not secrets.compare_digest(token.encode(), key.encode()):
                return
            req = Turn.model_validate(await asyncio.wait_for(ws.receive_json(), 10))
            result = await asyncio.to_thread(process, req)
            await ws.send_json(asdict(result))
        except Exception:
            # Never expose validation inputs, project settings or provider exceptions.
            pass
        finally:
            try:
                await ws.close()
            except Exception:
                pass

    @app.get("/api/github-preview")
    async def github_preview(url: str, branch: str = ""):
        from dashboard.github_preview import preview
        from dashboard.github_import import failure
        if len(url) > 256 or len(branch) > 256:
            return Response(status_code=400)
        if not busy.acquire(blocking=False):
            return Response(status_code=409)
        try:
            return await asyncio.to_thread(preview, url, branch)
        except Exception as exc:
            from fastapi.responses import JSONResponse
            return JSONResponse({"error":failure(exc)},status_code=400)
        finally:
            busy.release()

    @app.post("/api/github-import")
    async def github_import(url: str, branch: str, commit: str, request: Request, sample_only: bool = False, python_only: bool = False, folder: str = "", multi_only: bool = False):
        from dashboard.github_import import import_snapshot, sample, failure
        if len(folder)>120 or len(url)>256 or len(branch)>256 or not re.fullmatch(r"[a-f0-9]{40}", commit):
            return Response(status_code=400)
        if request.headers.get("content-length", "0") != "0":
            return Response(status_code=400)
        if not busy.acquire(blocking=False):
            return Response(status_code=409)
        try:
            if python_only or multi_only:
                from dashboard.python_view import import_python
                return await asyncio.to_thread(import_python, url, branch, commit, folder, register, multi=multi_only)
            if sample_only:
                return await asyncio.to_thread(sample, url, branch, commit, folder)
            return await asyncio.to_thread(import_snapshot, url, branch, commit, register)
        except Exception as exc:
            from fastapi.responses import JSONResponse
            return JSONResponse({"error":failure(exc)}, status_code=400)
        finally:
            busy.release()

    if DIST.is_dir():
        app.mount("/", StaticFiles(directory=DIST, html=True))
    return app


if __name__ == "__main__":
    import socket
    import uvicorn
    if not (DIST / "index.html").exists():
        raise SystemExit("Build dashboard first with npm run build.")
    secret = secrets.token_urlsafe(32)
    server = create_app(Orchestrator(Path.cwd()), secret, cloud_guard())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 8765))
        print("Private dashboard link (do not share): " + ORIGIN + "/#" + secret, flush=True)
        config = uvicorn.Config(server, access_log=False, proxy_headers=False,
                                ws="websockets-sansio", ws_max_size=8192, ws_max_queue=4)
        uvicorn.Server(config).run(sockets=[sock])
