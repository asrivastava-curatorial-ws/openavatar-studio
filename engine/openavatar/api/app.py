"""The web server: pages, sign-in, security headers, and the routes for the Studio and the displays."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.middleware.gzip import GZipMiddleware

from .. import __version__
from ..paths import PACKAGE, TITLES, Paths
from .common import body
from .security import COOKIE, SESSION_HOURS, Gate, good_host, same_origin

CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval' blob:; worker-src 'self' blob:; connect-src 'self' ws: wss: blob: data:; img-src 'self' blob: data:; "
       "media-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")
PAGES = {"studio": "/studio", "runner": "/setup", "animator": "/animator"}  # where each program begins
HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
           "Permissions-Policy": "microphone=(self), camera=(self), xr-spatial-tracking=(self), fullscreen=(self), geolocation=(), payment=(), usb=()"}
MIME = {".glb": "model/gltf-binary", ".vrm": "model/gltf-binary", ".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".json": "application/json", ".ktx2": "image/ktx2",
        ".wasm": "application/wasm", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".woff": "font/woff", ".html": "text/html; charset=utf-8",
        ".fbx": "application/octet-stream", ".hdr": "application/octet-stream", ".bin": "application/octet-stream", ".txt": "text/plain; charset=utf-8", ".tflite": "application/octet-stream",
        ".data": "application/octet-stream", ".binarypb": "application/octet-stream"}


def create_app(core, gate: Gate, control) -> FastAPI:
    name = TITLES[core.app]
    app = FastAPI(title=name, version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    ui = Paths.ui()

    def lan() -> bool:
        return bool(core.settings["network"]["lan"])

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        if not good_host(host, lan()):
            return JSONResponse({"detail": "This address is not allowed."}, 421)
        if request.method not in ("GET", "HEAD") and not same_origin(request.headers.get("origin"), host):
            return JSONResponse({"detail": "This request came from another website."}, 403)
        path = request.url.path
        if control.busy_moving and path.startswith("/api/") and path not in ("/api/status", "/api/health", "/api/me"):
            return JSONResponse({"detail": "The files are being moved. This takes a moment."}, 503)
        r: Response = await call_next(request)
        for h, v in HEADERS.items():
            r.headers.setdefault(h, v)
        if r.headers.get("content-type", "").startswith("text/html"):
            r.headers["Content-Security-Policy"] = CSP
        if request.url.path.startswith("/api/"):
            r.headers.setdefault("Cache-Control", "no-store")
        return r

    app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=5)

    @app.exception_handler(Exception)
    async def broken(_request: Request, e: Exception):
        import logging

        logging.getLogger("openavatar.api").exception("request failed", exc_info=e)
        return JSONResponse({"detail": "Something went wrong. The log has the details."}, 500)

    # ------------------------------------------------------------ sign-in
    def signed_in(r: Response, request: Request) -> Response:
        r.set_cookie(COOKIE, gate.new_session(), max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", secure=request.url.scheme == "https", path="/")
        return r

    @app.get("/api/health")
    async def health():
        return {"app": name, "version": __version__, "ok": True}

    @app.get("/api/me")
    async def me(request: Request):
        try:
            gate.admin(request)
            ok = True
        except HTTPException:
            ok = False
        return {"admin": ok, "has_pin": gate.has_pin, "version": __version__, "app": core.app}

    @app.post("/api/login")
    async def login(request: Request):
        d = await body(request)
        if gate.valid_key(d.get("key")) or (d.get("here") and gate.is_home(request)) or (d.get("pin") and gate.check_pin(str(d["pin"]), request.client.host if request.client else "?")):
            return signed_in(JSONResponse({"admin": True}), request)
        raise HTTPException(401, "That PIN is not right." if gate.has_pin else f"Open {name} on the PC it runs on, and set a PIN there first.")

    @app.post("/api/logout")
    async def logout():
        r = JSONResponse({"ok": True})
        r.delete_cookie(COOKIE, path="/")
        return r

    # ------------------------------------------------------------ files everyone may see
    @app.get("/api/assets/{name}")
    async def asset(name: str):
        """Uploaded models and pictures. Their names are long random strings, so only those who were given one can ask."""
        if not re.fullmatch(r"[\w\-]{12,40}\.(glb|vrm|webp|png|jpg|json)", name) or not (core.paths.assets / name).is_file():
            raise HTTPException(404, "This file no longer exists.")
        return FileResponse(core.paths.assets / name, media_type=MIME[Path(name).suffix], headers={"Cache-Control": "private, max-age=31536000, immutable"})

    @app.get("/avatars/{name}")
    async def shipped_file(name: str):
        if core.app != "animator" and re.fullmatch(r"[\w\-]+\.(glb|vrm|webp|svg)", name):
            from .. import characters

            for d in characters.folders(core.paths):
                if (d / name).is_file():
                    return FileResponse(d / name, media_type=MIME[Path(name).suffix], headers={"Cache-Control": "public, max-age=3600"})
        raise HTTPException(404, "Not found.")

    if core.app != "animator":
        from . import live

        app.include_router(live.routes(core, lan))
    if core.app == "animator":
        from ..animator import api as animator

        app.include_router(animator.routes(core, gate, control))
        app.include_router(animator.live(core, gate, lan))
    elif core.app == "runner":
        from ..runner import api as runner

        control.desk = runner.Desk(core, control, gate)  # type: ignore[arg-type]
        app.include_router(runner.remote(core, control))  # type: ignore[arg-type]
        app.include_router(runner.routes(core, gate, control))  # type: ignore[arg-type]
    else:
        from . import admin, publish

        app.include_router(admin.routes(core, gate, control))
        app.include_router(publish.routes(core, gate, control))

    # ------------------------------------------------------------ pages
    def html(name: str) -> Response:
        if ui is None:
            return Response("The user interface has not been built. Run: npm ci && npm run build  (in the ui folder)", 503, media_type="text/plain")
        return FileResponse(ui / name, media_type=MIME[".html"], headers={"Cache-Control": "no-cache"})

    @app.get("/")
    async def home():
        return RedirectResponse(PAGES[core.app])

    @app.get(PAGES[core.app])
    async def start():
        return html({"runner": "setup.html", "animator": "animator.html"}.get(core.app, "studio.html"))

    @app.get("/stage/{sid}")
    async def stage(sid: str):
        return html("stage.html")

    @app.get("/licenses.txt")
    async def licences():
        f = next((p for p in (PACKAGE / "data" / "THIRD_PARTY.md", PACKAGE.parent.parent / "docs" / "THIRD_PARTY.md") if p.is_file()), None)
        return FileResponse(f, media_type=MIME[".txt"]) if f else Response("", media_type="text/plain")

    @app.get("/{path:path}")
    async def static(path: str):
        if ui is None:
            raise HTTPException(404, "Not found.")
        f = (ui / path).resolve()
        if not f.is_relative_to(ui.resolve()) or not f.is_file() or f.suffix not in MIME:
            raise HTTPException(404, "Not found.")
        cache = "public, max-age=31536000, immutable" if path.startswith("static/") else "no-cache"
        return FileResponse(f, media_type=MIME[f.suffix], headers={"Cache-Control": cache})

    return app
