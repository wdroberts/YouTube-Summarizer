# YouTube Intelligence Pipeline

Extracts audio from a YouTube video, transcribes it (Whisper), writes a college-level summary (OpenAI), and finds
`.edu` / `.gov` / `.org` / publisher research links. Fully async; rate limited via slowapi middleware; temp files are
managed by a cleanup service.

> For personal/educational use only. Respect YouTube's Terms of Service and copyright; do not redistribute content.

## Setup
Requires Python 3.10+ and ffmpeg on your PATH (Windows: `winget install Gyan.FFmpeg`).
```bash
python -m venv venv && source venv/bin/activate     # Windows: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt                     # large: includes PyTorch for Whisper
cp .env.example .env                                # Windows: copy .env.example .env
# edit .env: set OPENAI_API_KEY and SEARCH_API_KEY (or SEARCH_PROVIDER=none to skip research links)
uvicorn src.main:app --reload
```
The Whisper model is downloaded and loaded in the background on first start. The optional
`ContentSummarizer.readability()` helper (not used by the API) needs `python -m nltk.downloader cmudict`.
Docs: http://localhost:8000/docs

## API
| Method | Path | Notes |
|---|---|---|
| GET | `/health` | liveness |
| POST | `/api/v1/process` | full pipeline; limit `RATE_LIMIT_PER_HOUR` (default 10) per IP |
| POST | `/api/v1/cleanup` | delete files older than `MAX_FILE_AGE_HOURS`; limit `RATE_LIMIT_CLEANUP_PER_HOUR` |
| GET | `/api/v1/stats` | storage stats |

```bash
curl -X POST localhost:8000/api/v1/process -H 'Content-Type: application/json' \
  -d '{"youtube_url":"https://www.youtube.com/watch?v=VIDEO_ID","max_summary_words":500,"num_research_links":5}'
```
Errors: 400 invalid/private/too-long video, 422 bad request body, 429 rate limited (with `Retry-After`),
503 upstream or configuration failure, 500 unexpected.

## Configuration
See `.env.example`. `SEARCH_PROVIDER` is `serpapi`, `bing`, `google` (`SEARCH_API_KEY=<cx>:<key>`) or `none`
(no research links). Cleanup: `CLEANUP_ON_SUCCESS` / `CLEANUP_ON_ERROR` (errors keep files by default for debugging),
plus an hourly background sweep (`CLEANUP_INTERVAL_SECONDS`). `WARM_UP_MODEL` (default `true`) loads Whisper at
startup so the first request doesn't wait for it; set it to `false` to load on first use instead.

## Design notes
- Blocking work (yt-dlp, Whisper) runs via `asyncio.to_thread`; Whisper calls are serialized (model isn't thread-safe).
- The video is resolved once by yt-dlp; duration and live-stream checks run on that metadata before any download.
  Playlist links download only the single video.
- yt-dlp failures are classified by its typed errors: unavailable/private videos are permanent (HTTP 400, no retry),
  network failures are retried with backoff (HTTP 503 if they persist).
- Requests for the same video are processed one at a time so they can't delete each other's temp files.
- Long transcripts are summarized in chunks (at most 3 concurrent API calls), then merged.
- Rate limits are set in `src/middleware.py` and read from config per request. Counters are in-memory, per process:
  with `--workers N` use a shared storage backend (e.g. Redis) for accurate limits.
- A failed research-link search returns the result with an empty link list instead of failing the request.

## Tests
```bash
pytest --cov=src
```
All external services (YouTube, Whisper, OpenAI, search APIs) are mocked.
