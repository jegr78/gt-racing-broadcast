#!/usr/bin/env python3
"""Download the stream Intro/Outro/Trailer clips and Intermission Music for OBS.

URL resolution priority per clip:  --intro-url/--outro-url/--trailer-url  >  env
RACECAST_INTRO_URL/RACECAST_OUTRO_URL/RACECAST_TRAILER_URL  >  Google Sheet 'Assets'
tab (a cell whose text is 'Intro Video'/'Outro Video'/'Trailer Video', URL in the
next non-empty cell to its right).

Intermission Music (--music-url / env RACECAST_INTERMISSION_MUSIC_URL / Assets tab
label 'Intermission Music') is downloaded as intermission.mp3. Accepts a Google
Drive share link (direct download) or any http(s) URL (yt-dlp audio extraction).
A missing music URL is a WARNING, not a failure; the neutral ambient-loop
placeholder is seeded instead.

Clips are written as intro.mp4 / outro.mp4 / trailer.mp4 / intermission.mp3 into
the media dir (repo: <repo>/runtime/media ; distributed package: <package>/media).
Never stored under src/, never committed.

Usage: python3 get-media.py [--which intro|outro|trailer|music|both|all] [--out DIR]
       [--sheet-id ID] [--assets-tab NAME] [--intro-url U] [--outro-url U]
       [--trailer-url U] [--music-url U]
"""
import argparse, csv, io, json, os, re, socket, subprocess, sys, time
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

# src/scripts holds the shared external_tool_env(); add it to sys.path the way
# racecast-feeds.py does so both a bare `python3 src/relay/get-media.py` (source,
# never frozen) and the frozen in-process run resolve it.
_HERE = os.path.dirname(os.path.abspath(__file__))
for _cand in (os.path.join(_HERE, "..", "scripts"),
              os.path.join(getattr(sys, "_MEIPASS", _HERE), "src", "scripts")):
    if os.path.isdir(_cand) and _cand not in sys.path:
        sys.path.insert(0, _cand)
from services import external_tool_env  # de-PyInstaller the env for the yt-dlp spawn
import asset_metadata  # noqa: E402
import atomic_replace  # noqa: E402
import placeholders  # noqa: E402  (pure stdlib helper, fills a missing clip)
import simulation  # noqa: E402


# Single muxed MP4 with audio, capped at 1080p (falls back to best available).
YTDLP_FORMAT = "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b"

# Transient-failure retry (#344). YouTube intermittently throws "HTTP Error 403"
# on the media-data fetch. A fresh yt-dlp invocation re-extracts new signed URLs,
# which is what clears the 403, so retry the whole download rather than skip the clip.
DOWNLOAD_ATTEMPTS = 3                 # total yt-dlp invocations before giving up
RETRY_BACKOFF_SECONDS = (3, 8)        # sleep before retry 2, retry 3, then last value
SOCKET_TIMEOUT_S = 10                 # yt-dlp default is 20 s per connect
YTDLP_RETRIES = 3                     # yt-dlp default is 10 per format
NODE_PROBE_TIMEOUT_S = 5
_VIDEO_NODE_HOST = re.compile(r"^(rr\d+---)(sn-[a-z0-9-]+)(\.googlevideo\.com)$")
_VIDEO_NODE = re.compile(r"^sn-[a-z0-9-]+$")

# Sheet label cell -> output key.
MEDIA_LABELS = {"intro video": "intro", "outro video": "outro",
                "trailer video": "trailer"}

# Music asset constants.
MUSIC_LABEL = "intermission music"   # Assets-tab label
MUSIC_KEY = "intermission"           # output basename stem -> intermission.mp3


def load_dotenv(start):
    """Load KEY=VALUE pairs from a .env at the script dir or the project root into
    os.environ; real env vars win. Bounded to the project (nearest ancestor with a
    .git/.env.example marker). KEEP IN SYNC with the copies in racecast-feeds.py and
    setup-assets.py."""
    candidates, d = [start], start
    for _ in range(4):
        if any(os.path.exists(os.path.join(d, mk)) for mk in (".git", ".env.example")):
            candidates.append(d)
            break
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    for c in candidates:
        p = os.path.join(c, ".env")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return p
    return None


