"""ASGI server for the React + Vite editorial frontend and bounded API proxy on :8501."""
from __future__ import annotations

from contextlib import asynccontextmanager
import mimetypes
import os
from pathlib import Path
import re

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse, Response
import httpx
import uvicorn

STREAM_REFRESH_RE = re.compile(r'^streams/([0-9a-fA-F-]{8,64})/refresh$')
ALLOWED_API_PREFIXES: tuple[str, ...] = (
    'health/ready',
    'health/live',
    'streams',
    'catalog',
    'catalog-map',
    'model-overview',
    'articles/',
    'events',
    'recommend',
)


def _resolve_dist_dir(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit).resolve()
    env_dir = os.environ.get('HMREC_WEB_DIST')
    if env_dir:
        return Path(env_dir).resolve()
    candidates = (
        Path('/opt/hmrec/web_dist'),
        Path(__file__).resolve().parents[3] / 'web' / 'dist',
    )
    for c in candidates:
        if c.is_dir():
            return c.resolve()
    return candidates[0]


def create_ui_app(
    *,
    dist_dir: str | Path | None = None,
    api_base_url: str | None = None,
    admin_password: str | None = None,
) -> FastAPI:
    """Create the ASGI application serving the SPA and proxying bounded `/api/*` routes."""
    root_dir = _resolve_dist_dir(dist_dir)
    upstream_url = api_base_url or os.environ.get('HMREC_API_URL', 'http://api:8000')
    app_secret = admin_password if admin_password is not None else os.environ.get('HM_APP_PASSWORD', '')

    client_holder: dict[str, httpx.AsyncClient] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        client_holder['http'] = httpx.AsyncClient(
            base_url=upstream_url,
            trust_env=False,
            timeout=httpx.Timeout(60.0, connect=10.0),
            follow_redirects=False,
        )
        try:
            yield
        finally:
            await client_holder['http'].aclose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get('/_stcore/health', response_class=PlainTextResponse)
    async def health() -> PlainTextResponse:
        return PlainTextResponse('ok', status_code=200)

    @app.websocket('/_stcore/stream')
    async def ws_probe(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            while True:
                msg = await websocket.receive_text()
                if msg == 'ping':
                    await websocket.send_text('pong')
        except WebSocketDisconnect:
            return
        except Exception:
            return

    @app.api_route('/api/{subpath:path}', methods=['GET', 'POST'])
    async def api_proxy(subpath: str, request: Request) -> Response:
        clean = subpath.lstrip('/')
        if '..' in clean or clean.startswith('admin'):
            raise HTTPException(status_code=403, detail='Forbidden route')

        http_client = client_holder['http']
        body = await request.body()
        if len(body) > 256 * 1024:
            raise HTTPException(status_code=413, detail='Payload too large')

        headers: dict[str, str] = {}
        ct = request.headers.get('content-type')
        if ct:
            headers['content-type'] = ct
        accept = request.headers.get('accept')
        if accept:
            headers['accept'] = accept

        refresh_match = STREAM_REFRESH_RE.fullmatch(clean)
        if refresh_match and request.method == 'POST':
            target_path = f'/admin/streams/{refresh_match.group(1)}/refresh'
            headers['Authorization'] = f'Bearer {app_secret}'
        else:
            if not any(clean == p or clean.startswith(p) for p in ALLOWED_API_PREFIXES):
                raise HTTPException(status_code=404, detail='Unknown API route')
            target_path = f'/{clean}'

        try:
            upstream_resp = await http_client.request(
                request.method,
                target_path,
                params=dict(request.query_params),
                content=body if body else None,
                headers=headers,
            )
        except httpx.HTTPError:
            raise HTTPException(status_code=503, detail='Upstream API unavailable') from None

        out_headers: dict[str, str] = {}
        for h_name in ('cache-control', 'content-type'):
            val = upstream_resp.headers.get(h_name)
            if val:
                out_headers[h_name] = val
        return Response(
            content=upstream_resp.content,
            status_code=upstream_resp.status_code,
            headers=out_headers,
        )

    @app.get('/{full_path:path}')
    async def serve_spa(full_path: str) -> Response:
        clean = full_path.strip('/')
        if clean:
            candidate = (root_dir / clean).resolve()
            try:
                candidate.relative_to(root_dir)
            except ValueError:
                raise HTTPException(status_code=404) from None
            if candidate.is_file() and not candidate.is_symlink():
                media_type, _ = mimetypes.guess_type(str(candidate))
                cache_hdr = (
                    'public, max-age=31536000, immutable'
                    if clean.startswith('assets/')
                    else 'public, max-age=300'
                )
                return FileResponse(
                    candidate,
                    media_type=media_type or 'application/octet-stream',
                    headers={'Cache-Control': cache_hdr},
                )
            # Missing asset file extensions should 404 rather than returning index.html
            if clean.startswith('assets/') or Path(clean).suffix in {
                '.js', '.css', '.png', '.jpg', '.jpeg', '.svg', '.json', '.ico', '.woff2', '.map'
            }:
                raise HTTPException(status_code=404)

        index_file = root_dir / 'index.html'
        if not index_file.is_file():
            return PlainTextResponse('UI bundle not built', status_code=503)
        return FileResponse(
            index_file,
            media_type='text/html; charset=utf-8',
            headers={'Cache-Control': 'no-cache'},
        )

    return app


def main() -> None:
    host = os.environ.get('HMREC_UI_HOST', '0.0.0.0')
    port = int(os.environ.get('HMREC_UI_PORT', '8501'))
    uvicorn.run(
        create_ui_app(),
        host=host,
        port=port,
        log_level='warning',
        access_log=False,
    )


if __name__ == '__main__':
    main()
