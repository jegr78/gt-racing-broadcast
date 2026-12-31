"""Control Center HTTP server: serves the static page, the JSON status API,
job control, and SSE streams (job output + service log tails) on localhost.
Same construction as the relay's control server (ThreadingHTTPServer +
make_handler closure). It binds 127.0.0.1 only; serve() and _allowed() are the
bind and auth seams.
Spec: docs/superpowers/specs/2026-06-07-control-center-design.md."""
import base64
import json, os, queue, shutil, tempfile, threading, time
from http.server import BaseHTTPRequestHandler
from http_server import NumericThreadingHTTPServer as ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import logsetup   # re-open-per-poll log tailing (scripts/ on sys.path via racecast)
import http_util
import audience_admin
import driver_radio_admin
import bundle_cache
from contextlib import ExitStack, nullcontext

APP_ID = "racecast-control-center"
DEFAULT_PORT = 8089
TAIL_LINES = 40          # how much history a log stream starts with
MAX_IMPORT_BYTES = 2 * 1024 * 1024 * 1024   # 2 GiB; profile bundles include media
MAX_FONT_BYTES = 8 * 1024 * 1024            # 8 MiB; an overlay font is tiny
MAX_JSON_BODY_BYTES = 16 * 1024 * 1024      # 16 MiB; overlay CSS may embed data: images
# Refused bodies are read (not parsed) up to this much before the 400, see _drain_refused_body.
DRAIN_LIMIT_BYTES = 1024 * 1024
DRAIN_TIMEOUT_S = 0.05
ANALYSIS_OPS = frozenset({"telemetry-index", "telemetry-import", "telemetry-export", "shift-reference-update", "gt7-data-update"})


def ui_port(env):
    """Port from RACECAST_UI_PORT (.env/environment), falling back to 8089."""
    try:
        return int(env.get("RACECAST_UI_PORT") or DEFAULT_PORT)
    except ValueError:
        return DEFAULT_PORT


def classify_ping(body):
    """'ours' when a racecast Control Center answered the ping, else 'foreign'."""
    try:
        return "ours" if json.loads(body.decode()).get("app") == APP_ID else "foreign"
    except Exception:
        return "foreign"


def probe_instance(host, port, fetch=None):
    """Is something on host:port? 'free' (nothing), 'ours' (a running Control
    Center), 'foreign' (another app)."""
    fetch = fetch or _fetch_ping
    try:
        body = fetch(host, port)
    except Exception:
        # A foreign server that errors on /api/ping reads as 'free'; the bind then
        # fails with OSError and prints the RACECAST_UI_PORT hint.
        return "free"
    return classify_ping(body)


def _fetch_ping(host, port):
    return http_util.get_bytes(f"http://{host}:{port}/api/ping", timeout=2)


def sse_frame(line):
    return f"data: {line}\n\n".encode("utf-8")


def sse_done(exit_code):
    return f"event: done\ndata: {exit_code}\n\n".encode("utf-8")


def _allowed(_handler):
    """Auth seam: always allowed, because the localhost-only bind is the
    boundary."""
    return True


LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _host_label(value):
    """The hostname part of a 'host[:port]' Host header (handles [::1]:port and
    a bare ::1); '' when absent."""
    v = (value or "").strip()
    if not v:
        return ""
    if v.startswith("["):                       # [::1]:8089 / [::1]
        end = v.find("]")
        return v[1:end] if end != -1 else v[1:]
    if v.count(":") == 1:                        # host:port
        return v.rsplit(":", 1)[0]
    return v                                     # bare host, or raw IPv6 (::1)


def request_csrf_ok(headers):
    """Reject cross-origin and DNS-rebind requests at the localhost trust boundary.
    The UI binds 127.0.0.1 only and has no auth, so a malicious web page the operator
    merely visits must not be able to drive the API: write .env, switch profile, run
    ops. A foreign Host header (DNS-rebinding away from a loopback name) or a
    cross-origin Origin/Referer (classic CSRF) is refused. Browsers always attach Origin to
    cross-origin POSTs; a client that sends none still has to carry a loopback Host.
    `headers` is any .get()-able map."""
    host = _host_label(headers.get("Host"))
    if host and host not in LOOPBACK_HOSTS:
        return False
    origin = headers.get("Origin")
    if origin is None:
        origin = headers.get("Referer")
    if origin is not None:
        try:
            parsed = urlparse(origin)
            if parsed.scheme not in {'http', 'https'} or parsed.hostname not in LOOPBACK_HOSTS:
                return False
            default = 443 if parsed.scheme == "https" else 80
            served = urlparse("http://" + (headers.get("Host") or "")).port or 80
            if headers.get("Host") and (parsed.port or default) != served:
                return False                     # another local port is another origin
        except ValueError:
            return False
    return True