# Drive helpers, copied verbatim from get-graphics.py; the test
# t_drive_helpers_match_get_graphics asserts byte-identical source. Do NOT move them
# into src/scripts/: these scripts stay dependency-light, like the load_dotenv copies.

def is_drive_url(url):
    """True iff the URL's HOST is drive.google.com (or a subdomain). A plain
    substring check would also match e.g. https://evil.example/?drive.google.com."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host == "drive.google.com" or host.endswith(".drive.google.com")


def drive_id(url):
    """Extract a Google-Drive file ID from a share or download URL, else None."""
    if not url:
        return None
    m = (re.search(r"/file/d/([A-Za-z0-9_-]+)", url)
         or re.search(r"[?&]id=([A-Za-z0-9_-]+)", url))
    return m.group(1) if m else None


def to_download_url(file_id):
    """Direct-download endpoint for a Drive file ID (no API key)."""
    return f"https://drive.google.com/uc?export=download&id={file_id}"


def drive_confirm_url(url, data):
    """Resolve the real file URL from a Drive large-file interstitial.

    `data` is the HTML body (bytes) Drive returned instead of the file. Drive
    has two interstitial formats: the current one is a <form> that GETs the
    drive.usercontent.google.com/download endpoint with hidden inputs (id,
    export, authuser, confirm, uuid); the legacy one embeds a `confirm=<token>`
    query param in a download link. Returns the URL to GET the file, or None if
    the body carries neither (the caller then raises)."""
    text = data.decode("utf-8", "replace")
    form = re.search(r"<form[^>]*\baction=\"([^\"]+)\"", text)
    if form:
        action = form.group(1).replace("&amp;", "&")
        params = {}
        for tag in re.findall(r"<input\b[^>]*>", text):
            name = re.search(r"name=\"([^\"]*)\"", tag)
            if not (name and name.group(1)):
                continue
            value = re.search(r"value=\"([^\"]*)\"", tag)
            params[name.group(1)] = value.group(1).replace("&amp;", "&") if value else ""
        if params:
            sep = "&" if "?" in action else "?"
            return action + sep + urlencode(params)
    m = re.search(r"confirm=([0-9A-Za-z_-]+)", text)
    if m:
        return url + "&confirm=" + m.group(1)
    return None


def _label_value(row, i):
    """Next non-empty cell right of the label at `i`, or None. The Assets tab's
    'Internal' checkbox exports as TRUE/FALSE in the gviz CSV: it is never a link,
    so an intentionally empty URL cell stays empty instead of yielding 'TRUE'."""
    for nxt in row[i + 1:]:
        v = (nxt or "").strip()
        if v.upper() in ("TRUE", "FALSE"):
            return None
        if v:
            return v
    return None


def media_urls_from_csv(rows):
    """Assets-tab rows -> {'intro': url, 'outro': url} (only found keys).
    Located by label cell so column positions can move: a cell equal (trimmed,
    case-insensitive) to a MEDIA_LABELS key marks the row; the value is the next
    non-empty cell to its right."""
    header, records = asset_metadata.parse(rows)
    if header:
        return {MEDIA_LABELS[asset_metadata.norm(row["name"])]: row["url"]
                for row in records if asset_metadata.norm(row["name"]) in MEDIA_LABELS and row["url"]}
    out = {}
    for row in rows:
        for i, cell in enumerate(row):
            key = MEDIA_LABELS.get((cell or "").strip().lower())
            if not key:
                continue
            v = _label_value(row, i)
            if v:
                out[key] = v
    return out


def music_url_from_csv(rows):
    """Assets-tab rows -> the Intermission-Music URL (Drive link OR YouTube/URL),
    located by a label cell == MUSIC_LABEL (trimmed, case-insensitive); value is
    the next non-empty cell. None if absent."""
    header, records = asset_metadata.parse(rows)
    if header:
        return next((row["url"] for row in records
                     if asset_metadata.norm(row["name"]) == MUSIC_LABEL and row["url"]), None)
    for row in rows:
        for i, cell in enumerate(row):
            if (cell or "").strip().lower() != MUSIC_LABEL:
                continue
            v = _label_value(row, i)
            if v:
                return v
    return None


def music_download_kind(url):
    """'drive' (direct download), 'ytdlp' (audio extract), or 'invalid'."""
    if not (url or "").startswith(("http://", "https://")):
        return "invalid"
    return "drive" if (is_drive_url(url) and drive_id(url)) else "ytdlp"


def build_music_cmd(url, out_path, cookies=None):
    """Argv to extract audio to an mp3 at out_path (its stem names the file).
    `--` precedes the URL so a sheet cell starting with '-' cannot be a flag."""
    name = os.path.splitext(os.path.basename(out_path))[0]
    stem = os.path.join(os.path.dirname(out_path), name + ".%(ext)s")
    cmd = [simulation.tool("yt-dlp"), "-x", "--audio-format", "mp3", "--no-warnings", "-o", stem]
    if cookies and os.path.exists(cookies):
        cmd += ["--cookies", cookies]
    cmd += ["--", url]
    return cmd


def cookies_path(cli, here):
    """Resolve the YouTube cookie jar for the yt-dlp download.

    An explicit `cli` path always wins; the racecast CLI passes it because it knows
    the real runtime dir even inside a frozen binary. The fallback next to the
    default runtime media dir is right for a source run but wrong under PyInstaller,
    where `here` is the ephemeral bundle, so it would point at a cookies file that
    never exists and Intro/Outro would 403. Legacy `cookies.txt` is the last resort
    on not-yet-migrated installs."""
    if cli:
        return cli
    rt = os.path.dirname(media_dir(here))
    new = os.path.join(rt, "yt-cookies.txt")
    return new if os.path.exists(new) else os.path.join(rt, "cookies.txt")


def media_dir(here):
    """Where clips live when --out is not given:
    repo layout (src/relay/) -> <repo>/runtime/media ; package (relay/) -> <pkg>/media."""
    if os.path.basename(here) == "relay" and os.path.basename(os.path.dirname(here)) == "src":
        return os.path.join(os.path.dirname(os.path.dirname(here)), "runtime", "media")
    return os.path.join(os.path.dirname(here), "media")


def seed_missing_media(out_dir, which, want_music=False):
    """Drop the right neutral placeholder for any missing intro.mp4/outro.mp4 (in
    `which`) and intermission.mp3 (when want_music). Returns sorted names written."""
    written = []
    for k in sorted(which):
        written += placeholders.fill_missing(
            [f"{k}.mp4"], out_dir, placeholders.media_placeholder_for(f"{k}.mp4"))
    if want_music:
        written += placeholders.fill_missing(
            ["intermission.mp3"], out_dir,
            placeholders.media_placeholder_for("intermission.mp3"))
    return sorted(written)


def reset_unlinked_media(out_dir, which, want_music=False):
    """Overwrite the neutral placeholder onto intro.mp4/outro.mp4 (in `which`) and
    intermission.mp3 (when want_music) that the Sheet no longer links, so a removed
    link reverts a stale clip (#387). Unlike seed_missing_media this REPLACES an
    existing file. Returns sorted names."""
    written = []
    for k in sorted(which):
        written += placeholders.reset_placeholders(
            [f"{k}.mp4"], out_dir, placeholders.media_placeholder_for(f"{k}.mp4"))
    if want_music:
        written += placeholders.reset_placeholders(
            ["intermission.mp3"], out_dir,
            placeholders.media_placeholder_for("intermission.mp3"))
    return sorted(written)


def resolve_urls(which, cli, env, csv_text):
    """Resolve a URL per key in `which` (a set of 'intro'/'outro').
    Priority: cli[key]  >  env['RACECAST_<KEY>_URL']  >  sheet label lookup.
    `csv_text` may be None (sheet not fetched)."""
    sheet = media_urls_from_csv(list(csv.reader(io.StringIO(csv_text)))) if csv_text else {}
    out = {}
    for key in which:
        out[key] = (cli.get(key) or env.get(f"RACECAST_{key.upper()}_URL") or sheet.get(key))
    return out


def fetch_assets_csv(sheet_id, tab, timeout=15):
    """Fetch the Assets tab as CSV via the public gviz endpoint (no API key)."""
    url = simulation.sheet_csv_url(sheet_id, tab)
    req = Request(url, headers={"User-Agent": "racecast-media/1.0"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def temp_path(out_path):
    """Where a clip is downloaded before it replaces out_path: same folder and
    extension, so yt-dlp merges into it and the replace stays on one volume."""
    stem, ext = os.path.splitext(out_path)
    return f"{stem}.download{ext}"


def _drop_temp_files(tmp):
    """Remove tmp and yt-dlp's part files beside it (best effort)."""
    folder, prefix = os.path.dirname(tmp) or ".", os.path.splitext(os.path.basename(tmp))[0] + "."
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        if name.startswith(prefix):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass  # held open or already gone


def fallback_node_url(url):
    """The same signed URL on the second cache node its `mn` list names, or None
    when the host is not the first node or no second node is named."""
    parts = urlparse(url)
    host = _VIDEO_NODE_HOST.match(parts.hostname or "")
    nodes = parse_qs(parts.query).get("mn", [""])[0].split(",")
    if not host or len(nodes) < 2 or host.group(2) != nodes[0] or not _VIDEO_NODE.match(nodes[1]):
        return None
    if parts.netloc.lower() != parts.hostname:      # userinfo or a port: not a cache-node URL
        return None
    return parts._replace(netloc=host.group(1) + nodes[1] + host.group(3)).geturl()


def is_youtube_url(url):
    host = (urlparse(url).hostname or "").lower()
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def host_reachable(host, timeout=NODE_PROBE_TIMEOUT_S):
    try:
        socket.create_connection((host, 443), timeout).close()
        return True
    except OSError:
        return False


def reroute_unreachable(info, reachable=host_reachable):
    """Point every format URL in a yt-dlp info dict whose cache node does not answer
    at its fallback node, in place. Returns the (old host, new host) pairs."""
    verdicts, swaps = {}, []

    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            for key, value in node.items():
                if key != "url" or not isinstance(value, str):
                    visit(value)
                    continue
                moved = fallback_node_url(value)
                if not moved:
                    continue
                host = urlparse(value).hostname
                if host not in verdicts:
                    verdicts[host] = reachable(host)
                if not verdicts[host]:
                    node[key] = moved
                    pair = (host, urlparse(moved).hostname)
                    if pair not in swaps:
                        swaps.append(pair)
    visit(info)
    return swaps


def build_download_cmd(url, out_path, cookies=None, info_json=None):
    """Argv for downloading one clip. `--` precedes the URL so a sheet cell
    beginning with '-' cannot be parsed as a yt-dlp flag (e.g. --exec, which
    would be arbitrary command execution). Cookies are inserted before the
    separator so they stay an option. With `info_json` yt-dlp downloads from
    that saved extraction instead of the URL."""
    # --force-overwrites + --no-continue: always re-fetch to match the currently
    # resolved URL. yt-dlp's default skips an existing output file and exits 0, which
    # silently froze a clip whenever one was already there, such as a placeholder
    # written before the URL was set.
    cmd = [simulation.tool("yt-dlp"), "-f", YTDLP_FORMAT, "--merge-output-format", "mp4",
           "--no-warnings", "--force-overwrites", "--no-continue",
           "--socket-timeout", str(SOCKET_TIMEOUT_S), "--retries", str(YTDLP_RETRIES),
           "-o", out_path]
    if cookies and os.path.exists(cookies):
        cmd += ["--cookies", cookies]
    cmd += ["--load-info-json", info_json] if info_json else ["--", url]
    return cmd


def fallback_download(url, out_path, cookies=None, env=None, runner=None,
                      reachable=host_reachable):
    """Download `url` through YouTube's fallback cache node when the node it was
    given does not answer. True when the clip was written; False when no format
    was rerouted or the download failed."""
    runner = runner or subprocess.run
    cmd = [simulation.tool("yt-dlp"), "--no-warnings", "-J"]
    if cookies and os.path.exists(cookies):
        cmd += ["--cookies", cookies]
    try:
        found = runner(cmd + ["--", url], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120, env=env)
        info = json.loads(found.stdout) if found.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    swaps = reroute_unreachable(info, reachable) if isinstance(info, dict) else []
    if not swaps:
        return False
    for old, new in swaps:
        print(f"  video host {old} does not answer; downloading from {new}")
    info_json = out_path + ".info.json"
    try:
        with open(info_json, "w", encoding="utf-8") as fh:
            json.dump(info, fh)
        done = runner(build_download_cmd(url, out_path, cookies, info_json=info_json),
                      timeout=600, env=env)
        return done.returncode == 0 and os.path.exists(out_path)
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        try:
            os.remove(info_json)
        except OSError:
            pass  # never written


def run_download(cmd, *, attempts=DOWNLOAD_ATTEMPTS, backoff=RETRY_BACKOFF_SECONDS,
                 runner=None, sleeper=time.sleep, timeout=600, env=None, rescue=None):
    """Run the yt-dlp download `cmd`, retrying a transient non-zero exit such as
    YouTube's intermittent 'HTTP Error 403' on the media data; each fresh invocation
    re-extracts new signed format URLs, which clears the 403. `FileNotFoundError`
    (yt-dlp not installed) and `TimeoutExpired` are NOT retried, the latter because
    it would mean up to attempts x timeout of stall. Returns the runner's result and
    re-raises the last error after the final attempt. `rescue` is asked once,
    after the first failure: a true answer means it downloaded the clip another
    way and ends the retries (returns None). `runner`/`sleeper` are injectable
    for tests."""
    runner = runner or subprocess.run
    for i in range(attempts):
        try:
            return runner(cmd, check=True, timeout=timeout, env=env)
        except subprocess.CalledProcessError:
            if i == 0 and rescue and rescue():
                return None
            if i + 1 >= attempts:
                raise                       # final attempt: propagate the live error
            delay = backoff[min(i, len(backoff) - 1)]
            print(f"  transient download failure (attempt {i + 1}/{attempts}); "
                  f"retrying in {delay}s")
            sleeper(delay)
    raise ValueError("attempts must be >= 1")   # only reachable if attempts <= 0


def download(url, out_path, cookies=None):
    """Download `url` to `out_path` as a single muxed MP4 (audio included).
    Uses yt-cookies.txt if it exists (YouTube bot-check parity with the relay).
    The URL comes from the multi-editor, semi-trusted Sheet Assets tab, so it must be a real
    http(s) URL, never a file:// path or a flag-like value. Retries a transient
    yt-dlp failure, and an unreachable YouTube cache node through its fallback
    node. The clip on disk is replaced only by a finished download."""
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError(f"refusing non-http(s) media URL: {url!r}")
    tmp, env = temp_path(out_path), external_tool_env()
    try:
        rescue = (lambda: fallback_download(url, tmp, cookies, env)) if is_youtube_url(url) else None
        run_download(build_download_cmd(url, tmp, cookies), env=env, rescue=rescue)
        atomic_replace.replace(tmp, out_path)
    finally:
        _drop_temp_files(tmp)


def download_drive_file(url, out_path, timeout=120):
    """GET a Drive file to out_path (binary). Handles the large-file confirm
    interstitial. Atomic write. Unlike get-graphics.download there is no PNG check."""
    req = Request(url, headers={"User-Agent": "racecast-media/1.0"})
    with urlopen(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "")
        data = resp.read()
    if ctype.startswith("text/html"):
        confirm_url = drive_confirm_url(url, data)
        if not confirm_url:
            raise RuntimeError("Drive returned an HTML interstitial with no confirm token")
        req2 = Request(confirm_url, headers={"User-Agent": "racecast-media/1.0"})
        with urlopen(req2, timeout=timeout) as resp2:
            data = resp2.read()
    tmp = out_path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, out_path)


