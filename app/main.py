"""FastAPI app that resolves an Instagram reel link and proxies its video.

Routes:
  GET  /              -> the single-page UI
  POST /api/resolve   -> resolve a reel URL to metadata + a local stream path
  GET  /video/{code}  -> range-aware streaming proxy of the CDN video
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from .extractor import ExtractError, invalidate, parse_shortcode, resolve

STATIC_DIR = Path(__file__).parent / "static"

# Instagram's CDN rejects requests without a browser-like UA and referer.
_CDN_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
    ),
    "Referer": "https://www.instagram.com/",
}

_PASS_THROUGH_HEADERS = (
    "content-type",
    "content-length",
    "content-range",
    "content-encoding",
    "accept-ranges",
)

app = FastAPI(title="Instagram Reel Clean Viewer")
_client = httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(30.0))


@app.on_event("shutdown")
async def _shutdown() -> None:
    await _client.aclose()


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/resolve")
async def api_resolve(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid request body."}, status_code=400)

    if not isinstance(body, dict):
        return JSONResponse({"error": "Invalid request body."}, status_code=400)

    url = body.get("url", "")
    try:
        shortcode = parse_shortcode(url)
        info = await asyncio.to_thread(resolve, shortcode)
    except ExtractError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    return JSONResponse(
        {
            "shortcode": info.shortcode,
            "stream_url": f"/video/{info.shortcode}",
            "title": info.title,
            "uploader": info.uploader,
            "duration": info.duration,
            "thumbnail": info.thumbnail,
        }
    )


@app.get("/video/{shortcode}")
async def video(shortcode: str, request: Request):
    try:
        info = await asyncio.to_thread(resolve, shortcode)
    except ExtractError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    range_header = request.headers.get("range")

    async def open_upstream(cdn_url: str):
        headers = dict(_CDN_HEADERS)
        if range_header:
            headers["Range"] = range_header
        req = _client.build_request("GET", cdn_url, headers=headers)
        return await _client.send(req, stream=True)

    upstream = await open_upstream(info.video_url)

    # A signed CDN URL can expire before our TTL; re-resolve once on 403.
    if upstream.status_code == 403:
        await upstream.aclose()
        invalidate(shortcode)
        try:
            info = await asyncio.to_thread(resolve, shortcode, force=True)
        except ExtractError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        upstream = await open_upstream(info.video_url)

    response_headers = {
        key: value
        for key, value in upstream.headers.items()
        if key.lower() in _PASS_THROUGH_HEADERS
    }
    response_headers.setdefault("accept-ranges", "bytes")

    async def body_iter():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()

    return StreamingResponse(
        body_iter(),
        status_code=upstream.status_code,
        headers=response_headers,
        media_type=upstream.headers.get("content-type", "video/mp4"),
    )
