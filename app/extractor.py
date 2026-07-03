"""Resolve Instagram reel/post URLs to a direct CDN video URL using yt-dlp.

yt-dlp is used purely as a resolver (download=False); it tracks Instagram's
anti-scraping changes so we don't hand-roll fragile GraphQL scraping. Resolved
CDN URLs are signed and short-lived, so results are cached with a short TTL.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

_SHORTCODE_RE = re.compile(
    r"instagram\.com/(?:[^/]+/)?(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)",
    re.IGNORECASE,
)

CACHE_TTL_SECONDS = 20 * 60


class ExtractError(Exception):
    """User-facing extraction failure with a readable message."""


@dataclass
class ResolvedVideo:
    shortcode: str
    video_url: str
    title: str | None
    uploader: str | None
    duration: float | None
    thumbnail: str | None


_cache: dict[str, tuple[ResolvedVideo, float]] = {}


def parse_shortcode(url: str) -> str:
    """Extract the shortcode from an Instagram reel/post URL, or raise."""
    if not url or not isinstance(url, str):
        raise ExtractError("Please provide a URL.")
    match = _SHORTCODE_RE.search(url.strip())
    if not match:
        raise ExtractError(
            "That doesn't look like an Instagram reel or post link. "
            "Expected something like https://www.instagram.com/reel/XXXX/"
        )
    return match.group(1)


def _extract(shortcode: str) -> ResolvedVideo:
    canonical = f"https://www.instagram.com/reel/{shortcode}/"
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "format": "best[ext=mp4]/best",
        "noplaylist": True,
    }
    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(canonical, download=False)
    except DownloadError as exc:
        raise ExtractError(_friendly_message(str(exc))) from exc

    video_url = info.get("url")
    if not video_url:
        raise ExtractError("Could not find a playable video for that link.")

    return ResolvedVideo(
        shortcode=shortcode,
        video_url=video_url,
        title=info.get("title"),
        uploader=info.get("uploader") or info.get("channel"),
        duration=info.get("duration"),
        thumbnail=info.get("thumbnail"),
    )


def _friendly_message(raw: str) -> str:
    low = raw.lower()
    if (
        "empty media" in low
        or "login" in low
        or "log in" in low
        or "logged-in" in low
        or "rate-limit" in low
        or "rate limit" in low
    ):
        return (
            "Instagram wouldn't return this reel anonymously right now. This often "
            "clears up on its own; try again shortly or with a different reel. "
            "(If it persists, updating yt-dlp usually helps: pip install -U yt-dlp.)"
        )
    if "not exist" in low or "not available" in low or "404" in low or "removed" in low:
        return "That reel could not be found. It may be private, deleted, or the link is wrong."
    return "Could not resolve that reel. Instagram may be blocking anonymous access right now."


def resolve(shortcode: str, *, force: bool = False) -> ResolvedVideo:
    """Return resolved video info for a shortcode, using the TTL cache."""
    now = time.monotonic()
    if not force:
        cached = _cache.get(shortcode)
        if cached and cached[1] > now:
            return cached[0]

    for key in [k for k, (_, expiry) in _cache.items() if expiry <= now]:
        del _cache[key]

    resolved = _extract(shortcode)
    _cache[shortcode] = (resolved, now + CACHE_TTL_SECONDS)
    return resolved


def invalidate(shortcode: str) -> None:
    _cache.pop(shortcode, None)