def download_music(url, out_path, cookies=None):
    """Download intermission music to out_path (intermission.mp3). Drive link ->
    direct download; otherwise yt-dlp audio extraction. Retries the transient
    yt-dlp failure like the video path."""
    kind = music_download_kind(url)
    if kind == "invalid":
        raise ValueError(f"refusing non-http(s) music URL: {url!r}")
    if kind == "drive":
        download_drive_file(to_download_url(drive_id(url)), out_path)
    else:
        tmp = temp_path(out_path)
        try:
            run_download(build_music_cmd(url, tmp, cookies), env=external_tool_env())
            atomic_replace.replace(tmp, out_path)
        finally:
            _drop_temp_files(tmp)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    load_dotenv(here)
    ap = argparse.ArgumentParser()
    ap.add_argument("--which",
                    choices=["intro", "outro", "trailer", "music", "both", "all"],
                    default="all",
                    help="Which assets to fetch: intro, outro, trailer, music, "
                         "both (=intro+outro), all (=intro+outro+trailer+music, default).")
    ap.add_argument("--out", default=media_dir(here),
                    help="Target dir for intro.mp4 / outro.mp4 / trailer.mp4 / "
                         "intermission.mp3 (default: media_dir).")
    ap.add_argument("--sheet-id", default=os.environ.get("RACECAST_SHEET_ID"),
                    help="Google Sheet ID holding the Assets tab. Default: env RACECAST_SHEET_ID.")
    ap.add_argument("--assets-tab", default="Assets")
    ap.add_argument("--intro-url", default=None)
    ap.add_argument("--outro-url", default=None)
    ap.add_argument("--trailer-url", default=None)
    ap.add_argument("--music-url", default=None,
                    help="Intermission Music URL (Drive link or yt-dlp-compatible). "
                         "Default: env RACECAST_INTERMISSION_MUSIC_URL or Assets tab.")
    ap.add_argument("--cookies", default=None,
                    help="Path to the YouTube cookie jar (yt-cookies.txt). Default: "
                         "resolved next to the runtime dir. The racecast CLI passes the "
                         "real path so a frozen binary does not 403 on Intro/Outro.")
    ap.add_argument("--metadata-only", action="store_true",
                    help="Refresh cached aliases without downloading asset bytes.")
    a = ap.parse_args()

    if a.which == "all":
        which = {"intro", "outro", "trailer"}
    elif a.which == "both":
        which = {"intro", "outro"}
    elif a.which == "music":
        which = set()
    else:
        which = {a.which}
    want_music = a.which in ("all", "music")

    cli = {"intro": a.intro_url, "outro": a.outro_url, "trailer": a.trailer_url}

    # Even explicit media URLs may have Sheet aliases; refresh metadata once. A
    # failed or unusable Sheet response leaves the metadata intact; outside
    # --metadata-only it is a warning and the CLI/env URLs still download.
    csv_text = None
    sheet_failed = False   # a configured Sheet could not be used this run
    if a.sheet_id:
        try:
            csv_text = fetch_assets_csv(a.sheet_id, a.assets_tab)
        except Exception as e:
            if a.metadata_only:
                sys.exit(f"ERROR: could not read sheet Assets tab: {e}")
            print(f"WARNING: could not read sheet Assets tab: {e}")
            sheet_failed = True
    if csv_text is not None:
        try:
            asset_metadata.refresh(a.out, list(csv.reader(io.StringIO(csv_text))), "media")
        except ValueError as error:
            if a.metadata_only:
                sys.exit(f"ERROR: could not refresh asset metadata: {error}")
            # Empty/HTML/unrecognized: its rows must not resolve or reset any clip.
            print(f"WARNING: unusable Assets tab response, keeping the previous "
                  f"metadata: {error}")
            csv_text, sheet_failed = None, True
        except OSError as error:
            if a.metadata_only:
                sys.exit(f"ERROR: could not refresh asset metadata: {error}")
            print(f"WARNING: could not refresh asset metadata, keeping the previous "
                  f"aliases: {error}")
    elif a.metadata_only:
        sys.exit("ERROR: metadata refresh requires a Sheet ID.")
    if a.metadata_only:
        print("Media metadata refreshed; asset bytes unchanged.")
        return

    # Resolve music URL: CLI > env > sheet.
    music_url = (
        a.music_url
        or os.environ.get("RACECAST_INTERMISSION_MUSIC_URL")
        or (music_url_from_csv(list(csv.reader(io.StringIO(csv_text)))) if csv_text else None)
    )

    urls = resolve_urls(which, cli, os.environ, csv_text)
    os.makedirs(a.out, exist_ok=True)
    # yt-cookies.txt lives in the runtime dir, independent of --out. An explicit
    # --cookies wins because a frozen binary's here-relative fallback points into
    # the PyInstaller bundle and would 403 Intro/Outro.
    cookies = cookies_path(a.cookies, here)

    failed = []
    unlinked = set()   # clips the Sheet has no link for -> reset to placeholder (#387)
    for key in sorted(which):
        url = urls.get(key)
        if not url and sheet_failed:
            print(f"No URL for {key} and the Assets tab was unusable; "
                  f"leaving {key}.mp4 unchanged.")
            continue
        if not url:
            print(f"No URL for {key} "
                  f"(sheet label '{key.title()} Video' / --{key}-url / "
                  f"RACECAST_{key.upper()}_URL); resetting to placeholder.")
            unlinked.add(key)
            continue
        out_path = os.path.join(a.out, f"{key}.mp4")
        print(f"Downloading {key}: {url}")
        try:
            download(url, out_path, cookies)
            print(f"OK -> {out_path}")
        except FileNotFoundError:
            sys.exit("ERROR: yt-dlp not found (brew install yt-dlp / pip install -U yt-dlp).")
        except subprocess.TimeoutExpired:
            print(f"WARNING: download timed out for {key} (600 s).")
            failed.append(key)
        except Exception as e:
            print(f"WARNING: download failed for {key}: {e}")
            failed.append(key)

    # Download intermission music (no URL -> reset to placeholder below, #387).
    music_unlinked = False
    if want_music:
        out_music = os.path.join(a.out, "intermission.mp3")
        if not music_url and sheet_failed:
            print("No Intermission Music URL and the Assets tab was unusable; "
                  "leaving intermission.mp3 unchanged.")
        elif not music_url:
            print("No Intermission Music URL "
                  "(sheet label 'Intermission Music' / --music-url / "
                  "RACECAST_INTERMISSION_MUSIC_URL); resetting to placeholder.")
            music_unlinked = True
        else:
            print(f"Downloading intermission music: {music_url}")
            try:
                download_music(music_url, out_music, cookies)
                print(f"OK -> {out_music}")
            except FileNotFoundError:
                sys.exit("ERROR: yt-dlp not found (brew install yt-dlp / pip install -U yt-dlp).")
            except subprocess.TimeoutExpired:
                print("WARNING: intermission music download timed out (600 s).")
            except Exception as e:
                print(f"WARNING: intermission music download failed: {e}")

    # Reset unlinked assets to their placeholder, then backfill any still-missing
    # one. Download failures are NOT reset, so a transient error never clobbers a
    # good clip.
    reset = reset_unlinked_media(a.out, unlinked, want_music=music_unlinked)
    if reset:
        print(f"Reset {len(reset)} asset(s) with no link to the placeholder: "
              f"{', '.join(reset)}")
    seeded = seed_missing_media(a.out, which, want_music=want_music)
    if seeded:
        print(f"Wrote neutral placeholder for {len(seeded)} missing: "
              f"{', '.join(seeded)}")

    if failed:
        sys.exit(f"Incomplete: {', '.join(sorted(failed))} not downloaded.")


if __name__ == "__main__":
    main()