def make_handler(ctx):
    """ctx: version, page_path, status() -> dict, relay_live() -> dict,
    obs_collection() -> dict, update_check(force) -> dict, streams_read() -> dict,
    streams_write(entries) -> dict, docs() -> dict,
    docs_content(key) -> (ctype, bytes)|None,
    docs_slides_serve(relpath) -> (path, ctype)|None (offline onboarding decks),
    ops {name: argv},
    build_argv(name, params) -> argv (raises ValueError), assets() -> dict,
    asset_files() -> dict, asset_roots() -> {kind: dir} (resolved live per call),
    tools() -> dict, apps() -> dict, preflight() -> dict, speedtest() -> dict,
    env_read() -> dict, env_write(entries) -> dict,
    devices_enumerate() -> dict (OBS video-device list for the solo capture
    input), devices_write(webcam, capture) -> dict (upsert into the .env),
    ps_discover() -> dict (GT7 console LAN discovery), ps_write(ip) -> dict
    (upsert the PS4/PS5 IP into the .env),
    gt7_forward_write(targets) -> dict (GT7 packet forward targets, #1130),
    feed_arm_write(mode) -> dict (feed arming auto|manual in the .env, #1325),
    init_plan(browser) -> dict (wizard plan: per-step done/kind/op/instruction),
    init_step(key) -> dict (run one non-job wizard step, {ok, done} | {ok: False, error}),
    profile_export(name, assets) -> dict, profile_import(path, force) -> dict,
    telemetry_recordings() -> dict, telemetry_laps(rec, session, track, car, build) -> dict,
    telemetry_lap(rec, session, lap, build) -> dict, telemetry_tracks() -> dict,
    telemetry_learn(rec, track_id, build) -> dict,
    telemetry_delete(rec) -> dict (solo POV lap analysis, query strings
    in; the routes pass build=False, so no request builds a lap index),
    report_read(name) -> dict (a report the report-generate job wrote; generating builds
    lap indexes, so it never runs in a request), report_send(path) -> dict,
    race_review_list() -> dict, race_review_file(name) -> path or None (only a listed
    review), race_review_folder(folder) -> dict (the race review, #1440),
    jobs (ui_jobs.JobManager), log_sources {name: {files, dir, archives, read}},
    favicon_path (the brand SVG served at /favicon.svg),
    shutdown() (installed by serve())."""

    # Read the bundled page once, now, while the extraction dir is certain to exist.
    # Lazy caching would not save a page that nobody opens before the OS temp-dir
    # cleaner runs, and this server is meant to be left running.
    _pages = bundle_cache.BundleCache()
    _context_script = os.path.join(os.path.dirname(ctx["page_path"]), "telemetry-context.js")
    _ai_script = os.path.join(os.path.dirname(ctx["page_path"]), "ai-analysis.js")
    _engineer_script = os.path.join(
        os.path.dirname(ctx["page_path"]), "race-engineer.js"
    )
    _radio_script = os.path.join(os.path.dirname(ctx['page_path']), '..', 'console', 'driver-radio.js')
    if not os.path.isfile(_radio_script):
        _radio_script = os.path.join(os.path.dirname(ctx['page_path']), '..', 'driver-radio.js')
    _workspace = os.path.join(os.path.dirname(ctx["page_path"]), "telemetry.html")
    _workspace_script = os.path.join(os.path.dirname(ctx["page_path"]), "telemetry-workspace.js")
    _shared_assets = {"/audience.js": ("audience.js", "application/javascript; charset=utf-8"),
                      "/league-widgets.js": ("league-widgets.js", "application/javascript; charset=utf-8"),
                      "/overlay-fit.js": ("overlay-fit.js", "application/javascript; charset=utf-8"),"/ui-base.css": ("ui-base.css", "text/css; charset=utf-8"),
                      "/telemetry-shell.js": ("telemetry-shell.js", "application/javascript; charset=utf-8")}
    _pages.prewarm([ctx["page_path"], _context_script, _ai_script, _engineer_script, _radio_script, _workspace, _workspace_script]
                   + [os.path.join(os.path.dirname(ctx["page_path"]), filename) for filename, _ctype in _shared_assets.values()])

    class Handler(BaseHTTPRequestHandler):
        def send_header(self, keyword, value):
            if keyword.lower() == "x-frame-options":
                self._framing_set = True
            super().send_header(keyword, value)

        def end_headers(self):
            # No page of another site may frame an answer, so none can click it for a user.
            if not getattr(self, "_framing_set", False):
                super().send_header("X-Frame-Options", "SAMEORIGIN")
                super().send_header("Content-Security-Policy", "frame-ancestors 'self'")
            self._framing_set = False
            super().end_headers()

        _CTYPES = {".png": "image/png", ".jpg": "image/jpeg",
                   ".jpeg": "image/jpeg", ".webp": "image/webp",
                   ".gif": "image/gif", ".svg": "image/svg+xml",
                   ".mp4": "video/mp4",
                   ".webm": "video/webm", ".mov": "video/quicktime",
                   ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
                   ".aac": "audio/aac", ".ogg": "audio/ogg",
                   ".oga": "audio/ogg", ".wav": "audio/wav",
                   ".flac": "audio/flac",
                   ".html": "text/html; charset=utf-8",
                   ".md": "text/plain; charset=utf-8",
                   ".txt": "text/plain; charset=utf-8"}

        def log_message(self, *args):
            pass                                  # quiet: one consumer, localhost

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode("utf-8")
            try:
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True      # the page closed or reloaded mid-answer

        def _context_allowed(self, mutation=False, structured=False):
            """Keep local context unavailable to foreign browser origins/DNS-rebinding hosts."""
            try:
                port = self.server.server_address[1]
                host = self.headers.get('Host') or f'127.0.0.1:{port}'
                parsed = urlparse('http://' + host)
                allowed = (parsed.hostname in {'127.0.0.1', 'localhost', '::1'}
                           and (parsed.port or 80) == port and parsed.username is None)
                origin = self.headers.get('Origin')
                if origin:
                    op = urlparse(origin)
                    allowed = allowed and op.scheme in {'http', 'https'} and op.netloc.lower() == host.lower()
            except ValueError:
                allowed = False
            if not allowed:
                if mutation:
                    self._drain_refused_body()
                self._json({'ok': False, 'error': {'code':'foreign_origin','message':'foreign analysis origin'} if structured else 'foreign context origin'}, code=403)
            return allowed

        def _context_result(self, result):
            code = (200 if result.get('ok') else 409 if result.get('conflict') else
                    404 if result.get('not_found') else 400 if result.get('invalid') else 500)
            return self._json(result, code=code)

        def _engineer_call(self, write, data):
            try:
                result = ctx["engineer_write" if write else "engineer_read"](data)
            except (KeyError, OSError, ValueError, TypeError):
                result = {
                    "ok": False,
                    "error": {
                        "code": "access_failed",
                        "message": "Engineer settings are unavailable",
                    },
                }
            error = (result.get("error") or {}).get("code")
            code = (
                200
                if result.get("ok")
                else 409
                if error in ("profile_changed", "conflict")
                else 404
                if error == "reference_unavailable"
                else 400
            )
            return self._json(result, code=code)

        def _ai_result(self, result):
            error = result.get("error") or {}
            code = error.get("code") if isinstance(error, dict) else "execution_failed"
            status = (
                200
                if result.get("ok")
                else 409
                if code
                in {
                    "busy",
                    "settings_busy",
                    "preview_changed",
                    "profile_changed",
                    "stale_source",
                    "unindexed",
                }
                else 403
                if code == "disabled"
                else 404
                if code == "not_found"
                else 413
                if code == "package_too_large"
                else 500
                if code in {"execution_failed", "preparation_failed"}
                else 400
            )
            return self._json(result, code=status)

        def _ai_call(self, operation, payload, inline=False):
            callback = ctx.get("ai_request")
            if callback is None:
                if operation == "settings":
                    return self._json({"ok": True, "enabled": False, "agents": [], "last": {}})
                if operation == "status":
                    return self._json({"ok": True, "busy": False, "active": None})
                return self._ai_result({
                    "ok": False,
                    "error": {"code": "disabled", "message": "AI analysis is disabled"},
                })
            if operation == "export":
                payload = dict(
                    payload, origin="http://127.0.0.1:" + str(self.server.server_address[1])
                )
            try:
                result = callback(operation, payload)
            except Exception:
                result = {
                    "ok": False,
                    "error": {
                        "code": "execution_failed",
                        "message": "Analysis operation failed",
                    },
                }
            if inline and result.get("ok"):
                try:
                    raw = base64.b64decode(result["content"], validate=True)
                except (KeyError, ValueError, TypeError):
                    return self._ai_result(dict(ok=False, error=dict(code="execution_failed", message="Report could not be opened")))
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Disposition", "inline")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; object-src 'none'; frame-ancestors 'none'")
                self.end_headers()
                self.wfile.write(raw)
                return None
            return self._ai_result(result)

        def _not_found(self, what="not found"):
            self._json({"ok": False, "error": what}, code=404)

        def _sse_headers(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()

        def _body_json(self):
            """Parsed JSON POST body as a dict; {} when absent/empty, None when
            negative, oversized, malformed, or not a JSON object. On None,
            `self._body_error` names the reason for the 400 answer."""
            self._body_error = "malformed JSON body"
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length == 0:
                return {}
            if length < 0:
                self._body_error = "invalid Content-Length"
                self._drain_refused_body()
                return None
            if length > MAX_JSON_BODY_BYTES:
                self._body_error = "request body too large"
                self._drain_refused_body()
                return None
            try:
                parsed = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                return None
            return parsed if isinstance(parsed, dict) else None

        def _drain_refused_body(self):
            """Read what the client already sent of a body we refuse, then close. Closing
            a socket with unread bytes makes Windows reset the connection, and the client
            loses the 400 that names the reason. Bounded by DRAIN_LIMIT_BYTES and a short
            timeout, so a client that never stops sending cannot hold the handler."""
            self.close_connection = True
            got = 0
            try:
                self.connection.settimeout(DRAIN_TIMEOUT_S)
                while got < DRAIN_LIMIT_BYTES:
                    chunk = self.rfile.read1(min(65536, DRAIN_LIMIT_BYTES - got))
                    if not chunk:
                        break
                    got += len(chunk)
            except OSError:
                pass  # nothing more arrived in time: answer with what we have

        def _serve_file(self, full):
            ctype = self._CTYPES.get(os.path.splitext(full)[1].lower(),
                                     "application/octet-stream")
            try:
                with open(full, "rb") as f:
                    data = f.read()
            except OSError:
                return self._not_found("asset not found")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return None

        def _download_file(self, full, filename, cleanup=False, content_type="application/zip"):
            """Stream a file back as an attachment, deleting it afterwards when
            `cleanup`."""
            try:
                size = os.path.getsize(full)
            except OSError:
                return self._not_found("bundle not found")
            try:
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Disposition",
                                 f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(size))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with open(full, "rb") as fh:
                    shutil.copyfileobj(fh, self.wfile)
            finally:
                if cleanup:
                    try:
                        os.unlink(full)
                    except OSError:  # best-effort temp cleanup
                        pass
            return None

        def _body_bytes(self, max_bytes):
            """Raw request body (<= max_bytes), or None when absent/oversized/short."""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            if length <= 0 or length > max_bytes:
                return None
            data = self.rfile.read(length)
            return data if len(data) == length else None

        def _serve_bytes(self, data, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return None

        def _body_to_tempfile(self, max_bytes):
            """Stream the request body to a temp file in chunks. Returns the path,
            or None when there is no body, it exceeds max_bytes, or the client sent
            fewer bytes than Content-Length. A truncated upload is never handed on."""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            if length <= 0 or length > max_bytes:
                return None
            fd, tmp = tempfile.mkstemp(prefix="upload-", suffix=".zip")
            remaining = length
            try:
                with os.fdopen(fd, "wb") as out:
                    while remaining > 0:
                        chunk = self.rfile.read(min(65536, remaining))
                        if not chunk:
                            break
                        out.write(chunk)
                        remaining -= len(chunk)
            except OSError:
                try:
                    os.unlink(tmp)
                except OSError:  # best-effort temp cleanup
                    pass
                return None
            if remaining > 0:                      # client sent a short body
                try:
                    os.unlink(tmp)
                except OSError:  # best-effort temp cleanup
                    pass
                return None
            return tmp

        def _analysis_request(self, method):
            """Scope analysis callbacks, including child argv, without process-global mutation."""
            path = urlparse(self.path).path
            query = parse_qs(urlparse(self.path).query, keep_blank_values=True)
            self.analysis_profile = None
            if "profile" not in query or not path.startswith(("/api/telemetry/", "/api/ai/", "/api/op/", "/api/jobs/")):
                return method()
            if not _allowed(self):
                return self._json({"ok": False, "error": "unauthorized"}, code=401)
            if not self._context_allowed(mutation=self.command == "POST", structured=True):
                return None
            values = query["profile"]
            if len(values) != 1 or not values[0]:
                return self._json({"ok": False, "error": {"code": "invalid_profile", "message": "Select one analysis profile"}}, code=400)
            self.analysis_profile = values[0]
            scope = ctx.get("telemetry_profile_scope", lambda _name: nullcontext())
            stack = ExitStack()
            try:
                stack.enter_context(scope(self.analysis_profile))
            except ValueError:
                return self._json({"ok": False, "error": {"code": "invalid_profile", "message": "Select an existing analysis profile"}}, code=400)
            with stack:
                if path.startswith('/api/jobs/'):
                    job = ctx['jobs'].snapshot(path.split('/')[3])
                    if job is None or job.get('profile') != self.analysis_profile:
                        return self._json({'ok': False, 'error': {'code': 'profile_mismatch', 'message': 'Job unavailable in this analysis profile'}}, code=404)
                return method()

        def do_GET(self):
            return self._analysis_request(self._get)

        def _get(self):
            if not _allowed(self):
                return self._json({"ok": False, "error": "unauthorized"}, code=401)
            if not request_csrf_ok(self.headers):
                return self._json({"ok": False, "error": {"code":"foreign_origin","message":"foreign analysis origin"} if urlparse(self.path).path.startswith(("/api/ai/","/api/engineer")) else "cross-origin request blocked"},
                                  code=403)
            path = urlparse(self.path).path
            if path == "/":
                return self._page()
            if path in _shared_assets:
                filename, ctype = _shared_assets[path]
                try:
                    return self._serve_bytes(_pages.read(os.path.join(os.path.dirname(ctx["page_path"]), filename)), ctype)
                except OSError:
                    return self._not_found("Local UI asset unavailable")
            if path in ("/telemetry", "/telemetry/"):
                if not self._context_allowed(structured=True):
                    return None
                return self._page(_workspace)
            if path == "/telemetry-workspace.js":
                try:
                    return self._serve_bytes(_pages.read(_workspace_script), "application/javascript; charset=utf-8")
                except OSError:
                    return self._not_found("Telemetry workspace unavailable")
            if path == "/favicon.svg":          # the racecast "rc" mark (#57)
                return self._serve_file(ctx["favicon_path"])
            if path == "/api/ping":
                return self._json({"app": APP_ID, "version": ctx["version"], "features": ["telemetry-workspace"]})
            if path == "/api/status":
                try:
                    return self._json({"ok": True, **ctx["status"]()})
                except Exception as exc:        # a broken probe must not 500-hang the poll
                    return self._json({"ok": False, "error": f"status failed: {exc}"}, code=500)
            if path == "/api/resources":
                try:
                    return self._json(ctx["resources"]())
                except Exception as exc:
                    return self._json({"available": False, "error": str(exc)}, code=500)
            if path == "/api/assets":
                try:
                    return self._json(ctx["assets"]())
                except Exception as exc:    # sheet/probe failure must stay JSON
                    return self._json({"ok": False,
                                       "error": f"assets check failed: {exc}"},
                                      code=500)
            if path == "/api/simulcast":
                try:
                    return self._json(ctx["simulcast_status"]())
                except Exception as exc:    # noqa: BLE001  a status read stays JSON
                    return self._json({"ok": False, "error": f"simulcast status failed: {exc}"},
                                      code=500)
            if path == "/api/producer-schedule":
                try:
                    return self._json(ctx["producer_schedule"]())
                except Exception as exc:    # sheet/probe failure must stay JSON
                    return self._json({"ok": False,
                                       "error": f"producer schedule failed: {exc}"},
                                      code=500)
            if path == "/api/assets/files":
                try:
                    return self._json(ctx["asset_files"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"asset listing failed: {exc}"},
                                      code=500)
            if path.startswith("/api/assets/file/"):
                rest = path[len("/api/assets/file/"):]
                kind, _, raw = rest.partition("/")
                name = unquote(raw)
                # Resolved per request like /api/assets/files, or the two diverge. (#55)
                roots = ctx["asset_roots"]()
                # Reject traversal: name must be a bare basename within the root.
                if (kind not in roots or not name
                        or name != os.path.basename(name)
                        or name in (".", "..")):
                    return self._not_found("asset not found")
                # Require the normalized path to stay inside the trusted root
                # before it reaches any filesystem call. The realpath + startswith
                # guard is its own statement because a compound `or` condition
                # defeats CodeQL's sanitizer recognition.
                root = os.path.realpath(roots[kind])
                full = os.path.realpath(os.path.join(root, name))
                if not full.startswith(root + os.sep):
                    return self._not_found("asset not found")
                if not os.path.isfile(full):
                    return self._not_found("asset not found")
                return self._serve_file(full)
            if path == "/api/setup":
                try:
                    return self._json({"tools": ctx["tools"](),
                                       "apps": ctx["apps"]()})
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"setup check failed: {exc}"},
                                      code=500)
            if path == "/api/preflight":
                try:
                    return self._json(ctx["preflight"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"preflight check failed: {exc}"},
                                      code=500)
            if path == "/api/speedtest":
                try:
                    return self._json(ctx["speedtest"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"speedtest read failed: {exc}"},
                                      code=500)
            if path == "/api/relay-live":
                try:
                    return self._json(ctx["relay_live"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"relay stats failed: {exc}"},
                                      code=500)
            if path == "/api/twitch-title":
                try:
                    return self._json(ctx["twitch_title"]())
                except Exception as exc:
                    return self._json({"ok": False, "error": f"Twitch title setting read failed: {exc}"}, code=500)
            if path == "/api/flag-signals":
                try:
                    return self._json(ctx["flag_signals"]())
                except Exception as exc:
                    return self._json({"ok": False, "error": f"flag signal setting read failed: {exc}"}, code=500)
            if path == "/api/driver-telemetry":
                try:
                    return self._json(ctx["driver_telemetry"]())
                except Exception as exc:
                    return self._json({"ok": False, "error": f"driver telemetry read failed: {exc}"}, code=500)
            if path == "/api/event-race":
                try:
                    return self._json(ctx["event_race_read"]())
                except Exception as exc:
                    return self._json({"ok": False, "error": f"race settings read failed: {exc}"},
                                      code=500)
            if path == "/api/public-desk":
                try:
                    return self._json(ctx["event_desk"]())
                except Exception as exc:
                    return self._json({"ok": False, "error": f"public desk read failed: {exc}"}, code=500)
            if path == "/api/event-timing":
                try:
                    return self._json(ctx["event_timing"]())
                except Exception as exc:
                    return self._json({"ok": False, "error": f"timing link read failed: {exc}"},
                                      code=500)
            if path == "/api/event-invite":
                try:
                    return self._json(ctx["event_invite"]())
                except Exception as exc:
                    return self._json({"ok": False, "error": f"invite read failed: {exc}"},
                                      code=500)
            if path == "/api/event-track":
                try:
                    layouts = parse_qs(urlparse(self.path).query).get("layouts") == ["1"]
                    return self._json(ctx["event_track_read"](layouts=layouts))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"track layout read failed: {exc}"},
                                      code=500)
            if path == "/api/event-title":
                try:
                    return self._json(ctx["event_title_read"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"event title read failed: {exc}"},
                                      code=500)
            if path == "/api/tailscale-peers":
                try:
                    return self._json({"ok": True, "peers": ctx["tailscale_peers"]()})
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"tailscale peers failed: {exc}"},
                                      code=500)
            if path == "/api/obs-collection":
                try:
                    return self._json(ctx["obs_collection"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"obs collection check failed: {exc}"},
                                      code=500)
            if path == "/api/update":
                force = "force=1" in (urlparse(self.path).query or "")
                try:
                    return self._json(ctx["update_check"](force))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"update check failed: {exc}"},
                                      code=500)
            if path == "/api/previews":
                force = "force=1" in (urlparse(self.path).query or "")
                try:
                    return self._json(ctx["previews"](force))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"preview list failed: {exc}"},
                                      code=500)
            if path == "/api/streams":
                try:
                    return self._json(ctx["streams_read"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"streams config read failed: {exc}"},
                                      code=500)
            if path == "/api/docs":
                try:
                    return self._json(ctx["docs"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"docs listing failed: {exc}"},
                                      code=500)
            if path.startswith("/api/docs/file/"):
                # The key is looked up in an allowlist (docs_content returns None
                # for anything unknown), so no path can be traversed out of the doc
                # set. Markdown is rendered to HTML; HTML is served as-is.
                key = unquote(path[len("/api/docs/file/"):])
                doc = ctx["docs_content"](key)
                if not doc:
                    return self._not_found("doc not found")
                ctype, body = doc
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return None
            if path == "/docs/slides" or path.startswith("/docs/slides/"):
                # Static, read-only serve of the bundled onboarding decks so they
                # open offline; docs_slides_serve guards traversal.
                rel = unquote(path[len("/docs/slides"):]).lstrip("/")
                serve = ctx.get("docs_slides_serve")
                hit = serve(rel) if serve else None
                if not hit:
                    return self._not_found("slides resource not found")
                with open(hit[0], "rb") as fh:
                    return self._serve_bytes(fh.read(), hit[1])
            if path == "/api/env":
                try:
                    return self._json(ctx["env_read"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not read .env: {exc}"},
                                      code=500)
            if path == "/api/devices":
                try:
                    return self._json(ctx["devices_enumerate"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not enumerate devices: {exc}"},
                                      code=500)
            if path == "/api/profiles":
                try:
                    return self._json(ctx["profiles"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"profiles listing failed: {exc}"},
                                      code=500)
            if path == "/api/profile/env":
                try:
                    return self._json(ctx["profile_env_read"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not read profile .env: {exc}"},
                                      code=500)
            if path == "/api/timing-host":
                return self._json(ctx["timing_host_status"]())
            if path == "/api/league-event":
                return self._json(ctx["league_event"]())
            if path == "/api/league-event/list":
                return self._json(ctx["league_events"]())
            if path == "/api/race-review":
                return self._json(ctx["race_review_list"]())
            if path == "/api/race-review/file":
                q = parse_qs(urlparse(self.path).query or "", keep_blank_values=True)
                name = (q.get("name") or [""])[0]
                full = ctx["race_review_file"](name)
                if not full:
                    return self._not_found("no such race review")
                return self._download_file(full, os.path.basename(full), content_type="text/html; charset=utf-8")
            if path == "/api/gt7-data":
                try:
                    return self._json(ctx["gt7_data_status"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": "could not read GT7 data: "
                                                f"{type(exc).__name__}"},
                                      code=500)
            if path == "/api/crew":
                try:
                    return self._json(ctx["crew_read"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not read crew roster: {exc}"},
                                      code=500)
            if path == "/api/profile/logo":
                p = ctx["profile_logo"]()
                return self._serve_file(p) if p else self._not_found("no logo")
            if path == "/api/console/status":
                try:
                    return self._json(ctx["console_status"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"console status failed: {exc}"},
                                      code=500)
            if path in ("/api/driver-radio", "/api/driver-radio/native", "/api/driver-radio/coach", "/api/driver-radio/setups"):
                if not audience_admin.allowed(self.client_address[0], self.server.server_address[1], self.headers):
                    return self._json({"ok":False,"error":"Radio setup requires the local server origin"}, code=403)
                callback=ctx.get("driver_radio")
                flags={'coach':True} if path.endswith('/coach') else {'native':path.endswith('/native')}
                if path.endswith('/setups'):
                    callback,flags=ctx.get("race_setups"),{}
                result=callback(**flags) if callback else {"ok":False,"error":"Radio controls unavailable"}
                code=200 if result.get('ok') or not path.endswith('/coach') or not result.get('code') else driver_radio_admin.error_status(result.get('code'))
                return self._json(result,code=code)
            if path in ("/api/audience/youtube", "/api/audience/twitch"):
                if not audience_admin.allowed(self.client_address[0], self.server.server_address[1], self.headers):
                    return self._json({"ok": False, "error": "Provider setup requires the local server origin"}, code=403)
                return self._json(ctx["audience_" + path.rsplit("/", 1)[1]]())
            if path == "/api/audience":
                if not self._context_allowed():
                    return None
                return self._json(ctx["audience_read"]())
            if path == "/api/overlay":
                try:
                    page = (parse_qs(urlparse(self.path).query or "").get(
                        "page") or ["hud"])[0]
                    return self._json(ctx["overlay_read"](page))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not read overlay css: {exc}"},
                                      code=500)
            if path == "/api/overlay/slots":
                try:
                    page = (parse_qs(urlparse(self.path).query or "").get(
                        "page") or ["hud"])[0]
                    return self._json(ctx["overlay_slots"](page))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not read overlay slots: {exc}"},
                                      code=500)
            if path == "/api/overlay/layout":
                try:
                    page = (parse_qs(urlparse(self.path).query or "").get(
                        "page") or ["hud"])[0]
                    return self._json(ctx["overlay_layout_read"](page))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not read overlay layout: {exc}"},
                                      code=500)
            if path == "/api/overlay/fonts":
                try:
                    return self._json(ctx["overlay_fonts"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not list overlay fonts: {exc}"},
                                      code=500)
            if path == "/api/fonts":
                try:
                    return self._json(ctx["machine_fonts"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not list font library: {exc}"},
                                      code=500)
            if path == "/api/fonts/catalog":
                try:
                    return self._json(ctx["font_catalog"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not load font catalog: {exc}"},
                                      code=500)
            if path == "/api/overlay/bg":
                page = (parse_qs(urlparse(self.path).query or "").get("page") or ["hud"])[0]
                p = ctx["overlay_bg"]() if page == "hud" else ctx["overlay_bg"](page)
                return self._serve_file(p) if p else self._not_found("no overlay frame")
            if path.startswith("/api/overlay/font/"):
                name = unquote(path[len("/api/overlay/font/"):])
                hit = ctx["overlay_font_serve"](name)
                if not hit:
                    return self._not_found("font not found")
                with open(hit[0], "rb") as fh:
                    return self._serve_bytes(fh.read(), hit[1])
            if path.startswith("/api/overlay/asset/"):
                rest = path[len("/api/overlay/asset/"):].split("/", 1)
                hit = (ctx["overlay_asset_serve"](rest[0], unquote(rest[1]))
                       if len(rest) == 2 else None)
                if not hit:
                    return self._not_found("asset not found")
                with open(hit[0], "rb") as fh:
                    return self._serve_bytes(fh.read(), hit[1])
            if path == "/api/backup":
                try:
                    return self._json(ctx["backup_list"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not list backups: {exc}"},
                                      code=500)
            if path == "/api/report/latest":
                return self._json(ctx["report_latest"]())
            if path == "/api/report/read":
                q = parse_qs(urlparse(self.path).query or "", keep_blank_values=True)
                try:
                    return self._json(ctx["report_read"]((q.get("name") or [""])[0]))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not read the report: "
                                                f"{type(exc).__name__}"},
                                      code=500)
            if path == '/driver-radio-ui.js':
                try:return self._serve_bytes(_pages.read(_radio_script),'application/javascript; charset=utf-8')
                except OSError:return self._not_found('Driver radio interface unavailable')
            if path == '/race-engineer.js':
                try:return self._serve_bytes(_pages.read(_engineer_script),'application/javascript; charset=utf-8')
                except OSError:return self._not_found('Engineer settings interface unavailable')
            if path == '/api/engineer':
                if not self._context_allowed(structured=True):return None
                query=parse_qs(urlparse(self.path).query or '',keep_blank_values=True)
                return self._engineer_call(False,{k:v[0] for k,v in query.items()})
            if path == '/ai-analysis.js':
                try:return self._serve_bytes(_pages.read(_ai_script), 'application/javascript; charset=utf-8')
                except OSError:return self._not_found('analysis interface unavailable')
            if path == '/telemetry-context.js':
                try:
                    return self._serve_bytes(_pages.read(_context_script), 'application/javascript; charset=utf-8')
                except OSError:
                    return self._not_found('context editor unavailable')
            if path == '/api/ai/report':
                if not self._context_allowed(structured=True):return None
                query=parse_qs(urlparse(self.path).query or '',keep_blank_values=True)
                return self._ai_call('export', dict({k:v[0] for k,v in query.items()}, format='html'), inline=True)
            if path in ('/api/ai/settings','/api/ai/probe','/api/ai/status','/api/ai/job','/api/ai/history','/api/ai/export','/api/ai/selection','/api/ai/references'):
                if not self._context_allowed(structured=True):return None
                query=parse_qs(urlparse(self.path).query or '',keep_blank_values=True)
                return self._ai_call(path.rsplit('/',1)[1],{k:v[0] for k,v in query.items()})
            if path == '/api/telemetry/definition-layouts':
                if not self._context_allowed():
                    return None
                try:
                    result = ctx['telemetry_definition_layouts']()
                except Exception as exc:
                    result = {'ok': False, 'error': 'could not read reference layouts: '+type(exc).__name__}
                return self._context_result(result)
            if path == '/api/telemetry/definition':
                if not self._context_allowed():
                    return None
                q = parse_qs(urlparse(self.path).query or '', keep_blank_values=True)
                try:
                    if 'layout_id' in q:
                        result = ctx['telemetry_definition_read'](**{key: (q.get(key) or [None])[0]
                            for key in ('rec', 'session', 'lap', 'layout_id', 'reverse')})
                    else:
                        result = ctx['telemetry_definition_read'](*[(q.get(k) or [None])[0] for k in ('rec', 'session', 'lap')])
                except Exception as exc:
                    result = {'ok': False, 'error': 'could not read track definition: '+type(exc).__name__}
                return self._context_result(result)
            if path == '/api/telemetry/shift-references':
                if not self._context_allowed():
                    return None
                q = parse_qs(urlparse(self.path).query or '', keep_blank_values=True)
                try:
                    result = ctx['telemetry_shift_references']((q.get('q') or [''])[0])
                except Exception as exc:
                    result = {'ok': False, 'error': 'could not read shift references: '+type(exc).__name__}
                return self._context_result(result)
            if path == '/api/telemetry/shifts':
                if not self._context_allowed():
                    return None
                q = parse_qs(urlparse(self.path).query or '', keep_blank_values=True)
                try:
                    result = ctx['telemetry_shifts']((q.get('rec') or [None])[0],
                                                     (q.get('session') or [None])[0],
                                                     (q.get('lap') or [None])[0])
                except Exception as exc:
                    result = {'ok': False, 'error': 'could not read shifts: '+type(exc).__name__}
                return self._context_result(result)
            if path == '/api/telemetry/context':
                if not self._context_allowed():
                    return None
                q = parse_qs(urlparse(self.path).query or '', keep_blank_values=True)
                try:
                    result = ctx['telemetry_context_read']((q.get('rec') or [None])[0],
                                                          (q.get('before') or [None])[0])
                except Exception as exc:
                    result = {'ok': False, 'error': 'could not read context: ' + type(exc).__name__}
                return self._context_result(result)
            if path == "/api/telemetry/recordings":
                try:
                    return self._json(ctx["telemetry_recordings"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not list recordings: "
                                                f"{type(exc).__name__}"},
                                      code=500)
            if path in ("/api/telemetry/laps", "/api/telemetry/lap"):
                q = parse_qs(urlparse(self.path).query or "", keep_blank_values=True)
                arg = {k: v[0] for k, v in q.items()}
                try:
                    if path.endswith("/laps"):
                        options = {'build': False}
                        if 'recs' in arg:
                            options['recs'] = arg['recs']
                        if 'lap' in arg or 'compare_all' in arg:
                            options.update(lap=arg.get('lap'), compare_all=arg.get('compare_all', False))
                        result = ctx["telemetry_laps"](arg.get("rec"), arg.get("session"),
                                                       arg.get("track"), arg.get("car"), **options)
                    else:
                        result = ctx["telemetry_lap"](arg.get("rec"), arg.get("session"),
                                                      arg.get("lap"), build=False)
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not read laps: {type(exc).__name__}"},
                                      code=500)
                return self._json(result)
            if path == "/api/telemetry/channels":
                q = parse_qs(urlparse(self.path).query or "", keep_blank_values=True)
                args = {k: v[0] for k, v in q.items() if k in {'rec', 'session', 'lap', 'keys', 'axis', 'start', 'end'}}
                try:
                    result = ctx['telemetry_channels'](**args)
                except Exception as exc:
                    return self._json({'ok': False, 'error': 'could not read channel detail: '+type(exc).__name__}, code=500)
                return self._json(result, code=200 if result.get('ok') else 400)
            if path == "/api/telemetry/tracks":
                try:
                    return self._json(ctx["telemetry_tracks"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not list tracks: "
                                                f"{type(exc).__name__}"},
                                      code=500)
            if path == "/api/init/plan":
                browser = parse_qs(urlparse(self.path).query or "").get(
                    "browser", ["firefox"])[0]
                try:
                    return self._json(ctx["init_plan"](browser))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"init plan failed: {exc}"},
                                      code=500)
            if path == "/api/profile/export":
                q = parse_qs(urlparse(self.path).query or "")
                name = (q.get("name") or [None])[0]
                assets = (q.get("assets") or ["1"])[0] != "0"
                try:
                    result = ctx["profile_export"](name, assets)
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"export failed: {exc}"}, code=500)
                if not result.get("ok"):
                    return self._json(result, code=400)
                return self._download_file(result["path"],
                                           f"{result['slug']}-profile.zip",
                                           cleanup=True)
            if path.startswith("/api/jobs/") and path.endswith("/stream"):
                job_id = path.split("/")[3]
                return self._stream_job(job_id) if job_id else self._not_found("unknown job")
            if path.startswith("/api/jobs/"):
                job_id = path.split("/")[3]
                snap = ctx["jobs"].snapshot(job_id) if job_id else None
                if not snap:
                    return self._not_found("unknown job")
                tail = (parse_qs(urlparse(self.path).query or "").get("tail") or ["0"])[0]
                if tail.isascii() and tail.isdigit() and int(tail) > 0:    # the last output lines, for a page
                    lines = ctx["jobs"].lines_since(job_id, 0)[0]
                    snap["lines"] = lines[-min(int(tail), 200):]
                return self._json({"ok": True, **snap})
            if path.startswith("/api/logs/") and path.endswith("/stream"):
                name = path.split("/")[3]   # "aggregate" is another registry source
                return self._stream_log(name) if name else self._not_found("unknown log")
            if path.startswith("/api/logs/") and path.endswith("/archives"):
                name = path.split("/")[3]
                return self._log_archives(name)
            if path.startswith("/api/logs/") and "/file" in path:
                name = path.split("/")[3]
                qs = parse_qs(urlparse(self.path).query or "")
                return self._log_file(name, qs.get("token", [""])[0])
            return self._not_found()

        def do_POST(self):
            return self._analysis_request(self._post)

        def _post(self):
            if not _allowed(self):
                return self._json({"ok": False, "error": "unauthorized"}, code=401)
            if not request_csrf_ok(self.headers):
                self._drain_refused_body()
                return self._json({"ok": False, "error": {"code":"foreign_origin","message":"foreign analysis origin"} if urlparse(self.path).path.startswith(("/api/ai/","/api/engineer")) else "cross-origin request blocked"},
                                  code=403)
            path = urlparse(self.path).path
            if path.startswith("/api/jobs/") and path.endswith("/cancel"):
                job_id = path.split("/")[3]
                result = ctx["jobs"].cancel(job_id) if job_id else None
                if result is None:
                    return self._not_found("unknown job")
                return self._json({"ok": True, "cancelled": result})
            if path == "/api/env":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["env_write"](body.get("entries") or [])
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not write .env: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/devices/select":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["devices_write"](body.get("webcam"), body.get("capture"),
                                                  body.get("mic"), body.get("tyres"),
                                                  mic_name=body.get("mic_name"),
                                                  radio_output=body.get("radio_output"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not save device selection: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/ps/discover":
                try:
                    return self._json(ctx["ps_discover"]())
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not discover PlayStation: {exc}"},
                                      code=500)
            if path == "/api/ps/save":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["ps_write"](body.get("ip"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not save PS IP: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/feed-arm":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["feed_arm_write"](body.get("mode"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not save the feed arming: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/gt7-forward":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["gt7_forward_write"](body.get("targets"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not save the forward targets: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/event-race":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                try:
                    result = ctx["event_race_write"]({k: v for k, v in body.items() if k != "expectedProfile"})
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not save the race settings: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/public-desk":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                try:
                    result = ctx["event_desk"](body.get("choice"), new=body.get("new") is True)
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not change the public desk: {exc}"}, code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/event-timing":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                try:
                    if body.get("serve") is not None:
                        result = ctx["event_timing"](serve=str(body["serve"]))
                        return self._json(result, code=200 if result.get("ok") else 400)
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not switch the timing link: {exc}"},
                                      code=500)
                try:
                    result = ctx["event_timing"](new=body.get("new") is True)
                    return self._json(result, code=200 if result.get("ok") else 400)
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not renew the timing link: {exc}"},
                                      code=500)
            if path == "/api/event-invite":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                try:
                    result = ctx["event_invite"](new=body.get("new") is True)
                    return self._json(result, code=200 if result.get("ok") else 400)
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not renew the invite: {exc}"},
                                      code=500)
            if path == "/api/event-track":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                try:
                    result = ctx["event_track_write"](body.get("id"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not set the track layout: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/event-title":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["event_title_write"](body.get("title"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not set event title: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/obs/stream-target":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error,
                                       "note": "malformed request"}, code=400)
                try:
                    result = ctx["obs_stream_target"]((body.get("part") or "").strip())
                except Exception as exc:               # noqa: BLE001  provider is best-effort
                    return self._json({"ok": False, "note": str(exc)}, code=400)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/report/send":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["report_send"](body.get("path"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not send report: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/streams":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["streams_write"](body.get("entries") or [])
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not write streams config: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/race-review/folder":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                result = ctx["race_review_folder"](body.get("folder"))
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/league-event/load":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                ref = body.get("ref")
                if not isinstance(ref, str):
                    return self._json({"ok": False, "error": "ref must be a string"}, code=400)
                try:
                    result = ctx["league_event_load"](ref)
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not load the league event: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/driver-telemetry":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                if "choice" not in body and "league" not in body:
                    return self._json({"ok": False, "error": "set choice (on, off, league) or league (true, false)"},
                                      code=400)
                try:
                    result = ctx["driver_telemetry"](choice=body.get("choice"), league=body.get("league"))
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not switch driver telemetry: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/twitch-title":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                if not isinstance(body.get("on"), bool):
                    return self._json({"ok": False, "error": "set on (true or false)"}, code=400)
                try:
                    result = ctx["twitch_title"](body["on"])
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not save the Twitch title setting: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/flag-signals":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                if not isinstance(body.get("on_air"), str):
                    return self._json({"ok": False, "error": "set on_air (graphic, chip, both, off)"}, code=400)
                try:
                    result = ctx["flag_signals"](body["on_air"])
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not save the flag signal setting: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/league-event/timing":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                if not isinstance(body.get("on"), bool):
                    return self._json({"ok": False, "error": "on must be true or false"}, code=400)
                try:
                    result = ctx["league_timing_set"](body["on"])
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not switch the timing page: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path in ("/api/league-result/send", "/api/league-result/refresh"):
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                args = {k: body.get(k) for k in ("race", "ref")}
                if path.endswith("/send"):
                    args.update(recording=body.get("recording"), index=body.get("index"))
                if any(v is not None and not isinstance(v, str) for k, v in args.items() if k != "index") or \
                        (args.get("index") is not None and (isinstance(args["index"], bool)
                                                            or not isinstance(args["index"], int))):
                    return self._json({"ok": False, "error": "race, ref and recording are text, index a number"},
                                      code=400)
                rec = args.get("recording")
                if rec is not None and (rec != os.path.basename(rec) or "\\" in rec or rec in ("", ".", "..")):
                    return self._json({"ok": False, "error": "recording is a file name in the profile's runtime folder"},
                                      code=400)
                key = "league_result_send" if path.endswith("/send") else "league_result_refresh"
                try:
                    result = ctx[key](**args)
                except Exception as exc:
                    return self._json({"ok": False, "error": f"the league result action failed: {exc}"}, code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/profile/use":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["profile_use"](body.get("name"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not switch profile: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/profile/new":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["profile_new"](
                        body.get("name"), body.get("from"),
                        kind=body.get("kind"), template=body.get("template"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not create profile: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/profile/env":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                try:
                    revision = body.get("revision")
                    result = ctx["profile_env_write"](body.get("entries") or [],
                                                      **({"revision": revision} if isinstance(revision, str) else {}))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not write profile .env: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/crew":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["crew_write"](body.get("row"), body.get("name"),
                                               body.get("director"), body.get("producer"),
                                               body.get("commentator"), body.get("race_control"),
                                               body.get("discord"),
                                               **({"race_engineer":body["race_engineer"]} if "race_engineer" in body else {}))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not write crew row: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/crew/delete":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["crew_delete"](body.get("row"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not delete crew row: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/console/funnel":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                result = ctx["console_funnel"](bool(body.get("on")))
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/console/funnel-auto":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                result = ctx["console_set_funnel_auto"](bool(body.get("auto")))
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/console/revoke":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                result = ctx["console_revoke"](body.get("streamer") or "")
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/console/post-link":
                result = ctx["console_post_link"]()
                return self._json(result, code=200 if result.get("ok") else 400)
            if path in ("/api/driver-radio", "/api/driver-radio/native", "/api/driver-radio/coach", "/api/driver-radio/setups"):
                if not audience_admin.allowed(self.client_address[0], self.server.server_address[1], self.headers):
                    self._drain_refused_body()
                    return self._json({"ok":False,"error":"Radio setup requires the local server origin"}, code=403)
                body=self._body_json()
                if not isinstance(body,dict):
                    return self._json({"ok":False,"error":"Radio command must be an object"}, code=400)
                callback=ctx.get("driver_radio")
                flags={'coach':True} if path.endswith('/coach') else {'native':path.endswith('/native')}
                if path.endswith('/setups'):
                    callback,flags=ctx.get("race_setups"),{}
                result=callback(body,**flags) if callback else {"ok":False,"error":"Radio controls unavailable"}
                return self._json(result, code=200 if result.get('ok') else driver_radio_admin.error_status(result.get('code')))
            if path in ("/api/audience/youtube", "/api/audience/twitch"):
                if not audience_admin.allowed(self.client_address[0], self.server.server_address[1], self.headers):
                    self._drain_refused_body()
                    return self._json({"ok": False, "error": "Provider setup requires the local server origin"}, code=403)
                body = self._body_json()
                if not isinstance(body, dict):
                    return self._json({"ok": False, "error": "Provider command must be an object"}, code=400)
                result = ctx["audience_" + path.rsplit("/", 1)[1]](body)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/audience":
                if not self._context_allowed(mutation=True):
                    return None
                body = self._body_json()
                if not isinstance(body, dict):
                    return self._json({"ok": False, "error": "Audience edit must be an object"}, code=400)
                result = ctx["audience_write"](body)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/overlay":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["overlay_write"](body.get("page"), body.get("content"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not write overlay css: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/overlay/apply":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error}, code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                try:
                    result = ctx["overlay_apply"](body.get("page"))
                except Exception as exc:
                    return self._json({"ok": False, "error": f"could not apply scene: {exc}"}, code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/overlay/layout":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                if (body.get("expectedProfile") or None) != (ctx.get("active_profile", lambda: None)() or None):
                    return self._json({"ok": False, "error": "Active league changed. Reload and try again"},
                                      code=409)
                try:
                    result = ctx["overlay_layout_write"](body.get("page"),
                                                         body.get("layout"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not write overlay layout: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/overlay/fonts":
                name = (parse_qs(urlparse(self.path).query or "").get(
                    "name") or [None])[0]
                data = self._body_bytes(MAX_FONT_BYTES)
                if data is None:
                    return self._json({"ok": False,
                                       "error": "upload too large or unreadable"},
                                      code=413)
                try:
                    result = ctx["overlay_font_upload"](name, data)
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not upload font: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/fonts/download":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["machine_font_download"](body.get("name"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not fetch Google font: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/fonts/restore":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["fonts_restore"](body.get("force") is True)
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not restore fonts: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/fonts/delete":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["machine_font_delete"](body.get("name"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not delete font: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/backup":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["backup_create"](
                        body.get("label"), body.get("force"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not create backup: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/backup/restore":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["backup_restore"](body.get("slug"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not restore backup: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/backup/delete":
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["backup_delete"](body.get("slug"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not delete backup: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == '/api/engineer':
                if not self._context_allowed(mutation=True,structured=True):return None
                body=self._body_json()
                if not isinstance(body,dict):return self._json({'ok':False,'error':{'code':'invalid_settings','message':'Use a JSON object'}},code=400)
                return self._engineer_call(True,body)
            if path in ('/api/ai/settings','/api/ai/preview','/api/ai/start','/api/ai/cancel','/api/ai/package-export'):
                if not self._context_allowed(mutation=True,structured=True):return None
                body=self._body_json()
                if body is None:
                    return self._ai_result({'ok':False,'error':{'code':'invalid_json','message':self._body_error}})
                operation='settings-save' if path.endswith('/settings') else path.rsplit('/',1)[1]
                return self._ai_call(operation,body)
            if path == '/api/telemetry/definition':
                if not self._context_allowed(mutation=True):
                    return None
                data = self._body_json()
                if data is None:
                    return self._json({'ok': False, 'error': self._body_error}, code=400)
                try:
                    result = ctx['telemetry_definition_write'](data)
                except Exception as exc:
                    result = {'ok': False, 'error': 'could not save track definition: '+type(exc).__name__}
                return self._context_result(result)
            if path == '/api/telemetry/context':
                if not self._context_allowed(mutation=True):
                    return None
                body = self._body_json()
                if body is None:
                    return self._json({'ok': False, 'error': self._body_error}, code=400)
                try:
                    result = ctx['telemetry_context_write'](body)
                except Exception as exc:
                    result = {'ok': False, 'error': 'could not save context: ' + type(exc).__name__}
                return self._context_result(result)
            if path == "/api/telemetry/delete":
                if not self._context_allowed(mutation=True):
                    return None
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["telemetry_delete"](body.get("rec"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not delete the recording: "
                                                f"{type(exc).__name__}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/telemetry/learn":
                if not self._context_allowed(mutation=True):
                    return None
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    result = ctx["telemetry_learn"](body.get("rec"), body.get("track_id"),
                                                    build=False, session=body.get("session"))
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"could not set the track: "
                                                f"{type(exc).__name__}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path.startswith("/api/init/step/"):
                key = unquote(path[len("/api/init/step/"):])
                try:
                    result = ctx["init_step"](key)
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"init step failed: {exc}"},
                                      code=500)
                return self._json(result, code=200 if result.get("ok") else 400)
            if path == "/api/profile/import":
                q = parse_qs(urlparse(self.path).query or "")
                force = (q.get("force") or ["0"])[0] == "1"
                tmp = self._body_to_tempfile(MAX_IMPORT_BYTES)
                if tmp is None:
                    return self._json({"ok": False,
                                       "error": "upload too large or unreadable"},
                                      code=413)
                try:
                    result = ctx["profile_import"](tmp, force)
                except Exception as exc:
                    return self._json({"ok": False,
                                       "error": f"import failed: {exc}"}, code=500)
                finally:
                    try:
                        os.unlink(tmp)
                    except OSError:  # best-effort temp cleanup
                        pass
                return self._json(result, code=200 if result.get("ok") else 400)
            if path.startswith("/api/op/"):
                name = path[len("/api/op/"):]
                if self.analysis_profile and name not in ANALYSIS_OPS:
                    return self._json({"ok": False, "error": {"code": "invalid_operation", "message": "This operation belongs to the broadcast profile"}}, code=400)
                if name not in ctx["ops"]:
                    return self._not_found(f"unknown operation: {name}")
                body = self._body_json()
                if body is None:
                    return self._json({"ok": False, "error": self._body_error},
                                      code=400)
                try:
                    argv = ctx["build_argv"](name, body.get("params"))
                    current = None
                    if name in ctx.get('profile_ops', ()):
                        current = ctx.get('active_profile', lambda:None)()
                        if not current:
                            return self._json({'ok':False,'error':'Select an active league profile first'},code=400)
                        if body.get('profile') != current:
                            return self._json({'ok':False,'error':'Active league changed. Reload and try again'},code=409)
                        argv = ['--profile', current] + argv
                    profile = self.analysis_profile or (ctx.get("telemetry_default_profile", lambda: None)() if name in ANALYSIS_OPS else None)
                    if profile and current is None:
                        argv = ["--profile", profile] + argv
                except ValueError as exc:
                    return self._json({"ok": False, "error": str(exc)}, code=400)
                if name == 'smoketest':
                    import smoketest
                    if not current:
                        return self._json({'ok':False,'error':'Select an active league profile first'},code=400)
                    typed = body.get('confirmation')
                    if not isinstance(typed, str) or len(typed)>511 or not smoketest.phrase_ok(current, typed):
                        return self._json({'ok':False,'error':'Type CLEAR SCHEDULE '+current+' exactly to confirm'},code=400)
                    job_id, err = ctx['jobs'].start(name, argv, input_text=typed+'\n')
                else:
                    job_id, err = ctx["jobs"].start(name, argv)
                if err:
                    return self._json({"ok": False, "error": err, "job_id": job_id},
                                      code=409)
                return self._json({"ok": True, "job_id": job_id})
            if path == "/api/quit":
                # A failing busy check must never make the service unstoppable: a
                # frozen build updated in place raises on any lazy import, so an
                # unknown state asks for the same confirmation as a busy one.
                try:
                    state = ctx.get("shutdown_state", lambda: {})()
                    message = "An AI analysis is running. Stopping the UI service interrupts it and disconnects both interfaces."
                except Exception:
                    state = {"ai_busy": True}
                    message = "Could not check for a running AI analysis. Stopping the UI service interrupts one if it runs and disconnects both interfaces."
                if state.get("ai_busy"):
                    body = self._body_json()
                    if body is None or body.get("confirm") is not True:
                        return self._json({"ok": False, "error": {"code": "active_work", "message": message}}, code=409)
                if not getattr(ctx.get('jobs'), 'prepare_shutdown', lambda:True)():
                    return self._json({'ok':False,'error':{'code':'smoke_running',
                        'message':'A smoke test is running. Wait for its event cleanup before stopping the UI service.'}},code=409)
                self._json({"ok": True})
                # shutdown() blocks until serve_forever() returns, so never call it
                # from a request thread directly.
                threading.Thread(target=ctx["shutdown"], daemon=True).start()
                return None
            return self._not_found()

        def _page(self, page_path=None):
            # Served from memory after the first read: a frozen build unpacks this
            # page into the OS temp dir, which the OS reaps on a schedule while we
            # keep running, so reading per request eventually fails.
            try:
                body = _pages.read(page_path or ctx["page_path"])
            except OSError:
                return self._not_found(bundle_cache.eviction_hint(ctx["page_path"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            # The page is fully self-contained (inline CSS/JS, same-origin assets),
            # so a strict CSP costs nothing and blocks external/object script loads
            # and <base> hijacking. 'unsafe-inline' is required by the inline app
            # code. (#101)
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "media-src 'self'; object-src 'none'; base-uri 'none'; "
                "form-action 'none'")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return None

        def _stream_job(self, job_id):
            if ctx["jobs"].snapshot(job_id) is None:
                return self._not_found("unknown job")
            self._sse_headers()
            since = 0
            try:
                while True:
                    chunk, since, code = ctx["jobs"].lines_since(job_id, since)
                    for line in chunk:
                        self.wfile.write(sse_frame(line))
                    if chunk:
                        self.wfile.flush()
                    # When the last lines and the exit code arrive together, the
                    # done frame fires one iteration later, on the empty-chunk pass.
                    if code is not None and not chunk:
                        self.wfile.write(sse_done(code))
                        self.wfile.flush()
                        return None
                    if not chunk:
                        time.sleep(0.4)
            except (BrokenPipeError, ConnectionResetError):
                return None                       # browser tab closed mid-stream

        def _src(self, name):
            return ctx.get("log_sources", {}).get(name)

        def _log_archives(self, name):
            src = self._src(name)
            if src is None:
                return self._not_found(f"unknown log: {name}")
            return self._json({"ok": True, "tokens": src["archives"]()})

        def _log_file(self, name, token):
            src = self._src(name)
            if src is None:
                return self._not_found(f"unknown log: {name}")
            # Structural guard up front; the source read() guards too.
            if not token or "/" in token or "\\" in token or ".." in token:
                return self._json({"ok": False, "error": "bad token"}, code=400)
            text = src["read"](token)
            return self._json({"ok": True, "text": text or ""})

        def _tail_files(self, files, label_of):
            """Yield (label, line) for the last TAIL_LINES of each file, then new
            lines in arrival order. Used by the single-source and aggregate streams.
            Returns (queue, stop); the caller sets stop['v'] = True on disconnect so
            the daemon reader threads exit."""
            q = queue.Queue(maxsize=2000)   # bounded: a stalled (not-yet-closed) client
            stop = {"v": False}             # must not let a busy log grow memory forever
            def emit(item):
                try:
                    q.put_nowait(item)
                except queue.Full:
                    pass  # consumer stalled: drop the line rather than grow unbounded
            def follow(path):
                # Seed with the last TAIL_LINES of history, then poll by re-opening
                # the file each pass (logsetup.read_new_lines). A held read handle
                # blocks the relay's midnight rename on Windows.
                pos = 0
                try:
                    with open(path, "rb") as fh:
                        data = fh.read()
                        pos = fh.tell()
                    for ln in data.decode("utf-8", "replace").splitlines()[-TAIL_LINES:]:
                        emit((label_of(path), ln))
                except OSError:
                    pos = 0  # not there yet; start from the top once it appears
                while not stop["v"]:
                    lines, pos = logsetup.read_new_lines(path, pos)
                    if lines:
                        for ln in lines:
                            emit((label_of(path), ln))
                    else:
                        time.sleep(0.4)
            for p in files:
                threading.Thread(target=follow, args=(p,), daemon=True).start()
            return q, stop

        def _stream_source(self, files, label_of):
            self._sse_headers()
            if not files:
                self.wfile.write(sse_frame("(no log yet, waiting)")); self.wfile.flush()
            q, stop = self._tail_files(files, label_of)
            try:
                while True:
                    try:
                        label, line = q.get(timeout=0.4)
                        self.wfile.write(sse_frame(f"[{label}] {line}"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n"); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                stop["v"] = True                  # browser tab closed mid-stream
                return None                        # ConnectionAbortedError is Windows (WinError 10053)

        def _stream_log(self, name):
            # "aggregate" is another registry source; its files are the union.
            src = self._src(name)
            if src is None:
                return self._not_found(f"unknown log: {name}")
            return self._stream_source(
                src["files"](), lambda p: os.path.basename(p).split(".log")[0])

    return Handler


class UiHTTPServer(ThreadingHTTPServer):
    """The stdlib listen backlog of 5 resets a browser's parallel requests."""
    request_queue_size = 128


def serve(ctx, host, port):
    """Build the server (caller runs serve_forever) and install ctx['shutdown'].
    Raises OSError when the port is taken; callers turn that into the
    RACECAST_UI_PORT hint."""
    httpd = UiHTTPServer((host, port), make_handler(ctx))
    httpd.daemon_threads = True                  # SSE threads die with the process
    ctx["shutdown"] = httpd.shutdown
    return httpd
