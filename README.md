# Reel Viewer

Local web app to watch Instagram reels without login walls, app-redirect
interstitials, or popups. Paste a reel link, press Watch, and the video plays
in a clean player. Nothing is downloaded to disk; the server proxies the video
bytes straight from Instagram's CDN to your browser.

> Written by [Claude Code](https://claude.com/claude-code).

## How it works

1. You paste a reel URL and submit.
2. The server extracts the shortcode and asks `yt-dlp` to resolve the reel to a
   direct CDN video URL (used as a resolver only, `download=False`).
3. The server returns the reel's metadata plus a local stream path
   (`/video/<shortcode>`). The raw CDN URL never reaches the browser.
4. The browser's `<video>` element loads that local path; the server proxies
   the bytes from the CDN, forwarding `Range` requests so seeking works.

## Code summary

```
ig/
  app/
    main.py         FastAPI app: page route, resolve API, streaming proxy
    extractor.py    yt-dlp wrapper: URL parsing, resolution, TTL cache
    static/
      index.html    single-page UI (vanilla JS, inline CSS)
  requirements.txt  pegged dependencies
  Makefile          install / run / update / upgrade / clean targets
```

- **`app/extractor.py`** — the resolver.
  - `parse_shortcode(url)` validates an Instagram reel/post/tv link and pulls
    out the shortcode; anything else raises `ExtractError`.
  - `resolve(shortcode)` runs `yt-dlp` (no download) to get the direct CDN URL
    plus title/uploader/thumbnail, and caches the result in memory for ~20 min
    (CDN URLs are signed and short-lived). Expired entries are pruned on use.
  - yt-dlp errors are mapped to short, user-readable messages
    (login-required / not-found / generic).

- **`app/main.py`** — the web server, three routes.
  - `GET /` serves the single-page UI.
  - `POST /api/resolve` takes `{"url": "..."}`, resolves it (off the event loop
    via `asyncio.to_thread`, since yt-dlp is blocking), and returns metadata +
    the local `/video/<shortcode>` stream path.
  - `GET /video/<shortcode>` is a byte-for-byte streaming proxy: it forwards the
    browser's `Range` header to the CDN, passes back the status and the
    content-type/length/range/encoding headers, and re-resolves once if the CDN
    returns `403` (signed URL expired early).

- **`app/static/index.html`** — one input, a Watch button, and a `<video>`
  player. Metadata is inserted with `textContent` (not `innerHTML`) so a
  malicious reel title can't inject script. No frameworks, no build step.

## Run

```sh
make run
```

`make run` creates the virtualenv, installs the pegged dependencies, and starts
the server. Then open http://localhost:8000 and paste a reel link. Use
`make run PORT=9000` to change the port.

Prefer to do it by hand:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Make targets

Run `make help` to list them.

| Target        | What it does                                                     |
|---------------|------------------------------------------------------------------|
| `install`     | Install the pegged dependencies into the venv                    |
| `run`         | Install (if needed) and start the app (`PORT=8000` default)       |
| `update`      | Bump **yt-dlp only** to the latest nightly (the usual IG fix)    |
| `upgrade`     | Bump **all** dependencies to their latest versions               |
| `clean`       | Remove `__pycache__` / `.pyc` (keeps the venv)                   |
| `distclean`   | Also remove the venv                                             |

## Dependencies and pinning

Versions are pegged in `requirements.txt` for reproducible installs. `yt-dlp` is
pinned to a **pre-release nightly** (`2026.7.2.234458.dev0`) because only the
nightly reliably resolves Instagram reels; the latest *stable* release returns
an empty media response. The exact `.dev0` pin lets pip select it without a
global `--pre` flag.

`make upgrade` is the only sanctioned way to move off the pegged versions. After
upgrading, re-peg with `pip freeze` if you want the new versions to stick.

## Notes

- **Anonymous only.** No Instagram credentials or cookies are used. Some reels
  ask for a login even when public; those show a friendly error and can't be
  resolved.
- **Local personal use.** No rate limiting or multi-user hardening; `uvicorn`
  binds `127.0.0.1` by default, so it is not exposed on your network.
- **Maintenance.** Instagram changes its internals often. If reels stop
  resolving, run `make update` to pull the latest yt-dlp nightly.
