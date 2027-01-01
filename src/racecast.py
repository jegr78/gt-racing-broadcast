#!/usr/bin/env python3
"""racecast operator CLI: one entrypoint for every service and setup action.

  python3 src/racecast.py relay start        # repo
  python3 racecast.py     relay start        # shipped package

  racecast relay     start|stop|restart|status|logs|run|open-panel|open-hud|open-status
  racecast companion start|stop|restart|status|logs|enable-control|open-buttons|open-admin
  racecast streams   start|stop|restart|status|logs
  racecast <svc> logs [-f] [--list] [--archive YYYY-MM-DD]   # tail merged live logs; --list archives; --archive reads one (svc: relay|streams|companion|obs|tailscale)
  racecast event     status|start|stop      # event-day readiness: check / bring-up / wind-down
  racecast event start --stint N             # takeover: stint N is on air now, so the relay starts there
  racecast event start --qualifying          # bring up in qualifying mode (Feed A serves the Qualifying tab; endurance only)
  racecast event start --force               # skip the pre-flight gate (start despite missing SHEET_ID/graphics)
  racecast event start --title "TEXT"        # the event title for the HUD and the report
  racecast event start --part N              # resume at broadcast Part N (with --stint: a mid-event restart)
  racecast event stop --no-report            # stop without the post-event report
  racecast event start --driver-telemetry on|off  # this event with or without the driver features (default: the league's DRIVER_TELEMETRY)
  racecast event track [ID|--clear|--list]  # the event's GT7 track layout: map and corner names from the first metre
  racecast event telemetry [on|off|league] [--league on|off]  # driver features for this event, or the league's DRIVER_TELEMETRY
  racecast event flags [graphic|chip|both|off]  # what Race Control's flag signals put on air (FLAG_ON_AIR)
  racecast event invite [--new]             # driver telemetry invite link (event start creates it, stop ends it)
  racecast event public-desk [on|off] [--new]  # public read-only Race Engineer desk on the league's timing host (solo POV)
  racecast event timing [--new] [--serve hosted|funnel]  # public live timing link (event start creates it, stop ends it)
  racecast event race [--formation on|off] [--laps N|--time] [--restart keep|neutralise] [--last-lap-seconds N]  # driver telemetry race
  racecast event league [REF]                # load the event REF from the league service (LEAGUE_SERVICE_URL), or show the loaded one and the service's events; stop clears it
  racecast event result show|send|refresh [RACE] [--recording FILE] [--index N] [--ref REF]  # the race result for the league service: show, send again (replaces the draft), refresh a pending status
  racecast event review list|make|folder [RECORDING|PATH] [--clear]  # race review file per race recording for the stewards (event stop makes it); folder: copy target on this machine
  racecast event takeover <A-ip> [--funnel] [--stint N]  # take over from another producer: read A's on-air stint+league, pull chat, bring up at that stint. --funnel <magicdns-host> pulls state over the public Funnel using the league CONSOLE_SECRET
  racecast tailscale up|down|status          # connect / disconnect / inspect Tailscale
  racecast obs refresh                       # force-reload the relay-served OBS browser sources (HUD incl. timer)
  racecast obs collection [set]              # report the active OBS scene collection (set = switch to the active profile's)
  racecast obs stream-target <part>          # set OBS stream service+key for a Producer Part (OBS must be stopped); a solo Channel tab with YouTube and Twitch goes through simulcast
  racecast simulcast status | stop [--force] # solo: the YouTube + Twitch simulcast service (relay start starts it, event stop stops it unless OBS streams)
  racecast simulcast title [on|off]          # solo: the Twitch title follows the YouTube title (TWITCH_TITLE_SYNC)
  racecast obs benchmark [--window S] [--settle S] [--scene NAME] [--keep-recording] [--json]   # FULL vs ROBUST on the on-air feed with a recording running; never while streaming
  racecast obs logs | tailscale logs         # tail OBS's log dir / the Tailscale status-snapshot log (same -f/--list/--archive flags)
  racecast sheet     url | open              # print / open the active league's Google Sheet (built from its SHEET_ID)
  racecast telemetry replay start <name|latest> [--speed X] [--from MIN] [--on-air] | stop | status
  racecast telemetry ui [--no-browser]       # local archive analysis workspace, independent of the broadcast profile
  racecast telemetry import <file.gt7rec>   # copy recording and optional lap index into active profile
  racecast telemetry record start|stop|status   # solo POV: record the GT7 telemetry trace (relay must run)
  racecast telemetry list | export <name|latest> [--out DIR] [--all] [--excel] | delete <name>   # recordings of the active profile -> samples.csv + laps.csv
  racecast telemetry analyze <name> --session N --agent ID [--laps N,N] [--template TEMPLATE] [--goal TEXT] [--questions TEXT] [--model NAME] [--language LANG] [--reference REC:S:L]   # preview selected cloud-provider input
  racecast telemetry analyze <name> --session N --agent ID --start --confirm-preview HASH   # explicitly start the reviewed immutable input
  racecast telemetry analyze --status | --cancel JOB_ID   # one machine-wide analysis; cancellation does not recover quota
  racecast radio provision [--whisper] [--kokoro]   # explicitly install validated local voice models; --kokoro: local speech only
  racecast radio smoke --kokoro              # two local syntheses; measure model load and speed
  racecast radio smoke --allow-cloud         # two configured Studio-Q calls; measure cold/warm/cache latency
  racecast telemetry index   # build the missing lap indexes (the Control Center runs it for lap comparison)
  racecast telemetry shifts <name> --lap N [--session N]   # offline shift references and recorded phases
  racecast telemetry shift-update CAR_ID   # explicitly update the local external reference for one vehicle
  racecast telemetry setups list | use <name> [practice|qualifying|race]   # solo: the race setups of the AI Race Engineer
  racecast timing-host deploy | status   # the league's public timing host (Cloudflare Worker): deploy or update it, or check it
  racecast gt7-data  update | status   # GT7 car names + track recognition data (updates are explicit by default; a running relay picks up new files within a minute)
  racecast app launch|quit obs|discord|tailscale   # start / gracefully quit a GUI app (Control Center buttons)
  racecast discord   join | leave | status   # drive the desktop Discord client into/out of the league's voice channel
  racecast status                            # aggregate health of all services
  racecast profile   list | show [<name>] | use <name> | new <name> [--from <source> | --kind solo [--template commentary|pov]] | export <name> [--no-assets] [--out PATH] | import <file> [--force]
  racecast --profile <name> <command>        # run one command against a non-active profile
  racecast --simulation [--force] <command>  # rehearse against simulated parties (RACECAST_SIM_*): no OBS, Discord, Companion, Tailscale or Funnel
  racecast chat      clear | pull <ip> [--port N] | import <file> | export [--out PATH]
  racecast health    export [--from TS] [--out PATH] | import <file.jsonl> | pull <tailscale-ip> [--port N] [--from TS]   # move the health history between events and machines
  racecast funnel    on|off [--force]        # public Tailscale Funnel for /console only
  racecast links     [--post]                # one /console launcher link per crew member; --post drops them into crew chat
  racecast console   setup-funnel [--apply] [--target T]   # one-time Funnel prerequisites via the Tailscale Admin API (RACECAST_TS_API_KEY); dry run without --apply
  racecast console   token revoke <streamer-name>          # invalidate one person's console link; re-issue with links
  racecast console   pull-versions <A-tailscale-ip> [--port N]   # takeover: adopt producer A's console link versions
  racecast report                            # generate the post-event report (last session) -> runtime/<profile>/reports/
  racecast report send [FILE]                # send the newest (or given) report to the league Discord as an attachment
  racecast backup    {create|list|restore|delete} <label>   # named look snapshots (overlay+graphics+media)
  racecast ui [--no-browser]                 # local Control Center web app (port 8089 / RACECAST_UI_PORT)
  racecast fonts restore [--force]           # re-add missing bundled overlay fonts; --force overwrites them in the library and every profile
  racecast freeport [PORT...] [--force]       # free a stuck feed port (default 53001-53003); kills orphaned holders, refuses a running relay/streams
  racecast device-scan [--webcam VAL] [--capture VAL] [--tyres VAL] [--mic VAL] [--radio-output VAL]  # enumerate OBS video-capture devices + microphones + playback devices and save the pick(s) to .env (interactive when no flags given)
  racecast gt7-discover [--save] [--print] [--timeout N] [--pick I]  # find the PS4/PS5 running GT7 and save its IP
  racecast smoketest [--minutes N] [--json] [--force] [--no-report]   # post-update check: real event + director rundown against discovered live streams
  racecast preflight | speedtest [--json] | cookies [twitch] [browser] | graphics | media | brands | setup [--out PATH] | install-tools [--yes] [--update] | install-apps [--yes] [--update]
  racecast obs-browser [--yes]               # Linux/ARM64: build & install OBS's Browser Source plugin from source (needed for the relay HUD)
  racecast export companion [--out PATH]     # write the Companion button config
  racecast init [--browser NAME] [--skip-installs] [--force]   # guided first-time setup
  racecast update [--check] [--yes] [--tag TAG]   # self-update the binary (--tag installs an exact release)
  racecast --version
"""
import atexit, contextlib, glob, hashlib, io, json, logging, os, re, shutil, sys, tempfile, threading, time, webbrowser, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
# Adapters (added in later tasks) import sibling modules from scripts/ at module
# level (e.g. `import services`), so this injection must stay at import time.
sys.path.insert(0, os.path.join(HERE, "scripts"))
import python_runtime
python_runtime.ensure_supported()
import subprocess
from contextlib import contextmanager
from dataclasses import replace as dc_replace
from contextvars import ContextVar
import services as sv
import init_setup as ins
import config as pcfg    # 'pcfg' (not 'cfg'): avoids F811 clash with local `cfg = json.loads(...)` dicts elsewhere in this file
import http_util
import simulation   # RACECAST_SIMULATION: skipped launches, loopback endpoints
import relay_process
import profile_admin as pa
import chat_admin as ca
import console_auth as cpa
import console_admin as cpadm
import cue_admin as cue
import health_store as hsmod
import report_build as rbuild
import resources
import notify   # pure Discord payload builders for producer events (#317)
import overlay_build as ob
import intermission_live
import split_layout
import audience_widgets
import audience_proxy
import fonts_bundle as fb
import ports as pt
import update_services
import app_version as _app_version

# PyInstaller marks the frozen binary with sys.frozen and unpacks bundled data
# (the whole src/ tree) to sys._MEIPASS. Repo + package mode stay subprocess-based.
IS_FROZEN = bool(getattr(sys, "frozen", False))

def _src_base(frozen, meipass, here):
    """Root of the source tree: bundled data dir when frozen, else this dir."""
    return os.path.join(meipass, "src") if frozen else here

def resource_path(rel):
    """Absolute path of a bundled/checked-out source file, e.g. 'obs/hud.html'."""
    return os.path.join(_src_base(IS_FROZEN, getattr(sys, "_MEIPASS", ""), HERE), rel)

def _overlay_page_path(page):
    """Path of an overlay page: in obs/, or next to racecast.py in the package of tools/build.py."""
    path = resource_path(f"obs/{page}.html")
    return path if os.path.isfile(path) else resource_path(f"{page}.html")

def _app_home(executable):
    """Directory holding a frozen binary's siblings: the other binary, runtime/,
    .env. Normally dirname(executable). But inside a macOS .app bundle the
    executable lives at <home>/<Name>.app/Contents/MacOS/<exe>, so the real home
    (where the sibling `racecast` binary and runtime/.env sit, NEXT TO the .app) is
    three levels up from Contents/MacOS/. A .app bundle is a macOS construct, so
    its layout is always POSIX ('/'). Parse with '/' explicitly, never os.sep,
    which would mis-split this path on a Windows test runner."""
    d = os.path.dirname(executable)
    parts = d.split("/")
    if (len(parts) >= 3 and parts[-1] == "MacOS" and parts[-2] == "Contents"
            and parts[-3].endswith(".app")):
        return "/".join(parts[:-3]) or "/"
    return d

def _sec_original_path(path):
    """Map a macOS App-Translocation path back to its original on-disk location
    via Security.framework's SecTranslocateCreateOriginalPathForURL (10.12+).
    Returns the original filesystem path, or None when the API is unavailable or
    the lookup fails (caller falls back to the input). Pure ctypes. No new dep."""
    import ctypes, ctypes.util
    sec_lib = ctypes.util.find_library("Security")
    cf_lib = ctypes.util.find_library("CoreFoundation")
    if not sec_lib or not cf_lib:
        return None
    sec, cf = ctypes.CDLL(sec_lib), ctypes.CDLL(cf_lib)
    if not hasattr(sec, "SecTranslocateCreateOriginalPathForURL"):
        return None
    vp, b, l, cp = ctypes.c_void_p, ctypes.c_bool, ctypes.c_long, ctypes.c_char_p
    cf.CFURLCreateFromFileSystemRepresentation.restype = vp
    cf.CFURLCreateFromFileSystemRepresentation.argtypes = [vp, cp, l, b]
    cf.CFURLGetFileSystemRepresentation.restype = b
    cf.CFURLGetFileSystemRepresentation.argtypes = [vp, b, cp, l]
    cf.CFRelease.argtypes = [vp]
    sec.SecTranslocateCreateOriginalPathForURL.restype = vp
    sec.SecTranslocateCreateOriginalPathForURL.argtypes = [vp, vp]
    raw = path.encode("utf-8")
    url = cf.CFURLCreateFromFileSystemRepresentation(None, raw, len(raw), False)
    if not url:
        return None
    try:
        original = sec.SecTranslocateCreateOriginalPathForURL(url, None)
        if not original:
            return None
        try:
            buf = ctypes.create_string_buffer(4096)
            if not cf.CFURLGetFileSystemRepresentation(original, True, buf, len(buf)):
                return None
            return buf.value.decode("utf-8")
        finally:
            cf.CFRelease(original)
    finally:
        cf.CFRelease(url)


def _untranslocate(path, frozen=None, platform=None, resolver=None):
    """Guard against macOS App Translocation. A quarantined .app launched from
    Finder runs from a randomized read-only copy under
    .../AppTranslocation/<uuid>/d/, so sys.executable, and every sibling path
    derived from it (.env, runtime/, the sibling racecast binary), points into that
    throwaway mount instead of the folder where the producer keeps the .app
    (issue #22: Settings showed .env under /private/var/.../AppTranslocation/).
    Map the path back to its real on-disk location. Translocation only affects a
    frozen .app on macOS, so both guards short-circuit elsewhere; best-effort.
    Any failure returns `path` unchanged. Pure-by-injection for tests."""
    frozen = IS_FROZEN if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    if not frozen or not platform.startswith("darwin"):
        return path
    resolver = _sec_original_path if resolver is None else resolver
    try:
        return resolver(path) or path
    except Exception:
        return path


_REAL_EXE = None

def _real_executable():
    """sys.executable, mapped out of any macOS App-Translocation mount so sibling
    resolution finds the producer's real folder. Cached (stable per process)."""
    global _REAL_EXE
    if _REAL_EXE is None:
        _REAL_EXE = _untranslocate(sys.executable)
    return _REAL_EXE


def _runtime_base(frozen, executable, here):
    """Machine-local state dir. Frozen: next to the binary (document: keep the
    binary in its own folder). Repo (src/) -> <repo>/runtime ; package -> <pkg>/runtime."""
    if frozen:
        return os.path.join(_app_home(executable), "runtime")
    if os.path.basename(here) == "src":
        return os.path.join(os.path.dirname(here), "runtime")
    return os.path.join(here, "runtime")

def _runtime_base_dir():
    """The un-scoped machine runtime/ dir. The active-profile pointer and the
    shared cookie jar live here directly; per-league state lives under _runtime_dir()."""
    return _runtime_base(IS_FROZEN, _real_executable(), HERE)

def _profile_runtime(base_runtime, profile_name):
    """Profile-scoped runtime dir: <base>/<profile> when a profile is active,
    else the base (fresh machine / no profile yet)."""
    return os.path.join(base_runtime, profile_name) if profile_name else base_runtime

_analysis_profile = ContextVar("analysis_profile", default=None)
_telemetry_launch_profile = None


@contextmanager
def telemetry_profile_scope(name):
    """Bind only this request to a validated archive; never change process env/pointer."""
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    if not pa.valid_profile_name(name) or name not in pcfg.list_profiles(root):
        raise ValueError("Select an existing analysis profile")
    token = _analysis_profile.set(name)
    try:
        yield
    finally:
        _analysis_profile.reset(token)


def _active_profile_name():
    """The active profile name (tolerant): RACECAST_PROFILE env / the active
    pointer / the sole profile -- or None if none can be resolved, so commands
    that do not need a profile still work."""
    selected = _analysis_profile.get()
    if selected is not None:
        return selected
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    try:
        return pcfg.resolve_active_profile(
            pcfg.list_profiles(root),
            env_value=os.environ.get("RACECAST_PROFILE"),
            pointer=pcfg.read_active_pointer(_runtime_base_dir()))
    except pcfg.ProfileError:
        return None

def _runtime_dir():
    return _profile_runtime(_runtime_base_dir(), _active_profile_name())

def _ui_app_log_dir():
    """Control Center app.log lives machine-wide at runtime/logs (NOT per-profile):
    the UI's actions span profiles (install-tools, preflight, cookies, freeport…),
    and the active profile can change mid-session."""
    return os.path.join(_runtime_base_dir(), "logs")

def _ui_app_log_path():
    return os.path.join(_ui_app_log_dir(), "app.log")

def _profile_env_pairs(rc):
    """Every league env key with the ResolvedConfig's value ("" when unset)."""
    return (("RACECAST_SHEET_ID", rc.sheet_id),
             ("RACECAST_SHEET_PUSH_URL", rc.sheet_push_url),
             ("RACECAST_INTRO_URL", rc.intro_url),
             ("RACECAST_OUTRO_URL", rc.outro_url),
             ("RACECAST_TRAILER_URL", rc.trailer_url),
             ("RACECAST_DISCORD_WEBHOOK_URL", rc.discord_webhook_url),
             ("RACECAST_OBS_COLLECTION", rc.obs_collection),
             ("RACECAST_CONSOLE_SECRET", rc.console_secret),
             ("RACECAST_DISCORD_CLIENT_ID", rc.discord_client_id),
             ("RACECAST_DISCORD_CLIENT_SECRET", rc.discord_client_secret),
             ("RACECAST_DISCORD_VOICE_URL", rc.discord_voice_url),
             # The token and the publish key stay in profile.env; only the URL is shown.
             ("RACECAST_TIMING_HOST_URL", rc.timing_host_url),
             # the relay re-reads the timing host keys from here without a restart
             ("RACECAST_PROFILE_ENV_FILE",
              os.path.join(rc.profile_dir, "profile.env") if rc.profile_dir else ""),
             ("RACECAST_EVENT_TITLE", rc.event_title),
             ("RACECAST_GRAPHICS_TAKE", rc.graphics_take),
             ("RACECAST_TELEMETRY_RECORD", rc.telemetry_record),
             ("RACECAST_PROFILE_NAME", rc.name),
             ("RACECAST_LOGO", rc.logo_path),
             ("RACECAST_KIND", rc.kind),   # endurance|solo; relay's --solo default
             ("RACECAST_TEMPLATE", rc.template))  # solo starter template (commentary|pov)


def _profile_env_vars(rc):
    """The league values from a ResolvedConfig to push into the child env, as a
    dict of the non-empty ones. These are exactly what the relay / one-shots /
    probes read (RACECAST_SHEET_ID etc.)."""
    return {k: v for k, v in _profile_env_pairs(rc) if v}


# The league env keys, and the env var that lists which of them the profile layer
# injected. The list travels with the environment, so a `racecast relay start`
# child of the Control Center still knows an inherited value came from a profile
# (#768).
PROFILE_ENV_KEYS = tuple(k for k, _ in _profile_env_pairs(
    pcfg.ResolvedConfig(profile="", name="", sheet_id="")))
PROFILE_ENV_MARKER = "RACECAST_PROFILE_ENV_KEYS"


def _profile_owned_keys(environ):
    """The league keys an earlier profile apply injected into `environ`."""
    return {k for k in environ.get(PROFILE_ENV_MARKER, "").split(",") if k}


def _mark_profile_owned(key, environ=None):
    """Record `key` as injected by the profile layer."""
    environ = os.environ if environ is None else environ
    environ[PROFILE_ENV_MARKER] = ",".join(sorted(_profile_owned_keys(environ) | {key}))


def _apply_profile_env(rc, environ=None):
    """Make the league keys in `environ` reflect exactly this profile (#768). A key
    the profile sets is injected. A key it leaves empty is dropped when an earlier
    profile injected it, or reset to the machine .env value when there is one, so a
    long-running Control Center never hands the previous league's console secret,
    Discord webhook or sheet webhook to the next relay. A value the machine .env or
    the shell set, and no profile injected, stays."""
    environ = os.environ if environ is None else environ
    values = _profile_env_vars(rc)
    machine = rc.machine_env or {}
    for key in _profile_owned_keys(environ) - set(values):
        if machine.get(key):
            environ[key] = machine[key]
        else:
            environ.pop(key, None)
    environ.update(values)
    environ.update(simulation.env_overrides(environ))
    environ[PROFILE_ENV_MARKER] = ",".join(sorted(values))

def _apply_active_profile_env():
    """Resolve the active profile and make os.environ carry exactly its league
    values (_apply_profile_env: a value the previous profile injected and this one
    leaves empty is dropped), so every downstream consumer (relay daemon, one-shots,
    event probes) inherits them. Tolerant: no profile -> no-op. Returns the profile
    name or None."""
    name = _active_profile_name()
    if not name:
        return None
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    try:
        rc = pcfg.resolve_config(root, override=name,
                                 runtime_root=_runtime_base_dir())
    except pcfg.ProfileError:
        return None
    _apply_profile_env(rc)
    return name

def _env_base(frozen, executable, here):
    """Directory whose .env configures this run (mirrors _runtime_base):
    frozen -> next to the binary; repo (src/) -> repo root; package -> here."""
    if frozen:
        return _app_home(executable)
    if os.path.basename(here) == "src":
        return os.path.dirname(here)
    return here

def _env_file():
    return os.path.join(_env_base(IS_FROZEN, _real_executable(), HERE), ".env")

def parse_env_text(text):
    """Minimal .env parser (KEY=VALUE, '#' comments, optional quotes). Matches the
    semantics of the bounded load_dotenv() copies in the src/ scripts."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if key:
            out[key] = val.strip().strip("'\"")
    return out

def ensure_env_file(exe_dir, frozen=None):
    """First run of the frozen binary: the release archives ship .env.example
    next to the binary but never a real .env (an upgrade extract must not
    clobber filled-in secrets). Copy the template once so the operator only
    fills in values. Returns True iff .env was created."""
    frozen = IS_FROZEN if frozen is None else frozen
    if not frozen:
        return False
    env_path = os.path.join(exe_dir, ".env")
    example = os.path.join(exe_dir, ".env.example")
    if os.path.exists(env_path) or not os.path.exists(example):
        return False
    try:
        shutil.copyfile(example, env_path)
    except OSError as exc:
        print(f"warning: could not create .env next to the binary ({exc}). "
              "Copy .env.example to .env manually.", file=sys.stderr)
        return False
    print("created .env next to the binary. Fill in the required values "
          "(see the comments inside).", file=sys.stderr)
    return True


def _bundled_example_profile():
    """Path of the profiles/example/ league template bundled inside the frozen
    binary (build-binary.py --add-data). None when not frozen / not bundled."""
    if not IS_FROZEN:
        return None
    return os.path.join(getattr(sys, "_MEIPASS", ""), "profiles", "example")


def ensure_example_profile(exe_dir, frozen=None, bundled=None):
    """First run of the frozen binary: seed profiles/example/ next to the binary
    from the template bundled inside it, so `racecast profile new <name>` (which
    copies profiles/example/) works out of the box. The release archives ship only
    the binaries + .env.example, and `racecast update` swaps just the binary, so the
    template has to travel inside the binary and be unpacked here once. Never
    clobbers an existing profiles/example/. Returns True iff it was created."""
    frozen = IS_FROZEN if frozen is None else frozen
    if not frozen:
        return False
    src = _bundled_example_profile() if bundled is None else bundled
    target = os.path.join(exe_dir, "profiles", "example")
    if (os.path.exists(target) or not src
            or not os.path.isfile(os.path.join(src, "profile.env"))):
        return False
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copytree(src, target)
    except OSError as exc:
        print(f"warning: could not seed profiles/example next to the binary "
              f"({exc}). `racecast profile new` will not find a template.",
              file=sys.stderr)
        return False
    print("seeded profiles/example next to the binary (league template for "
          "`racecast profile new`).", file=sys.stderr)
    return True


def _bundled_fonts_zip():
    """Path of the fonts.zip carrying the curated overlay-font set: bundled inside
    the frozen binary (_MEIPASS/fonts.zip) or at the repo root in dev. None when
    absent (e.g. a dev who never ran tools/fetch-fonts.py)."""
    if IS_FROZEN:
        p = os.path.join(getattr(sys, "_MEIPASS", ""), "fonts.zip")
    else:
        p = os.path.join(os.path.dirname(HERE), "fonts.zip")
    return p if os.path.isfile(p) else None


def ensure_bundled_fonts():
    """Seed the machine-wide overlay font library (runtime/fonts/) from the bundled
    fonts.zip on start, so every install has the curated baseline set without a
    manual download. Stamp-gated + only-if-absent + zip-slip-safe (see
    fonts_bundle.extract_bundled); fully best-effort. Returns True iff anything was
    extracted."""
    zip_path = _bundled_fonts_zip()
    if not zip_path:
        return False
    try:
        res = fb.extract_bundled(zip_path, _machine_fonts_dir())
    except Exception as exc:
        print(f"warning: could not seed bundled fonts ({exc}).", file=sys.stderr)
        return False
    if res.get("extracted"):
        print(f"seeded {len(res['extracted'])} overlay font(s) into runtime/fonts/.",
              file=sys.stderr)
        return True
    return False


def _old_binaries(exe_dir):
    """The program files an update moved aside in `exe_dir`."""
    pattern = re.compile(r"racecast(-ui)?-old(-\d+)?\.exe", re.IGNORECASE)
    try:
        return [os.path.join(exe_dir, n) for n in os.listdir(exe_dir) if pattern.fullmatch(n)]
    except OSError:
        return []


def cleanup_old_binary(exe_dir, frozen=None, platform=None):
    """Best-effort removal of the racecast*-old*.exe leftovers that `racecast update` leaves
    behind on Windows (a running exe can only be renamed, not deleted, during the swap).
    Skipped while an update may still need them for its way back.
    Returns True iff at least one leftover existed and was removed."""
    frozen = IS_FROZEN if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    if not frozen or not platform.startswith("win") or os.environ.get(update_services.SWAPPING):
        return False
    removed = False
    for old in _old_binaries(exe_dir):
        try:
            os.remove(old)
            removed = True
        except OSError:
            pass  # still locked by a lingering process; retried on the next run
    return removed


def _force_utf8_io(streams=None):
    """Issue #24. Implementation lives in logsetup so every entrypoint can reach it; the
    name stays because _BOOTSTRAP_STEPS pins this sequence."""
    import logsetup            # scripts/ is on sys.path (see the insert near line 49)
    logsetup.harden_stdio(streams)


def _load_env_frozen():
    """Frozen binary: load <exe-dir>/.env into os.environ (existing env wins).
    The scripts' own load_dotenv() can't find it, their marker walk starts in
    the throwaway _MEIPASS dir, but they all let real env vars take precedence.
    A source run takes only RACECAST_PROFILE from its .env, so every reader of the active
    profile agrees with config.resolve_config, which reads that file itself."""
    if not IS_FROZEN:
        selected = _read_env_file().get("RACECAST_PROFILE")
        if selected:
            os.environ.setdefault("RACECAST_PROFILE", selected)
        return
    # _app_home (not dirname): a macOS .app nests the exe under Contents/MacOS/,
    # so .env lives next to the bundle, not inside it; _real_executable also maps
    # out of any App-Translocation mount. (#22)
    path = os.path.join(_app_home(_real_executable()), ".env")
    try:
        with open(path, encoding="utf-8") as fh:
            pairs = parse_env_text(fh.read())
    except OSError:
        return
    for key, val in pairs.items():
        os.environ.setdefault(key, val)

# Known system CA bundle locations (macOS ships /etc/ssl/cert.pem; the Linux
# paths cover Debian/Ubuntu and RHEL/Fedora).
CA_BUNDLES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt",
              "/etc/pki/tls/certs/ca-bundle.crt")


def pick_ca_bundle(cafile, capath, candidates, exists=os.path.exists):
    """The CA bundle SSL_CERT_FILE should point at, or None when the build's
    own OpenSSL default paths work (or no candidate exists). Pure for tests."""
    if (cafile and exists(cafile)) or (capath and exists(capath)):
        return None
    for path in candidates:
        if exists(path):
            return path
    return None


def _ensure_ssl_certs():
    """Frozen on macOS/Linux: the bundled OpenSSL looks for CA certs at the
    BUILD machine's compile-time paths, which usually don't exist on the
    producer's machine -> every in-process HTTPS call dies with
    CERTIFICATE_VERIFY_FAILED. Point SSL_CERT_FILE at the system bundle
    instead (Windows uses the OS cert store natively). Must run before any
    ssl context is created; children inherit the variable."""
    if not IS_FROZEN or sys.platform.startswith("win") or os.environ.get("SSL_CERT_FILE"):
        return
    import ssl
    paths = ssl.get_default_verify_paths()
    bundle = pick_ca_bundle(paths.openssl_cafile, paths.openssl_capath, CA_BUNDLES)
    if bundle:
        os.environ["SSL_CERT_FILE"] = bundle

# Where `racecast install-tools` (brew) drops yt-dlp/streamlink/ffmpeg/deno on macOS:
# Apple-silicon Homebrew, then Intel Homebrew. A Finder/Dock launch omits these
# from PATH. (#38)
TOOL_PATH_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")


def augment_path(current, candidates, exists=os.path.isdir):
    """The PATH `current` should become so the tool dirs in `candidates` are
    reachable: each candidate that exists on disk but is missing from PATH,
    prepended (candidate order preserved) ahead of the existing entries. Returns
    None when nothing needs adding (every existing candidate is already on PATH,
    or none exist) so the caller can leave os.environ untouched. Pure for tests."""
    have = current.split(os.pathsep) if current else []
    add = [d for d in candidates if exists(d) and d not in have]
    if not add:
        return None
    return os.pathsep.join(add + have)


def _ensure_tool_path():
    """Prepend the tool dirs `racecast install-tools` writes to but that aren't on
    this process's PATH, so preflight AND the spawned relay resolve them.

    Three sources:
    * The racecast-managed bin dir (runtime/bin). Where install-tools drops the
      direct-download tools (deno on Linux, the Ookla speedtest CLI on mac/Linux);
      it is NEVER on the user's shell PATH, so add it on every platform.
    * Frozen on macOS only: a binary launched from Finder/Dock inherits a truncated
      PATH (/usr/bin:/bin:/usr/sbin:/sbin) that omits Homebrew, so the brew-installed
      yt-dlp/streamlink/ffmpeg/deno look missing (issue #38). Prepend the Homebrew
      bin dirs too.
    * Windows only: the winget package dir of a tool whose WinGet\\Links alias an
      upgrade dropped, APPENDED (_append_winget_tool_dirs).

    All only ever add genuinely-missing dirs that exist on disk, so a terminal
    launch with a full PATH is left untouched. Binary-relative paths
    (settings/assets) never went through PATH, which is why those already work."""
    candidates = [os.path.join(_runtime_base_dir(), "bin")]  # == speedtest.managed_bin_dir
    if IS_FROZEN and sys.platform == "darwin":
        candidates += list(TOOL_PATH_DIRS)
    new = augment_path(os.environ.get("PATH", ""), candidates)
    if new:
        os.environ["PATH"] = new
    if sys.platform.startswith("win"):
        _append_winget_tool_dirs()


def _append_winget_tool_dirs():
    """Windows: a winget/UniGetUI upgrade of a portable tool (yt-dlp, deno, ffmpeg)
    can drop its WinGet\\Links alias, so the tool vanishes from PATH while its exe
    stays in the package dir and the relay refuses to start. APPEND the package dir
    of every tool PATH no longer resolves: appended, so a working PATH entry always
    wins; a no-op when every tool resolves."""
    import install_tools as it
    missing = [t for t in it.TOOLS if not shutil.which(t)]
    if not missing:
        return
    local = os.environ.get("LOCALAPPDATA", "")
    packages = os.path.join(local, "Microsoft", "WinGet", "Packages") if local else ""
    have = os.environ.get("PATH", "")
    add = [d for d in it.winget_tool_dirs(missing, packages)
           if d not in have.split(os.pathsep)]
    if add:
        os.environ["PATH"] = os.pathsep.join(([have] if have else []) + add)


def _script_invocation(rel, args, frozen, base=None):
    """How to run a src/ script: subprocess in repo/package mode; in-process when
    frozen (the .py files ship as bundled data, there is no python3 to exec)."""
    if frozen:
        base = base if base is not None else _src_base(True, getattr(sys, "_MEIPASS", ""), HERE)
        return ("inprocess", os.path.join(base, *rel.split("/")), list(args))
    script = os.path.join(HERE, *rel.split("/"))
    if simulation.active():
        return ("subprocess", simulation.guarded_argv(sys.executable, script, list(args)), None)
    return ("subprocess", [sys.executable, script] + list(args), None)

def _run_module(path, args, **kwargs):
    """Load a bundled script by file path and run its main(**kwargs) with patched argv.
    Returns an exit code (SystemExit from argparse/sys.exit is translated; an int
    return value from main() is honored, e.g. preflight returns 1 on failure)."""
    import importlib.util
    name = os.path.splitext(os.path.basename(path))[0].replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    old_argv = sys.argv
    sys.argv = [os.path.basename(path)] + list(args)
    try:
        spec.loader.exec_module(mod)
        fn = getattr(mod, "main", None)
        if fn is None:
            print(f"racecast: {os.path.basename(path)} has no main()", file=sys.stderr)
            return 1
        result = fn(**kwargs)
        return result if isinstance(result, int) else 0
    except SystemExit as e:
        if e.code is None:
            return 0
        if isinstance(e.code, int):
            return e.code
        print(e.code, file=sys.stderr)  # mirror Python: sys.exit(str) -> stderr + 1
        return 1
    finally:
        sys.argv = old_argv

def _run_script(rel, args, **kwargs):
    """Run a bundled script; `kwargs` reach its main() in the frozen binary only."""
    kind, target, extra = _script_invocation(rel, args, IS_FROZEN)
    if kind == "subprocess":
        return subprocess.call(target)
    return _run_module(target, extra, **kwargs)

def _relay_daemon_argv(rest, frozen):
    """Detached relay child: frozen -> the binary re-invokes itself in foreground
    mode (relay_run adds the runtime args there); otherwise python3 runs the
    script directly with this profile's runtime + the shared cookie jar."""
    if frozen:
        return [sys.executable, "relay", "run"] + list(rest)
    return [sys.executable, _relay_script()] + _relay_runtime_args() + list(rest)

def _setup_import_name(kind=None):
    """Filename of the localized OBS import for `kind` (default: RACECAST_KIND env).
    Solo profiles get GT_Racing_Solo.import.json; endurance/unknown get
    GT_Racing_Endurance.import.json."""
    if kind is None:
        kind = pcfg.normalize_kind(os.environ.get("RACECAST_KIND", ""))
    return "GT_Racing_Solo.import.json" if kind == "solo" else "GT_Racing_Endurance.import.json"

def _oneshot_extra(command, rest, runtime_dir, base_dir, overlay_css=None, kind=None,
                   profile_graphics=None):
    """Extra argv for a one-shot. The asset writers (graphics/media/setup) get a
    profile-scoped --out (+ setup's --media/--graphics) so their output lands
    under runtime/<profile>/ in every run mode -- those are baked into the OBS
    collection as absolute paths. The machine-level one-shots that take
    --runtime-dir (preflight, cookies) get the un-scoped BASE runtime, so the
    shared cookie jar stays at runtime/yt-cookies.txt. The user's own --out wins.
    overlay_css: when given and the file exists, injected as --overlay-css for
    setup (so the OBS collection bakes the active POV-box geometry). kind: the
    active profile kind (endurance|solo) picks setup's default --out basename --
    defaults to RACECAST_KIND from the environment (the CLI applies the active
    profile's env, incl. RACECAST_KIND, before dispatching a one-shot -- the same
    source setup-assets itself reads), so callers rarely need to pass it explicitly."""
    if kind is None:
        kind = pcfg.normalize_kind(os.environ.get("RACECAST_KIND", ""))
    extra = []
    if command in RUNTIME_DIR_ONESHOTS:
        extra += ["--runtime-dir", base_dir]
    if "--out" not in rest:
        setup_name = _setup_import_name(kind)
        out = {"graphics": os.path.join(runtime_dir, "graphics"),
               "media": os.path.join(runtime_dir, "media"),
               "brands": os.path.join(runtime_dir, "brands"),
               "setup": os.path.join(runtime_dir, setup_name)}.get(command)
        if out:
            extra += ["--out", out]
    # `racecast media` downloads Intro/Outro from YouTube -> it needs the shared
    # cookie jar (bot-check parity with the relay). get-media's own here-relative
    # fallback points into the PyInstaller bundle on a frozen binary and 403s, so
    # hand it the REAL top-level jar (same one the relay gets via _cookies_path).
    # Injected only when a jar exists and the user didn't pass their own.
    if command == "media" and "--cookies" not in rest:
        for name in ("yt-cookies.txt", "cookies.txt"):
            ck = os.path.join(base_dir, name)
            if os.path.isfile(ck):
                extra += ["--cookies", ck]
                break
    if command == "setup":
        for flag, sub in (("--media", "media"), ("--graphics", "graphics")):
            if flag not in rest:
                extra += [flag, os.path.join(runtime_dir, sub)]
    if (command == "setup" and overlay_css and "--overlay-css" not in rest
            and os.path.isfile(overlay_css)):
        extra += ["--overlay-css", overlay_css]
    if (command == "setup" and profile_graphics and "--profile-graphics" not in rest
            and os.path.isdir(profile_graphics)):
        extra += ["--profile-graphics", profile_graphics]
    return extra

def _relay_script():
    return os.path.join(HERE, "relay", "racecast-feeds.py")

def _relay_pid_path():
    # Singleton: the relay binds the shared control port 8088 plus the feed ports,
    # so only one can run per machine. Its PID therefore lives at the un-scoped
    # runtime/ top level, not under runtime/<profile>/, so stop/status/restart find
    # the one running relay whatever profile is active. A per-profile PID let a
    # `profile use` orphan it on 8088. (#273)
    return os.path.join(_runtime_base_dir(), "relay.pid")

def _relay_profile_path():
    """Records which profile the running relay was started under (top-level, next
    to relay.pid). Lets `relay logs`/`status` resolve the relay's OWN per-profile
    logs dir even after `profile use` changed the active profile (#273)."""
    return os.path.join(_runtime_base_dir(), "relay.profile")

def _running_relay_profile():
    """The profile slug the running relay was started under: the relay's own record, else
    its stamp, or "" when neither exists."""
    owner = _relay_owner()
    if owner is not None:
        return _owner_profile(owner)
    try:
        with open(_relay_profile_path(), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""

def _relay_owner():
    """The relay that recorded itself as holding this install's control port, or None."""
    return relay_process.owner(_relay_process_dir(), _relay_port())


def _relay_process_dir():
    return _runtime_base_dir()


def _relay_pid():
    """The PID of this install's relay: relay.pid, unless the relay holding the control
    port recorded itself and relay.pid is missing or names another process."""
    pid = sv.read_pid(_relay_pid_path())
    owner = _relay_owner()
    return pid if owner is None or pid in owner.pids else owner.tracked


def _owner_profile(owner):
    """The profile slug the recorded relay runs under."""
    if os.path.normcase(owner.runtime) == os.path.normcase(os.path.abspath(_runtime_dir())):
        return _active_profile_name() or ""
    return os.path.basename(owner.runtime)


def _adopt_relay(owner):
    """Track a relay that runs without its PID file: relay.pid, stamps and start marker.
    relay.pid keeps the relay's own start time, which the uptime is read from."""
    path = _relay_pid_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(str(owner.tracked))
    if owner.since:
        os.utime(path, (owner.since, owner.since))
    _write_relay_profile_stamp(_owner_profile(owner), owner.mode)
    _record_relay_start(owner.tracked)


_relay_lock_held = threading.local()


@contextlib.contextmanager
def _relay_start_held(lock):
    """The body runs as the holder of `lock`, which is released afterwards."""
    if lock.unsupported:
        print(f"relay: no start lock here ({lock.unsupported}). Do not start two relays at once.")
    _relay_lock_held.on = True
    try:
        yield
    finally:
        _relay_lock_held.on = False
        lock.release()


@contextlib.contextmanager
def _relay_start_lock(busy):
    """Hold the install's relay start lock, or exit with `busy` when another process has it.
    Nested use in one thread is a no-op."""
    if getattr(_relay_lock_held, "on", False):
        yield
        return
    lock = relay_process.StartLock(_relay_process_dir())
    if not lock.acquire():
        sys.exit(f"racecast: {busy}")
    with _relay_start_held(lock):
        yield


def _abort_relay_start():
    """Stop the relay another start is still bringing up; that start then gives up."""
    pid = _relay_pid()
    if not sv.pid_alive(pid) or _relay_http_ok() or not _relay_is_target(pid):
        return False
    return sv.stop_pid(pid, _relay_pid_path(), timeout=3, is_target=_relay_is_target)


@contextlib.contextmanager
def _relay_start_turn(rest):
    """Hold the start lock for a start, waiting for another one. With --stint the relay
    that one is still bringing up is stopped, so it comes up at that stint. A start that
    waited and then finds no relay gives up: the first one failed or was stopped."""
    if getattr(_relay_lock_held, "on", False):
        yield
        return
    stint = _stint_args(rest)
    lock = relay_process.StartLock(_relay_process_dir())
    waited = not lock.acquire()
    if waited:
        print("relay: another relay start or restart is running. "
              + (f"Taking it over at stint {stint[1]}…" if stint else "Waiting for it…"))
        end = time.monotonic() + RELAY_LOCK_WAIT_S
        while not lock.acquire(1.0):
            if stint:
                _abort_relay_start()
            if time.monotonic() >= end:
                sys.exit("racecast: another relay start is still running. Check: racecast relay "
                         "status. Abort it with: racecast relay stop")
    with _relay_start_held(lock):
        if waited and not stint and relay_start_plan(**_relay_start_signals())[0] == "start":
            sys.exit("racecast: the relay start this one waited for was stopped or failed. "
                     "Nothing was started. Check: racecast relay logs")
        yield


def _running_relay_dir():
    """The runtime dir of the profile the relay is RUNNING under (from the
    relay.profile stamp), or the active profile's dir when no stamp exists. The
    relay daemon writes its logs under this dir, so logs/status must read from
    the same place even after the active profile switched (#273)."""
    slug = _running_relay_profile()
    return _profile_runtime(_runtime_base_dir(), slug) if slug else _runtime_dir()

def _relay_mode_path():
    return os.path.join(_runtime_base_dir(), "relay.mode")

def _relay_run_mode():
    """The mode a relay started now runs in: "simulation" or "live"."""
    return "simulation" if simulation.active() else "live"

def _running_relay_run_mode():
    """The running relay's mode from its own record or its stamp, "" for neither."""
    owner = _relay_owner()
    if owner is not None:
        return owner.mode
    try:
        with open(_relay_mode_path(), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""

def _write_relay_profile_stamp(profile=None, mode=None):
    """Stamp the active profile and the mode as the relay's, just before spawn (or the
    given ones for an adopted relay); the previous relay's start marker goes."""
    try:
        os.remove(_relay_start_path())
    except OSError:
        pass  # no marker from an earlier relay
    path = _relay_profile_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write((_active_profile_name() or "") if profile is None else profile)
    with open(_relay_mode_path(), "w", encoding="utf-8") as fh:
        fh.write(mode or _relay_run_mode())

def _relay_start_path():
    """The relay process's start marker (simulation.process_started), next to relay.pid,
    so a recycled PID is not taken for the relay."""
    return os.path.join(_runtime_base_dir(), "relay.started")


def _record_relay_start(pid):
    marker = simulation.process_started(pid)
    if marker:
        path = _relay_start_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(marker)


def _recorded_relay_start():
    try:
        with open(_relay_start_path(), encoding="utf-8") as fh:
            return fh.read().strip() or None
    except (OSError, ValueError):   # unreadable or not UTF-8: no marker
        return None


def _relay_identity(pid):
    """"relay", "other" or "unknown" for the PID file's process (services.relay_identity)."""
    owner = _relay_owner()
    if owner is not None and pid in owner.pids:
        return "relay"
    return sv.relay_identity(pid, _recorded_relay_start())


def _relay_is_target(pid):
    """Whether `relay stop` may signal `pid`: only a process proven to be the relay."""
    return _relay_identity(pid) == "relay"


def _clear_relay_profile_stamp():
    if _relay_owner() is None:
        with contextlib.suppress(OSError):
            os.remove(relay_process.record_path(_relay_process_dir(), _relay_port()))
    for path in (_relay_profile_path(), _relay_mode_path(), _relay_start_path()):
        try:
            os.remove(path)
        except OSError:
            pass  # no stamp to clear, already gone

def _refuse_live_relay_in_simulation():
    """A simulated stop never touches a relay that runs outside simulation mode."""
    if simulation.active() and _running_relay_run_mode() != "simulation":
        sys.exit("racecast: the running relay is a live relay, not a simulation one. "
                 "Stop it without --simulation.")

def _event_title_path():
    """The active profile's persisted event-title file (#207). The relay's
    EventTitleStore loads this on startup, so writing it before a takeover bring-up
    makes the new relay adopt producer A's on-air title."""
    return os.path.join(_runtime_dir(), "event.json")

def _part_index(rest):
    """Extract + validate a --part flag ("--part 2" / "--part=2"), mirroring
    _stint_args. Default 1. Exits on an invalid value (fail fast before the
    detached relay is spawned)."""
    for i, tok in enumerate(rest):
        val = None
        if tok == "--part" and i + 1 < len(rest):
            val = rest[i + 1]
        elif tok.startswith("--part="):
            val = tok.split("=", 1)[1]
        if val is not None:
            if not val.isdigit() or int(val) < 1:
                sys.exit("--part must be a 1-based Part number (got {!r}).".format(val))
            return int(val)
    return 1


def _part_path():
    """The active profile's persisted broadcast-Part pointer. The relay's
    PartStore loads this on construction, so writing it before bring-up sets the
    Part the relay comes up on."""
    return os.path.join(_runtime_dir(), "part.json")


def _has_part_flag(rest):
    return any(tok == "--part" or tok.startswith("--part=") for tok in rest)


def _write_part_reset(index, mode="race"):
    """Reset the broadcast-Part pointer to Part `index`, not-live. `event start`
    is the one reliable reset point (every event begins with it; a clean
    last-Part-stop / event stop can't be detected). A fresh relay adopts this on
    construction; writing while a relay already runs is inert (PartStore loads
    once at start): so a mid-event re-run does not disturb the live pointer. A
    continued event writes the saved index back (`_resume_point`). Best-effort."""
    path = _part_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"index": int(index), "live": False, "mode": mode, "event_mode": mode}, fh)
    except OSError as exc:
        print("note: could not reset part.json ({}). Continuing.".format(exc))


def _write_part_mode(mode):
    """Record a fresh event's mode in part.json beside a running relay's live pointer,
    which stays as it is; `event stop` reads `event_mode`, which the relay keeps. Best-effort."""
    path = _part_path()
    doc = _read_on_air(path)
    doc["mode"] = doc["event_mode"] = mode
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    except OSError as exc:
        print("note: could not record the event mode in part.json ({}). Continuing.".format(exc))


def _relay_log_path():
    return os.path.join(_running_relay_dir(), "logs", "relay.console.log")

def _relay_boot_log_path():
    """Where start_detached captures the daemon's raw stdout/stderr (crashes/tracebacks
    BEFORE logging is configured). MUST differ from _relay_log_path(): the relay's own
    TimedRotatingFileHandler owns relay.console.log, and a second writer on the same
    file would corrupt rotation (the inherited fd would keep writing to the renamed
    inode at midnight). Mirrors the static-streams feed_<port>.boot.log split."""
    return os.path.join(_running_relay_dir(), "logs", "relay.boot.log")

def _tailscale_snapshot_path():
    # Appended on relay start (and on `tailscale status`); grouped with the
    # running relay's logs so the aggregate log view stays coherent after a
    # profile switch. Falls back to the active profile when no relay runs (#273).
    return os.path.join(_running_relay_dir(), "logs", "tailscale.snapshot.log")

def _append_tailscale_snapshot():
    """Best-effort: append a timestamped `tailscale status` block to the snapshot log."""
    if simulation.active():   # the host's tailnet is not part of a simulation
        return
    try:
        import tailscale as _ts
        # tailscale_backend() probes `status --json`; if that hangs it times out and
        # returns binary=None, so the second `status` call below never runs (no
        # compounding block). When the binary IS found the daemon is responsive, so
        # the second call returns promptly.
        binary, _state, _ip = _ts.tailscale_backend()
        if binary is None:
            text = "tailscale binary not found"   # module present, CLI binary absent
        else:
            out = subprocess.run([binary, "status"], capture_output=True, text=True,
                                 errors="replace", timeout=5,
                                 env=sv.external_tool_env(),
                                 **sv.no_window_kwargs())
            text = (out.stdout or out.stderr or "").strip() or "no output"
        ts_str = time.strftime("%Y-%m-%d %H:%M:%S")
        path = _tailscale_snapshot_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # append-only and small per entry, so no rotation is needed (prune_old_logs is
        # mtime-based and won't touch it while the relay is in regular use).
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(_ts.status_snapshot_text(text, ts_str))
    except Exception:  # noqa: BLE001
        pass


def _relay_feed_logs():
    """The relay's per-feed logs (feed_A/B/POV.log) under the RUNNING relay's
    profile logs dir (#273, follows the relay, not the active profile)."""
    d = os.path.join(_running_relay_dir(), "logs")
    return sorted(glob.glob(os.path.join(d, "feed_*.log")))

def _relay_files():
    files = ([_relay_log_path()] + _relay_feed_logs()
             + [os.path.join(_running_relay_dir(), "logs", "event-stop.log")])
    return [f for f in files if os.path.exists(f)]

def _app_files():
    p = _ui_app_log_path()
    return [p] if os.path.exists(p) else []

def _streams_files():
    d = os.path.join(_streams_static_dir(), "logs")
    return sorted(glob.glob(os.path.join(d, "feed_*.log")))

def _obs_files():
    import logsetup
    if simulation.active():   # the host's OBS is not the simulated one
        return []
    d = logsetup.obs_log_dir(sys.platform)
    newest = logsetup.newest_log(d)
    return [newest] if newest else []

def _companion_files():
    if simulation.active():   # Companion is skipped in simulation
        return []
    p = _companion_log_path()
    return [p] if p else []

def _tailscale_files():
    p = _tailscale_snapshot_path()
    return [p] if os.path.exists(p) else []

def _read_dated(dirpath, files, date):
    """Concatenate the rotated archives for `date` across a racecast source's files,
    each line source-prefixed. Empty string if none / bad date (guarded by
    resolve_archive)."""
    import logsetup
    chunks = []
    for f in files:
        arch = logsetup.resolve_archive(dirpath, os.path.basename(f), date)
        if arch:
            with open(arch, encoding="utf-8", errors="replace") as fh:
                label = os.path.basename(f).split(".log")[0]
                chunks += [f"[{label}] {ln.rstrip(chr(10))}" for ln in fh]
    return "\n".join(chunks)

def _read_named(dirpath, token):
    """Read one external log file by basename, guarded to dirpath. None if invalid."""
    if not token or "/" in token or "\\" in token or os.sep in token or ".." in token:
        return None
    root = os.path.realpath(dirpath)
    full = os.path.realpath(os.path.join(dirpath, token))
    try:
        if os.path.commonpath([root, full]) != root or not os.path.isfile(full):
            return None
    except ValueError:
        return None
    with open(full, encoding="utf-8", errors="replace") as fh:
        return fh.read()

def _log_sources():
    """Registry: source name -> {files, dir, archives, read}. Archives are opaque
    TOKENS: racecast sources use rotation dates (YYYY-MM-DD); external apps
    (obs/companion) use the older filenames in their dir (they do not follow our
    rotation naming). `read(token)` resolves a token to text per source. The UI and
    CLI both consume this registry."""
    relay_dir = os.path.join(_running_relay_dir(), "logs")   # follows the relay (#273)
    streams_dir = os.path.join(_streams_static_dir(), "logs")
    app_dir = _ui_app_log_dir()                              # machine-wide Control Center log
    import logsetup
    def rc_src(files_fn, dirpath):
        return {"files": files_fn, "dir": dirpath,
                "archives": (lambda: logsetup.archive_dates(
                    dirpath, [os.path.basename(f) for f in files_fn()])),
                "read": (lambda tok: _read_dated(dirpath, files_fn(), tok))}
    def ext_src(files_fn, dirpath):
        def archives():
            cur = set(os.path.basename(f) for f in files_fn())   # exclude the live/newest
            return [os.path.basename(f) for f in logsetup.list_logs(dirpath)
                    if os.path.basename(f) not in cur]
        return {"files": files_fn, "dir": dirpath, "archives": archives,
                "read": (lambda tok: _read_named(dirpath, tok))}
    reg = {
        "relay": rc_src(_relay_files, relay_dir),
        "streams": rc_src(_streams_files, streams_dir),
        "tailscale": rc_src(_tailscale_files, relay_dir),
        "obs": ext_src(_obs_files, logsetup.obs_log_dir(sys.platform)),
        "companion": ext_src(_companion_files,
                             os.path.dirname(_companion_log_path() or "") or "."),
        "app": rc_src(_app_files, app_dir),
    }
    def _agg_files():
        out = []
        for n in ("relay", "streams", "obs", "companion", "tailscale"):
            out += reg[n]["files"]()
        return out
    reg["aggregate"] = {"files": _agg_files, "dir": relay_dir,
                        "archives": (lambda: []),       # aggregate is live-only
                        "read": (lambda _tok: "")}
    return reg

def _cookies_path():
    """The YouTube cookie jar -- SHARED across leagues, at the un-scoped runtime/
    root. Canonical name is yt-cookies.txt; a legacy cookies.txt is migrated once."""
    base = _runtime_base_dir()
    new = os.path.join(base, "yt-cookies.txt")
    legacy = os.path.join(base, "cookies.txt")
    if not os.path.isfile(new) and os.path.isfile(legacy):
        try:
            os.replace(legacy, new)
        except OSError:
            return legacy   # migration failed -> keep using legacy this run
    return new

def _active_overlay_dir():
    """profiles/<active>/overlay for the active profile, or None when no profile
    resolves. (Does not check existence, callers decide.)"""
    active = _active_profile_name()
    if not active:
        return None
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    return os.path.join(pcfg.profiles_dir(root), active, "overlay")

def _active_profile_graphics_dir():
    """profiles/<active>/graphics for the active profile, or None when no profile
    resolves. Committed per-profile graphics (e.g. a demo Overlay.png) that
    setup-assets seeds into the runtime graphics dir as a fallback. (Does not
    check existence, callers decide.)"""
    active = _active_profile_name()
    if not active:
        return None
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    return os.path.join(pcfg.profiles_dir(root), active, "graphics")

def _overlay_relay_args(overlay_dir):
    """Keep the profile path even before its first Save creates the directory."""
    if overlay_dir:
        return ["--overlay-dir", overlay_dir]
    return []

def _relay_runtime_args():
    """Runtime args every relay invocation gets: its profile-scoped runtime dir
    plus the shared cookie jar (see _cookies_path), and the active profile's
    overlay path, including before its first Save. Placed before the caller's rest so an
    explicit flag in rest still wins."""
    return (["--runtime-dir", _runtime_dir(), "--runtime-base", _runtime_base_dir(),
             "--cookies", _cookies_path()]
            + _overlay_relay_args(_active_overlay_dir()))


def _feed_ports():
    """The relay's feed ports (Feed A, Feed B, POV): RACECAST_SIM_FEED_PORTS in simulation,
    which the relay reads itself when it starts."""
    return simulation.feed_ports(default=pt.FEED_PORTS)


RELAY_PORT = 8088


def _relay_port():
    """The relay control port this command talks to: RACECAST_SIM_RELAY_PORT in
    simulation, so a simulated CLI or Control Center never reaches a live relay."""
    return simulation.relay_port(default=RELAY_PORT)

OVERLAY_BUILDER_PAGES = ("hud", "intermission", "splitscreen", "drivers")
STANDBY_SCENE = "Standby"   # canonical scene name in src/obs/GT_Racing_Endurance.json

# The relay-served pages OBS renders as browser sources (panel is tablet-only).
OBS_PAGE_PATHS = ("/hud", "/hud/override.css",
                  "/splitscreen", "/splitscreen/override.css",
                  "/splitscreen/hud", "/splitscreen/hud/override.css",
                  "/intermission", "/intermission/override.css",
                  "/drivers", "/drivers/override.css",
                  "/live-timing")
# Pages a relay started before an update may not serve yet; the others still refresh.
NEWER_OBS_PAGE_PATHS = ("/live-timing",)


def _fetch_relay_page(path):
    return http_util.get_bytes(f"http://127.0.0.1:{_relay_port()}{path}", timeout=3)


def relay_serves_pages(fetch=None, paths=OBS_PAGE_PATHS, failed=None, newer=NEWER_OBS_PAGE_PATHS):
    """True when the relay answers every OBS page outside `newer` (False: relay down,
    --no-hud); each path it did not answer, up to the first outside `newer`, is
    appended to `failed`."""
    fetch = fetch or _fetch_relay_page
    for path in paths:
        try:
            fetch(path)
        except Exception:
            if failed is not None:
                failed.append(path)
            if path not in newer:
                return False
    return True


def wait_for(probe, wait, clock=time.monotonic, sleep=time.sleep):
    """Poll probe() until truthy or `wait` seconds elapsed; checks at least
    once, so wait=0 means 'probe now, no retries'."""
    deadline = clock() + wait
    while True:
        if probe():
            return True
        if clock() >= deadline:
            return False
        sleep(0.5)


SERVICES = ("relay", "companion", "streams")
SERVICE_VERBS = ("start", "stop", "restart", "status", "logs")
# Per-service verbs beyond the common set (relay foreground + browser-open shortcuts).
EXTRA_VERBS = {
    "relay": ("run", "open-panel", "open-hud", "open-status"),
    "companion": ("open-buttons", "open-admin", "enable-control"),
}
# Internal verbs: routed but never advertised (frozen feed children use run-feed).
HIDDEN_VERBS = {"streams": ("run-feed",)}
ONESHOTS = ("preflight", "speedtest", "cookies", "graphics", "media", "brands", "setup", "install-tools", "install-apps", "obs-browser", "update")
EVENT_VERBS = ("status", "start", "stop", "takeover", "track", "invite", "telemetry", "timing", "public-desk", "race", "league",
               "result", "review", "flags")
TAILSCALE_VERBS = ("up", "down", "status", "logs")
OBS_VERBS = ("refresh", "collection", "logs", "stream-target", "benchmark")
SHEET_VERBS = ("url", "open")           # active league's Google Sheet (from SHEET_ID)
TELEMETRY_VERBS = ("ui", "replay", "import", "record", "list", "export", "delete", "index", "shifts", "shift-update", "analyze", "setups")   # GT7 telemetry recordings
RADIO_VERBS = ("smoke", "provision")
GT7DATA_VERBS = ("update", "status")      # GT7 reference data
TIMING_HOST_VERBS = ("deploy", "status")   # the league's public timing host (#1161)
SIMULCAST_VERBS = ("status", "stop", "title")       # solo YouTube + Twitch simulcast daemon
APP_VERBS = ("launch", "quit")          # GUI app control for the Control Center
APP_CONTROLLED = ("obs", "discord", "tailscale")   # GUI apps racecast can launch + quit

USAGE = __doc__
HELP_FLAGS = ("-h", "--help")


def usage_for(topic):
    """The USAGE lines for one command (services also get the shared `<svc>` lines),
    or the full USAGE when there is no topic or the command has no lines of its own."""
    if not topic:
        return USAGE
    heads = [f"racecast {topic}"] + (["racecast <svc>"] if topic in SERVICES else [])
    lines = [ln for ln in USAGE.splitlines()
             if any(ln.strip() == h or ln.strip().startswith(h + " ") for h in heads)]
    if not lines:
        return USAGE
    return "\n".join(lines) + "\n\nFull reference: racecast --help"


def route(argv):
    """Resolve argv into an action dict WITHOUT executing. Raises ValueError on bad
    usage. This is the unit-test seam; main() executes the result."""
    if not argv or argv[0] in ("-h", "--help"):
        return {"kind": "help"}
    if argv[0] == "help":
        return {"kind": "help", "topic": argv[1]} if len(argv) > 1 else {"kind": "help"}
    if argv[0] in ("--version", "-V"):
        return {"kind": "version"}
    cmd, rest = argv[0], argv[1:]
    # A help flag must never run the command. Oneshots are the exception: they
    # forward their args to a script whose own argparse prints the fuller help.
    if cmd not in ONESHOTS and any(a in HELP_FLAGS for a in rest):
        return {"kind": "help", "topic": cmd}
    if cmd == "status" and not rest:
        return {"kind": "aggregate"}
    if cmd in SERVICES:
        verb = rest[0] if rest else None
        valid = SERVICE_VERBS + EXTRA_VERBS.get(cmd, ())
        if verb not in valid + HIDDEN_VERBS.get(cmd, ()):
            raise ValueError(f"usage: racecast {cmd} {{{'|'.join(valid)}}}")
        return {"kind": "service", "command": cmd, "verb": verb, "rest": rest[1:]}
    if cmd == "event":
        verb = rest[0] if rest else None
        if verb not in EVENT_VERBS:
            raise ValueError(f"usage: racecast event {{{'|'.join(EVENT_VERBS)}}}")
        return {"kind": "service", "command": "event", "verb": verb, "rest": rest[1:]}
    if cmd == "tailscale":
        verb = rest[0] if rest else None
        if verb not in TAILSCALE_VERBS:
            raise ValueError(f"usage: racecast tailscale {{{'|'.join(TAILSCALE_VERBS)}}}")
        return {"kind": "service", "command": "tailscale", "verb": verb, "rest": rest[1:]}
    if cmd == "obs":
        verb = rest[0] if rest else None
        if verb not in OBS_VERBS:
            raise ValueError(f"usage: racecast obs {{{'|'.join(OBS_VERBS)}}}")
        return {"kind": "service", "command": "obs", "verb": verb, "rest": rest[1:]}
    if cmd == "sheet":
        verb = rest[0] if rest else None
        if verb not in SHEET_VERBS:
            raise ValueError(f"usage: racecast sheet {{{'|'.join(SHEET_VERBS)}}}")
        return {"kind": "service", "command": "sheet", "verb": verb, "rest": rest[1:]}
    if cmd == "telemetry":
        verb = rest[0] if rest else None
        if verb not in TELEMETRY_VERBS:
            raise ValueError(f"usage: racecast telemetry {{{'|'.join(TELEMETRY_VERBS)}}}")
        return {"kind": "service", "command": "telemetry", "verb": verb, "rest": rest[1:]}
    if cmd == "radio":
        verb = rest[0] if rest else None
        if verb not in RADIO_VERBS:
            raise ValueError(f"usage: racecast radio {{{'|'.join(RADIO_VERBS)}}}")
        return {"kind": "service", "command": "radio", "verb": verb, "rest": rest[1:]}
    if cmd == "gt7-data":
        verb = rest[0] if rest else None
        if verb not in GT7DATA_VERBS:
            raise ValueError(f"usage: racecast gt7-data {{{'|'.join(GT7DATA_VERBS)}}}")
        return {"kind": "service", "command": "gt7-data", "verb": verb, "rest": rest[1:]}
    if cmd == "simulcast":
        verb = rest[0] if rest else None
        if verb not in SIMULCAST_VERBS + ("run",):
            raise ValueError(f"usage: racecast simulcast {{{'|'.join(SIMULCAST_VERBS)}}}")
        return {"kind": "service", "command": "simulcast", "verb": verb, "rest": rest[1:]}
    if cmd == "timing-host":
        verb = rest[0] if rest else None
        if verb not in TIMING_HOST_VERBS:
            raise ValueError(f"usage: racecast timing-host {{{'|'.join(TIMING_HOST_VERBS)}}}")
        return {"kind": "service", "command": "timing-host", "verb": verb, "rest": rest[1:]}
    if cmd == "app":
        verb = rest[0] if rest else None
        if verb not in APP_VERBS:
            raise ValueError(f"usage: racecast app {{{'|'.join(APP_VERBS)}}} {{obs|discord}}")
        return {"kind": "service", "command": "app", "verb": verb, "rest": rest[1:]}
    if cmd == "ui":
        return {"kind": "ui", "rest": rest}
    if cmd == "freeport":
        return {"kind": "freeport", "rest": rest}
    if cmd == "fonts":
        if rest[:1] != ["restore"]:
            raise ValueError("usage: racecast fonts restore [--force]")
        return {"kind": "fonts", "rest": rest}
    if cmd == "device-scan":
        return {"kind": "device-scan", "rest": rest}
    if cmd == "gt7-discover":
        return {"kind": "gt7-discover", "rest": rest}
    if cmd == "init":
        return {"kind": "init", "rest": rest}
    if cmd == "profile":
        return {"kind": "profile", "rest": rest}
    if cmd == "chat":
        return {"kind": "chat", "rest": rest}
    if cmd == "discord":
        return {"kind": "discord", "rest": rest}
    if cmd == "health":
        return {"kind": "health", "rest": rest}
    if cmd == "report":
        return {"kind": "report", "rest": rest}
    if cmd == "console":
        if not rest or rest[0] not in CONSOLE_VERBS:
            raise ValueError(f"usage: racecast console {{{'|'.join(CONSOLE_VERBS)}}}")
        return {"kind": "console", "rest": rest}
    if cmd == "funnel":
        return {"kind": "funnel", "rest": rest}
    if cmd == "links":
        return {"kind": "links", "rest": rest}
    if cmd == "smoketest":
        return {"kind": "smoketest", "rest": rest}
    if cmd == "backup":
        return {"kind": "backup", "rest": rest}
    if cmd in ONESHOTS:
        return {"kind": "oneshot", "command": cmd, "rest": rest}
    if cmd == "export":
        if rest[:1] != ["companion"]:
            raise ValueError("usage: racecast export companion [--out PATH]")
        return {"kind": "export", "target": "companion", "rest": rest[1:]}
    raise ValueError(f"unknown command: {cmd}")


def profile_switch_block_reason(relay_alive, streams_alive, force):
    """Which RUNNING services would be left serving the OLD league after a
    `profile use` switch (they bind the shared control/feed ports). Returns the
    list of running service names, or [] when nothing blocks (or --force). The
    relay survives the switch, its PID is the singleton (#273), but it keeps
    serving the previous profile, which is rarely what the operator intends, so
    refuse unless --force."""
    if force:
        return []
    running = []
    if relay_alive:
        running.append("relay")
    if streams_alive:
        running.append("static streams")
    return running


def profile_cmd(rest):
    """`racecast profile list|show|use|new|export|import` -- manage league profiles. Resolves the
    project root + runtime dir the same way the rest of the CLI does, so it
    sees profiles/ and runtime/active-profile consistently with config.py."""
    try:
        opts = pa.parse_profile_args(rest)
    except ValueError as e:
        sys.exit(f"racecast: {e}")
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    runtime_root = _runtime_base_dir()   # the active-profile pointer is un-scoped
    active = pcfg.read_active_pointer(runtime_root)
    verb = opts["verb"]
    if verb == "list":
        print(pa.format_profile_list(pcfg.list_profiles(root), active))
        return None
    if verb == "new":
        try:
            target = pa.create_profile(root, opts["name"], opts["source"],
                                       kind=opts["kind"], template=opts["template"])
        except ValueError as e:
            sys.exit(f"racecast: {e}")
        slug = os.path.basename(target)        # typed name -> directory slug
        env_path = os.path.join(target, pcfg.PROFILE_ENV_NAME)
        if opts["kind"] == "solo":
            print(f"created solo profile '{slug}' "
                  f"(template: {opts['template']}) at {target}")
            print(f"  edit {env_path} (fill in SHEET_ID), then: racecast profile use {slug}")
        else:
            print(f"created profile '{slug}' at {target}")
            print(f"  edit {env_path} (fill in SHEET_ID), then: "
                  f"racecast profile use {slug}")
        return None
    if verb == "export":
        res = profile_export_data(opts["name"],
                                  include_assets=not opts["no_assets"],
                                  dest=opts["out"] or os.getcwd())
        if not res.get("ok"):
            sys.exit(f"racecast: {res['error']}")
        print(f"exported profile '{opts['name']}' -> {res['path']}")
        return None
    if verb == "import":
        res = profile_import_data(opts["file"], force=opts["force"])
        if not res.get("ok"):
            sys.exit(f"racecast: {res['error']}")
        print(f"imported profile '{res['name']}' ({res['display']})")
        print(f"  switch to it: racecast profile use {res['name']}")
        return None
    if verb == "use":
        blocking = profile_switch_block_reason(
            _relay_is_alive(), _streams_is_alive(), opts["force"])
        if blocking:
            svc = " and ".join(blocking)
            sys.exit(
                f"racecast: a running {svc} would be left serving the current "
                f"profile after the switch.\n"
                f"  stop it first (racecast relay stop / racecast streams stop), "
                f"or re-run: racecast profile use {opts['name']} --force")
        try:
            pa.set_active_profile(root, runtime_root, opts["name"])
        except ValueError as e:
            sys.exit(f"racecast: {e}")
        print(f"active profile: {opts['name']}")
        return None
    # verb == "show"
    try:
        rcfg = pcfg.resolve_config(root, override=opts["name"],
                                   runtime_root=runtime_root)
    except pcfg.ProfileError as e:
        sys.exit(f"racecast: {e}")
    print(pa.format_profile_show(rcfg, active))
    return None


CHAT_VERBS = ("clear", "pull", "import", "export")


def _chat_path():
    return os.path.join(_runtime_dir(), "chat.json")


def _chat_reload_if_running():
    """Best-effort: tell a running local relay to re-read chat.json. A relay
    that is down is fine. It loads the file on next start."""
    try:
        _fetch_relay_page("/chat/reload")
        return True
    except Exception:
        return False


def _health_db_path():
    return os.path.join(_runtime_dir(), "health-history.db")


HEALTH_VERBS = ("export", "import", "pull")


def health_cmd(rest):
    """`racecast health export|import|pull`: move health history across events/machines."""
    verb = rest[0] if rest else None
    if verb not in HEALTH_VERBS:
        sys.exit(f"usage: racecast health {{{'|'.join(HEALTH_VERBS)}}}")
    args = rest[1:]
    db = _health_db_path()

    if verb == "export":
        out, frm = "health-export.jsonl", 0
        if "--out" in args:
            i = args.index("--out")
            if i + 1 >= len(args):
                sys.exit("usage: racecast health export [--from TS] [--out PATH]")
            out = args[i + 1]
        if "--from" in args:
            i = args.index("--from")
            try:
                frm = float(args[i + 1])
            except (IndexError, ValueError):
                sys.exit("racecast: --from requires a numeric epoch value")
        conn = hsmod.open_db(db)
        hsmod.migrate(conn)
        lines = hsmod.export_jsonl(conn, frm)
        conn.close()
        with open(out, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + ("\n" if lines else ""))
        print(f"Exported {len(lines)} samples -> {out}")
        return None

    if verb == "import":
        if not args:
            sys.exit("usage: racecast health import <file.jsonl>")
        try:
            with open(args[0], encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except OSError as e:
            sys.exit(f"racecast: could not read {args[0]}: {e}")
        conn = hsmod.open_db(db)
        hsmod.migrate(conn)
        n = hsmod.import_jsonl(conn, lines)
        conn.close()
        print(f"Imported {n} new samples into {db}")
        return None

    if verb == "pull":
        if not args:
            sys.exit("usage: racecast health pull <tailscale-ip> [--port N] [--from TS]")
        host = args[0]
        port = _remote_relay_port(host, args[1:])
        frm = 0
        if "--from" in args[1:]:
            i = args.index("--from", 1)
            try:
                frm = float(args[i + 1])
            except (IndexError, ValueError):
                sys.exit("racecast: --from requires a numeric epoch value")
        url = f"http://{host}:{port}/health/raw?from={frm}"
        try:
            with http_util.open_url(url, timeout=5) as resp:
                if resp.status != 200:
                    sys.exit(f"racecast: pull failed. HTTP {resp.status} from {host}")
                body = resp.read().decode("utf-8")
        except Exception as e:
            sys.exit(f"racecast: pull failed. {type(e).__name__}: {e} (local history unchanged)")
        conn = hsmod.open_db(db)
        hsmod.migrate(conn)
        n = hsmod.import_jsonl(conn, body.splitlines())
        conn.close()
        print(f"Pulled {n} new samples from {host}.")
        return None


def _discord_voice_client():
    """Build a DiscordVoiceClient from the active profile's env, or exit with a hint."""
    import discord_rpc
    cid = os.environ.get("RACECAST_DISCORD_CLIENT_ID", "")
    sec = os.environ.get("RACECAST_DISCORD_CLIENT_SECRET", "")
    if not cid or not sec:
        sys.exit("racecast: this league has no DISCORD_CLIENT_ID/SECRET in profile.env")
    cache = os.path.join(_runtime_dir(), "discord-rpc-token.json")
    return discord_rpc.DiscordVoiceClient(cid, sec, cache)


def _discord_voice_target():
    """(guild, channel) from the Sheet `Discord Voice` override then the env fallback."""
    import discord_rpc
    sheet_val = ""
    sid = os.environ.get("RACECAST_SHEET_ID", "")
    if sid:
        url = simulation.sheet_csv_url(sid, discord_rpc.CONFIG_TAB)
        try:
            sheet_val = discord_rpc.discord_voice_from_csv(
                http_util.get_bytes(url, timeout=8).decode("utf-8"))
        except Exception:  # noqa: BLE001  Sheet unreachable -> fall back to env
            sheet_val = ""
    return discord_rpc.resolve_voice_target(
        sheet_val, os.environ.get("RACECAST_DISCORD_VOICE_URL", ""))


DISCORD_VERBS = ("join", "leave", "status")


def discord_cmd(rest):
    """`racecast discord join|leave|status`: drive the desktop client's voice channel."""
    verb = rest[0] if rest else "status"
    if verb not in DISCORD_VERBS:
        sys.exit("usage: racecast discord {%s}" % "|".join(DISCORD_VERBS))
    if verb == "status":
        # Read-only: never build the client (so it works without CLIENT_ID/SECRET).
        target = _discord_voice_target()
        print("discord voice target: " + ("#".join(target) if target else "none configured"))
        if not (os.environ.get("RACECAST_DISCORD_CLIENT_ID") and
                os.environ.get("RACECAST_DISCORD_CLIENT_SECRET")):
            print("discord app: no DISCORD_CLIENT_ID/SECRET in this league's profile.env")
        return 0
    if simulation.active():
        print(simulation.skipped(f"discord {verb}"))
        return 0
    client = _discord_voice_client()
    if verb == "leave":
        ok, note = client.leave()
        print("discord: " + note)
        return 0 if ok else 1
    target = _discord_voice_target()
    if not target:
        sys.exit("racecast: no voice channel configured (Sheet `Discord Voice` or DISCORD_VOICE_URL)")
    ok, note = client.join(*target)
    print("discord: " + note)
    return 0 if ok else 1


def _discord_autojoin_enabled(env):
    """Auto-join is default-on; RACECAST_DISCORD_AUTOJOIN=0 disables it."""
    return env.get("RACECAST_DISCORD_AUTOJOIN", "1") != "0"


def _discord_autojoin():
    """Best-effort voice join during event start, never fatal, secrets stay quiet."""
    if simulation.active():
        print(simulation.skipped("discord voice auto-join"))
        return
    if not _discord_autojoin_enabled(os.environ):
        return
    if not (os.environ.get("RACECAST_DISCORD_CLIENT_ID") and
            os.environ.get("RACECAST_DISCORD_CLIENT_SECRET")):
        return
    try:
        target = _discord_voice_target()
        if not target:
            return
        client = _discord_voice_client()
        # allow_consent=False: auto-join uses only a cached/refreshable token and
        # never opens the interactive consent popup, so an unattended box can't hang.
        ok, note = client.join(*target, allow_consent=False)
        print("discord: " + note if ok
              else "discord: voice auto-join skipped. " + note)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001  auto-join must never break event start
        print("discord: voice auto-join skipped ({})".format(type(exc).__name__))


def _discord_autoleave_enabled(env):
    """Auto-leave is default-on; RACECAST_DISCORD_AUTOLEAVE=0 disables it."""
    return env.get("RACECAST_DISCORD_AUTOLEAVE", "1") != "0"


def _discord_autoleave():
    """Best-effort voice leave during event stop. The counterpart to the event-start
    auto-join. Never fatal. Unlike join it needs no channel target (leave just sends
    SELECT_VOICE_CHANNEL with a null channel)."""
    if simulation.active():
        print(simulation.skipped("discord voice auto-leave"))
        return
    if not _discord_autoleave_enabled(os.environ):
        return
    if not (os.environ.get("RACECAST_DISCORD_CLIENT_ID") and
            os.environ.get("RACECAST_DISCORD_CLIENT_SECRET")):
        return
    try:
        client = _discord_voice_client()
        # allow_consent=False: leave uses only a cached/refreshable token and never
        # opens the interactive consent popup, so an unattended stop can't hang.
        ok, note = client.leave(allow_consent=False)
        print("discord: " + note if ok
              else "discord: voice auto-leave skipped. " + note)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001  auto-leave must never break event stop
        print("discord: voice auto-leave skipped ({})".format(type(exc).__name__))


REPORT_VERBS = ("generate", "send")


def _reports_dir():
    return os.path.join(_runtime_dir(), "reports")


def _report_event_title():
    """Active profile's event title from runtime/<profile>/event.json ('' if absent)."""
    try:
        with open(os.path.join(_runtime_dir(), "event.json"), encoding="utf-8") as fh:
            return (json.load(fh).get("title") or "").strip()
    except (OSError, ValueError):
        return ""


def _report_host():
    """This producer machine's hostname, surfaced in the report so it is clear which
    box produced it. Best-effort. '' when the OS can't answer."""
    import socket
    try:
        return (socket.gethostname() or "").strip()
    except OSError:
        return ""


def _session_start_path():
    """The active profile's event-session-start marker (CLI-owned, gitignored)."""
    return os.path.join(_runtime_dir(), "session.json")


def _write_session_start(now=None):
    """Record when THIS event began, so the post-event report window starts at this
    event. Without it, a quick event restart within report_build.SESSION_GAP_S merges
    the previous event's health samples into this report's window (the window START
    never resets). Overwritten on every `event start`. Best-effort. A write failure
    just falls back to the sample-contiguity heuristic."""
    try:
        os.makedirs(_runtime_dir(), exist_ok=True)
        with open(_session_start_path(), "w", encoding="utf-8") as fh:
            json.dump({"start": time.time() if now is None else now}, fh)
    except OSError as exc:
        print("note: could not write session.json ({}). Continuing.".format(exc))


def _write_session_stop(now=None):
    """Record when the event stopped, so a race review made later ends its laps there."""
    try:
        with open(_session_start_path(), encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict):
            return
        doc["stop"] = time.time() if now is None else now
        with open(_session_start_path(), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    except (OSError, ValueError):
        pass  # no event start on record, so no stop either


def _write_session_joined(runtime, now=None):
    """Record when this machine began hosting an event it did not start (a takeover):
    the race review of an event without a recording begins there."""
    path = os.path.join(runtime, "session.json")
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        doc = {}
    doc = doc if isinstance(doc, dict) else {}
    doc["joined"] = time.time() if now is None else now
    try:
        os.makedirs(runtime, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    except OSError:
        pass  # the review then falls back to the event start on record


def _reset_telemetry_record():
    """Drop the live recording switch so a new broadcast starts from TELEMETRY_RECORD."""
    try:
        os.remove(os.path.join(_runtime_dir(), "telemetry-record.json"))
    except OSError:
        pass  # no live toggle recorded yet


def _telemetry_record_wanted(rc):
    """The active profile's TELEMETRY_RECORD default as a bool, per the same rules
    the relay applies to RACECAST_TELEMETRY_RECORD. False when no profile resolves."""
    import gt7_recording as gr
    return gr.record_default(
        {"RACECAST_TELEMETRY_RECORD": rc.telemetry_record if rc else ""})


def _sync_live_telemetry_record():
    """Push the profile default into a running relay, which does not re-read the deleted
    state file. Best-effort; gate it on _relay_already_running_for_active_profile()."""
    try:
        want = _telemetry_record_wanted(_active_config())
        _relay_record_call("start" if want else "stop")
    except Exception:  # noqa: BLE001  best-effort, event start must proceed either way
        pass


def _relay_already_running_for_active_profile():
    """True exactly when relay_start would no-op with action "running"."""
    return relay_start_plan(**_relay_start_signals())[0] == "running"


def _relay_running_after_boot(stint=False):
    """_relay_already_running_for_active_profile, after waiting for our own relay that
    still reads the Google Sheet. With `stint` it does not wait: relay start restarts
    a starting relay at that stint. Exits when the relay is still starting after the wait."""
    signals = _relay_start_signals()
    action = relay_start_plan(**signals)[0]
    if action != "starting" or stint:
        return action == "running"
    pid = signals["pidfile_pid"]
    print(f"relay is starting (pid {pid}) and still reading the Google Sheet. Waiting…")
    if not _wait_relay_boot(pid) and sv.pid_alive(pid):
        sys.exit(f"racecast: {_boot_wait_failed(pid)}")
    return _relay_already_running_for_active_profile()


def _is_continuation_start(rest):
    """True when this `event start` continues an in-progress broadcast rather than
    beginning a fresh one: any --stint/--part flag marks a mid-event bring-up (a local
    recovery restart or a stint-corrected takeover). A continuation must NOT reset the
    report session window: only a fresh `event start` (and never a takeover) does."""
    for tok in rest:
        if tok in ("--stint", "--part") or tok.startswith(("--stint=", "--part=")):
            return True
    return False


# A plain `event start` continues an unstopped event when its invite or the event
# relay's last-alive stamp is younger than the first, and the invite younger than the second.
EVENT_CONTINUE_MAX_AGE_S = 12 * 3600
EVENT_MAX_AGE_S = 36 * 3600


def _event_continues(created, last_alive, now):
    """Whether an unstopped event's invite (`created`) or its relay's last-alive stamp
    lies less than EVENT_CONTINUE_MAX_AGE_S before `now`, with the invite less than
    EVENT_MAX_AGE_S old. Pure."""
    def _stamp(t):
        return isinstance(t, (int, float)) and not isinstance(t, bool) and t <= now
    if not _stamp(created) or now - created >= EVENT_MAX_AGE_S:
        return False
    newest = max([created] + ([last_alive] if _stamp(last_alive) else []))
    return now - newest < EVENT_CONTINUE_MAX_AGE_S


def _unstopped_event_continues():
    """True when `event stop` has not ended this profile's event and it is recent."""
    import driver_invite
    invite = driver_invite.current(_driver_invite_path())
    if invite is None:
        return False
    alive = _read_on_air(_on_air_record_path()).get("alive")
    return _event_continues(invite.get("created"), alive, time.time())


def _on_air_record_path():
    """The race stint on air and the last-alive stamp an event relay writes."""
    return os.path.join(_runtime_dir(), "on-air.json")


def _read_on_air(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _read_positive(path, key):
    try:
        with open(path, encoding="utf-8") as fh:
            value = json.load(fh).get(key)
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else None


def _resume_point(mode):
    """(stint, part) a continued event in `mode` resumes, each None when unknown: the
    last recorded race stint (race only) and the Part pointer saved in the same mode."""
    stint = _read_positive(_on_air_record_path(), "stint") if mode == "race" else None
    part = (_read_positive(_part_path(), "index")
            if _read_on_air(_part_path()).get("mode") == mode else None)
    return stint, part


def _clear_on_air_record():
    try:
        os.remove(_on_air_record_path())
    except OSError:
        pass  # nothing recorded


def _read_session_start():
    """The current event's start ts (float) from session.json, or None."""
    try:
        with open(_session_start_path(), encoding="utf-8") as fh:
            v = json.load(fh).get("start")
        return float(v) if v is not None else None
    except (OSError, ValueError, TypeError):
        return None


# A source that logged during THIS session has an mtime >= the session start; the
# grace absorbs a line written just before `event start` and small clock skew, while
# still excluding a source that has not run in hours/days.
REPORT_LOG_FRESHNESS_GRACE_S = 300


def _report_log_is_fresh(mtime, since, grace_s=REPORT_LOG_FRESHNESS_GRACE_S):
    """Whether a bundled log file (mtime) belongs to the report session: True when
    `since` is None (no window -> keep everything, back-compat) or mtime is within
    `since - grace`. Excludes a stale leftover from a source that did not run this
    session: e.g. a weeks-old runtime/static/logs/feed_*.log from a one-off `racecast
    streams` test, which otherwise rode along in every unrelated event's report bundle
    (#519). Pure: unit-tested."""
    if since is None:
        return True
    return mtime >= since - grace_s


def _report_log_files(since=None):
    """Current (non-archive) log files to bundle with the report, as (source, path)
    pairs across ALL Control Center log sources (relay, streams, obs, companion,
    tailscale, app). The same live set the Control Center's "All (live)" view shows.
    When `since` (the report window start) is given, a file whose mtime predates the
    session (by more than the grace) is dropped, so a stale leftover from a source that
    did not run this session can't ride along (#519). Best-effort: [] when the registry
    can't be built, a single source that raises is skipped rather than aborting the
    rest, and an unstattable file is kept (never silently dropped). The source name lets
    the caller lay the files out under logs/<source>/ so relay and streams (both
    feed_*.log) don't collide. Archives (rotated older files) are left out."""
    try:
        reg = _log_sources()
    except Exception:  # noqa: BLE001  bundling logs must never break the report send
        return []
    pairs = []
    for source in ("relay", "streams", "obs", "companion", "tailscale", "app"):
        entry = reg.get(source)
        if not entry:
            continue
        try:
            for fp in entry["files"]():
                if not (fp and os.path.isfile(fp)):
                    continue
                if since is not None:
                    try:
                        if not _report_log_is_fresh(os.path.getmtime(fp), since):
                            continue
                    except OSError:
                        pass  # can't stat -> keep it (conservative, matches old behavior)
                pairs.append((source, fp))
        except Exception:  # noqa: BLE001  one flaky source must not drop the others
            continue
    return pairs


def _relay_schedule_mode():
    """The live relay's schedule mode ('race'/'qualifying') from /status, or None
    when the relay is unreachable. Best-effort. The report title marker degrades
    gracefully. Reuses the loopback JSON helper (no bare urllib)."""
    try:
        data = _relay_fetch_json(f"http://127.0.0.1:{_relay_port()}/status")
        mode = data.get("mode")
        return mode if mode in ("race", "qualifying") else None
    except Exception:  # noqa: BLE001  best-effort
        return None


def qualifying_mode_mismatch_note(requested_qualifying, actual_mode):
    """Warning when `event start --qualifying` was requested but the live relay came up in
    a different mode (actual_mode read from /status), usually a missing Qualifying tab.
    On 2026-07-10 this silently left the relay in race mode, so the Parts control pushed
    the wrong stream key and the stream went nowhere. Pure → unit-tested. None when the
    mode is consistent, was not requested, or the relay is unreachable (actual_mode None)."""
    if requested_qualifying and actual_mode is not None and actual_mode != "qualifying":
        return (f"event start --qualifying was requested but the relay came up in "
                f"{actual_mode.upper()} mode. The Qualifying tab may be missing/unreadable. "
                f"The Parts control will select the wrong stream key. Fix the Sheet's "
                f"Qualifying tab, then re-run event start --qualifying.")
    return None


def _switch_relay_mode(mode):
    return _relay_fetch_json(f"http://127.0.0.1:{_relay_port()}/mode/{mode}")


def _obs_stream_active():
    """OBS's stream state read now: True, False, or None when OBS does not answer."""
    import obs_ws
    reachable, stats, _note = obs_ws.get_health_stats()
    return stats.get("stream_active") if reachable else None


def _program_busy(status, read_stream=None):
    """Why the running relay's program may be on air: "" only when its /status reports
    OBS reachable and not streaming and OBS read now agrees. Unknown counts as on air.
    A live Part is a stream, so the Part record only explains a refusal."""
    obs = status.get("obs") if isinstance(status.get("obs"), dict) else {}
    stream = obs.get("stream_active") if obs.get("reachable") is True else None
    if stream is True:
        why = "OBS is streaming"
    elif stream is not False:
        why = "the relay could not read whether OBS is streaming"
    else:
        now = (read_stream or _obs_stream_active)()
        if now is False:
            return ""
        why = "OBS is streaming" if now is True else "OBS did not answer whether it is streaming"
    return why + (" (the Part record says live)" if status.get("part_live") is True else "")


def _align_running_relay_mode(requested, read_status=None, switch=None, read_stream=None):
    """Switch an already running relay to the mode Start event asked for, as the Director
    Panel's toggle does, but only while nothing is on air: the switch re-points both feeds
    to stint 1. Returns what happened for the operator, or None when the relay is already
    in that mode or cannot be read."""
    status = (read_status or _relay_status_probe)()
    actual = status.get("mode") if isinstance(status, dict) else None
    if actual not in ("race", "qualifying") or actual == requested:
        return None
    busy = _program_busy(status, read_stream)
    if busy:
        return (f"WARNING: relay: still in {actual} mode, not switched to {requested} because "
                f"{busy}. Switching re-points both feeds to stint 1. Switch it between sessions "
                f"in the Director Panel (Schedule: switch -> {requested.upper()}).")
    try:
        res = (switch or _switch_relay_mode)(requested)
    except Exception as exc:  # noqa: BLE001  reported to the operator
        return f"relay: still in {actual} mode, the switch to {requested} failed ({exc})."
    if isinstance(res, dict) and res.get("error"):
        return f"relay: still in {actual} mode, the switch to {requested} failed: {res['error']}"
    stale = (" The Part record says live, OBS is not streaming."
             if status.get("part_live") is True else "")
    return f"relay: was running in {actual} mode, switched to {requested} mode.{stale}"


def _qualifying_title(base):
    """Append ' — Qualifying' to a report/event title when the live relay is in
    qualifying mode; an empty base becomes just 'Qualifying'. Unchanged otherwise."""
    if _relay_schedule_mode() == "qualifying":
        return f"{base} — Qualifying" if base else "Qualifying"
    return base


def _report_name_map():
    """{stint_index (1-based): commentator name} from the LOCAL relay's /schedule/data
    (which runs the canonical schedule parser). Only the `name` field is used. The
    `url` is ignored (redaction). Empty dict when the relay is unreachable."""
    try:
        data = _relay_fetch_json(f"http://127.0.0.1:{_relay_port()}/schedule/data")
        return {r["row"]: (r.get("name") or "").strip()
                for r in (data.get("rows") or [])
                if isinstance(r.get("row"), int) and (r.get("name") or "").strip()}
    except Exception:  # noqa: BLE001  best-effort; names degrade gracefully
        return {}


def _report_backlog_thresholds():
    """The relay's fan-out reserve and backlog threshold from the machine .env, so the
    report counts "behind live" exactly as the relay's yellow reason did (#586)."""
    env = {k: _machine_env_value(k) for k in ("RACECAST_FEED_PREBUFFER_S",
                                              "RACECAST_FEED_BACKLOG_WARN_S")}
    return {"prebuffer_s": hsmod.feed_prebuffer_s(env),
            "backlog_warn_s": hsmod.feed_backlog_warn_s(env)}


def _recordings_in_window(rows, frm, to):
    """The list_recordings rows whose span [started, started + duration_s] overlaps [frm, to]."""
    import datetime
    out = []
    for r in rows:
        try:
            start = datetime.datetime.fromisoformat(r["started"]).timestamp()
            duration = float(r.get("duration_s") or 0.0)
        except (KeyError, TypeError, ValueError):
            continue
        if start <= to and start + duration >= frm:
            out.append(r)
    return out


def _report_telemetry(frm, to):
    """The report's telemetry block from the active profile's GT7 recordings in the
    window, including the one the relay is still writing. Solo POV only; None when
    nothing overlaps or the data is unreadable."""
    if not _profile_has_telemetry():
        return None
    try:
        import driver_radio_recording
        import gt7_recording
        import report_telemetry as rtel
        rows = _recordings_in_window(gt7_recording.list_recordings(_telemetry_rec_dir()),
                                     frm, to)
        if not rows:
            return None
        dbs = _telemetry_dbs()
        indexes = []
        for r in rows:
            try:
                idx = _telemetry_full_index(r["path"], dbs)
            except Exception as exc:  # noqa: BLE001  one broken recording must not drop the others
                print(f"note: telemetry recording {r['name']} skipped "
                      f"({_telemetry_reason(exc, r['name'])}).")
                continue
            indexes.append(dict(_telemetry_with_shifts(_telemetry_with_context(idx, r["path"]), r['path']), partial=r["partial"],
                                radio=driver_radio_recording.messages(driver_radio_recording.read_journal(r["path"]))))
        return rtel.telemetry_block(indexes, (frm, to))
    except Exception as exc:  # noqa: BLE001  telemetry must never fail the report
        print(f"note: telemetry section skipped ({_telemetry_reason(exc)}).")
        return None


def _report_tyre_sets():
    """[{entry, text, open}] of the race's tyre sets, None when there are none or they cannot be read."""
    try:
        import driver_race
        import tyre_sets
        with open(os.path.join(_runtime_dir(), driver_race.ACTIONS), encoding="utf-8") as fh:
            doc = json.load(fh)
        ledger = tyre_sets.Ledger(doc.get("tyre_sets") if isinstance(doc, dict) else None)
    except (OSError, ValueError):
        return None
    return [{"entry": e, "text": s["text"], "open": len(s["pending"])}
            for e, s in sorted(ledger.summaries().items())] or None


def _build_report_file(frm=None, to=None, gap=None, out=None):
    """Core generator. Returns {'path','html','summary'}. Raises ValueError when the
    selected window has no samples."""
    auto_start, auto_end = frm is None, to is None
    session_floor = _read_session_start() if auto_start or auto_end else None
    gap = rbuild.SESSION_GAP_S if gap is None else gap
    conn = hsmod.open_db(_health_db_path())
    hsmod.migrate(conn)
    try:
        if frm is None or to is None:
            all_ts = [r["ts"] for r in
                      conn.execute("SELECT ts FROM samples ORDER BY ts ASC").fetchall()]
            # Floor the window at THIS event's start so a quick restart within
            # SESSION_GAP_S no longer merges the previous event's samples.
            s, e = rbuild.select_session(all_ts, gap, floor=session_floor)
            frm = s if frm is None else frm
            to = e if to is None else to
        if frm is None or to is None:
            raise ValueError("no health data for that window")
        sampled, sample_end = (frm, to), to
        # A known part/stream stop can follow the final periodic sample. Do not
        # absorb a later start, even if its first health sample has not arrived.
        event_from = max(frm-hsmod.GAP_S, session_floor if session_floor is not None else frm-hsmod.GAP_S) if auto_start else frm
        events = hsmod.query_events(conn, event_from, to + gap if auto_end else to)
        have_parts = any(event.get('type') == 'part_start' and event['ts'] <= sample_end for event in events)
        next_start = min((event['ts'] for event in events
                          if event['ts'] > sample_end and (event.get('type') == 'part_start'
                              or not have_parts and event.get('type') == 'obs_stream_start')),
                         default=None)
        if next_start is not None:
            events = [event for event in events if event['ts'] < next_start]
        live_start, live_end = rbuild.session_window(events, (frm, to))
        if auto_start:
            frm = live_start
        if auto_end:
            to = live_end
        samples = hsmod.query_range(conn, frm, to)
        if not samples and auto_start and auto_end:   # on air for less than one sample interval
            frm, to = min(frm, sampled[0]), max(to, sampled[1])
            samples = hsmod.query_range(conn, frm, to)
        events = [event for event in events if frm <= event['ts'] <= to]
    finally:
        conn.close()
    if not samples:
        raise ValueError("no health data for that window")
    bucketed = rbuild.bucket_samples(samples)
    title = _qualifying_title(_report_event_title())
    report = rbuild.build_report(bucketed, events, _report_name_map(), title,
                                 (frm, to), time.time(), host=_report_host(),
                                 telemetry=_report_telemetry(frm, to),
                                 solo=_profile_is_solo(), tyre_sets=_report_tyre_sets(),
                                 **_report_backlog_thresholds())
    html = rbuild.render_html(report)
    os.makedirs(_reports_dir(), exist_ok=True)
    date_str = time.strftime("%Y-%m-%d", time.localtime(frm))
    path = out or os.path.join(_reports_dir(), rbuild.report_filename(title, date_str))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(html)
    return {"path": path, "html": html, "summary": rbuild.render_summary_text(report),
            "report": report, "window": (frm, to)}


def _latest_report():
    try:
        files = [os.path.join(_reports_dir(), f) for f in os.listdir(_reports_dir())
                 if f.endswith(".html")]
    except OSError:
        return None
    return max(files, key=os.path.getmtime) if files else None


def _send_report_core(path, report=None, window=None):
    """Post the report to the league Discord as a GT-Racecast embed with the HTML.
    Plus the session's relay logs, clipped to the report window. Zipped as a
    download-only attachment. Raises on any failure."""
    if not path:
        raise ValueError("no report found: run `racecast report` first")
    with open(path, "rb") as fh:
        content = fh.read()
    webhook, league = _active_discord_webhook()
    if not webhook:
        raise ValueError("No DISCORD_WEBHOOK_URL configured for this league")
    title = _qualifying_title(_report_event_title() or league or "Event")
    fields_kv = rbuild.report_discord_fields(report) if report else []
    host = (report.get("header", {}) if report else {}).get("host") or _report_host()
    payload = notify.report_discord_payload(
        title, fields_kv, host=host,
        description=rbuild.report_finding_text(report) if report else "")
    frm, to = window if window else (None, None)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(os.path.basename(path), content)
        for source, fp in _report_log_files(since=frm):
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as lf:
                    # logs/<source>/<basename>: relay and streams both use feed_*.log,
                    # so the source subdir keeps them from colliding in the archive.
                    zf.writestr(f"logs/{source}/{os.path.basename(fp)}",
                                rbuild.slice_log_by_window(lf.read(), frm, to))
            except OSError:
                pass  # a log that vanished/rotated mid-send is not fatal
    zip_name = os.path.splitext(os.path.basename(path))[0] + ".zip"
    fields = {"payload_json": json.dumps(payload)}
    files = [("files[0]", zip_name, buf.getvalue(), "application/zip")]
    http_util.post_multipart(webhook, fields=fields, files=files, timeout=15)


def report_read_data(name):
    """A report the report-generate job wrote, by its file name in the reports dir. The
    Control Center generates through that job, so no request builds a lap index."""
    try:
        names = [f for f in os.listdir(_reports_dir()) if f.endswith(".html")]
    except OSError:
        names = []
    if not name or name not in names:
        return {"ok": False, "error": f"no report named {name!r}"}
    path = os.path.join(_reports_dir(), name)
    try:
        with open(path, encoding="utf-8") as fh:
            return {"ok": True, "path": path, "html": fh.read()}
    except OSError as exc:
        return {"ok": False, "error": f"could not read the report: {_telemetry_reason(exc)}"}


def report_latest_data():
    """The newest report in the reports dir, which is the one `event stop` wrote unless a
    later one was generated: {ok, path, html}, or {ok: false, none: true} without one."""
    latest = _latest_report()
    if latest is None:
        return {"ok": False, "none": True, "error": "no report yet"}
    return report_read_data(os.path.basename(latest))


def report_send_data(path=None):
    """Send a generated report (the Control Center's Send). Only an .html file in the
    reports dir: the request body must not pick any local file for the league webhook."""
    if path is not None:
        reports = os.path.realpath(_reports_dir())
        real = os.path.realpath(path)
        if os.path.dirname(real) != reports or not real.endswith(".html") or not os.path.isfile(real):
            return {"ok": False, "error": "only a generated report from the reports folder can be sent"}
    try:
        _send_report_core(path or _latest_report())
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001  surface the message to the UI
        return {"ok": False, "error": str(exc)}


def _report_parse_args(args):
    frm = to = out = None
    gap = None

    def _num(flag):
        i = args.index(flag)
        try:
            return args[i + 1]
        except IndexError:
            sys.exit(f"racecast: {flag} requires a value")

    if "--from" in args:
        try:
            frm = float(_num("--from"))
        except ValueError:
            sys.exit("racecast: --from requires a numeric epoch value")
    if "--to" in args:
        try:
            to = float(_num("--to"))
        except ValueError:
            sys.exit("racecast: --to requires a numeric epoch value")
    if "--session-gap" in args:
        try:
            gap = float(_num("--session-gap"))
        except ValueError:
            sys.exit("racecast: --session-gap requires a numeric seconds value")
    if "--out" in args:
        out = _num("--out")
    return frm, to, gap, out


def report_cmd(rest):
    """`racecast report [generate] [--from TS --to TS --session-gap S --out PATH]`
    | `racecast report send [FILE]` — generate/send the post-event report."""
    verb = rest[0] if rest and rest[0] in REPORT_VERBS else "generate"
    args = rest[1:] if (rest and rest[0] in REPORT_VERBS) else rest

    if verb == "send":
        path = args[0] if args and not args[0].startswith("--") else _latest_report()
        try:
            _send_report_core(path)
        except (OSError, ValueError) as exc:
            sys.exit(f"racecast: {exc}")
        except Exception as exc:  # noqa: BLE001  network/HTTP
            sys.exit(f"racecast: Discord send failed. {type(exc).__name__}: {exc}")
        print(f"Sent {os.path.basename(path)} to the league Discord.")
        return None

    frm, to, gap, out = _report_parse_args(args)
    try:
        result = _build_report_file(frm, to, gap, out)
    except (OSError, ValueError) as exc:
        sys.exit(f"racecast: {exc}. Nothing to report.")
    print(result["summary"])
    print(f"Report written -> {result['path']}")
    return None


def _cues_path():
    return os.path.join(_runtime_dir(), "cues.json")


def _cues_reload_if_running():
    """Best-effort: tell a running local relay to re-read cues.json (handover
    while it is up). A relay that is down loads the file on next start."""
    try:
        _fetch_relay_page("/cues/reload")
        return True
    except Exception:
        return False


def chat_cmd(rest):
    """`racecast chat clear|pull|import|export`: manage the crew-chat history."""
    verb = rest[0] if rest else None
    if verb not in CHAT_VERBS:
        sys.exit(f"usage: racecast chat {{{'|'.join(CHAT_VERBS)}}}")
    path = _chat_path()
    args = rest[1:]

    if verb == "clear":
        ca.write_messages(path, [])
        running = _chat_reload_if_running()
        print("Chat cleared." + ("" if running else
                                 " (relay not running, applies on next start.)"))
        return None

    if verb == "export":
        out = None
        if args[:1] == ["--out"]:
            if len(args) < 2:
                sys.exit("usage: racecast chat export [--out PATH]  (--out requires a value)")
            out = args[1]
        try:                                  # prefer the live relay, fall back to the file
            body = _fetch_relay_page("/chat/data")
            payload = json.loads(body)
        except Exception:
            payload = {"messages": ca.load_messages(path)}
        out = out or "chat-export.json"
        msgs = ca.validate_payload(payload)
        ca.write_messages(out, msgs)
        print(f"Exported {len(msgs)} messages -> {out}")
        return None

    if verb == "import":
        if not args:
            sys.exit("usage: racecast chat import <file>")
        try:
            with open(args[0], encoding="utf-8") as fh:
                payload = json.load(fh)
        except FileNotFoundError:
            sys.exit(f"racecast: file not found: {args[0]}")
        except (OSError, ValueError) as e:
            sys.exit(f"racecast: could not read {args[0]}: {e}")
        try:
            n = ca.apply_pulled(path, payload)    # validates before writing
        except ValueError as e:
            sys.exit(f"racecast: import failed. {e} (local chat unchanged)")
        running = _chat_reload_if_running()
        print(f"Imported {n} messages." + ("" if running else " (relay not running.)"))
        return None

    if verb == "pull":
        if not args:
            sys.exit("usage: racecast chat pull <tailscale-ip> [--port N]")
        host = args[0]
        port = _remote_relay_port(host, args[1:])
        url = f"http://{host}:{port}/chat/data"
        try:
            with http_util.open_url(url, timeout=5) as resp:
                if resp.status != 200:
                    sys.exit(f"racecast: pull failed. HTTP {resp.status} from {host}")
                payload = json.loads(resp.read())
        except Exception as e:
            sys.exit(f"racecast: pull failed. {type(e).__name__}: {e}"
                     " (local chat unchanged)")
        try:
            n = ca.apply_pulled(path, payload)
        except ValueError as e:
            sys.exit(f"racecast: pull failed. {e} (local chat unchanged)")
        running = _chat_reload_if_running()
        print(f"Pulled {n} messages from {host}." +
              ("" if running else " (relay not running, applies on next start.)"))
        return None


CONSOLE_VERBS = ("setup-funnel", "token", "pull-versions")


def _console_versions_path():
    """runtime/<active-profile>/console-versions.json. Same dir the relay reads,
    matching _chat_path()."""
    return os.path.join(_runtime_dir(), "console-versions.json")


def _set_env_key(path, key, value):
    """Set ONE key in a .env / profile.env, preserving every other key + comments.
    _write_env_file()/merge_env_text() treat their `entries` as the COMPLETE
    desired key set (any existing key NOT passed is dropped), so we must read the
    full file, update/add the one key, and write the whole set back. {ok}|{error}."""
    entries = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            entries = [{"key": k, "value": v}
                       for k, v in parse_env_text(fh.read()).items()]
    for e in entries:
        if e["key"] == key:
            e["value"] = value
            break
    else:
        entries.append({"key": key, "value": value})
    return _write_env_file(path, entries)


def _console_roster():
    """Distinct streamer names from the active schedule (first-seen order), read
    from the running relay's /schedule/data. Raises on an unreachable relay."""
    data = _relay_fetch_json(f"http://127.0.0.1:{_relay_port()}/schedule/data")
    seen, roster = set(), []
    for row in (data or {}).get("rows", []):
        name = (row.get("name") or "").strip()
        key = cpa.streamer_key(name)
        if key and key not in seen:
            seen.add(key)
            roster.append(name)
    return roster


def _crew_roster():
    """Distinct crew names (Director/Producer) from the running relay's
    /crew/data (first-seen order). Raises on an unreachable relay. Mirrors
    _console_roster. Empty list when the league has no Crew tab."""
    data = _relay_fetch_json(f"http://127.0.0.1:{_relay_port()}/crew/data")
    seen, roster = set(), []
    for row in (data or {}).get("rows", []):
        name = (row.get("name") or "").strip()
        key = cpa.streamer_key(name)
        if key and key not in seen:
            seen.add(key)
            roster.append(name)
    return roster


def _crew_roster_safe():
    """_crew_roster() that returns [] instead of raising (Control Center poll)."""
    try:
        return _crew_roster()
    except Exception:
        return []


def _links_roster():
    """People to mint console links for = live Schedule roster ∪ Crew tab,
    deduped by streamer_key (pinned == asset_key, the key resolve_roles uses),
    schedule first so commentators keep their existing order. Raises if the
    schedule is unreadable (relay down); crew is best-effort."""
    roster = list(_console_roster())            # may raise if relay is down
    seen = {cpa.streamer_key(n) for n in roster}
    for name in _crew_roster_safe():
        key = cpa.streamer_key(name)
        if key and key not in seen:
            seen.add(key)
            roster.append(name)
    return roster


def _post_chat_message(text):
    """Best-effort POST of one crew-chat message to the local relay."""
    http_util.post_json(f"http://127.0.0.1:{_relay_port()}/chat/send",
                        {"user": "Producer", "text": text}, timeout=3)


def funnel_cmd(rest):
    """`racecast funnel on|off`: public ingress for ONLY /console via Tailscale
    Funnel (the role-adaptive crew launcher; #216). Requires MagicDNS + HTTPS +
    the 'funnel' nodeAttr (one-time tailnet-admin step); funnel() surfaces the
    verbatim error if missing. Only /console is mounted. Root control endpoints
    stay tailnet/loopback-only (the security boundary)."""
    import tailscale as ts
    if not rest or rest[0] not in ("on", "off"):
        sys.exit("usage: racecast funnel {on|off} [--force]")
    if simulation.active():
        print(simulation.skipped(f"funnel {rest[0]}"))
        return None
    enable = rest[0] == "on"
    binary, _state, _ip = ts.tailscale_backend()
    if not binary:
        sys.exit("racecast: Tailscale CLI not found / backend not running.")
    # Fail fast on the one-time prerequisite: without the 'funnel' nodeAttr the
    # `tailscale funnel` CLI blocks on an interactive enable prompt (a 20 s hang
    # with no stdin). Detect it and print the exact admin steps instead.
    if enable and "--force" not in rest and not ts.funnel_capable():
        sys.exit(
            "racecast: this node is not authorized for Tailscale Funnel yet.\n"
            "One-time tailnet-admin setup at https://login.tailscale.com/admin :\n"
            "  1. DNS -> enable MagicDNS AND HTTPS Certificates\n"
            "  2. Access Controls -> grant the 'funnel' nodeAttr, e.g.:\n"
            '       "nodeAttrs": [{ "target": ["autogroup:member"], "attr": ["funnel"] }]\n'
            "Then re-run 'racecast funnel on'. (Use --force to skip this check.)")
    ok, detail = ts.funnel(binary, path="/console", target_port=_relay_port(),
                           enable=enable)
    if not ok:
        sys.exit(f"racecast: funnel {'on' if enable else 'off'} failed: {detail}\n"
                 "Hint: enable MagicDNS + HTTPS and add the 'funnel' nodeAttr in the "
                 "tailnet policy (one-time admin step).")
    print(f"funnel {'enabled' if enable else 'disabled'}. {detail}".strip())
    return None


def links_cmd(rest):
    """`racecast links [--post]`: print one /console launcher link per person
    (Crew tab ∪ live Schedule). Each link carries a signed identity token; the
    relay resolves the person's roles server-side, so one link adapts to
    commentator/director/producer. --post drops them into crew chat. (#216)"""
    _apply_active_profile_env()
    secret = _ensure_active_console_secret()
    if not secret:
        sys.exit("racecast: no active league profile. Create or select one first.")
    try:
        roster = _links_roster()
    except Exception:
        sys.exit("racecast: could not read the schedule (is the relay running?).")
    if not roster:
        sys.exit("racecast: no crew or streamers found (is the relay running?).")
    host = _tailscale_ip() or "<tailscale-ip>"
    magic = _tailscale_magicdns() or "<your-magicdns-host>"
    versions = cpadm.load_versions(_console_versions_path())
    post = "--post" in rest
    lines = []
    for name in roster:
        key = cpa.streamer_key(name)
        tok = cpa.mint_token(secret, key, cpadm.current_version(versions, key))
        url = f"https://{magic}/console?t={tok}"                # Funnel host
        lan = f"http://{host}:{_relay_port()}/console?t={tok}"      # tailnet fallback
        print(f"{name}:\n  funnel:  {url}\n  tailnet: {lan}")
        lines.append(f"{name}: {url}")
    print()
    print("Share this ONE link with the whole crew (Discord login resolves their role):")
    print(f"  https://{magic}/console")
    print("Discord OAuth redirect URI to register in the league's Discord app:")
    print(f"  https://{magic}/console/oauth/callback")
    if post:
        try:
            _post_chat_message("Console links:\n" + "\n".join(lines))
            print("posted links into crew chat.")
        except Exception:
            print("note: could not post to crew chat (relay not running?).")
    return None


def _console_token(args):
    """`racecast console token revoke <streamer>`. Bump that streamer's version
    so their current link stops validating; re-issue with 'racecast links'.
    The relay reads console-versions.json per request, so the bump is immediate.
    No relay reload needed."""
    if len(args) < 2 or args[0] != "revoke":
        sys.exit("usage: racecast console token revoke <streamer-name>")
    key = cpa.streamer_key(args[1])
    if not key:
        sys.exit("racecast: empty streamer name.")
    new_ver = cpadm.bump_version(_console_versions_path(), key)
    print(f"revoked '{args[1]}' (key {key}) -> version {new_ver}. "
          "Re-issue with 'racecast links'.")
    return None


def _console_pull_versions(args):
    """`racecast console pull-versions <ip> [--port N]`. Fetch producer A's
    console-versions over the tailnet and adopt them locally (takeover). Mirrors
    `chat pull`: tailnet trust, best-effort."""
    if not args or args[0].startswith("-"):
        sys.exit("usage: racecast console pull-versions <A-tailscale-ip> [--port N]")
    host = args[0]
    port = _remote_relay_port(host, args[1:])
    # The endpoint authenticates on the shared league secret (same league = same
    # secret, which travels with the profile). We send OUR secret; A validates it.
    _apply_active_profile_env()
    secret = os.environ.get("RACECAST_CONSOLE_SECRET") or ""
    try:
        payload = http_util.get_json(f"http://{host}:{port}/cockpit/versions",
                                     headers={"X-Console-Secret": secret}, timeout=5)
    except Exception as exc:
        sys.exit(f"racecast: could not fetch console versions from {host}:{port} "
                 f"({type(exc).__name__})")
    if not isinstance(payload, dict):
        sys.exit(f"racecast: bad console versions response from {host}:{port}")
    try:
        count = cpadm.apply_pulled(_console_versions_path(), payload)
    except ValueError as exc:
        sys.exit(f"racecast: bad console versions payload: {exc}")
    print(f"pulled {count} console version record(s) from {host}.")
    return None


def _ensure_active_console_secret():
    """Zero-config console: make sure the active league has a CONSOLE_SECRET so the
    relay can mint/verify tokens without an explicit setup step, and mirror it into
    os.environ so a spawned relay inherits it. Generates a random per-league secret
    in profile.env on first use; idempotent; respects an already-set secret (so an
    exported/imported league keeps its tokens). Only provisions into a real, existing
    profile: never the shipped 'example' profile and never a non-existent one.
    Best-effort: returns the secret or None and never raises."""
    try:
        env_val = (os.environ.get("RACECAST_CONSOLE_SECRET") or "").strip()
        if env_val:
            return env_val
        import secrets
        name, ppath = _active_profile_env_strict()
        if not name or name == "example" or not ppath or not os.path.exists(ppath):
            return None
        with open(ppath, encoding="utf-8") as fh:
            parsed = parse_env_text(fh.read())
            existing = parsed.get("CONSOLE_SECRET", "")
        if existing:                       # already provisioned (or exported) -> reuse
            os.environ["RACECAST_CONSOLE_SECRET"] = existing
            _mark_profile_owned("RACECAST_CONSOLE_SECRET")
            return existing
        fresh = secrets.token_hex(32)      # first use on this league -> generate + persist
        if not _set_env_key(ppath, "CONSOLE_SECRET", fresh).get("ok"):
            return None
        os.environ["RACECAST_CONSOLE_SECRET"] = fresh
        _mark_profile_owned("RACECAST_CONSOLE_SECRET")   # belongs to this league (#768)
        return fresh
    except Exception:
        return None


def console_cmd(rest):
    """`racecast console token|setup-funnel|pull-versions`: manage the
    Commentator Cockpit (issue #191). The console is zero-config: a per-league
    CONSOLE_SECRET is auto-generated on first relay start and the relay serves
    /cockpit whenever one exists (token-gated). PUBLIC exposure is the top-level
    `racecast funnel` command. Console links (Crew ∪ Schedule) are issued via the
    top-level `racecast links` command (#216)."""
    verb, args = rest[0], rest[1:]

    if verb == "setup-funnel":
        return _console_setup_funnel(args)
    if verb == "token":
        return _console_token(args)
    if verb == "pull-versions":
        return _console_pull_versions(args)
    sys.exit(f"usage: racecast console {{{'|'.join(CONSOLE_VERBS)}}}")


BACKUP_VERBS = ("create", "list", "restore", "delete")


def _backup_sources():
    """The four dirs a look backup spans for the active profile."""
    overlay = _active_overlay_dir()              # profiles/<active>/overlay
    g_dir, m_dir = _asset_dirs()                 # runtime/<active>/graphics|media
    return {"overlay": overlay, "graphics": g_dir, "media": m_dir,
            "backups": os.path.join(_runtime_dir(), "backups")}


def backup_cmd(rest):
    """`racecast backup create|list|restore|delete <label>`. Named look snapshots
    (overlay CSS + graphics + media) for the active profile."""
    import backup_admin as ba
    verb = rest[0] if rest else None
    if verb not in BACKUP_VERBS:
        sys.exit(f"usage: racecast backup {{{'|'.join(BACKUP_VERBS)}}} [<label>]")
    args = rest[1:]
    src = _backup_sources()
    profile = _active_profile_name() or ""

    if verb == "list":
        items = ba.list_backups(src["backups"])
        if not items:
            print("No backups yet. Create one: racecast backup create <label>")
            return None
        for it in items:
            c = it["counts"]
            print(f"  {it['label']}  ({it['created']}, {it['bytes']} bytes, "
                  f"overlay {c.get('overlay',0)} / graphics {c.get('graphics',0)} "
                  f"/ media {c.get('media',0)})")
        return None

    if verb == "create":
        if not args:
            sys.exit("usage: racecast backup create <label> [--force]")
        force = "--force" in args
        label = " ".join(a for a in args if a != "--force").strip()
        if not label:
            sys.exit("racecast: backup create needs a label")
        try:
            path = ba.create_backup(label, src, profile=profile, force=force)
        except FileExistsError as e:
            sys.exit(f"racecast: {e}")
        except ValueError as e:
            sys.exit(f"racecast: {e}")
        print(f"Saved look '{label}' -> {path}")
        return None

    if verb == "delete":
        if not args:
            sys.exit("usage: racecast backup delete <label>")
        try:
            removed = ba.delete_backup(src["backups"], args[0])
        except ValueError as e:
            sys.exit(f"racecast: {e}")
        print("Deleted." if removed else "racecast: no such backup.")
        return None

    # verb == "restore"
    if not args:
        sys.exit("usage: racecast backup restore <label>")
    try:
        slug = ba.sanitize_label(args[0])
    except ValueError as e:
        sys.exit(f"racecast: {e}")
    zip_path = os.path.join(src["backups"], f"{slug}.zip")
    try:
        ba.restore_backup(zip_path, src)
    except ValueError as e:
        sys.exit(f"racecast: restore failed. {e} (live look unchanged)")
    print(f"Restored look '{args[0]}'.")
    _refresh_obs_pages()   # best-effort: reload the overlay browser sources
    print("Note: OBS graphics/media sources reload on the next scene activation "
          "(or right-click → Refresh).")
    return None


def _tailscale_ip():
    if simulation.active():
        return None
    try:
        import tailscale
        return tailscale.detect_tailscale_ip()
    except Exception:
        return None


def _tailscale_magicdns():
    """This machine's MagicDNS name (the public Funnel host), or '' if unavailable."""
    if simulation.active():
        return ""
    try:
        import tailscale
        return tailscale.detect_magicdns_name()
    except Exception:
        return ""


def _tailscale_peers():
    """Tailnet peers for the Control Center takeover dropdown ([] best-effort)."""
    try:
        import tailscale
        return tailscale.tailscale_peers()
    except Exception:
        return []

def _relay_http_ok():
    """True iff the relay control server answers on localhost."""
    try:
        # .read() drains the socket; we only care whether the request succeeds
        http_util.get_bytes(f"http://127.0.0.1:{_relay_port()}/status", timeout=3)
        return True
    except Exception:
        return False


def _starting_reply(exc):
    """True when an HTTPError is the relay's boot reply: it bound the control port
    and still reads the Google Sheet."""
    if getattr(exc, "code", None) != 503:
        return False
    try:
        body = json.loads(exc.read().decode("utf-8", "replace"))
    except Exception:
        return False
    return isinstance(body, dict) and body.get("starting") is True


def _relay_starting():
    """True iff the relay control server answers with its boot reply."""
    try:
        http_util.get_bytes(f"http://127.0.0.1:{_relay_port()}/status", timeout=3)
    except http_util.HTTPError as exc:
        return _starting_reply(exc)
    except Exception:
        return False
    return False


def _relay_fetch_json(url, timeout=3):
    """GET a relay control-server endpoint and parse its JSON body."""
    return http_util.get_json(url, timeout=timeout)


def _relay_telemetry_source():
    """The running relay's GET /telemetry/data payload (a dict) so the caller can read
    its latched-console `source` field. None on any failure (no relay, telemetry
    disabled -> 404, timeout, non-dict body)."""
    try:
        data = http_util.get_json(
            f"http://127.0.0.1:{_relay_port()}/telemetry/data", timeout=2)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    return data


def _discover_consoles(**kwargs):
    # Lazy peer import (see build-binary.py hidden-imports). Guard it so a broken/
    # partial install degrades to an empty result instead of crashing resolve_console's
    # never-raise contract (the CLI has no outer wrapper; the CC endpoint does).
    try:
        import gt7_discovery
    except ImportError as exc:
        return {"consoles": [], "note": f"discovery unavailable: {exc}"}
    return gt7_discovery.discover_consoles(**kwargs)


def resolve_console(timeout=4.0, *, discover=None, relay_get=None):
    """Resolve GT7 console IP(s) two ways: prefer a running relay's already-latched
    console (no second 33740 bind, instant); else broadcast-scan the LAN. Returns
    {consoles, note, from_relay}. Never raises.

    Note: tier-1 (from_relay) returns whatever the relay latched, and the relay latches
    the first responder BEFORE decrypting (racecast-feeds.py _telemetry_loop), so on a
    noisy LAN it can be a non-GT7 host; the tier-2 scanner is decrypt-gated. Same LAN
    trust boundary either way (spec non-goal)."""
    relay_get = relay_get or _relay_telemetry_source
    relayed = relay_get()
    src = relayed.get("source") if isinstance(relayed, dict) else None
    if src:
        return {"consoles": [src], "note": "", "from_relay": True}
    discover = discover or _discover_consoles
    res = discover(timeout=timeout)
    return {"consoles": res.get("consoles", []), "note": res.get("note", ""),
            "from_relay": False}


def _active_console_secret():
    """The active league's CONSOLE_SECRET from the resolved profile env ('' if unset).
    Same league = same secret (it travels with `profile export`), so producer B already
    holds A's secret: no typing needed for a same-league takeover."""
    _apply_active_profile_env()
    return (os.environ.get("RACECAST_CONSOLE_SECRET") or "").strip()


def _funnel_takeover_base(host):
    """`https://<magicdns-host>/console/takeover` from a MagicDNS host or a pasted URL.
    Strips any scheme and trailing path (e.g. '.../console') the operator pasted."""
    host = (host or "").strip()
    if "://" in host:
        host = host.split("://", 1)[1]
    host = host.split("/", 1)[0].rstrip("/")
    return "https://%s/console/takeover" % host


def _takeover_get(url, secret=None, timeout=5):
    """GET a (funnel) takeover endpoint with the step-up secret header. Raises
    HTTPError on 401/403 (bad secret) so the caller can distinguish auth
    rejection from a network failure."""
    headers = {"X-Console-Secret": secret} if secret else None
    return http_util.get_json(url, headers=headers, timeout=timeout)


def _takeover_get_text(url, secret=None, timeout=5):
    """GET a (funnel) takeover endpoint that returns text (NDJSON), with step-up."""
    headers = {"X-Console-Secret": secret} if secret else None
    with http_util.open_url(url, headers=headers, timeout=timeout) as r:
        return r.read().decode("utf-8")


def _relay_post_json(url, payload, timeout=3):
    """POST a JSON body to a relay control-server endpoint and parse its JSON
    reply (the write sibling of _relay_fetch_json)."""
    return json.loads(http_util.post_json(url, payload, timeout=timeout).decode("utf-8"))


_EVENT_TITLE_SANITIZER = None


def _event_title_sanitizer():
    """The relay's single sanitize_event_title rule (#207), loaded once and cached.
    One source of truth for EVENT_TITLE_MAX/normalization. The Control Center must
    not duplicate it (CLAUDE.md: keep the rule un-forked)."""
    global _EVENT_TITLE_SANITIZER
    if _EVENT_TITLE_SANITIZER is None:
        _EVENT_TITLE_SANITIZER = \
            _load_relay_module("relay/racecast-feeds.py").sanitize_event_title
    return _EVENT_TITLE_SANITIZER


def relay_status_data(read_pid=None, alive=None, probe=None, mode=None, starting=None):
    """Structured relay state: one source for `racecast status` (text) and the
    Control Center's /api/status (JSON). `probe` returns the relay's /status dict or
    None. Injection points are for tests."""
    injected = read_pid is not None
    read_pid = read_pid or sv.read_pid
    alive = alive or sv.pid_alive
    probe = probe or _relay_status_probe
    filed = read_pid(_relay_pid_path())
    pid = filed if injected else _relay_pid()
    is_alive = alive(pid)
    status = probe() if is_alive else None
    booting = bool(is_alive and status is None and (starting or _relay_starting)())
    awake = status.get("keep_awake") if isinstance(status, dict) else None
    schedule = status.get("mode") if isinstance(status, dict) else None
    return {"pid": pid, "alive": is_alive, "port": _relay_port(),
            "untracked": bool(is_alive and pid != filed),
            "profile": _running_relay_profile() if is_alive else "",
            "http_ok": status is not None, "starting": booting,
            "keep_awake": awake if isinstance(awake, dict) else None,
            "mode": ((mode or _running_relay_run_mode)() or "live") if is_alive else None,
            "schedule_mode": schedule if schedule in ("race", "qualifying") else None}


def _relay_status_probe():
    """The relay's /status as a dict, {} for a non-dict answer, None when it does not answer."""
    try:
        status = _relay_fetch_json(f"http://127.0.0.1:{_relay_port()}/status")
    except Exception:
        return None
    return status if isinstance(status, dict) else {}


def keep_awake_text(awake):
    """One phrase for the relay's idle-sleep block, "" when the relay did not report it."""
    if not isinstance(awake, dict):
        return ""
    if awake.get("held"):
        return "idle sleep blocked"
    note = awake.get("note") or ""
    return "idle sleep NOT blocked" + (f" ({note})" if note else "")


def _relay_extra_text(data, tailscale_ip):
    """The CLI's extra column for a live relay, from relay_status_data()."""
    parts = [f"control http://127.0.0.1:{data['port']}/status OK" if data["http_ok"]
             else f"(port {data['port']} starting: reading the Google Sheet)" if data.get("starting")
             else f"(port {data['port']} not responding)"]
    if data.get("untracked"):
        parts.append("not in relay.pid (`racecast relay start` tracks it again)")
    awake = keep_awake_text(data.get("keep_awake"))
    if awake:
        parts.append(awake)
    if tailscale_ip:
        parts.append(f"tablet/panel http://{tailscale_ip}:{data['port']}/panel")
    return "  ".join(parts)

def _companion_tablet_port():
    """Companion's web/tablet port from its config.json (best effort, 8000)."""
    try:
        cc = _companion()
        with open(cc.companion_config_path(sys.platform), encoding="utf-8") as fh:
            return int(json.load(fh).get("http_port", 8000))
    except Exception:
        return 8000


def _frozen_child_env():
    """Env for daemon children spawned from the frozen --onefile binary.
    PyInstaller >= 6.10 treats a child running the SAME executable as a worker
    that shares the parent's _MEIPASS extraction dir. Which the parent deletes
    on exit, killing the daemon ('Failed to import encodings module'). Setting
    PYINSTALLER_RESET_ENVIRONMENT=1 is the documented way to spawn an
    independent instance: the child extracts its own bundle and outlives us.

    The child also gets its extraction dir moved OUT of the OS temp dir into
    runtime/bundle. A daemon runs for days, and every OS reaps its temp dir on a
    schedule without asking whether anything is still using it. A relay that
    stays up between two events otherwise loses its HUD pages mid-life while
    looking healthy (see services.daemon_bundle_env)."""
    if not IS_FROZEN:
        return None
    env = os.environ.copy()
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    bundle_dir = os.path.join(_runtime_base_dir(), "bundle")
    try:
        os.makedirs(bundle_dir, exist_ok=True)
    except OSError:
        return env  # unwritable install dir; keep the OS default, don't fail
    sv.prune_bundle_dirs(bundle_dir)
    return sv.daemon_bundle_env(env, bundle_dir)


def relay_start_plan(*, port_pids, feed_pids, pidfile_pid, pidfile_alive,
                     running_profile, active_profile, http_ok, running_mode="",
                     active_mode="live", pidfile_relay=True, starting=False):
    """Pure: decide what `relay start` must do, from the gathered signals.

    Returns (action, kill_pids, reason):
      action  "start"   control port free -> just start
              "running" exactly one healthy active-profile relay we own -> no-op
              "starting" that relay still reads the Google Sheet -> wait for it
              "heal"    a defect (orphan / split-brain / wrong-profile / dead-PID /
                        not-responding) -> kill kill_pids, then start fresh
      kill_pids  sorted union of the 8088 + feed-port holders (heal only, else [])
              "refuse"  the holder runs in the other mode (simulation vs live): never
                        kill or reuse it, the operator stops it
      reason     short plain-language defect string (heal and refuse, else "")

    An EMPTY/unknown running_profile counts as a mismatch (heal): a current-binary
    relay always writes its stamp, so a stampless holder is a pre-stamp/old daemon.
    A live relay of the other mode in this install's PID file refuses on any port: a
    simulation relay may run on another control port, and a start would overwrite the
    PID file and stamps of the other one.
    """
    port_set = set(port_pids)
    simulated = active_mode == "simulation"
    if pidfile_alive and pidfile_relay and simulated != (running_mode == "simulation"):
        if simulated:
            return ("refuse", [], f"a live relay is running (PID {pidfile_pid}). Stop it "
                                  "first without simulation mode: racecast relay stop")
        return ("refuse", [], f"a simulation relay is running (PID {pidfile_pid}). Stop it "
                              "first: racecast relay stop")
    if not port_set:
        return ("start", [], "")
    if simulated != (running_mode == "simulation"):
        if simulated:
            return ("refuse", [], f"port {_relay_port()} is held by a relay outside simulation "
                                  f"mode. Stop it first: racecast relay stop")
        if pidfile_alive and pidfile_pid in port_set:   # a stale stamp alone never blocks
            return ("refuse", [], "a simulation relay is running. Stop it first: "
                                  "racecast relay stop")
    single = len(port_set) == 1
    ours = single and pidfile_alive and (pidfile_pid in port_set)
    if ours and running_profile and running_profile == active_profile:
        if http_ok:
            return ("running", [], "")
        if starting:
            return ("starting", [], "")
    kill = sorted(port_set | set(feed_pids))
    holders = ", ".join(str(p) for p in sorted(port_set))
    if len(port_set) > 1:
        reason = f"split-brain: {len(port_set)} listeners on port {_relay_port()}"
    elif not pidfile_alive:
        reason = f"dead pidfile but port {_relay_port()} held by PID {holders}"
    elif pidfile_pid not in port_set:
        reason = f"foreign holder PID {holders}"
    elif not http_ok:
        reason = f"relay not responding on port {_relay_port()}"
    else:
        reason = f"serving profile {running_profile or '(none)'!r}, active is {active_profile!r}"
    return ("heal", kill, reason)


def _relay_start_signals():
    """The keyword arguments relay_start_plan decides on, gathered from this machine.

    The PID file is the un-scoped singleton (_relay_pid_path), so it finds the one
    tracked relay even across a profile switch; pids_on_port finds EVERY listener
    (incl. an untracked orphan / a Windows dual-bind split-brain) the PID file
    cannot see."""
    owner = _relay_owner()
    pid = _relay_pid()
    alive = sv.pid_alive(pid)
    # The frozen binary's launcher is in the PID file while its child holds the port.
    port_pids = [pid if owner is not None and p == owner.pid else p
                 for p in pt.pids_on_port(_relay_port())]
    own = len(set(port_pids)) == 1 and alive and pid in port_pids
    answered = bool(port_pids) and _relay_http_ok()
    starting = bool(port_pids) and not answered and _relay_starting()
    return {"port_pids": port_pids, "starting": starting,
            "pidfile_relay": bool(alive and _relay_identity(pid) != "other"),
            # A simulated start cannot prove who holds a feed port, so it kills none of them.
            "feed_pids": [] if simulation.active() else
            sorted({p for fp in pt.FEED_PORTS for p in pt.pids_on_port(fp)}),
            "pidfile_pid": pid, "pidfile_alive": alive,
            "running_profile": _running_relay_profile(),
            "active_profile": _active_profile_name() or "",
            "running_mode": _running_relay_run_mode(),
            "active_mode": _relay_run_mode(),
            "http_ok": answered or (bool(port_pids) and not starting and _relay_responds(own))}


RELAY_PROBE_TRIES = 3     # our own relay may be busy (Sheet refresh, telemetry load)
RELAY_PROBE_GAP_S = 2.0


def _relay_responds(own, probe=None, sleep=time.sleep):
    """Whether the relay answers. Our own relay gets RELAY_PROBE_TRIES probes before
    `relay start` treats it as hung and heals, which would cut both feeds."""
    probe = probe or _relay_http_ok
    tries = RELAY_PROBE_TRIES if own else 1
    for i in range(tries):
        if probe():
            return True
        if i + 1 < tries:
            sleep(RELAY_PROBE_GAP_S)
    return False


RELAY_START_VERIFY_S = 15   # seconds to confirm the freshly spawned relay bound its control port
RELAY_BOOT_WAIT_S = 300     # a relay answering "starting" reads about ten Sheet tabs, each up to 15 s


def _boot_wait_failed(pid):
    return (f"relay (pid {pid}) did not finish starting within {RELAY_BOOT_WAIT_S} s. "
            "Check: racecast relay logs. Stop it with: racecast relay stop")


def _wait_relay_boot(pid, wait=RELAY_BOOT_WAIT_S):
    """Wait while relay `pid` answers "starting"; True once it answers /status."""
    ready = []

    def _done():
        if _relay_http_ok():
            ready.append(True)
            return True
        return not sv.pid_alive(pid)

    wait_for(_done, wait)
    return bool(ready)


def _spawn_relay_verified(argv, attempts=2, verify_s=RELAY_START_VERIFY_S):
    """Spawn the relay daemon and CONFIRM it actually bound the control port, retrying
    once. start_detached returns a PID the instant the child is forked, but the child
    fail-fast aborts if a just-killed holder's port is still clearing (the 2026-07-10
    event-start race), so a returned PID is NOT proof the relay is up. Poll /status; if
    it never answers, respawn once. The port has had time to clear by then. Returns the
    live PID, or None after giving up. Never lets the caller announce 'relay started' for
    a dead child (which made the failed qualifying bring-up look green)."""
    reason = None

    def _other(pid):
        """The relay that holds the port when it is not our child."""
        owner = _relay_owner()
        return owner if owner is not None and pid not in owner.pids else None

    for attempt in range(1, attempts + 1):
        offset = _relay_boot_log_size()
        pid = sv.start_detached(argv, _relay_boot_log_path(), _relay_pid_path(),
                                env=_frozen_child_env())
        up, booting = [], []

        def _settled(up=up, booting=booting, pid=pid):
            # Stop waiting once the relay answers OR its process is gone: a relay
            # that exits at startup never binds, so the full window is wasted.
            if _relay_http_ok():
                # HTTP alone can be an unrelated listener. Never return a PID
                # which already exited, including a failed frozen bootloader.
                sv._reap_zombie(pid)
                if sv.pid_alive(pid) and _other(pid) is None:
                    up.append(True)
                return True
            sv._reap_zombie(pid)   # POSIX: an unreaped dead child still "exists"
            if not sv.pid_alive(pid):
                return True
            if sv.read_pid(_relay_pid_path()) != pid:
                return True   # a relay stop or another start took this relay over
            if not booting and _relay_starting():
                if _other(pid) is not None:
                    return True
                booting.append(True)
                return True
            return False

        started = time.monotonic()
        wait_for(_settled, verify_s)
        if booting and not up and sv.pid_alive(pid):
            print(f"  relay is up and still reading the Google Sheet. Waiting up to "
                  f"{RELAY_BOOT_WAIT_S} s…")
            wait_for(_settled, RELAY_BOOT_WAIT_S)
        if up:
            _record_relay_start(pid)
            return pid
        if _other(pid) is None and sv.read_pid(_relay_pid_path()) != pid:
            # `relay stop` or a start with --stint took the PID file: never respawn over it.
            print(f"  relay PID {pid} was stopped or replaced while it started. "
                  "Check: racecast relay status")
            return None
        reason = relay_boot_failure_line(_relay_boot_log_since(offset))
        if booting and not reason and sv.pid_alive(pid):
            reason = f"still starting after {RELAY_BOOT_WAIT_S} s"
        # A slow startup may still be fetching Sheet tabs. Reap this owned
        # attempt before another start overwrites its PID or binds its ports.
        # Keep the PID file if cleanup fails so stop/status can still find it.
        if not sv.stop_pid(pid, timeout=3):
            print(f"  ERROR: relay startup PID {pid} could not be stopped. "
                  "No retry was started; run 'racecast relay stop' before retrying.")
            return None
        if sv.read_pid(_relay_pid_path()) == pid:
            try:
                os.remove(_relay_pid_path())
            except FileNotFoundError:
                pass  # Another completed stop already removed this attempt.
        winner = _other(pid)
        if winner is not None:
            _adopt_relay(winner)
            print(f"  another relay (pid {winner.tracked}) took port {_relay_port()} first. "
                  "It stays up and tracked. Check: racecast relay status")
            return None
        if booting or (reason and not re.search(r"\bport\b", reason, re.IGNORECASE)):
            break   # it bound the port, or a config/tool error: a respawn fails the same way
        if attempt < attempts:
            print(f"  relay not responding on port {_relay_port()} yet. The port may still "
                  f"be clearing; retrying ({attempt + 1}/{attempts})…")
            # A child that died at once on a still-clearing port needs the rest of
            # the window before the respawn, as the full verify wait used to give it.
            wait_for(lambda: False, max(0.0, verify_s - (time.monotonic() - started)))
    if reason:
        print(f"  relay exited during startup: {reason}")
    print(f"  ERROR: relay failed to come up on port {_relay_port()} after {attempt} "
          f"attempt(s). Check: racecast relay logs")
    return None


def relay_boot_failure_line(text):
    """Pure: the line in a relay boot-log chunk that says why the relay died at
    startup, or None. The relay's own fatal exits print "ERROR: ..."; an uncaught
    crash ends the chunk with its traceback's exception line. A handled
    "--- Logging error ---" report (a log-rotation hiccup) ends with its
    "Arguments:" line, so it never counts."""
    lines = [ln.rstrip() for ln in (text or "").splitlines() if ln.strip()]
    for ln in reversed(lines):
        if ln.startswith("ERROR:"):
            return ln
    if lines and "Traceback (most recent call last):" in text \
            and re.match(r"^[A-Za-z_][\w.]*(Error|Exception|Exit)\b", lines[-1]):
        return lines[-1]
    return None


def _relay_boot_log_size():
    try:
        return os.path.getsize(_relay_boot_log_path())
    except OSError:
        return 0


def _relay_boot_log_since(offset):
    """What the relay wrote to its boot log after byte `offset` (this spawn only:
    the file is appended across starts). A file now shorter than `offset` was
    rotated by the spawn (services.open_boot_log), so it holds only this spawn's
    output: read it from the top. "" when unreadable."""
    try:
        with open(_relay_boot_log_path(), "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(offset if offset <= fh.tell() else 0)
            return fh.read(sv.BOOT_LOG_CAP).decode("utf-8", errors="replace")
    except OSError:
        return ""


RELAY_LOCK_WAIT_S = RELAY_BOOT_WAIT_S + 60   # the start it waits for may use its whole boot wait


def relay_start(rest):
    """Start the relay daemon, one start at a time per install."""
    with _relay_start_turn(rest):
        return _relay_start(rest)


def _relay_start(rest):
    stint = _stint_args(rest)   # validate early: fail fast BEFORE spawning the daemon
    signals = _relay_start_signals()
    pid = signals["pidfile_pid"]
    action, kill_pids, reason = relay_start_plan(**signals)
    if action == "refuse":
        sys.exit(f"racecast: {reason}")
    owner = _relay_owner()
    if action in ("running", "starting") and owner is not None \
            and sv.read_pid(_relay_pid_path()) not in owner.pids:
        _adopt_relay(owner)
        print(f"relay: PID {owner.tracked} runs without its PID file. Tracking it again.")
    if action == "starting" and stint:
        action, kill_pids = "heal", sorted(set(signals["port_pids"]) | set(signals["feed_pids"]))
        reason = f"still starting; restarting it at stint {stint[1]}"
    if action == "starting":
        print(f"relay is starting (pid {pid}) and still reading the Google Sheet. Waiting…")
        if not _wait_relay_boot(pid):
            print(f"  ERROR: {_boot_wait_failed(pid)}")
            return None
        action = "running"
    if action == "running":
        print(f"relay already running (pid {pid}).")
        if stint:
            print(f"  --stint ignored (relay keeps its position). To reposition the "
                  f"running relay open http://127.0.0.1:{_relay_port()}/set/stint/{stint[1]}")
        relay_status([])
        return None
    if action == "heal":
        # Self-heal a defect (orphan / split-brain / wrong-profile / dead-PID /
        # unresponsive). Kill by port, not via the PID file or `freeport`, which
        # refuses while a relay is alive, so a cross-profile or old-binary orphan
        # is actually cleared instead of deadlocking the start (#273 follow-up).
        print(f"relay: clearing stale holder(s) of port {_relay_port()} "
              f"({reason}). Killing PID {', '.join(map(str, kill_pids))}, then restarting.")
        if owner is not None and owner.tracked in kill_pids:
            kill_pids = [owner.pid, *(p for p in kill_pids if p != owner.pid)]   # the port holder first
        for kpid in kill_pids:
            pt.kill_pid(kpid)
        left = sorted({p for p in pt.pids_on_port(_relay_port())})
        if left:
            print(f"  WARNING: port {_relay_port()} STILL held by PID "
                  f"{', '.join(map(str, left))} after kill. Start may fail.")
        if os.path.exists(_relay_pid_path()):
            os.remove(_relay_pid_path())
        _clear_relay_profile_stamp()
    # action in {"start", "heal"} -> fresh start.
    # A feed port may still LISTEN even with 8088 free (a leaked static-streams
    # streamlink) -> warn rather than letting Feed A loop silently in "connecting".
    busy = [p for p in _feed_ports() if pt.pids_on_port(p)]
    if busy:
        print(f"WARNING: feed port(s) {', '.join(map(str, busy))} already in use. "
              f"That feed may fail to bind. If it does: racecast relay stop, then racecast "
              f"freeport, then start again.")
    forced = simulation.active() and bool(os.environ.get(simulation.FORCE))
    problem = _force_pass_problem() if forced else ""
    if problem:
        sys.exit(f"racecast: {problem}")
    _ensure_active_console_secret()   # zero-config console: provision + inject the secret
    # Resolve + inject the producer name (#317) so the relay can tag its OBS-stream
    # events and /status; the child inherits it via the environment.
    os.environ["RACECAST_PRODUCER_NAME"] = _resolve_producer_name()
    _write_relay_profile_stamp()      # record the running profile before spawn (#273)
    argv = _relay_daemon_argv(rest, IS_FROZEN)
    newpid = _spawn_relay_verified(argv)
    if newpid is None:
        return 1                      # the failure is already reported
    print(f"relay started (pid {newpid}). Watch it: racecast relay logs -f")
    if forced:
        try:
            _hold_simulation_force(newpid)
        except OSError as exc:
            print(f"  WARNING: the relay does not hold the --force pass ({exc}). Stop it with "
                  "racecast --simulation --force relay stop.")
    _append_tailscale_snapshot()
    _refresh_obs_pages(wait=0)    # relay already confirmed up -> refresh OBS pages now
    _ensure_simulcast_for_profile()
    # Post-start verification: exactly one process should now hold 8088. More than
    # one means a residual dual-bind split-brain survived -> surface it, don't hide it.
    holders = sorted({p for p in pt.pids_on_port(_relay_port())})
    if len(holders) > 1:
        print(f"  WARNING: {len(holders)} processes listen on port {_relay_port()} "
              f"(PID {', '.join(map(str, holders))}). Possible split-brain; "
              f"re-run 'racecast relay start' to reconcile.")
    return None

def _sync_pov_transform(set_transform=None, solo=None, set_enabled=None):
    """Best-effort live sibling of the setup-time POV/webcam bake: push every
    mapped overlay slot's box position/size onto its OBS scene item (see
    overlay_build.OVERLAY_SLOT_OBS_SOURCES, 'pov' -> Stint/'Feed POV' (Program in
    solo), 'webcam'
    -> Program/'Solo Webcam'). Reads the hud.html base and the profile override
    CSS ONCE, then loops the slots, merging override over base per slot (so an
    override of only some props keeps the rest at the base) and calling
    SetSceneItemTransform. Silent per-slot on any miss. OBS unreachable, no
    overlay, no base rule for that slot, missing scene/source (e.g. no 'Solo
    Webcam' in an endurance collection). `set_transform` is a test seam
    (defaults to obs_ws.set_scene_item_transform); `solo` defaults to the active
    profile's kind and picks each slot's scene (overlay_build.slot_scene). It also
    hides each VISIBILITY_SLOTS item the profile CSS hides (#766), but never shows
    one: the director may have hidden the webcam on air, and this runs on obs refresh
    and backup restore too. Showing is the setup bake's job. `set_enabled` is that
    seam (defaults to obs_ws.set_scene_item_enabled)."""
    import overlay_build
    if solo is None:
        solo = _profile_is_solo()
    try:
        with open(_overlay_page_path("hud"), encoding="utf-8") as fh:
            base_style = overlay_build.base_style(fh.read())
    except OSError as exc:
        print(f"obs: box sync skipped. Could not read hud.html ({exc.strerror or exc}).")
        return
    override_css = ""
    od = _active_overlay_dir()
    css = os.path.join(od, "hud.css") if od else None
    if css and os.path.isfile(css):
        try:
            with open(css, encoding="utf-8", errors="replace") as fh:
                override_css = fh.read()
        except OSError:
            override_css = ""
    try:
        import obs_ws
        if set_transform is None:
            set_transform = obs_ws.set_scene_item_transform
        for slot_id, box in overlay_build.slot_boxes(base_style, override_css).items():
            tgt = overlay_build.OVERLAY_SLOT_OBS_SOURCES[slot_id]
            transform = obs_ws.pov_scene_item_transform(box)
            ok, note = set_transform(overlay_build.slot_scene(slot_id, solo),
                                     tgt["source"], transform)
            if ok:
                print(f"obs: {slot_id} box synced to '{tgt['source']}' "
                      f"({box['left']},{box['top']} {box['width']}x{box['height']}).")
            elif not obs_ws.is_missing_item(note):
                print(f"obs: {slot_id} box sync failed for '{tgt['source']}'. {note}")
        if set_enabled is None:
            set_enabled = obs_ws.set_scene_item_enabled
        for slot_id, visible in overlay_build.slot_visibility(override_css).items():
            if visible:
                continue
            source = overlay_build.OVERLAY_SLOT_OBS_SOURCES[slot_id]["source"]
            ok, note = set_enabled(overlay_build.slot_scene(slot_id, solo), source, False)
            if ok:
                print(f"obs: '{source}' hidden as the profile CSS says.")
            elif not obs_ws.is_missing_item(note):
                print(f"obs: could not hide '{source}'. {note}")
    except Exception as exc:  # noqa: BLE001  best-effort contract
        print(f"obs: box sync skipped ({exc}).")
        return


def _refresh_obs_pages(wait=0):
    """Reload the relay-served OBS browser sources, the scriptable right-click →
    'Refresh cache of current page'. Always reloads: OBS's CEF keeps stale page JS,
    and a source that loaded while the relay was down keeps an error page that never
    retries. Best effort like _release_obs_feeds: one notice, never an exception.
    wait: seconds to allow a just-spawned relay to open its control port, because a
    refresh against a closed port would itself load that error page."""
    if not wait_for(_relay_http_ok, wait):
        print(f"obs: page refresh skipped. Relay not responding on port {_relay_port()}.")
        return
    failed = []
    if not relay_serves_pages(failed=failed):
        print(f"obs: page refresh skipped. Could not read {failed[-1] if failed else 'the OBS pages'} from the relay.")
        return
    for path in failed:
        print(f"obs: {path} not refreshed. The relay does not serve it; restart the relay after an update.")
    try:
        import obs_ws
        names, note = obs_ws.refresh_browser_inputs(needle=f"127.0.0.1:{_relay_port()}", skip_paths=tuple(failed))
        if note:
            print(f"obs: page refresh skipped. {note}")
            return
    except Exception as exc:                # a start must never fail on this
        print(f"obs: page refresh skipped ({exc}).")
        return
    print(f"obs: refreshed browser sources {', '.join(names)}." if names
          else "obs: no relay browser sources in OBS. Nothing to refresh.")
    _sync_pov_transform()              # live POV-box position sibling (best effort)
    for page in ("intermission", "splitscreen"):
        synced = _sync_scene_layouts(page=page)
        for warning in synced.get("warnings") or ():
            print(f"obs: {page} layout sync failed. {warning}")
    # Feed A/B ship close_when_inactive=False; fan-out needs True so OBS disconnects
    # off-air and no stale backlog forms. Track the flag unconditionally, so a
    # fallback to direct-serve reverts A/B to False. POV ships True, correct in both
    # modes, and is left untouched. Best effort.
    # Mirror of fanout_enabled in racecast-feeds.py.
    _fanout = _machine_env_value("RACECAST_FEED_FANOUT").strip().lower() not in {"0", "false", "no", "off"}
    try:
        note = obs_ws.set_feed_close_when_inactive(list(obs_ws.FEED_SOURCES.values()), _fanout)
        if note:
            print("obs: " + note)
    except Exception as exc:  # noqa: BLE001  best-effort contract
        print(f"obs: close_when_inactive skipped ({exc}).")


def app_launch_cmd(rest):
    """Launch a GUI app (obs|discord) detached. The same mechanism `racecast event
    start` uses, exposed as a button so the Control Center can start each app
    individually. Best effort: a missing app or spawn error exits non-zero."""
    name = rest[0] if rest else None
    if name not in APP_CONTROLLED:
        sys.exit(f"usage: racecast app launch {{{'|'.join(APP_CONTROLLED)}}}")
    if simulation.active():
        print(simulation.skipped(name))
        return
    ev = _event_modules()[0]
    cmd = ev.launch_command(name, sys.platform)
    if cmd is None:
        if name == "tailscale" and sys.platform.startswith("linux"):
            sys.exit("app: Tailscale on Linux has no GUI app to launch. It runs as "
                     "a daemon. Connect with `racecast tailscale up` (first time: "
                     f"{_tailscale_login_hint()}).")
        sys.exit(f"app: cannot launch {name} on this system. Is it installed?")
    argv, cwd = cmd
    if name == "obs":
        try:
            running = ev.app_running_checked("obs")
        except Exception:  # noqa: BLE001  an unknown state takes the waiting launch path
            running = False
        if running:
            print("OBS is already running.")
            return
    # Same environment handling as `event start`: this is the documented manual
    # fallback for launching OBS, so it must not fail in the ways event start no
    # longer does (#572): the frozen library path, and no session overrides
    # when run over SSH.
    child_env, _overrides = _gui_child_env(name, ev)
    try:
        _gui_spawn(argv, cwd, child_env, name)
    except OSError as exc:
        sys.exit(f"app: failed to launch {name} ({exc}).")
    print(f"Launched {name}.")


def app_quit_cmd(rest):
    """Ask a GUI app (obs|discord) to quit. Graceful where possible (macOS
    AppleScript quit, Windows taskkill, Linux pkill). The Control Center wraps
    this in a confirm dialog; quitting OBS mid-broadcast is the operator's call."""
    name = rest[0] if rest else None
    if name not in APP_CONTROLLED:
        sys.exit(f"usage: racecast app quit {{{'|'.join(APP_CONTROLLED)}}}")
    if simulation.active():
        print(simulation.skipped(name))
        return
    ev = _event_modules()[0]
    cmd = ev.quit_command(name, sys.platform)
    if cmd is None:
        sys.exit(f"app: cannot quit {name} on this system.")
    deadline = time.monotonic() + OBS_EXIT_WAIT_S
    try:
        kwargs = {"timeout": OBS_EXIT_WAIT_S} if name == "obs" else {}
        rc = subprocess.run(cmd, capture_output=True, **kwargs).returncode
    except subprocess.TimeoutExpired:
        sys.exit("app: OBS quit request timed out; no forced termination was attempted.")
    except OSError as exc:
        sys.exit(f"app: failed to quit {name} ({exc}).")
    if rc != 0:
        sys.exit(f"app: {name} did not quit (exit {rc}). It may not be running.")
    if name != "obs":
        print(f"Asked {name} to quit.")
        return
    try:
        exited = _wait_for_obs_exit(timeout=max(0, deadline - time.monotonic()))
    except OSError as exc:
        sys.exit(f"app: cannot confirm OBS exit ({exc}); no forced termination was attempted.")
    if not exited:
        sys.exit("app: OBS is still running or shutting down after 30 seconds; "
                 "no forced termination was attempted. Wait before launching again.")
    print("OBS exited.")


def obs_refresh_cmd(_rest):
    """Refresh every relay-served browser source. The scriptable
    right-click → Refresh."""
    # Upfront probe for a real exit code + directive message; _refresh_obs_pages
    # re-probes internally (best-effort, exit 0), an accepted localhost double GET.
    if not _relay_http_ok():
        sys.exit(f"obs: relay not responding on port {_relay_port()}. Start it first "
                 "(refreshing against a dead relay loads an error page in OBS).")
    _refresh_obs_pages()


def obs_collection_cmd(rest):
    """`racecast obs collection` reports the active OBS scene collection; add `set` to
    switch OBS to the GT Racing Endurance collection. Best effort. OBS must be running
    with obs-websocket reachable. A mismatch exits non-zero so scripts/CI notice;
    `set` exits non-zero on failure so the Control Center job shows red."""
    import obs_ws
    expected = _active_obs_collection()
    if rest[:1] == ["set"] and len(rest) == 1:
        ok, note = obs_ws.set_scene_collection(name=expected)
        if not ok:
            sys.exit(f"obs: scene collection switch failed. {note}")
        print(f"obs: {note or 'scene collection switched to ' + expected}.")
        return
    if rest:
        sys.exit("usage: racecast obs collection [set]")
    status, note = obs_ws.get_scene_collection(expected=expected)
    if status is None:
        sys.exit(f"obs: scene collection check skipped. {note}")
    if status["match"]:
        print(f"obs: scene collection '{status['current']}' active. Correct.")
        return
    if status["expected_present"]:
        sys.exit(f"obs: scene collection '{status['current']}' active. Expected "
                 f"'{status['expected']}'. Run `racecast obs collection set`.")
    if status["renamed_variant"]:
        sys.exit(f"obs: scene collection '{status['current']}' active. Looks renamed "
                 f"from '{status['expected']}'; switch manually in OBS.")
    sys.exit(f"obs: '{status['expected']}' collection not found in OBS. Import it "
             f"with `racecast setup`.")


CHANNEL_TAB = "Channel"               # single-event platform (YT/Twitch)


def _gviz_csv_url(sheet_id, tab):
    return simulation.sheet_csv_url(sheet_id, tab)


def _apply_stream_target(part, fetch=None, post=None, apply_obs=None,
                         refresh_env=None, apply_dual=None, apply_loopback=None,
                         stop_simulcast=None):
    """Resolve a Producer Part -> (platform from Channel tab, key from the
    get_stream_key webhook) and apply it to OBS via set_stream_service. Returns
    (ok, note); `note` NEVER contains the key. Seams (fetch/post/apply_obs/
    refresh_env) are test hooks. Production uses http_util + obs_ws. The OBS
    apply is only reached after a key is obtained; the stopped-stream guard lives
    in set_stream_service."""
    import producer as prod
    import broadcast_chat as bc
    import stream_target as st
    import obs_ws
    (refresh_env or _apply_active_profile_env)()
    sheet_id = os.environ.get("RACECAST_SHEET_ID") or ""
    if not sheet_id:
        return False, "no SHEET_ID set for the active profile"
    push_url = os.environ.get("RACECAST_SHEET_PUSH_URL") or ""
    if not push_url:
        return False, ("no SHEET_PUSH_URL in the active profile. The stream-key "
                       "webhook is required")
    fetch = fetch or (lambda u: http_util.get_bytes(u, timeout=15)
                      .decode("utf-8", "replace"))
    post = post or (lambda u, o: http_util.post_json(u, o, timeout=15))
    apply_obs = apply_obs or obs_ws.set_stream_service
    try:
        prod_rows = prod.parse_producer_rows(fetch(_gviz_csv_url(sheet_id, PRODUCER_TAB)))
        chan_rows = bc.parse_channel_tab(fetch(_gviz_csv_url(sheet_id, CHANNEL_TAB)))
    except Exception as exc:                           # noqa: BLE001  tolerant fetch
        return False, f"sheet fetch failed: {type(exc).__name__}"
    ref = st.resolve_part_ref(prod_rows, part)
    if not ref:
        return False, f"no stream-key reference for Part {part!r} (Producer tab)"
    mode, platform = st.stream_mode(os.environ.get("RACECAST_KIND", ""), chan_rows)

    def fetch_key(r):
        try:
            return st.parse_stream_key_response(post(push_url, {"action": "get_stream_key", "ref": r}))
        except Exception as exc:                       # noqa: BLE001  tolerant webhook
            return "", f"stream-key webhook failed: {type(exc).__name__}"
    if mode == "dual":
        row = next(r for r in prod_rows if (r.get("part") or "").strip().lower() == part.strip().lower())
        refs, err = st.dual_refs(row)
        if err:
            return False, err
        import simulcast
        return (apply_dual or simulcast.apply_dual)(
            refs, fetch_key, _runtime_base_dir(),
            apply_loopback or obs_ws.set_stream_loopback)
    if not platform:
        return False, "no channel/platform configured (Channel tab)"
    key, err = fetch_key(ref)
    if err:
        return False, err
    ok, note = apply_obs(platform, key)
    del key  # drop our last named reference to the key (do not carry it into the return path)
    if not ok:
        return False, note
    if os.environ.get("RACECAST_KIND", "") == "solo":
        import simulcast
        (stop_simulcast or simulcast.client_stop)(_runtime_base_dir())  # OBS no longer uses it
    return True, f"stream target set for Part {part} on {platform}. Stream key set"


def _profile_stream_mode(fetch=None):
    """("dual", platforms) or ("single", platform) for the active profile's Channel tab;
    ("single", "") when it cannot be read."""
    import broadcast_chat as bc
    import stream_target as st
    sheet_id = os.environ.get("RACECAST_SHEET_ID") or ""
    if not sheet_id or pcfg.normalize_kind(os.environ.get("RACECAST_KIND", "")) != "solo":
        return "single", ""
    fetch = fetch or (lambda u: http_util.get_bytes(u, timeout=15).decode("utf-8", "replace"))
    try:
        rows = bc.parse_channel_tab(fetch(_gviz_csv_url(sheet_id, CHANNEL_TAB)))
    except Exception:                                  # noqa: BLE001  best effort
        return "single", ""
    return st.stream_mode("solo", rows)


def _ensure_simulcast_for_profile(mode=None, ensure=None):
    """Start the simulcast daemon when the solo Channel tab names YouTube and Twitch.
    Started here, not by the relay, so a relay restart never takes it down."""
    import simulcast
    if (mode or _profile_stream_mode)()[0] != "dual":
        return None
    st, note = (ensure or simulcast.ensure_running)(_runtime_base_dir())
    if st is None:
        print(f"  WARNING: simulcast did not start: {note}")
    else:
        print("simulcast: ready for YouTube and Twitch")
    return st


def _stop_simulcast(stop=None, status=None, force=False):
    """Stop the simulcast service unless OBS still streams through it. True when stopped."""
    import simulcast
    st = (status or simulcast.client_status)(_runtime_base_dir())
    if st and st.get("publishing") and not force:
        print("simulcast: left running, OBS still streams to YouTube and Twitch. "
              "End the Part first, or `racecast simulcast stop --force`.")
        return False
    if (stop or simulcast.client_stop)(_runtime_base_dir()):
        print("simulcast: stopped")
        return True
    return False


def simulcast_status_data(status=None):
    """{ok, running, publishing, targets:{platform:{state, error}}} for the CLI and the
    Control Center. Never carries a key."""
    import simulcast
    st = (status or simulcast.client_status)(_runtime_base_dir())
    if st is None:
        return {"ok": True, "running": False, "publishing": False, "targets": {}}
    targets = {p: {"state": t.get("state"), "error": t.get("error") or ""}
               for p, t in (st.get("targets") or {}).items()}
    return {"ok": True, "running": True, "publishing": bool(st.get("publishing")), "targets": targets}


def simulcast_status_cmd(rest):
    d = simulcast_status_data()
    if not d["running"]:
        print("simulcast: not running")
        return
    print(f"simulcast: running, OBS {'publishing' if d['publishing'] else 'not publishing'}")
    for platform, t in sorted(d["targets"].items()):
        extra = f" ({t['error']})" if t["error"] else ""
        print(f"  {platform}: {t['state']}{extra}")


def simulcast_stop_cmd(rest):
    """`racecast simulcast stop [--force]`: refused while OBS streams through it."""
    import simulcast
    st = simulcast.client_status(_runtime_base_dir())
    if st and st.get("publishing") and "--force" not in rest:
        sys.exit("simulcast: OBS streams through it, stopping ends YouTube and Twitch. "
                 "Add --force to stop anyway.")
    if not _stop_simulcast(status=lambda d: st, force=True):
        print("simulcast: not running")


def twitch_title_data(on=None, rc=None):
    """The Twitch title sync switch: {ok, on}. `on` writes TWITCH_TITLE_SYNC to the
    profile.env; a running relay reads it at the next Part start or title check."""
    import twitch_title
    rc = _active_config() if rc is None else rc
    env = _driver_telemetry_env(rc)
    if not env:
        return {"ok": False, "error": "no active profile"}
    if on is not None:
        if not isinstance(on, bool):
            return {"ok": False, "error": "on must be true or false"}
        written = _set_env_key(env, twitch_title.KEY, "1" if on else "0")
        if not written.get("ok"):
            return {"ok": False, "error": written.get("error") or "could not write profile.env"}
    return {"ok": True, "on": twitch_title.enabled(env)}


def simulcast_title_cmd(rest):
    """`racecast simulcast title [on|off]`."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast simulcast title",
        description="Show or set whether the Twitch title follows the YouTube title while a solo "
                    "profile streams to both. TWITCH_TITLE_SYNC in profile.env, default off. After "
                    "turning it on, reconnect Twitch once in the Control Center.")
    parser.add_argument("choice", nargs="?", choices=("on", "off"))
    args = parser.parse_args(rest)
    d = twitch_title_data(None if args.choice is None else args.choice == "on")
    if not d["ok"]:
        print(d["error"])
        sys.exit(1)
    print(f"Twitch title follows YouTube: {'on' if d['on'] else 'off'}.")


def simulcast_run_cmd(rest):
    """Foreground daemon; the frozen binary's detached simulcast child runs this."""
    import simulcast
    return simulcast.main(["serve"] + list(rest))


def obs_stream_target_cmd(rest):
    """`racecast obs stream-target <part>`: set OBS's stream service+key for a
    Producer Part. Only works while OBS is NOT streaming; the key is fetched from
    the Sheet webhook and never printed."""
    if len(rest) != 1:
        sys.exit("usage: racecast obs stream-target <part>")
    ok, note = _apply_stream_target(rest[0])
    if not ok:
        sys.exit(f"obs: stream target not set. {note}")
    print(f"obs: {note} ✓")


class _BenchmarkRelay:
    """The two relay calls `obs benchmark` needs, over the loopback control port."""

    def __init__(self, base=None):
        self.base = base or f"http://127.0.0.1:{_relay_port()}"

    def status(self):
        return _relay_fetch_json(self.base + "/status")

    def set_quality(self, feed, tier):
        reply = _relay_post_json(f"{self.base}/feed/{feed}/quality", {"tier": tier})
        if not reply.get("ok"):
            raise RuntimeError(reply.get("error") or f"relay refused tier {tier!r}")
        return reply

    def feed_reset(self, feed):
        """Rejoin OBS to the feed (#614): the RESET primitive the Director Panel uses."""
        reply = _relay_post_json(f"{self.base}/obs/feed-reset", {"feed": feed})
        if not reply.get("ok"):
            raise RuntimeError(reply.get("error") or f"relay refused the reset of Feed {feed}")
        return reply


def _parse_benchmark_args(rest):
    """`obs benchmark` flags -> dict, or ValueError with the usage line."""
    import obs_benchmark as ob
    import obs_ws
    usage = ("usage: racecast obs benchmark [--window S] [--settle S] [--scene NAME] "
             "[--keep-recording] [--json]")
    opts = {"window_s": ob.DEFAULT_WINDOW_S, "settle_s": ob.DEFAULT_SETTLE_S,
            "scene": obs_ws.STINT_SCENE, "keep_recording": False, "json": False}
    it = iter(rest)
    for arg in it:
        if arg in ("--keep-recording", "--json"):
            opts[arg[2:].replace("-", "_")] = True
        elif arg in ("--window", "--settle"):
            try:
                val = int(next(it))
            except (StopIteration, ValueError):
                raise ValueError(usage) from None
            floor = 10 if arg == "--window" else ob.MIN_SETTLE_S
            if val < floor:
                raise ValueError(f"{arg} must be at least {floor} s")
            opts["window_s" if arg == "--window" else "settle_s"] = val
        elif arg == "--scene":
            opts["scene"] = next(it, "") or ""
            if not opts["scene"]:
                raise ValueError(usage)
        else:
            raise ValueError(usage)
    return opts


def obs_benchmark_cmd(rest):
    """`racecast obs benchmark` (#584): measure the on-air feed at FULL and at ROBUST
    with a recording running, then persist the result for `racecast preflight`.
    Refuses while OBS streams or records; restores scene, tier and recording after."""
    _refuse_in_solo("OBS benchmark: it measures the stint feeds")
    import obs_benchmark as ob
    import obs_ws
    try:
        opts = _parse_benchmark_args(rest)
    except ValueError as exc:
        sys.exit(str(exc))
    if not _relay_http_ok():
        sys.exit(f"obs: relay not responding on port {_relay_port()}. Start it with a "
                 "live stint first.")
    session, note = obs_ws._connect("127.0.0.1", None, None, 10.0)
    if session is None:
        sys.exit(f"obs: benchmark needs OBS. {note}")
    relay_mod = _load_relay_module("relay/racecast-feeds.py")
    flags = {"youtube": (relay_mod.STREAMLINK_SERVE, relay_mod.STREAMLINK_SERVE_ROBUST),
             "twitch": (relay_mod.STREAMLINK_TWITCH, relay_mod.STREAMLINK_TWITCH_ROBUST)}
    total = 2 * (opts["window_s"] + opts["settle_s"])
    print(f"obs: benchmark on the on-air feed, about {total} s plus two reconnects. "
          "The feed reconnects twice; do not run this on air.")
    try:
        record = ob.run(_BenchmarkRelay(), session, _runtime_base_dir(), flags=flags,
                        scene=opts["scene"], window_s=opts["window_s"],
                        settle_s=opts["settle_s"], keep_recording=opts["keep_recording"],
                        progress=print)
    except ob.BenchmarkRefused as exc:
        sys.exit(f"obs: benchmark refused. {exc}")
    except Exception as exc:                          # noqa: BLE001  operator-facing exit
        sys.exit(f"obs: benchmark failed. {exc}")
    finally:
        session.close()
    print(json.dumps(record, indent=2) if opts["json"] else ob.render(record, time.time()))


def resolve_device_selection(devices, token):
    """Map a user token to a device value. token: "" -> (None,None) (skip/leave);
    a 1-based index; a case-insensitive name substring; or an exact value. Returns
    (value, None) or (None, error)."""
    token = (token or "").strip()
    if not token:
        return None, None
    if token.isdigit():
        i = int(token)
        if 1 <= i <= len(devices):
            return devices[i - 1]["value"], None
        return None, f"index {i} out of range (1..{len(devices)})"
    for d in devices:                                   # exact value first
        if d["value"] == token:
            return d["value"], None
    matches = [d for d in devices if token.lower() in d.get("name", "").lower()]
    if len(matches) == 1:
        return matches[0]["value"], None
    if not matches:
        return None, f"no device matches {token!r}"
    return None, f"{token!r} is ambiguous ({len(matches)} matches)"


def device_name_for(devices, value):
    """The listed name of the device whose value is `value`, or None. device-scan and
    the Control Center store it as RACECAST_MIC_NAME so the relay can re-find a mic
    whose OS id changed (#668). Pure."""
    for d in devices or ():
        if value and d.get("value") == value:
            return d.get("name") or None
    return None


def _parse_device_scan_args(rest):
    """(webcam_token_or_None, capture_token_or_None, mic_token_or_None,
    tyres_token_or_None, radio_output_token_or_None). Anything but --webcam/--capture/
    --mic/--tyres/--radio-output is a usage error."""
    webcam = None
    capture = None
    mic = None
    tyres = None
    radio_output = None
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg == "--webcam" and i + 1 < len(rest):
            webcam = rest[i + 1]
            i += 2
        elif arg == "--capture" and i + 1 < len(rest):
            capture = rest[i + 1]
            i += 2
        elif arg == "--mic" and i + 1 < len(rest):
            mic = rest[i + 1]
            i += 2
        elif arg == "--tyres" and i + 1 < len(rest):
            tyres = rest[i + 1]
            i += 2
        elif arg == "--radio-output" and i + 1 < len(rest):
            radio_output = rest[i + 1]
            i += 2
        else:
            raise ValueError(
                "usage: racecast device-scan [--webcam VAL] [--capture VAL] "
                "[--mic VAL] [--tyres VAL] [--radio-output VAL]")
    return webcam, capture, mic, tyres, radio_output


def radio_output_choices(devices):
    """Playback devices keyed by NAME, which is what ffplay opens; the system default
    keeps its value "default". Pure."""
    return [{"name": d["name"], "value": "default" if d["value"] == "default" else d["name"]}
            for d in devices or () if d.get("name")]


def device_scan_cmd(rest):
    """`racecast device-scan [--webcam VAL] [--capture VAL] [--mic VAL] [--tyres VAL]
    [--radio-output VAL]`.
    Enumerate the OBS video-capture devices and microphones available to this
    machine (via a throwaway-scene OBS probe, no collection needs importing), then
    write the operator's picks to the machine .env as RACECAST_WEBCAM/RACECAST_CAPTURE/
    RACECAST_MIC/RACECAST_TYRES_CAPTURE (#304, mic added in #307, tyres added in the
    solo Commentary HUD plan). VAL is a 1-based list index (into its own list, video
    indices for --webcam/--capture/--tyres, mic indices for --mic), a case-insensitive
    name substring, or an exact device value; blank/omitted leaves that slot untouched.
    --tyres resolves against the SAME enumerated video device list as --webcam/--capture.
    Leave it unset, or pick the capture card itself, when one card carries the game:
    setup-assets then crops the tyres/fuel widget from the capture card's source (#597);
    only a different device creates a second input. --radio-output (Windows) stores the
    playback device of the driver radio's voice as RACECAST_RADIO_OUTPUT. Without flags
    and on a TTY it prompts interactively; headless it just lists the devices and hints
    at the flags (never blocks on input())."""
    import obs_ws
    try:
        webcam_tok, capture_tok, mic_tok, tyres_tok, radio_tok = _parse_device_scan_args(rest)
    except ValueError as exc:
        sys.exit(str(exc))
    res = obs_ws.probe_device_options()
    devices, note = res["devices"], res["note"]
    mics, mic_note = res["mic"], res["mic_note"]
    outputs = radio_output_choices(res["output"])
    if not devices and not mics and not outputs:
        sys.exit(f"device-scan: {note or mic_note or 'no devices found'}. "
                 "Start OBS with obs-websocket enabled, then retry.")
    if devices:
        print("Available video devices:")
        for i, d in enumerate(devices, start=1):
            print(f"  {i}. {d['name']}")
    if mics:
        print("Available microphones:")
        for i, d in enumerate(mics, start=1):
            print(f"  {i}. {d['name']}")
    if outputs:
        print("Available playback devices (driver radio voice):")
        for i, d in enumerate(outputs, start=1):
            print(f"  {i}. {d['name']}")
    if all(tok is None for tok in (webcam_tok, capture_tok, mic_tok, tyres_tok, radio_tok)):
        if not sys.stdin.isatty():
            print("racecast: pass --webcam VAL, --capture VAL, --mic VAL, --tyres VAL "
                 "and/or --radio-output VAL to select one (non-interactive session).")
            return None
        webcam_tok = input("Webcam [index/name, blank=skip]: ")
        capture_tok = input("Capture [index/name, blank=skip]: ")
        mic_tok = input("Mic [index/name, blank=skip]: ")
        tyres_tok = input("Tyres/fuel capture, only for a second card "
                          "[index/name, blank=skip; unset = crop of the capture card]: ")
        if outputs:
            radio_tok = input("Driver radio voice output [index/name, blank=skip]: ")
    errors = []
    webcam_val, werr = resolve_device_selection(devices, webcam_tok or "")
    if werr:
        errors.append(f"webcam: {werr}")
    capture_val, cerr = resolve_device_selection(devices, capture_tok or "")
    if cerr:
        errors.append(f"capture: {cerr}")
    mic_val, mierr = resolve_device_selection(mics, mic_tok or "")
    if mierr:
        errors.append(f"mic: {mierr}")
    tyres_val, terr = resolve_device_selection(devices, tyres_tok or "")
    if terr:
        errors.append(f"tyres: {terr}")
    radio_val, rerr = resolve_device_selection(outputs, radio_tok or "")
    if rerr:
        errors.append(f"radio output: {rerr}")
    if errors:
        sys.exit("device-scan: " + "; ".join(errors))
    updates = {}
    if webcam_val is not None:
        updates["RACECAST_WEBCAM"] = webcam_val
    if capture_val is not None:
        updates["RACECAST_CAPTURE"] = capture_val
    if mic_val is not None:
        updates["RACECAST_MIC"] = mic_val
        mic_name = device_name_for(mics, mic_val)
        if mic_name:
            updates["RACECAST_MIC_NAME"] = mic_name
    if tyres_val is not None:
        updates["RACECAST_TYRES_CAPTURE"] = tyres_val
    if radio_val is not None:
        updates["RACECAST_RADIO_OUTPUT"] = radio_val
    if not updates:
        print("device-scan: nothing to write (no selection made).")
        return None
    res = env_upsert_data(updates)
    if not res.get("ok"):
        sys.exit(f"device-scan: {res.get('error')}")
    print(f"device-scan: wrote {', '.join(sorted(updates))} to .env.")
    if set(updates) - {"RACECAST_RADIO_OUTPUT"}:
        print("Re-run `racecast setup` to bake these into the OBS collection.")
    if radio_val is not None:
        print("Restart the relay to play the driver radio voice on that device.")
    return None


_PS_HOST_RE = re.compile(r"^[A-Za-z0-9.\-]{1,253}\Z")   # mirrors ui_ops._HOST_RE


def ps_ip_write_data(ip, path=None):
    """Validate + upsert the PS4/PS5 IP into the machine .env as
    RACECAST_GT7_PS_IP. `path` is a test seam (mirrors env_upsert_data's)."""
    ip = (ip or "").strip()
    if not _PS_HOST_RE.match(ip):
        return {"ok": False, "error": f"invalid host/IP: {ip!r}"}
    return env_upsert_data({"RACECAST_GT7_PS_IP": ip}, path=path)


def gt7_forward_write_data(text, path=None):
    """Validate + upsert the GT7 forward targets (#1130) into the machine .env as
    RACECAST_GT7_FORWARD; an empty text clears them. `path` is a test seam."""
    import gt7_forward
    targets, errors = gt7_forward.parse(text if isinstance(text, str) else "")
    if errors:
        return {"ok": False, "error": "; ".join(errors)}
    value = gt7_forward.format_targets(targets)
    result = env_upsert_data({gt7_forward.ENV_NAME: value}, path=path)
    return dict(result, value=value) if result.get("ok") else result


FEED_ARM_ENV = "RACECAST_MANUAL_FEED_ARM"


def feed_arm_write_data(mode, path=None):
    """Store the feed arming mode (#1325) in the machine .env as the relay's
    RACECAST_MANUAL_FEED_ARM flag: `auto` writes off, `manual` writes on (never the
    old template's 1, which the Control Center flags). A real environment value
    still wins at relay start. `path` is a test seam."""
    flags = {"auto": "off", "manual": "on"}
    if not isinstance(mode, str) or mode not in flags:
        return {"ok": False, "error": "feed arming is auto or manual"}
    result = env_upsert_data({FEED_ARM_ENV: flags[mode]}, path=path)
    return dict(result, mode=mode) if result.get("ok") else result


def _parse_gt7_discover_args(rest):
    """Return (save, print_only, timeout, pick). Raises ValueError on bad input."""
    usage = ("usage: racecast gt7-discover [--save] [--print] "
             "[--timeout N] [--pick INDEX]")
    save = print_only = False
    timeout = 4.0
    pick = None
    it = iter(rest)
    for tok in it:
        if tok == "--save":
            save = True
        elif tok == "--print":
            print_only = True
        elif tok == "--timeout":
            try:
                timeout = float(next(it))
            except (StopIteration, ValueError):
                raise ValueError(f"--timeout needs a number. {usage}") from None
        elif tok == "--pick":
            try:
                pick = next(it)
            except StopIteration:
                raise ValueError(f"--pick needs an index. {usage}") from None
        else:
            raise ValueError(f"unknown flag {tok!r}. {usage}")
    return save, print_only, timeout, pick


def gt7_discover_cmd(rest):
    """`racecast gt7-discover [--save] [--print] [--timeout N] [--pick I]`. Find the
    PS4/PS5 running GT7 on the LAN (reuses a running relay's latched console when up,
    else a broadcast scan) and write its IP to RACECAST_GT7_PS_IP. --save skips the
    prompt (for non-TTY); --print never writes; --pick selects when several are found."""
    try:
        save, print_only, timeout, pick = _parse_gt7_discover_args(rest)
    except ValueError as exc:
        sys.exit(str(exc))
    res = resolve_console(timeout=timeout)
    consoles, note = res["consoles"], res["note"]
    if res["from_relay"]:
        print(f"Using console latched by the running relay: {consoles[0]}")
    if not consoles:
        print(f"gt7-discover: {note}")
        return None
    if len(consoles) == 1:
        chosen = consoles[0]
        print(f"Found PlayStation: {chosen}")
    else:
        print("Found PlayStations:")
        for i, ip in enumerate(consoles, start=1):
            print(f"  {i}. {ip}")
        if pick is None:
            if not sys.stdin.isatty():
                print("gt7-discover: pass --pick INDEX to choose one "
                      "(non-interactive session).")
                return None
            pick = input(f"Pick [1-{len(consoles)}, blank=cancel]: ").strip()
        if not pick:
            print("gt7-discover: cancelled.")
            return None
        try:
            chosen = consoles[int(pick) - 1]
        except (ValueError, IndexError):
            sys.exit(f"gt7-discover: invalid selection {pick!r}.")
    if print_only:
        return None
    if not save and sys.stdin.isatty():
        ans = input(f"Save {chosen} to RACECAST_GT7_PS_IP? [Y/n]: ").strip().lower()
        if ans in ("n", "no"):
            print("gt7-discover: not saved.")
            return None
    elif not save:
        print(f"gt7-discover: found {chosen} (pass --save to write it to .env).")
        return None
    out = ps_ip_write_data(chosen)
    if not out.get("ok"):
        sys.exit(f"gt7-discover: {out.get('error')}")
    print(f"gt7-discover: wrote RACECAST_GT7_PS_IP={chosen} to .env.")
    print("Restart the relay (`racecast relay restart`) to apply.")
    return None


def _active_sheet_url():
    """The active league's Google-Sheet edit URL, or '' when no profile resolves
    or its SHEET_ID is unset. Tolerant: any resolution failure -> ''."""
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    sheet_id = _active_sheet_id(root, _runtime_base_dir(), _active_profile_name())
    return pcfg.sheet_edit_url(sheet_id)


def _sheet_url_or_exit():
    url = _active_sheet_url()
    if not url:
        sys.exit("sheet: no SHEET_ID set for the active profile. Set it in "
                 "profiles/<name>/profile.env (racecast profile show).")
    return url


def sheet_url_cmd(_rest):
    """Print the active league's Google-Sheet edit URL (built from SHEET_ID)."""
    print(_sheet_url_or_exit())


def sheet_open_cmd(_rest):
    """Open the active league's Google Sheet in the default browser."""
    _open_url(_sheet_url_or_exit())


def _telemetry_rec_dir():
    return os.path.join(_runtime_dir(), "telemetry-recordings")


def _relay_record_call(verb):
    """GET /telemetry/record/<verb> on the local relay; None when unreachable or 404."""
    try:
        return http_util.get_json(
            f"http://127.0.0.1:{_relay_port()}/telemetry/record/{verb}", timeout=5)
    except Exception:
        return None


def _relay_record_status():
    """The running relay's telemetry.record block from /status, or None."""
    try:
        st = http_util.get_json(f"http://127.0.0.1:{_relay_port()}/status", timeout=3)
    except Exception:
        return None
    return ((st or {}).get("telemetry") or {}).get("record")


def _foreign_relay_profile():
    """The profile a reachable relay runs under when it is not the active one, else ""."""
    running = _running_relay_profile()
    if running and running != (_active_profile_name() or "") and _relay_http_ok():
        return running
    return ""


def _recording_sort_key(row):
    """(started_ts, mtime): mtime breaks the tie between recordings started in the same second."""
    import datetime
    try:
        started = datetime.datetime.fromisoformat(row["started"]).timestamp()
    except (TypeError, ValueError):
        started = float("-inf")
    try:
        mtime = os.path.getmtime(row["path"])
    except OSError:
        mtime = 0.0
    return (started, mtime)


def _find_recording(rec_dir, name):
    """Path of the recording `name` (file name, stem or 'latest') in rec_dir, or None.
    Only names list_recordings found in rec_dir match, so a path never resolves."""
    import gt7_recording as gr
    rows = gr.list_recordings(rec_dir)
    if name == "latest" and rows:
        return max(rows, key=_recording_sort_key)["path"]
    for row in rows:
        if name in (row["name"], gr.recording_stem(row["path"])):
            return row["path"]
    return None


def _resolve_recording(rec_dir, name):
    path = _find_recording(rec_dir, name)
    if path is None:
        sys.exit(f"no recording named {name!r} in {rec_dir} (see 'racecast telemetry list')")
    return path


def _ai_source(name, profile_root, machine, profile):
    import ai_control
    import ai_package
    import dataclasses
    import gt7_laps
    import gt7_tracks
    import gt7_track_definitions as td

    rec_dir = os.path.join(profile_root, "telemetry-recordings")
    path = _find_recording(rec_dir, name)
    if path is None:
        raise ai_control.ControlError(
            "not_found", "Recording not found in the active profile"
        )
    bundled = resource_path("assets/gt7")
    idx = gt7_laps.cached(path, machine, bundled)
    if idx is None:
        raise ai_control.ControlError(
            "unindexed",
            "Run racecast telemetry index for this profile before preparing analysis",
        )
    source = ai_package.load_source(rec_dir, os.path.basename(path), idx)
    context_rows = []
    for session in sorted({r["session"] for r in idx["laps"]}):
        context_rows.extend(ai_package._rows(source, session))
    joined = dict(idx, laps=context_rows, context_snapshot=source.context)
    tracks = gt7_tracks.TrackDB.load(machine, bundled)
    store = td.Store(machine, resource_path("assets/gt7/track-definitions"))
    try:
        joined = td.annotate_index(joined, source.context["data"], store, tracks, idx)
    except (ValueError, OSError, KeyError):
        joined["track_definition_error"] = "Optional track definitions unavailable"
    return dataclasses.replace(source, index=joined)



def _ai_enrich_source(source, session, laps):
    """Replay bounded offline shift detail only for the selected usable laps."""
    import gt7_recording
    import copy
    import dataclasses

    index = copy.deepcopy(source.index)
    snapshots = index.setdefault("shift_reference_snapshots", {})
    for row in index["laps"]:
        if row["session"] != session or row["lap"] not in laps:
            continue
        try:
            analysis = _telemetry_shift_analysis(source.path, index, row)
            row["shift_analysis"] = analysis
            snapshots[analysis["reference_id"]] = copy.deepcopy(analysis["reference"])
        except (OSError, ValueError, KeyError, gt7_recording.RecordingError) as exc:
            row["shift_analysis"] = {
                "unavailable": True,
                "error": _telemetry_reason(exc),
            }
    return dataclasses.replace(source, index=index)

def _ai_controller():
    import ai_control

    profile = _active_profile_name() or ""
    machine = _runtime_base_dir()
    root = _profile_runtime(machine, profile)
    import ai_reports

    return ai_control.Controller(
        machine,
        root,
        profile,
        lambda name: _ai_source(name, root, machine, profile),
        validate=ai_reports.validate,
        enrich_source=_ai_enrich_source,
    )


def ai_request_data(operation, payload=None):
    import ai_control
    import ai_agents
    import ai_jobs
    import ai_package

    payload = {} if payload is None else payload
    try:
        control = _ai_controller()
        if (
            operation not in ("settings", "settings-save", "probe")
            and payload.get("profile", control.profile) != control.profile
        ):
            raise ai_control.ControlError(
                "profile_changed",
                "Active profile changed; select it explicitly and reload analysis",
            )
        if operation == "settings":
            return dict(control.settings.read(), ok=True)
        if operation == "settings-save":
            return dict(control.settings.save(payload), ok=True)
        if operation == "probe":
            cfg = next(
                (
                    a
                    for a in control.settings.read()["agents"]
                    if a["id"] == payload.get("id")
                ),
                None,
            )
            if cfg is None:
                raise ai_control.ControlError(
                    "invalid_selection", "Choose a registered agent configuration"
                )
            adapter = ai_agents.Adapter(cfg)
            result = adapter.probe()
            result["model_suggestions"] = adapter.discover_models()
            return dict(result, ok=True, id=cfg["id"])
        if operation == "selection":
            return control.selection(payload.get("rec"))
        if operation == "references":
            return control.references(payload.get("rec"), payload.get("session"))
        if operation == "preview":
            return control.preview(payload)
        if operation == "start":
            return control.start(payload)
        if operation == "status":
            return control.status()
        if operation == "job":
            return control.job(payload.get("id"))
        if operation == "history":
            return control.history(payload.get("rec"))
        if operation == "export":
            return control.export(
                payload.get("id"), payload.get("format"), origin=payload.get("origin")
            )
        if operation == "package-export":
            return control.export_preview(payload)
        if operation == "cancel":
            return control.cancel(payload.get("id"))
        raise ai_control.ControlError("invalid_selection", "Unknown analysis operation")
    except (
        ai_control.ControlError,
        ai_agents.AgentError,
        ai_jobs.JobError,
        ai_package.PackageError,
    ) as exc:
        return {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
    except Exception:
        return {
            "ok": False,
            "error": {
                "code": "preparation_failed",
                "message": "Analysis preparation failed; inspect the recording/index/context",
            },
        }


def telemetry_ui_cmd(rest):
    """Open the archive workspace through the common local UI service."""
    if any(arg != "--no-browser" for arg in rest):
        sys.exit("usage: racecast telemetry ui [--no-browser] [--profile NAME]")
    from urllib.parse import urlencode
    profile = _telemetry_launch_profile or _active_profile_name()
    destination = "/telemetry" + ("?" + urlencode({"profile": profile}) if profile else "")
    return run_ui(rest, open_browser="--no-browser" not in rest, destination=destination)



def telemetry_analyze_cmd(rest):
    import argparse

    ap = argparse.ArgumentParser(prog="racecast telemetry analyze")
    ap.add_argument("name", nargs="?", help="recording name or stem")
    ap.add_argument("--session", type=int, help="completed GT7 session number")
    ap.add_argument("--laps", help="comma-separated completed lap numbers")
    ap.add_argument("--agent", help="named machine agent configuration ID")
    ap.add_argument("--model", help="explicit model name, no fallback")
    ap.add_argument(
        "--template", choices=("driving-technique", "consistency", "session-overview")
    )
    ap.add_argument("--goal", default="", help="practice goal")
    ap.add_argument("--questions", default="", help="additional questions")
    ap.add_argument("--language", help="report language, default UI language")
    ap.add_argument(
        "--reference",
        action="append",
        default=[],
        help="explicit recording:session:lap reference",
    )
    ap.add_argument(
        "--start", action="store_true", help="explicitly start the confirmed analysis"
    )
    ap.add_argument("--confirm-preview", help="fingerprint from a reviewed preview")
    ap.add_argument(
        "--status", action="store_true", help="show machine-wide analysis status"
    )
    ap.add_argument(
        "--cancel", metavar="JOB_ID", help="cancel the owned analysis process tree"
    )
    args = ap.parse_args(rest)
    if args.status or args.cancel:
        result = ai_request_data(
            "cancel" if args.cancel else "status", {"id": args.cancel}
        )
    else:
        if not args.name or args.session is None:
            ap.error("recording and --session are required")
        try:
            refs = []
            for value in args.reference:
                name, session, lap = value.rsplit(":", 2)
                refs.append(dict(rec=name, session=int(session), lap=int(lap)))
            payload = dict(
                rec=args.name,
                session=args.session,
                agent=args.agent,
                goal=args.goal,
                questions=args.questions,
                references=refs,
            )
            if args.laps:
                payload["laps"] = [int(n) for n in args.laps.split(",")]
        except ValueError:
            ap.error("laps/references require numeric session and lap identifiers")
        for key in ("model", "template", "language", "confirm_preview"):
            value = getattr(args, key)
            if value is not None:
                payload[key] = value
        if args.start:
            import ai_control
            import ai_jobs

            ai_jobs.interrupt_on_termination()
            try:
                result = _ai_controller().start(payload, background=False)
            except ai_control.ControlError as exc:
                result = {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
        else:
            result = ai_request_data("preview", payload)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if not result.get("ok"):
        sys.exit(1)


def telemetry_replay_cmd(rest):
    """Control a replay in the active profile's running relay."""
    import argparse
    from urllib.parse import urlencode
    parser = argparse.ArgumentParser(prog="racecast telemetry replay")
    parser.add_argument("action", choices=("start", "stop", "status"))
    parser.add_argument("name", nargs="?")
    parser.add_argument("--speed", type=float, default=1.0, help="Playback speed, > 0 and <= 100")
    parser.add_argument("--from", dest="skip", type=float, default=0.0, help="Start position in minutes")
    parser.add_argument("--on-air", action="store_true", help="Confirm replay reaches the streaming HUD")
    args = parser.parse_args(rest)
    if _foreign_relay_profile():
        sys.exit("telemetry replay refused: relay runs another profile")
    query = {}
    if args.action == "start":
        if not args.name:
            parser.error("start requires a recording name or latest")
        if args.name == "latest":
            import gt7_recording
            rows = [r for r in gt7_recording.list_recordings(_telemetry_rec_dir()) if not r["partial"]]
            if not rows:
                sys.exit("No finalized recordings in the active profile")
            args.name = max(rows, key=_recording_sort_key)["name"]
        query = {"name": args.name, "speed": args.speed, "from": args.skip,
                 "on-air": "1" if args.on_air else "0"}
    elif args.name:
        parser.error("stop and status take no recording name")
    try:
        out = http_util.get_json(
            f"http://127.0.0.1:{_relay_port()}/telemetry/replay/{args.action}?" + urlencode(query), timeout=15)
    except Exception as exc:
        try:
            error = json.load(exc).get("error")
        except (ValueError, TypeError, AttributeError, OSError):
            error = None
        sys.exit(error or "Telemetry replay unavailable: start the solo POV relay first")
    if out.get("error"):
        sys.exit(out["error"])
    print(json.dumps(out, ensure_ascii=True))


def telemetry_import_data(filename):
    """Validate and exclusively copy one capture and its optional lap index."""
    import shutil
    from pathlib import Path
    import gt7_recording
    source = Path(filename)
    if source.suffix != ".gt7rec" or source.is_symlink() or not source.is_file():
        raise ValueError("Import requires a regular .gt7rec recording")
    gt7_recording.Recording(str(source))
    root = Path(_telemetry_rec_dir())
    if root.is_symlink():
        raise ValueError("Recording directory must not be a symlink")
    root.mkdir(parents=True, exist_ok=True)
    target = root / source.name
    sidecar = source.with_suffix(".laps.json")
    destination = target.with_suffix(".laps.json")
    if target.exists() or target.is_symlink() or Path(str(target) + ".part").exists() or destination.exists() or destination.is_symlink():
        raise ValueError("A recording or lap index with this name already exists")
    if sidecar.is_symlink():
        raise ValueError("Lap index must not be a symlink")
    created = []
    try:
        for src, dst in [(source, target)] + ([(sidecar, destination)] if sidecar.is_file() else []):
            with dst.open("xb") as out:
                created.append(dst)
                with src.open("rb") as inp:
                    shutil.copyfileobj(inp, out)
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return {"ok": True, "name": target.name}


def telemetry_import_cmd(rest):
    import argparse
    parser = argparse.ArgumentParser(prog="racecast telemetry import")
    parser.add_argument("file", help="Local .gt7rec recording to copy into the active profile")
    args = parser.parse_args(rest)
    try:
        out = telemetry_import_data(args.file)
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit("Unreadable telemetry recording header")
    print(json.dumps(out, ensure_ascii=True))


def telemetry_record_cmd(rest):
    """Start, stop or report the relay's telemetry recording."""
    verb = rest[0] if rest else None
    if verb not in ("start", "stop", "status"):
        sys.exit("usage: racecast telemetry record start|stop|status")
    foreign = _foreign_relay_profile()
    if foreign:
        sys.exit(f"telemetry recording refused: the relay runs profile {foreign!r}, "
                 f"not the active profile {_active_profile_name() or ''!r}")
    out = _relay_record_status() if verb == "status" else _relay_record_call(verb)
    if out is None:
        sys.exit("telemetry recording unavailable: the relay is not running, or the "
                 "active profile is not a solo POV broadcast")
    state = "recording" if out.get("active") else "off"
    print(f"telemetry recording: {state}" + (f" -> {out['file']}" if out.get("file") else ""))
    if out.get("error"):
        print(f"error: {out['error']}")


def telemetry_list_cmd(_rest):
    """List the active profile's recordings. Lap count and duration come from a valid lap
    index; only a recording without one is replayed."""
    import gt7_recording as gr
    rec_dir = _telemetry_rec_dir()
    rows = gr.list_recordings(rec_dir)
    base, bundled = _runtime_base_dir(), resource_path("assets/gt7")
    version = _telemetry_data_version()
    for row in rows:
        idx = _telemetry_cached_brief(row["path"], base, bundled, version)
        if idx is not None and idx.get("start_ts") is not None and idx.get("end_ts") is not None:
            row["laps"], row["duration_s"] = len(idx["laps"]), idx["end_ts"] - idx["start_ts"]
            continue
        try:
            row["laps"], row["duration_s"] = gr.replay_counts(row["path"])
        except (gr.RecordingError, OSError):    # e.g. the relay finalised a .part meanwhile
            row["laps"] = 0
    foreign = _foreign_relay_profile()
    note = f"note: the relay runs profile {foreign!r}, its recordings are not listed here"
    if not rows:
        print(f"no telemetry recordings in {rec_dir}")
        if foreign:
            print(note)
        return
    open_file = None if foreign else (_relay_record_status() or {}).get("file")
    total = 0
    for row in rows:
        total += row["size"]
        mark = ("recording" if open_file and row["name"].startswith(open_file)
                else "unclosed" if row["partial"] else "")
        print(f"{gr.recording_stem(row['path'])}  {row['size'] / 1e6:7.1f} MB  "
              f"{row['duration_s'] / 60:6.1f} min  {row['laps']:4d} laps  {mark}".rstrip())
    print(f"{len(rows)} recording(s), {total / 1e6:.1f} MB in {rec_dir}")
    if foreign:
        print(note)


def telemetry_index_cmd(rest):
    """Build the lap index of every closed recording of the active profile that has none."""
    if rest:
        sys.exit("usage: racecast telemetry index")
    built, failed = [0], []

    def report(stem, idx, exc):
        if exc is not None:
            failed.append(stem)
            print(f"{stem}: not indexed ({_telemetry_reason(exc)})", flush=True)
        else:
            built[0] += 1
            print(f"{stem}: {len(idx['laps'])} laps", flush=True)
    _telemetry_pool_indexes(_telemetry_rec_dir(), True, report=report)
    # The last line names every failure: the Control Center reads only the output's tail.
    print(f"{built[0]} recording(s) indexed"
          + (f", {len(failed)} failed: {', '.join(failed)}" if failed else ""))
    if failed:
        sys.exit(1)


def telemetry_export_cmd(rest):
    """Export one recording to samples.csv + laps.csv."""
    import argparse
    import gt7_export as gx
    import gt7_recording as gr
    ap = argparse.ArgumentParser(prog="racecast telemetry export")
    ap.add_argument("name", help="recording name, its stem, or 'latest'")
    ap.add_argument("--out", help="output directory (default: <recording>/ next to it)")
    ap.add_argument("--all", action="store_true",
                    help="keep menu, pause and loading packets")
    ap.add_argument("--diagnostics", action="store_true", help="write uncertain raw fields separately to diagnostics.csv")
    ap.add_argument("--excel", action="store_true",
                    help="semicolon + decimal comma + BOM for a German Excel")
    args = ap.parse_args(rest)
    rec_dir = _telemetry_rec_dir()
    path = _resolve_recording(rec_dir, args.name)
    out_dir = args.out or os.path.join(rec_dir, gr.recording_stem(path))
    tracks, cars = _telemetry_dbs()
    try:
        analysis = _telemetry_with_shifts(_telemetry_with_context(_telemetry_full_index(path), path), path)
        res = gx.export_csv(path, out_dir, include_all=args.all, excel=args.excel,
                            cars=cars, tracks=tracks, key=_telemetry_track_key(path), diagnostics=args.diagnostics,
                            track_analysis=analysis, shift_analysis=analysis)
    except Exception as e:  # noqa: BLE001  a damaged file or a full disk ends in one line, not a traceback
        sys.exit(f"could not export {os.path.basename(path)}: {_telemetry_reason(e)}")
    print(f"wrote {res['samples']} samples and {res['laps']} laps to {res['dir']}")
    if res["dropped"]:
        print(f"note: {res['dropped']} packets were dropped while recording")
    if res.get('context_error'):
        print('note: ' + res['context_error'])


def _telemetry_delete_path(rec_dir,path):
    """Serialize source deletion with machine-wide analysis admission."""
    import ai_jobs
    import gt7_context
    import gt7_recording
    lease=ai_jobs.Lease(_runtime_base_dir())
    try:lease.acquire()
    except ai_jobs.JobError:return 'An AI analysis is running; cancel it or wait before deleting recordings',[]
    try:
        try:identity=gt7_context.source_identity(path)
        except (OSError,ValueError,gt7_recording.RecordingError):identity=None
        return _telemetry_delete_path_locked(rec_dir,path,identity)
    finally:lease.close()


def _telemetry_delete_path_locked(rec_dir, path, analysis_identity):
    """Delete the recording at `path`, its export folder and its lap index. Returns
    (error, notes): `error` is the refusal or failure text (None on success), `notes` name
    leftovers that could not be removed. Shared by the CLI and the Control Center."""
    import gt7_laps
    import gt7_recording as gr
    name = os.path.basename(path)
    open_file = _relay_open_file()
    if open_file and name.startswith(open_file):
        return (f"{name} is currently recording; stop it first "
                "('racecast telemetry record stop')"), []
    stem = gr.recording_stem(path)
    export_dir = os.path.join(rec_dir, stem)
    try:
        os.remove(path)
        if os.path.isdir(export_dir):
            shutil.rmtree(export_dir)
    except OSError as e:
        return f"could not delete {name}: {e.strerror}", []
    with _TELEMETRY_LOCK:
        _TELEMETRY_MEMO.pop(path, None)
        _TELEMETRY_BUILD_LOCKS.pop(path, None)
    notes = []
    tmp_prefix = stem + gt7_laps.CACHE_SUFFIX[:-len(".json")] + "-"
    try:
        leftovers = [os.path.join(rec_dir, f) for f in os.listdir(rec_dir)
                     if f.startswith(tmp_prefix) and f.endswith(".tmp")]
    except OSError as e:
        leftovers = []
        notes.append(f"could not look for {tmp_prefix}*.tmp files: {e.strerror}")
    try:
        import gt7_context
        gt7_context.delete_recording(path)
    except (OSError, ValueError) as exc:
        notes.append('could not remove recording context: ' + _telemetry_reason(exc))
    import gt7_track_pick
    for f in [gt7_laps.cache_path(path), gt7_track_pick.sidecar_path(path)] + leftovers:
        try:
            os.remove(f)
        except FileNotFoundError:
            pass  # never indexed
        except OSError as e:
            notes.append(f"could not remove {os.path.basename(f)}: {e.strerror}")
    try:
        import ai_reports
        ai_reports.delete_recording_analyses(os.path.dirname(os.path.abspath(rec_dir)),analysis_identity,os.path.basename(path))
    except (OSError,ValueError) as exc:
        notes.append('could not remove recording analyses: '+_telemetry_reason(exc))
    return None, notes


def telemetry_delete_cmd(rest):
    """Delete one recording, its export folder and its lap index."""
    if len(rest) != 1:
        sys.exit("usage: racecast telemetry delete <name>")
    rec_dir = _telemetry_rec_dir()
    path = _resolve_recording(rec_dir, rest[0])
    error, notes = _telemetry_delete_path(rec_dir, path)
    if error:
        sys.exit(error)
    print(f"deleted {os.path.basename(path)}")
    for note in notes:
        print(f"note: {note}")


def telemetry_delete_data(rec):
    """The Control Center's delete: one recording of the active profile by name, the same
    as `racecast telemetry delete`. {ok, deleted, notes} or {ok: False, error}; the error
    never carries a machine path. Never raises."""
    try:
        rec_dir = _telemetry_rec_dir()
        # exact names only: the CLI's 'latest' shortcut has no place in a delete request
        path = _find_recording(rec_dir, rec) if rec != "latest" else None
        if not path:
            return {"ok": False, "error": f"no recording named {rec!r}"}
        error, notes = _telemetry_delete_path(rec_dir, path)
        if error:
            return {"ok": False, "error": error}
        return {"ok": True, "deleted": os.path.basename(path), "notes": notes}
    except Exception as exc:  # noqa: BLE001  a route answers, it never raises
        return {"ok": False, "error": f"could not delete the recording: {type(exc).__name__}"}


_TELEMETRY_MEMO = {}          # path -> (stamp, lap index without traces), oldest first
_TELEMETRY_DERIVED_MEMO = {}
_TELEMETRY_DEFINITION_DBS = {}
TELEMETRY_MEMO_MAX = 4096    # a few KB per lap in memory; a list scan over every recording must fit
_TELEMETRY_LOCK = threading.Lock()      # guards the memo and the build-lock table
_TELEMETRY_BUILD_LOCKS = {}             # path -> Lock, so one recording is never indexed twice at once


def _telemetry_context_store(rec):
    import gt7_context as gc
    rec_dir = _telemetry_rec_dir()
    if rec in (None, ''):
        return gc.Store.prepared(rec_dir), None
    path = _find_recording(rec_dir, rec) if isinstance(rec, str) else None
    if not path:
        raise FileNotFoundError(2, 'recording not found')
    return gc.Store.for_recording(path), path


def _telemetry_context_response(store, path, before=None):
    import gt7_context as gc
    doc = store.read()
    result = {'ok': True, 'profile': _active_profile_name(), 'context': doc,
              'prepared': path is None, 'recording_active': False,
              'sessions': sorted(doc['data']['sessions'], key=int), 'service_hints': []}
    try:
        result['templates'] = gc.templates(_telemetry_rec_dir())['templates']
    except (OSError, ValueError) as exc:
        result['templates'], result['templates_error'] = {}, _telemetry_reason(exc)
    try:
        result['history'] = store.history(before=int(before) if before is not None else None)
    except (OSError, ValueError) as exc:
        result['history'], result['history_error'] = [], _telemetry_reason(exc)
    if path is not None:
        open_file = _relay_open_file()
        result['recording_active'] = bool(open_file and os.path.basename(path).startswith(open_file))
        idx = None if result['recording_active'] else _telemetry_cached_brief(
            path, _runtime_base_dir(), resource_path('assets/gt7'))
        if idx:
            result['sessions'] = sorted(set(result['sessions']) |
                                        {str(l['session']) for l in idx['laps']}, key=int)
            result['service_hints'] = [dict(session=l['session'], lap=l['lap'],
                                           events=l.get('service_events', []),
                                           start_t_s=l['start_t_s'], end_t_s=l['end_t_s'])
                                       for l in idx['laps'] if l.get('lap_role') == 'pit' or l.get('service_events')]
    if not result['sessions']:
        result['sessions'] = ['1']
    return result


def _telemetry_context_error(exc):
    import gt7_context as gc
    import gt7_recording as gr
    if isinstance(exc, gc.Conflict):
        return {'ok': False, 'error': str(exc), 'conflict': True}
    if isinstance(exc, FileNotFoundError):
        return {'ok': False, 'error': 'recording not found', 'not_found': True}
    if isinstance(exc, (ValueError, gr.RecordingError)):
        return {'ok': False, 'error': _telemetry_reason(exc), 'invalid': True}
    return {'ok': False, 'error': 'could not access context: ' + _telemetry_reason(exc)}


def telemetry_context_read_data(rec=None, before=None):
    """Context is editable even while the capture is being written; never replay in a request."""
    try:
        store, path = _telemetry_context_store(rec)
        return _telemetry_context_response(store, path, before)
    except Exception as exc:  # noqa: BLE001  a context failure must not hide raw telemetry
        return _telemetry_context_error(exc)


def telemetry_context_write_data(payload):
    import gt7_context as gc
    try:
        if not isinstance(payload, dict):
            raise ValueError('context request must be an object')
        if payload.get('profile') != _active_profile_name():
            raise gc.Conflict('active profile changed; reload before saving')
        store, path = _telemetry_context_store(payload.get('rec'))
        if payload.get('source_id') != store.source_id:
            raise gc.Conflict('recording identity changed; reload before saving')
        action = payload.get('action', 'save')
        expected = payload.get('expected_revision')
        if action == 'save':
            store.save(payload.get('data'), expected, payload.get('draft'))
        elif action == 'restore':
            store.restore(payload.get('revision'), expected)
        elif action in ('apply-template', 'copy-session'):
            doc = store.read()
            session = gc._number(payload.get('session', 1), 'session', True)
            if action == 'apply-template':
                template = gc.templates(_telemetry_rec_dir())['templates'].get(payload.get('template_id'))
                if template is None:
                    raise ValueError('template not found')
                data = gc.apply_template(doc['data'], template, session)
            else:
                source = gc._number(payload.get('source_session'), 'source session', True)
                data = gc.copy_session(doc['data'], source, session)
            store.save(data, expected, operation=action)
        elif action == 'select-track-variant':
            if path is None:
                raise ValueError('select sector variants on a recorded GT7 session')
            doc = store.read()
            selected = telemetry_track_definition_read_data(payload.get('rec'), payload.get('session'), payload.get('lap'))
            if not selected.get('ok'):
                raise ValueError(selected.get('error', 'sector definition unavailable'))
            definition = selected['definition']
            if payload.get('variant_id') not in {v['id'] for v in definition['variants']}:
                raise ValueError('selected larger-sector variant is unavailable')
            session = gc._number(payload.get('session'), 'session', True)
            if doc['data'].get('track_definition') is None:
                doc['data']['track_definition'] = {}
            choices = doc['data']['track_definition'].setdefault('selections', {})
            choices[str(session)] = {'layout_id': definition['layout_id'], 'reverse': definition['reverse'],
                                     'variant_id': payload['variant_id']}
            store.save(doc['data'], expected, doc.get('draft', {}), operation='select-track-variant')
        elif action == 'save-template':
            gc.save_template(_telemetry_rec_dir(), payload.get('template_id'), payload.get('name'),
                             payload.get('settings'), shift_reference=payload.get('shift_reference'))
        elif action == 'delete-template':
            gc.delete_template(_telemetry_rec_dir(), payload.get('template_id'))
        else:
            raise ValueError('unknown context action')
        return _telemetry_context_response(store, path)
    except Exception as exc:  # noqa: BLE001  no metadata error may escape a request
        return _telemetry_context_error(exc)


def _telemetry_definition_dbs():
    key = (_runtime_base_dir(), resource_path('assets/gt7'), _telemetry_data_version())
    with _TELEMETRY_LOCK:
        if key not in _TELEMETRY_DEFINITION_DBS:
            _TELEMETRY_DEFINITION_DBS.clear()
            _TELEMETRY_DEFINITION_DBS[key] = _telemetry_dbs()
        return _TELEMETRY_DEFINITION_DBS[key]


def _telemetry_with_definitions(result, data, path):
    import copy
    import gt7_recording
    import gt7_track_definitions as td
    tracks = _telemetry_definition_dbs()[0]
    store = _telemetry_definition_store()
    files = []
    for layout in sorted({r.get('track_id') for r in result['laps'] if r.get('track_id')}):
        identity = tracks.name(layout)
        if not identity:
            continue
        override = store.path(layout, identity['reverse'])
        for candidate in (override, os.path.join(store.bundled, os.path.basename(override))):
            try:
                files.append((candidate, *gt7_recording.file_signature(candidate)))
            except FileNotFoundError:
                files.append((candidate, None, None))
    stamp = _telemetry_stamp(path)
    key = (stamp, result.get('context_revision'),
           json.dumps(data, sort_keys=True), tuple(files))
    with _TELEMETRY_LOCK:
        cached = _TELEMETRY_DERIVED_MEMO.get(path)
    if cached is not None and cached[0] == key:
        output = dict(result, track_definition_snapshots=copy.deepcopy(cached[2]))
        derived = cached[1]
        output['laps'] = [dict(r, **copy.deepcopy(derived.get((r['session'], r['lap']), {}))) for r in result['laps']]
        if result.get('open_lap'):
            r = result['open_lap']
            output['open_lap'] = dict(r, **copy.deepcopy(derived.get((r['session'], r['lap']), {})))
        return output
    full = result if all(r.get('trace') for r in result['laps']) else _telemetry_cached_full(path)
    output = td.annotate_index(result, data, store, tracks, full)
    fields = {'track_definition_warnings', 'larger_sectors', 'corner_metrics', 'combination_metrics',
              'definition_fingerprint', 'sector_variant_id', 'track_definition'}
    rows = output['laps']+([output['open_lap']] if output.get('open_lap') else [])
    derived = {(r['session'], r['lap']): {k: copy.deepcopy(v) for k, v in r.items() if k in fields} for r in rows}
    with _TELEMETRY_LOCK:
        _TELEMETRY_DERIVED_MEMO.pop(path, None)
        _TELEMETRY_DERIVED_MEMO[path] = (key, derived, copy.deepcopy(output['track_definition_snapshots']))
        while len(_TELEMETRY_DERIVED_MEMO) > 64:
            del _TELEMETRY_DERIVED_MEMO[next(iter(_TELEMETRY_DERIVED_MEMO))]
    return output


def _telemetry_with_context(idx, path):
    """Join optional manual context without changing a memoized/rebuildable raw index."""
    import gt7_context as gc
    try:
        doc = gc.Store.for_recording(path).read()
        data, revision, error = doc['data'], doc['revision'], None
    except Exception as exc:  # noqa: BLE001  broken notes never discard captured laps
        data, revision, error = {}, None, _telemetry_reason(exc)
    snapshot = {k: v for k, v in doc.items() if k not in {'draft', 'operation'}} if error is None else None
    rows = idx['laps'] + ([idx['open_lap']] if idx.get('open_lap') else [])
    lookup = {(l['session'], l['lap']): l for l in rows}
    previous, annotated = {}, []
    for lap in rows:
        annotated.append(gc.annotate(data, lap, lap_lookup=lookup,
                                     previous_lap=previous.get(lap['session'])))
        previous[lap['session']] = lap['lap']
    result = dict(idx, laps=annotated[:len(idx['laps'])], context_revision=revision,
                  context_snapshot=snapshot)
    if idx.get('open_lap'):
        result['open_lap'] = annotated[-1]
    if error:
        result['context_error'] = error
        for lap in result['laps']:
            lap['context_warnings'].append('Saved context is unavailable')
    try:
        result = _telemetry_with_definitions(result, data, path)
    except Exception as exc:  # noqa: BLE001  optional markers never discard packet/context analysis
        result['track_definition_error'] = type(exc).__name__
    return result


def _telemetry_track_key(path):
    """The learned-assignment key "<profile>/<stem>", or None without an active profile."""
    import gt7_recording as gr
    name = _active_profile_name()
    return f"{name}/{gr.recording_stem(path)}" if name else None


def _telemetry_dbs():
    """(TrackDB, CarDB) for the lap index: the updated GT7 data when valid, else bundled."""
    import gt7_cars
    import gt7_data
    import gt7_tracks
    base, bundled = _runtime_base_dir(), resource_path("assets/gt7")
    return (gt7_tracks.TrackDB.load(base, bundled),
            gt7_cars.CarDB(gt7_data.cars_dir(base, bundled)))


def _telemetry_data_version():
    import gt7_data
    return gt7_data.data_version(_runtime_base_dir(), resource_path("assets/gt7"))


def _telemetry_stamp(path, version=None):
    import gt7_recording
    return (*gt7_recording.file_signature(path),
            _telemetry_data_version() if version is None else version)


def _relay_open_file():
    """The file name the relay of the active profile is recording to, or None."""
    return None if _foreign_relay_profile() else (_relay_record_status() or {}).get("file")


def _telemetry_memo_get(path, stamp):
    with _TELEMETRY_LOCK:
        hit = _TELEMETRY_MEMO.pop(path, None)
        if hit is None or hit[0] != stamp:
            return None
        _TELEMETRY_MEMO[path] = hit
        return hit[1]


def _telemetry_memo_put(path, stamp, idx):
    """Store the index without traces and points; returns that summary form."""
    import gt7_laps
    brief = dict(idx, laps=[gt7_laps.summary(lap) for lap in idx["laps"]])
    if idx.get("open_lap") is not None:
        brief["open_lap"] = gt7_laps.summary(idx["open_lap"])
    with _TELEMETRY_LOCK:
        _TELEMETRY_MEMO.pop(path, None)
        _TELEMETRY_MEMO[path] = (stamp, brief)
        while len(_TELEMETRY_MEMO) > TELEMETRY_MEMO_MAX:
            del _TELEMETRY_MEMO[next(iter(_TELEMETRY_MEMO))]
    return brief


def _telemetry_build_lock(path):
    with _TELEMETRY_LOCK:
        return _TELEMETRY_BUILD_LOCKS.setdefault(path, threading.Lock())


def _telemetry_load(path, dbs, stamp=None):
    """(full index, summary form) from the cache file, built when the cache is missing or
    stale; refreshes the memo. `dbs` is a (TrackDB, CarDB), a callable returning one, or
    None. The caller holds the recording's build lock."""
    import gt7_laps
    base, bundled = _runtime_base_dir(), resource_path("assets/gt7")
    stamp = stamp or _telemetry_stamp(path)
    idx, old = gt7_laps.lookup(path, base, bundled)
    if idx is None:
        tracks, cars = dbs() if callable(dbs) else dbs or _telemetry_dbs()
        idx = gt7_laps.index(path, tracks, cars, base, key=_telemetry_track_key(path),
                             bundled=bundled, old=old)
    return idx, _telemetry_memo_put(path, stamp, idx)


def _telemetry_full_index(path, dbs=None):
    """The full lap index of a recording of the active profile: every lap with its 5 m
    `trace` and its `points`, read from the cache file and built when that is missing or
    stale. `dbs` is an optional (TrackDB, CarDB). Not memoised, so it costs a cache-file
    read per call; use it for one lap, learning or a report. Callers treat it as read-only."""
    with _telemetry_build_lock(path):
        return _telemetry_load(path, dbs)[0]


def _telemetry_index(path, dbs=None, stamp=None):
    """The lap index of a recording of the active profile in summary form (laps without
    `trace` and `points`), memoised per process while the file and the GT7 data are
    unchanged. The result is the memo entry itself: callers must not modify it."""
    stamp = stamp or _telemetry_stamp(path)
    hit = _telemetry_memo_get(path, stamp)
    if hit is not None:
        return hit
    with _telemetry_build_lock(path):
        hit = _telemetry_memo_get(path, stamp)    # built while we waited
        return hit if hit is not None else _telemetry_load(path, dbs, stamp)[1]


def _telemetry_reason(exc, rec=None):
    """An error text that never carries a machine path: an OSError's strerror, our own
    ValueError texts, and only the type name of anything else."""
    import gt7_recording as gr
    if isinstance(exc, OSError):
        return exc.strerror or type(exc).__name__
    if isinstance(exc, gr.RecordingError):
        reason = getattr(exc, "reason", None)
        if reason:
            return f"{rec}: {reason}" if rec else reason
        return f"{rec} is not a readable recording" if rec else "not a readable recording"
    if isinstance(exc, ValueError):
        return str(exc)
    cls = type(exc)
    return cls.__name__ if cls.__module__ == "builtins" else f"{cls.__module__}.{cls.__name__}"


def _telemetry_cached_brief(path, base, bundled, version=None):
    """The summary form from the memo or a still-valid cache file, else None; never builds."""
    import gt7_laps
    try:
        stamp = _telemetry_stamp(path, version)
    except OSError:
        return None
    hit = _telemetry_memo_get(path, stamp)
    if hit is not None:
        return hit
    idx = gt7_laps.cached(path, base, bundled)
    return _telemetry_memo_put(path, stamp, idx) if idx is not None else None


def _telemetry_unindexed(rec):
    """The answer of a request that found no valid lap index; the page then runs the
    telemetry-index job. `data_version` is read after the check, so a GT7 data change
    during it names the newer version."""
    return {"ok": True, "unindexed": 1,
            "note": f"{rec} has no lap index yet: racecast telemetry index builds it",
            "data_version": _telemetry_data_version()}


def _telemetry_cached_full(path):
    """The full lap index from a still-valid cache file, else None; never builds."""
    import gt7_laps
    return gt7_laps.cached(path, _runtime_base_dir(), resource_path("assets/gt7"))


def telemetry_recordings_data():
    """Control Center Telemetry view: the active profile's recordings, newest first, with
    the track from a still-valid lap index. Never builds an index and never raises."""
    try:
        import gt7_recording as gr
        base, bundled = _runtime_base_dir(), resource_path("assets/gt7")
        open_file, version = _relay_open_file(), _telemetry_data_version()
        rows = []
        for row in sorted(gr.list_recordings(_telemetry_rec_dir()), key=_recording_sort_key,
                          reverse=True):
            writing = bool(open_file and row["name"].startswith(open_file))
            idx = None if writing else _telemetry_cached_brief(row["path"], base, bundled,
                                                               version)
            rows.append({"name": row["name"], "rec": gr.recording_stem(row["path"]),
                         "started": row["started"], "size": row["size"],
                         "start_ts": idx.get("start_ts") if idx else None,
                         "completed_laps": sum(bool(l.get("capture_complete")) for l in idx["laps"]) if idx else None,
                         "duration_s": round(row["duration_s"], 1),
                         "laps": len(idx["laps"]) if idx else None,
                         "partial": row["partial"],
                         "recording": writing,
                         "indexed": idx is not None,
                         "track": idx.get("track") if idx else None})
        return {"ok": True, "recordings": rows}
    except Exception as exc:
        return {"ok": False,
                "error": f"could not list telemetry recordings: {_telemetry_reason(exc)}"}


def _telemetry_pool_indexes(rec_dir, build, only=None, report=None):
    """(summary indexes, count of recordings without one) of the profile's closed
    recordings, or only of the recording named `only`. With `build` a missing index is
    built (seconds per recording), else it is counted. `report(stem, idx, exc)` sees
    each build."""
    import gt7_recording as gr
    base, bundled = _runtime_base_dir(), resource_path("assets/gt7")
    open_file, version = _relay_open_file(), _telemetry_data_version()
    loaded, indexes, unindexed = [], [], 0

    def dbs():
        if not loaded:
            loaded.append(_telemetry_dbs())
        return loaded[0]
    for row in gr.list_recordings(rec_dir):
        if open_file and row["name"].startswith(open_file):
            continue    # indexing a growing file would rebuild it on every request
        stem = gr.recording_stem(row["path"])
        if only is not None and stem != only:
            continue
        idx = _telemetry_cached_brief(row["path"], base, bundled, version)
        if idx is None and not build:
            unindexed += 1
            continue
        if idx is None:
            try:
                idx = _telemetry_index(row["path"], dbs, _telemetry_stamp(row["path"], version))
            except Exception as exc:  # noqa: BLE001  one unreadable recording must not hide the others
                if report:
                    report(stem, None, exc)
                continue
            if report:
                report(stem, idx, None)
        indexes.append(_telemetry_with_context(idx, row["path"]))
    return indexes, unindexed


def _telemetry_summary(idx):
    """The post-event report's telemetry figures for one recording, one group per track and
    car, so the Telemetry view shows the report's numbers. Without the map: the view draws
    its own. None when the recording has no laps, or when the figures cannot be built: the
    lap list must stay readable without them."""
    import report_telemetry
    try:
        block = report_telemetry.telemetry_block([idx], (float("-inf"), float("inf")))
    except Exception:  # noqa: BLE001  a summary never breaks the lap list
        return None
    if block is None:
        return None
    groups = [{k: v for k, v in g.items() if k != "map"} for g in block["groups"]]
    return {"laps_total": block["laps_total"], "laps_counted": block["laps_counted"],
            "groups": groups}


def telemetry_laps_data(rec=None, session=None, track=None, car=None, build=True, lap=None, compare_all=False, recs=None):
    """One recording's laps (car None), or the counted laps comparable with a track and
    car across the profile's recordings. Arguments are query strings. Without `build`
    a recording without a valid lap index answers `unindexed: 1`, and a pool uses only
    the recordings with one and counts the rest in `unindexed`. Never raises."""
    try:
        car_id = int(car) if car else None
        sess = int(session) if session else None
    except (TypeError, ValueError):
        return {"ok": False, "error": "car and session must be numbers"}
    try:
        reference_lap = int(lap) if lap is not None else None
    except (TypeError, ValueError):
        return {'ok': False, 'error': 'lap must be a number'}
    try:
        import gt7_laps
        import gt7_recording as gr
        import gt7_context as gc
        rec_dir = _telemetry_rec_dir()
        if car is None:
            path = _find_recording(rec_dir, rec)
            if not path:
                return {"ok": False, "error": f"no recording named {rec!r}"}
            open_file = _relay_open_file()
            if open_file and os.path.basename(path).startswith(open_file):
                return {"ok": False,
                        "error": "recording in progress: stop the recording to analyse it"}
            if not build:
                idx = _telemetry_cached_brief(path, _runtime_base_dir(),
                                              resource_path("assets/gt7"))
                if idx is None:
                    return _telemetry_unindexed(rec)
            else:
                try:
                    idx = _telemetry_index(path)
                except gr.RecordingError:
                    return {"ok": False, "error": f"{rec} is not a readable recording"}
            idx = _telemetry_with_context(idx, path)
            head = {k: idx.get(k) for k in ("rec", "name", "started", "start_ts", "end_ts",
                                            "dropped", "track", "sessions")}
            head["completed_laps"] = sum(bool(lap.get("capture_complete")) for lap in idx["laps"])
            head["partial_segments"] = len(idx["laps"]) - head["completed_laps"] + bool(idx.get("open_lap"))
            return {"ok": True, "recording": head, "laps": [dict(lap) for lap in idx["laps"]],
                    "open_lap": dict(idx["open_lap"]) if idx.get("open_lap") else None,
                    "context_revision": idx.get('context_revision'),
                    "summary": _telemetry_summary(idx)}
        track_id = track or None
        stem = gr.recording_stem(rec) if rec else None
        if track_id is None and (stem is None or sess is None):
            return {"ok": False, "error": "laps on an unknown track compare within one "
                                          "session: pass rec and session"}
        indexes, unindexed = _telemetry_pool_indexes(rec_dir, build,
                                                     stem if track_id is None else None)
        selected = None
        if recs is not None:
            if not isinstance(recs, str):
                return {"ok": False, "error": "invalid recording selection"}
            selected = set()
            for name in recs.split(',') if recs else []:
                path = _find_recording(rec_dir, name)
                if not path:
                    return {"ok": False, "error": "invalid recording selection: recording unavailable"}
                selected.add(gr.recording_stem(path))
        candidates = gt7_laps.pool(indexes, track_id, car_id, rec=stem, session=sess)
        available = {idx['rec'] for idx in indexes if any(
            l.get('car_id') == car_id and (l.get('track_id') == track_id if track_id is not None
                else l.get('track_id') is None and idx['rec'] == stem and l.get('session') == sess)
            for l in idx['laps'])}
        recordings = [{k: idx.get(k) for k in ('rec', 'started', 'start_ts')}
                      | {'laps': len(idx['laps']),
                         'completed_laps': sum(bool(l.get('capture_complete')) for l in idx['laps'])}
                      for idx in indexes if idx['rec'] in available]
        recordings.sort(key=lambda row: row.get('start_ts') or 0, reverse=True)
        if selected is not None:
            candidates = [l for l in candidates if l['rec'] in selected]

        reference = next((l for idx in indexes if idx.get('rec') == stem
                          for l in idx['laps'] if l['session'] == sess and l['lap'] == reference_lap), None)
        broader = compare_all is True or str(compare_all).lower() in {'1', 'true', 'on'}
        laps = [dict(l) for l in candidates if broader or
                (gc.compatible(reference, l) if reference else l.get('comparison_eligible', True))]
        confirmed = bool(laps and all(l.get('context_confirmed') for l in laps))
        import gt7_track_definitions as td
        sector_reference = reference or next((l for l in laps if l.get('track_definition')), None)
        sector_theory = (td.theoretical(laps, sector_reference['track_definition'],
                                       sector_reference['sector_variant_id'])
                         if sector_reference and sector_reference.get('track_definition') else None)
        return {"ok": True, "laps": laps, "recordings": recordings, "context_confirmed": confirmed,
                "comparison_warnings": (['Includes other conditions or roles'] if broader else []) +
                                       ([] if confirmed else ['Comparison conditions unconfirmed']), "unindexed": unindexed,
                "data_version": _telemetry_data_version(),
                "sector_theory": sector_theory,
                "best_sectors": gt7_laps.best_sectors(laps),
                "theoretical_best": gt7_laps.theoretical_best(laps)}
    except Exception as exc:
        return {"ok": False, "error": f"could not read the laps: {_telemetry_reason(exc, rec)}"}


def telemetry_lap_data(rec, session, lap, build=True):
    """One lap with its 5 m trace for the comparison charts. Without `build` a recording
    without a valid lap index answers `unindexed: 1`. Never raises."""
    try:
        s, n = int(session), int(lap)
    except (TypeError, ValueError):
        return {"ok": False, "error": "session and lap must be numbers"}
    try:
        import gt7_laps
        import gt7_recording as gr
        path = _find_recording(_telemetry_rec_dir(), rec)
        if not path:
            return {"ok": False, "error": f"no recording named {rec!r}"}
        open_file = _relay_open_file()
        if open_file and os.path.basename(path).startswith(open_file):
            return {"ok": False,
                    "error": "recording in progress: stop the recording to analyse it"}
        if not build:
            idx = _telemetry_cached_full(path)
            if idx is None:
                return _telemetry_unindexed(rec)
        else:
            try:
                idx = _telemetry_full_index(path)
            except gr.RecordingError:
                return {"ok": False, "error": f"{rec} is not a readable recording"}
        idx = _telemetry_with_context(idx, path)
        available = idx["laps"] + ([idx["open_lap"]] if idx.get("open_lap") else [])
        for row in available:
            if row["session"] == s and row["lap"] == n:
                return {"ok": True, "lap": dict({k: v for k, v in row.items() if k != "points"},
                                    recording_id=(idx.get("context_snapshot") or {}).get("source_id")),
                        "step_m": gt7_laps.STEP_M, "sector_m": gt7_laps.SECTOR_M}
        return {"ok": False, "error": f"no lap {n} in session {s} of {rec}"}
    except Exception as exc:
        return {"ok": False, "error": f"could not read the lap: {_telemetry_reason(exc, rec)}"}


def telemetry_channels_data(rec=None, session=None, lap=None, keys=None, axis='distance', start=None, end=None):
    """Catalog or bounded selected detail. HTTP never builds or replays a whole index."""
    import math
    import gt7_channels
    import gt7_channel_detail
    if rec is None:
        return {'ok': True, 'channels': gt7_channels.descriptors(), 'schema_version': gt7_channels.SCHEMA_VERSION}
    try:
        if any(isinstance(v, bool) or isinstance(v, float) and (not math.isfinite(v) or int(v) != v)
               for v in (session, lap)):
            raise ValueError('session and lap require integer identifiers')
        if isinstance(start, bool) or isinstance(end, bool):
            raise ValueError('boolean window bounds are invalid')
        s, n = int(session), int(lap)
        keys = keys.split(',') if isinstance(keys, str) else keys
        low = 0 if start is None else float(start)
        high = None if end is None else float(end)
        path = _find_recording(_telemetry_rec_dir(), rec)
        if not path:
            return {'ok': False, 'error': f'no recording named {rec!r}'}
        open_file = _relay_open_file()
        if path.endswith('.part') or open_file and os.path.basename(path).startswith(open_file):
            return {'ok': False, 'error': 'recording in progress: stop the recording to analyse it'}
        idx = _telemetry_cached_full(path)
        if idx is None:
            return _telemetry_unindexed(rec)
        rows = idx['laps'] + ([idx['open_lap']] if idx.get('open_lap') else [])
        row = next((r for r in rows if r['session'] == s and r['lap'] == n), None)
        if row is None:
            return {'ok': False, 'error': f'no lap {n} in session {s} of {rec}'}
        tracks, _cars = _telemetry_dbs()
        detail = gt7_channel_detail.window(path, idx, row, keys or [], axis, low, high, tracks)
        return {'ok': True, 'rec': rec, 'session': s, 'lap': n, 'detail': detail}
    except (ValueError, TypeError) as exc:
        return {'ok': False, 'error': str(exc)}
    except Exception as exc:
        return {'ok': False, 'error': 'could not read channel detail: ' + _telemetry_reason(exc, rec)}


def _telemetry_definition_store():
    import gt7_track_definitions as td
    return td.Store(_runtime_base_dir(), resource_path('assets/gt7/track-definitions'))


def _telemetry_definition_scope(rec, session, lap):
    import gt7_context
    s, n = int(str(session)), int(str(lap))
    path = _find_recording(_telemetry_rec_dir(), rec)
    if path is None:
        raise FileNotFoundError('recording not found')
    open_file = _relay_open_file()
    if path.endswith('.part') or open_file and os.path.basename(path).startswith(open_file):
        raise ValueError('recording in progress: stop the recording to edit its map')
    index = _telemetry_cached_full(path)
    if index is None:
        raise ValueError('recording needs a current lap index')
    row = next((r for r in index['laps']+([index['open_lap']] if index.get('open_lap') else [])
                if r['session'] == s and r['lap'] == n), None)
    if row is None:
        raise ValueError('selected lap is unavailable')
    tracks, _cars = _telemetry_dbs()
    identity = tracks.name(row['track_id']) if row.get('track_id') else None
    if not identity:
        raise ValueError('set the track layout before editing shared markers')
    import gt7_track_definitions as td
    geometry = td.geometry_lap(index['laps'], row['track_id'], tracks) or row
    return path, row, identity, tracks, geometry, gt7_context.source_identity(path)


def telemetry_definition_layouts_data():
    """Layouts with a downloaded reference line, including their reverse directions."""
    try:
        tracks, _cars = _telemetry_dbs()
        return {'ok': True, 'tracks': [{key: row[key] for key in ('id', 'track', 'layout', 'reverse')}
                for row in tracks.layouts() if tracks.has_downloaded_line(row['id'])]}
    except Exception as exc:
        return _telemetry_context_error(exc)


def _telemetry_reference_definition_scope(layout_id, reverse):
    import hashlib
    import gt7_track_definitions as td
    layout_id = td.token(layout_id)
    if isinstance(reverse, str) and reverse in ('true', 'false'):
        reverse = reverse == 'true'
    if not isinstance(reverse, bool):
        raise ValueError('driving direction must be true or false')
    tracks, _cars = _telemetry_dbs()
    identity = tracks.name(layout_id)
    if not identity or identity['reverse'] != reverse:
        raise ValueError('unknown layout or driving direction')
    geometry = tracks.reference_trace(layout_id)
    if not geometry:
        raise ValueError('a downloaded reference racing line is required; learned layouts need a recording')
    fingerprint = hashlib.sha256(json.dumps({'layout_id': layout_id, 'reverse': reverse, 'geometry': geometry},
                               sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    return identity, tracks, {'trace': geometry}, 'reference-line:'+fingerprint


def telemetry_track_definition_read_data(rec=None, session=None, lap=None, layout_id=None, reverse=None):
    import gt7_track_definitions as td
    try:
        if layout_id is not None:
            if any(value is not None for value in (rec, session, lap)):
                raise ValueError('choose a layout or a recording, not both')
            identity, tracks, geometry, source_id = _telemetry_reference_definition_scope(layout_id, reverse)
            scope = {'scope': 'layout', 'layout_id': identity['id'], 'reverse': identity['reverse']}
        else:
            _path, row, identity, tracks, geometry, source_id = _telemetry_definition_scope(rec, session, lap)
            scope = {'scope': 'recording', 'rec': rec, 'session': row['session'], 'lap': row['lap']}
        stored = _telemetry_definition_store().read(identity['id'], identity['reverse'])
        definition = stored['definition'] or td.proposals(geometry['trace'], identity['id'], identity['reverse'])
        if layout_id is not None and stored['definition'] is None:
            definition['numbering_scheme'] = 'Unreviewed reference-line candidates'
            definition['provenance'].append('Candidates from the downloaded reference racing line; manual review required')
        try:
            projection, problem = td.project_definition(definition, tracks), None
        except ValueError as exc:
            projection, problem = None, str(exc)  # keep the map so the anchor can be moved back
        return {'ok': True, **stored, 'definition': definition, 'projection': projection, 'projection_error': problem,
                'geometry': [{'d': p['d'], 'x': p['x'], 'z': p['z']} for p in geometry.get('trace', [])],
                'profile': _active_profile_name(), 'source_id': source_id,
                **scope}
    except Exception as exc:
        return _telemetry_context_error(exc)


def telemetry_track_definition_write_data(payload):
    import gt7_context as gc
    import gt7_track_definitions as td
    try:
        gc._object(payload)
        if payload.get('profile') != _active_profile_name():
            raise gc.Conflict('active profile changed; reload before applying map edits')
        if payload.get('scope') == 'layout':
            identity, tracks, _geometry, source_id = _telemetry_reference_definition_scope(payload.get('layout_id'), payload.get('reverse'))
        else:
            _path, row, identity, tracks, _geometry, source_id = _telemetry_definition_scope(
                payload.get('rec'), payload.get('session'), payload.get('lap'))
        if payload.get('source_id') != source_id:
            raise gc.Conflict('source identity changed; reload before applying map edits')
        definition = td.validate_definition(payload.get('definition'))
        if definition['layout_id'] != identity['id'] or definition['reverse'] != identity['reverse']:
            raise ValueError('map edits belong to another layout or driving direction')
        td.project_definition(definition, tracks)
        _telemetry_definition_store().save(definition, payload.get('expected_revision'))
        if payload.get('scope') == 'layout':
            return telemetry_track_definition_read_data(layout_id=identity['id'], reverse=identity['reverse'])
        return telemetry_track_definition_read_data(payload['rec'], payload['session'], payload['lap'])
    except Exception as exc:
        return _telemetry_context_error(exc)

_TELEMETRY_SHIFT_MEMO = {}


def _telemetry_shift_analysis(path, index, row):
    import copy
    import hashlib
    import gt7_shifts as shifts
    doc = index.get('context_snapshot')
    if doc is None:
        doc = _telemetry_context_store(index['rec'])[0].read()
    session = doc['data']['sessions'].get(str(row['session']), {})
    cache = shifts.Cache(_runtime_base_dir())
    source_path = cache.path(row['car_id']) if row.get('car_id') else None
    try:
        st = os.stat(source_path) if source_path else None
        source_stamp = (st.st_mtime_ns, st.st_size) if st else None
    except FileNotFoundError:
        source_stamp = None
    key = (_telemetry_stamp(path), row['session'], row['lap'], doc['revision'], source_stamp)
    with _TELEMETRY_LOCK:
        hit = _TELEMETRY_SHIFT_MEMO.get((path, row['session'], row['lap']))
    if hit and hit[0] == key:
        return copy.deepcopy(hit[1])
    warnings = []
    try:
        external = cache.read(row['car_id']) if row.get('car_id') else None
    except (OSError, ValueError) as exc:
        external = None
        warnings.append('External shift reference unavailable: '+_telemetry_reason(exc))
    observed = shifts.recorded_rows(path, index, row)
    result = shifts.analyse(observed['rows'], row, external, session.get('shift_reference'),
                            session.get('confirmed', False), observed['observed_ratios'])
    result.update(display_alerts=observed['display_alerts'],
                  time_basis='Receiver-clock seconds from recorded lap boundary',
                  capture_complete=bool(row.get('capture_complete')),
                  warnings=warnings+observed['ratio_warnings']+
                           ([] if row.get('capture_complete') else ['Partial lap capture; shift phases can be incomplete']))
    result['reference_id'] = hashlib.sha256(json.dumps(result['reference'], sort_keys=True,
                                                       allow_nan=False).encode()).hexdigest()
    with _TELEMETRY_LOCK:
        item = (path, row['session'], row['lap'])
        _TELEMETRY_SHIFT_MEMO.pop(item, None)
        _TELEMETRY_SHIFT_MEMO[item] = (key, copy.deepcopy(result))
        while len(_TELEMETRY_SHIFT_MEMO) > 64:
            del _TELEMETRY_SHIFT_MEMO[next(iter(_TELEMETRY_SHIFT_MEMO))]
    return result


def telemetry_shifts_data(rec, session, lap):
    """Offline post-session reference lookup; no index replay or source update in HTTP."""
    try:
        try:
            s, n = int(str(session)), int(str(lap))
        except (ValueError, TypeError):
            raise ValueError('shift session and lap must be numbers') from None
        path = _find_recording(_telemetry_rec_dir(), rec)
        if path is None:
            raise FileNotFoundError('recording not found')
        open_file = _relay_open_file()
        if path.endswith('.part') or open_file and os.path.basename(path).startswith(open_file):
            raise ValueError('recording in progress: stop the recording to analyse shifts')
        index = _telemetry_cached_full(path)
        if index is None:
            raise ValueError('recording needs a current lap index')
        index = _telemetry_with_context(index, path)
        rows = index['laps']+([index['open_lap']] if index.get('open_lap') else [])
        row = next((r for r in rows if r['session'] == s and r['lap'] == n), None)
        if row is None:
            raise ValueError('selected lap is unavailable')
        return {'ok': True, 'profile': _active_profile_name(), 'rec': rec, 'session': s, 'lap': n,
                'analysis': _telemetry_shift_analysis(path, index, row)}
    except Exception as exc:
        return _telemetry_context_error(exc)


def telemetry_shift_references_data(query=None):
    """Machine-local shift reference cache per vehicle, independent of any recording.
    An empty query lists the vehicles with a local entry; nothing here touches the network."""
    import gt7_shifts
    try:
        _tracks, cars = _telemetry_dbs()
        cache = gt7_shifts.Cache(_runtime_base_dir())
        query = (query or '').strip()[:80]
        if query:
            rows = cars.search(query, limit=25)
        else:
            try:
                names = os.listdir(cache.root)
            except FileNotFoundError:
                names = []
            ids = sorted(int(n[:-5]) for n in names if n.endswith('.json') and n[:-5].isdigit())
            rows = [cars.lookup(i) or {'id': i, 'maker': None, 'name': f'Car #{i}', 'group': None}
                    for i in ids[:200]]
        out = []
        for row in rows:
            entry = dict(row, cached=False, fetched_at=None, curve=False, ratios=False, error=None)
            try:
                value = cache.read(row['id'])
            except (OSError, ValueError, TypeError) as exc:
                entry['error'] = 'local entry unreadable: '+type(exc).__name__
            else:
                if value is not None:
                    entry.update(cached=True, fetched_at=value['source'].get('fetched_at'),
                                 curve=value.get('curve') is not None, ratios=value.get('ratios') is not None)
            out.append(entry)
        return {'ok': True, 'query': query, 'cars': out}
    except Exception as exc:
        return _telemetry_context_error(exc)


def _telemetry_with_shifts(index, path):
    """Explicit report/export snapshot; optional shift failures do not erase other data."""
    import copy
    result = copy.deepcopy(index)
    result['shift_reference_snapshots'] = {}
    for row in result['laps']:
        try:
            analysis = _telemetry_shift_analysis(path, result, row)
            row['shift_analysis'] = analysis
            result['shift_reference_snapshots'][analysis['reference_id']] = copy.deepcopy(analysis['reference'])
        except Exception as exc:
            row['shift_analysis'] = {'unavailable': True, 'error': _telemetry_reason(exc)}
    return result


def _race_setup_library():
    import race_setups
    return race_setups.Library.for_profile(_runtime_dir())


def telemetry_setups_cmd(rest):
    """List the active profile's race setups or choose one, with or without a running relay."""
    import driver_radio_access
    import race_setups
    usage = "usage: racecast telemetry setups list | use <name> [practice|qualifying|race]"
    if not (rest == ["list"] or rest[:1] == ["use"] and len(rest) in (2, 3)):
        sys.exit(usage)
    try:
        library = _race_setup_library()
        view = library.view()
        if rest[0] == "use":
            row = next((s for s in view["setups"] if s["name"].casefold() == rest[1].casefold()), None)
            if row is None:
                sys.exit(f"no race setup {rest[1]!r}; racecast telemetry setups list shows them")
            body = {"action": "use", "id": row["id"]}
            if len(rest) == 3:
                body["session"] = rest[2]
            view = library.command(body)
    except driver_radio_access.RadioError as exc:
        sys.exit(str(exc))
    if not view["setups"]:
        print("no race setups yet; create one in the Driver Radio panel or the Control Center")
        return
    for number, row in enumerate(view["setups"], 1):
        parts = "; ".join(race_setups.describe(dict(values, session=kind)) for kind, values in row["parts"].items())
        print(f"{'*' if row['id'] == view['selected'] else ' '} {number:2d}  {row['name']}: {parts or 'empty'}")
    if view["session"]:
        print(f"session: {view['session']}{'' if view['confirmed'] else ' (not confirmed)'}")


def _reset_race_setup():
    """A fresh event keeps the chosen setup as stored, unconfirmed."""
    import driver_radio_access
    try:
        _race_setup_library().event_start()
    except driver_radio_access.RadioError as exc:
        print(f"race setups: {exc}")


def race_setups_data(body=None):
    """The active profile's race setups for the Control Center, read and changed on disk so
    they can be prepared before the relay runs."""
    import driver_radio_access
    active = _active_profile_name()
    try:
        if not active:
            raise ValueError("Choose a profile first")
        if body is not None and body.get("expectedProfile") != active:
            raise ValueError("Active profile changed; reload the race setups")
        library = _race_setup_library()
        result = library.view() if body is None else library.command(
            {k: v for k, v in body.items() if k != "expectedProfile"})
        return {"ok": True, "profile": active, "result": result}
    except driver_radio_access.RadioError as exc:
        return {"ok": False, "error": str(exc), "code": exc.code}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def telemetry_shift_update_cmd(rest):
    import gt7_shifts
    if len(rest) != 1 or not str(rest[0]).isascii() or not str(rest[0]).isdigit():
        sys.exit('usage: racecast telemetry shift-update CAR_ID')
    try:
        result = gt7_shifts.Cache(_runtime_base_dir()).update(int(rest[0]))
    except Exception as exc:
        sys.exit('shift source update failed: '+_telemetry_reason(exc))
    print('shift source car '+str(result['car_id'])+' at '+result['source']['commit'])
    print('curve: '+('available' if result['curve'] else 'unavailable')+
          '; source ratios: '+('available' if result['ratios'] else 'unavailable'))


def telemetry_shifts_cmd(rest):
    import argparse
    parser = argparse.ArgumentParser(prog='racecast telemetry shifts')
    parser.add_argument('recording')
    parser.add_argument('--session', type=int, default=1)
    parser.add_argument('--lap', type=int, required=True)
    args = parser.parse_args(rest)
    path = _resolve_recording(_telemetry_rec_dir(), args.recording)
    _telemetry_full_index(path)
    reply = telemetry_shifts_data(os.path.basename(path).removesuffix('.gt7rec'), args.session, args.lap)
    if not reply['ok']:
        sys.exit(reply['error'])
    print(json.dumps(reply['analysis'], ensure_ascii=True, indent=2))


def telemetry_tracks_data():
    """Every GT7 layout for the Set track choice. Never raises."""
    try:
        tracks, _cars = _telemetry_dbs()
        return {"ok": True, "tracks": [{k: t[k] for k in ("id", "track", "layout", "reverse")}
                                       for t in tracks.layouts()]}
    except Exception as exc:
        return {"ok": False,
                "error": f"could not load the track list: {_telemetry_reason(exc)}"}


def telemetry_learn_data(rec, track_id, build=True, session=None):
    """Assign GT7 session `session` of a recording to a layout (without a session the
    whole recording). Without a downloaded racing line for the layout, also learn its
    line from the longest counted lap of that session, so later recordings on it are
    recognised; `learned` in the answer says whether that happened. Without a session
    that needs the counted laps to come from one session: a recording often holds
    several tracks. Learning needs the lap index: without `build` a recording without a
    valid one answers `unindexed: 1`. Never raises."""
    if session is not None and (type(session) is not int or session < 1):
        return {"ok": False, "error": "invalid session"}
    try:
        import gt7_laps
        import gt7_recording as gr
        path = _find_recording(_telemetry_rec_dir(), rec)
        if not path:
            return {"ok": False, "error": f"no recording named {rec!r}"}
        open_file = _relay_open_file()
        if open_file and os.path.basename(path).startswith(open_file):
            return {"ok": False,
                    "error": "recording in progress: stop the recording to analyse it"}
        key = _telemetry_track_key(path)
        if key is None:
            return {"ok": False, "error": "no active profile"}
        if session is not None:
            key = gr.session_key(key, session)
        tracks, cars = _telemetry_dbs()
        info = tracks.name(str(track_id or ""))
        if info is None:
            return {"ok": False, "error": "unknown track layout"}
        if tracks.has_downloaded_line(info["id"]):
            learned = tracks.learn(info["id"], [], 0.0, key=key)
            return {"ok": True, "track": gr.brief_track(info), "learned": bool(learned)}
        if not build:
            idx = _telemetry_cached_full(path)
            if idx is None:
                return _telemetry_unindexed(rec)
        else:
            try:
                idx = _telemetry_full_index(path, (tracks, cars))
            except gr.RecordingError:
                return {"ok": False, "error": f"{rec} is not a readable recording"}
        counted = [lap for lap in idx["laps"]
                   if lap["status"] in gt7_laps.COUNTED and lap.get("points")
                   and session in (None, lap["session"])]
        if not counted:
            where = "this recording" if session is None else f"session {session}"
            return {"ok": False, "error": f"{where} has no counted lap to learn the "
                                          "track from"}
        if len({lap["session"] for lap in counted}) > 1:
            return {"ok": False, "error": "this recording holds counted laps of several "
                                          "sessions: set the track of one session"}
        best = max(counted, key=lambda lap: lap["distance_m"])
        learned = tracks.learn(info["id"], best["points"], best["distance_m"], key=key)
        return {"ok": True, "track": gr.brief_track(info), "learned": bool(learned)}
    except ValueError as exc:
        return {"ok": False, "error": f"could not learn the track: {exc}"}
    except OSError as exc:
        return {"ok": False,
                "error": f"could not save the learned track: {_telemetry_reason(exc)}"}
    except Exception as exc:
        return {"ok": False, "error": f"could not set the track: {_telemetry_reason(exc, rec)}"}


def _gt7_data_module():
    import gt7_data
    return gt7_data


def _gt7_files_ok(files):
    return any(not str(v).startswith("error") for v in files.values())


def gt7_data_update_data():
    """Force a GT7 data update for `racecast gt7-data update`; never raises."""
    try:
        res = _gt7_data_module().update(_runtime_base_dir(), force=True)
    except Exception as exc:  # noqa: BLE001  the Control Center shows the message instead
        return {"ok": False, "error": f"could not update GT7 data: {_telemetry_reason(exc)}"}
    return {"ok": _gt7_files_ok(res["files"]), "changed": res["changed"], "files": res["files"]}


def _timing_host_sources():
    """(worker.js bytes, {module name: viewer page}) from the checkout, the package or the binary."""
    import public_desk_page

    def text(folder, name):
        path = next((p for p in (resource_path(f"{folder}/{name}"), resource_path(name)) if os.path.exists(p)), None)
        if path is None:
            raise FileNotFoundError(f"this install lacks a timing host file ({name}): "
                                    "reinstall or update racecast")
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    worker_src = text("timing-host", "worker.js").encode("utf-8")
    try:
        desk = public_desk_page.build(text("console", "race-engineer.html"), text("ui", "telemetry-widgets.js"),
                                      text("console", "public-desk.js"))
    except ValueError as e:
        raise OSError(str(e)) from e
    return worker_src, {"page.js": text("console", "timing.html"), "desk-page.js": desk}


def timing_host_deploy_data(deploy_fn=None, env=None, nudge=None, desk=None):
    """Deploy or update the active league's timing host (#1161) and store its URL and
    publish key in profile.env. {ok, url} or {ok: False, error}. Seams: `deploy_fn`,
    `env` (profile name, profile.env path), `nudge`."""
    import secrets as _secrets
    import timing_host
    import timing_host_deploy
    active, path = env or _active_profile_env_strict()
    if not active:
        return {"ok": False, "error": "no active profile: create or select one first"}
    values = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            values = parse_env_text(fh.read())
    account, token = values.get("TIMING_HOST_ACCOUNT_ID", ""), values.get("TIMING_HOST_API_TOKEN", "")
    if not account or not token:
        return {"ok": False, "error": "Set TIMING_HOST_ACCOUNT_ID and TIMING_HOST_API_TOKEN in the "
                                      "league profile first (Profile view or profile.env)."}
    key = values.get("TIMING_HOST_PUBLISH_KEY", "")
    if len(key) < timing_host_deploy.MIN_KEY:
        key = _secrets.token_urlsafe(32)
        written = _set_env_key(path, "TIMING_HOST_PUBLISH_KEY", key)
        if not written.get("ok"):
            return {"ok": False, "error": written.get("error") or "could not store the publish key"}
    try:
        worker_src, pages = _timing_host_sources()
    except OSError as e:
        return {"ok": False, "error": str(e)}
    urls = {}
    for kind in _timing_host_kinds(desk):
        r = (deploy_fn or timing_host_deploy.deploy)(account, token, active, worker_src, pages, key, kind=kind)
        if not r.get("ok"):
            return r
        written = _set_env_key(path, timing_host.URL_KEYS[kind], r["url"])
        if not written.get("ok"):
            return {"ok": False, "error": written.get("error") or "could not store the host URL"}
        urls[kind] = r["url"]
    (nudge or _nudge_relay_timing_host)()
    return {"ok": True, "url": urls[timing_host.TIMING], "desk_url": urls.get(timing_host.TELEMETRY)}


def _timing_host_kinds(desk=None):
    """The Workers the league needs: the public timing's, and for solo POV the desk's (#1714)."""
    import timing_host
    has_desk = _profile_has_telemetry() if desk is None else desk
    return [timing_host.TIMING] + ([timing_host.TELEMETRY] if has_desk else [])


def timing_host_status_data(status_fn=None, env=None, desk=None):
    """The active league's timing host as Cloudflare and the relay see it. Never raises."""
    import timing_host_deploy
    try:
        active, path = env or _active_profile_env_strict()
        if not active:
            return {"ok": False, "error": "no active profile: create or select one first"}
        values = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                values = parse_env_text(fh.read())
        worker_src, pages = _timing_host_sources()
        found = [(status_fn or timing_host_deploy.status)(
            values.get("TIMING_HOST_ACCOUNT_ID", ""), values.get("TIMING_HOST_API_TOKEN", ""),
            active, worker_src, pages, kind=kind) for kind in _timing_host_kinds(desk)]
        failed = next((r for r in found if not r.get("ok")), None)
        r = failed or (dict(found[0], desk=found[1]) if len(found) > 1 else found[0])
        live = _relay_timing_link()
        return dict(r, relay=(live or {}).get("host"))
    except Exception as exc:
        return {"ok": False, "error": f"could not check the timing host: {type(exc).__name__}"}


def timing_host_deploy_cmd(rest):
    """racecast timing-host deploy: upload or update the league's Worker."""
    if rest:
        sys.exit("usage: racecast timing-host deploy")
    r = timing_host_deploy_data()
    if not r["ok"]:
        sys.exit(f"racecast: {r['error']}")
    print(f"Timing host deployed: {r['url']}")
    if r.get("desk_url"):
        print(f"Public Race Engineer desk deployed: {r['desk_url']}")
    print("A running relay publishes to it now; `racecast event timing` shows the hosted link.")


def timing_host_status_cmd(rest):
    """racecast timing-host status: is the Worker deployed and current, is the relay connected."""
    if rest:
        sys.exit("usage: racecast timing-host status")
    r = timing_host_status_data()
    if not r["ok"]:
        sys.exit(f"racecast: {r['error']}")
    if not r.get("configured", True):
        print("No timing host: set TIMING_HOST_ACCOUNT_ID and TIMING_HOST_API_TOKEN in the profile.")
        return
    if not r["deployed"]:
        print("Not deployed yet: run `racecast timing-host deploy`.")
        return
    print(f"Timing host: {r['url']}")
    print("  code:  " + ("current" if r["up_to_date"] else "update needed: run `racecast timing-host deploy`"))
    desk = r.get("desk")
    if desk:
        print("  Race Engineer desk: " + (f"{desk['url']}, " if desk["deployed"] else "") + (
            "current" if desk["up_to_date"] else "update needed: run `racecast timing-host deploy`"))
    relay = r.get("relay")
    if relay is None:
        print("  relay: not running")
    else:
        print("  relay: " + (f"connected, {relay.get('viewers', 0)} viewers" if relay.get("connected")
                             else f"not connected ({relay.get('last_error') or 'starting'})"))


def _event_gt7_lines_fetch(status=None, update=None):
    """`event start` runs the GT7 data update (track lines and car tables) once, when no
    track lines were ever downloaded (#1613); later updates stay explicit (#849). The line to print, or None."""
    import event as ev
    status = status or gt7_data_status_data()
    if not status.get("ok") or ev.has_track_lines(status):
        return None
    res = (update or gt7_data_update_data)()
    state = (res.get("files") or {}).get("signatures.json", "")
    if res.get("ok") and not str(state).startswith("error"):
        return "gt7 data: track lines downloaded for track recognition."
    why = res.get("error") or str(state).removeprefix("error: ") or "download failed"
    return (f"gt7 data: track lines not downloaded ({why}): tracks are not recognised "
            "until `racecast gt7-data update` succeeds.")


def gt7_data_status_data():
    """Source, age and row count of each GT7 data file; never raises."""
    try:
        st = _gt7_data_module().status(_runtime_base_dir(), resource_path("assets/gt7"))
    except Exception as exc:  # noqa: BLE001  the Control Center shows the message instead
        return {"ok": False, "error": f"could not read GT7 data: {_telemetry_reason(exc)}"}
    return {"ok": True, "checked": st["checked"], "files": st["files"]}


def gt7_data_update_cmd(rest):
    """Fetch the latest GT7 car and track data now."""
    if rest:
        sys.exit("usage: racecast gt7-data update")
    res = gt7_data_update_data()
    if "error" in res:
        sys.exit(res["error"])
    for name, state in sorted(res["files"].items()):
        print(f"{name}: {state}")
    if not res["ok"]:
        sys.exit("GT7 data update failed (offline?)")


def gt7_data_status_cmd(_rest):
    """Show where each GT7 data file comes from and how many rows it holds."""
    st = gt7_data_status_data()
    if not st["ok"]:
        sys.exit(st["error"])
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(st["checked"])) if st["checked"] else "never"
    print(f"last check: {when}")
    for name, f in sorted(st["files"].items()):
        if f["source"] == "missing":
            print(f"{name}: not downloaded yet (run 'racecast gt7-data update')")
            continue
        print(f"{name}: {f['source']}, {f['rows'] if f['rows'] is not None else '?'} rows")


def _release_obs_feeds():
    """Make OBS (via obs-websocket) drop its connections to the just-killed
    feeds. Otherwise OBS keeps the half-dead connections and the kernel pins
    the feed ports in FIN_WAIT_1 until OBS restarts. The next preflight then
    warns "port in use". Must run AFTER the kill: the rebuild would reconnect
    to a still-live relay. Best effort: OBS closed, auth missing, anything.
    Print one notice and keep going."""
    try:
        import obs_ws
        names, note = obs_ws.release_feed_inputs(ports=_feed_ports())
    except Exception as exc:                # a stop must never fail on this
        print(f"obs: feed release skipped ({exc}).")
        return
    if names:
        print(f"obs: released media inputs {', '.join(names)} "
              f"(frees the feed ports; they restart on scene activation).")
    elif note:
        print(f"obs: feed release skipped. {note}")

def relay_stop(rest):
    pid = _relay_pid()
    if sv.pid_alive(pid):
        _refuse_live_relay_in_simulation()
    if not sv.pid_alive(pid):
        if os.path.exists(_relay_pid_path()):
            os.remove(_relay_pid_path())
        _clear_relay_profile_stamp()        # no relay -> no running-profile stamp
        print("relay is not running.")
        return
    target = _relay_is_target
    if not _relay_is_target(pid):
        port = _relay_port()
        holders = sorted(set(pt.pids_on_port(port)))
        if pid in holders:
            target = None    # it holds the relay control port, so it is the relay
        elif holders:
            print(f"relay: PID {pid} in the PID file is not the relay, and port {port} is held "
                  f"by PID {', '.join(map(str, holders))}. Nothing was stopped; check that "
                  f"process before freeing the port.")
            raise SystemExit(1)
        else:
            if os.path.exists(_relay_pid_path()):
                os.remove(_relay_pid_path())
            _clear_relay_profile_stamp()
            print(f"relay: PID {pid} in the PID file is not the relay and nothing listens on "
                  f"port {port}, so the relay is not running. Removed the stale PID file.")
            return
    if sv.stop_pid(pid, _relay_pid_path(), is_target=target):
        _clear_relay_profile_stamp()
        print("relay stopped.")
        _release_obs_feeds()                # AFTER the kill, see docstring
    else:
        print("relay may still be running.")

def _restart_resume_args(rest):
    """(flags, note) so a restarted relay comes back where it was: --qualifying for a
    relay in qualifying mode, else --stint N for the race stint on air. Read from the
    running relay's /status, else from the on-air record of an unstopped event; a
    /status with an empty schedule knows the mode but not the stint. An explicit
    --stint, --qualifying or --no-qualifying wins, and an explicit --stint means a race
    stint, so it ends qualifying; `note` says so."""
    status = _relay_status_probe() if _relay_already_running_for_active_profile() else None
    status = status if isinstance(status, dict) else None
    continues = _unstopped_event_continues()
    recorded = _read_positive(_on_air_record_path(), "stint") if continues else None
    if status is not None:
        live = status.get("live") if isinstance(status.get("live"), dict) else {}
        mode = live.get("mode")
        if status.get("solo") is True:
            mode = "qualifying" if (status.get("qualifying") or {}).get("active") is True else "race"
        stint = recorded if status.get("schedule_len") == 0 else live.get("stint")
    elif continues:
        mode = ("qualifying" if _read_on_air(_on_air_record_path()).get("mode") == "qualifying"
                else "race")
        stint = recorded
    else:
        return [], ""
    if "--qualifying" in rest:
        return [], ""
    if mode == "qualifying":
        if _stint_args(rest):
            return [], ("relay: --stint names a race stint, so the relay restarts in race mode "
                        "(add --qualifying to stay in qualifying).")
        return ([] if "--no-qualifying" in rest else ["--qualifying"]), ""
    if (mode == "race" and not _stint_args(rest) and isinstance(stint, int)
            and not isinstance(stint, bool) and stint >= 1):
        return ["--stint", str(stint)], ""
    return [], ""


def relay_restart(rest):
    """Stop, then start where the relay was. Refused while another start runs: waiting
    would cut the relay that start brings up."""
    with _relay_start_lock(busy="another relay start or restart is running. Nothing was "
                                "restarted. Check: racecast relay status"):
        _relay_restart(rest)


def _relay_restart(rest):
    resume, note = _restart_resume_args(rest)   # before the stop: afterwards nothing answers
    relay_stop([])
    if note:
        print(note)
    if resume:
        print("relay: resuming " + ("qualifying mode" if resume[0] == "--qualifying"
                                    else f"stint {resume[1]}") + ".")
    return relay_start(resume + rest)

def relay_status(rest):
    d = relay_status_data()
    extra = _relay_extra_text(d, _tailscale_ip()) if d["alive"] else ""
    print(sv.status_line("relay", d["pid"], d["alive"], extra))

def _logs_cmd(source_name, rest):
    """Shared `<service> logs` handler over the _log_sources() registry. Supports
    `--list` (archive tokens), `--archive TOKEN` (read one archive), and a live
    merged tail of the source's files (-f/--follow to follow)."""
    src = _log_sources().get(source_name)
    if src is None:
        print(f"(unknown log source: {source_name})"); return
    if "--list" in rest:
        toks = src["archives"]()
        print("\n".join(toks) if toks else "(no archives)")
        return
    if "--archive" in rest:
        i = rest.index("--archive")
        if i + 1 >= len(rest):
            print("(--archive needs a token, run with --list to see available ones)")
            return
        tok = rest[i + 1]
        text = src["read"](tok)
        print(text if text else f"(no archive '{tok}')")
        return
    sv.tail_merged(src["files"](), follow=("-f" in rest or "--follow" in rest))

def relay_logs(rest):      _logs_cmd("relay", rest)

def relay_run(rest):
    _ensure_active_console_secret()   # zero-config console: provision + inject the secret
    raise SystemExit(_run_script("relay/racecast-feeds.py",
                                 _relay_runtime_args() + rest))


def _companion():
    import companion_common as cc
    return cc

def _companion_cmds(cc):
    if sys.platform.startswith("win"):
        return cc.companion_control_commands(sys.platform, cc.find_companion_exe())
    if sys.platform == "darwin":
        return cc.companion_control_commands(sys.platform)
    import companion_linux as cl
    unit = cl.detect_unit()
    return cl.control_commands(unit) if unit else None

def _companion_unsupported_msg():
    if sys.platform.startswith("win"):
        return ("companion: Companion.exe not found. Set RACECAST_COMPANION_EXE in .env "
                "to its full path and retry.")
    if sys.platform == "darwin":
        return "companion: Companion control is unavailable on this macOS setup."
    return ("companion: no companion.service found (WSL/host or manual install). "
            "Run and bind Companion yourself.")

def _companion_running(cc):
    cmds = _companion_cmds(cc)
    if not cmds:
        return False
    # errors="replace": tasklist writes OEM-codepage output that the ANSI codepage
    # Python uses for text=True cannot decode. The matched token is pure ASCII.
    # env=external_tool_env(): the frozen binary must not leak its _MEIPASS onto
    # LD_LIBRARY_PATH, else systemctl loads our bundled libcrypto, exits non-zero,
    # and Companion is misreported as stopped.
    probe = subprocess.run(cmds["running"], capture_output=True, text=True,
                           errors="replace", env=sv.external_tool_env(),
                           **sv.no_window_kwargs())
    return cc.parse_running(sys.platform, probe.returncode, probe.stdout or "")

def _companion_start_linux(cc, cl, unit, rest):
    """Linux companion-pi: set the bind via the root helper, which restarts the
    service. No config.json editing (headless ignores it; the bind is the
    --admin-address flag injected via the systemd drop-in)."""
    if not os.path.exists(cl.HELPER_PATH):
        sys.exit("companion: control not set up yet. Run `racecast companion "
                 "enable-control` once (installs the systemd bind helper + sudoers).")
    bind_arg = rest[0] if rest else "auto"
    ts = _tailscale_ip()
    ip = cc.desired_bind_ip(bind_arg, ts)
    if bind_arg == "auto" and not ts:
        print("companion: no Tailscale IP. Binding 127.0.0.1 (this machine only).")
    if subprocess.run(["sudo", "-n", cl.HELPER_PATH, ip]).returncode != 0:
        sys.exit("companion: passwordless start failed. Run `racecast companion "
                 "enable-control`, or start manually: `sudo systemctl start companion`.")
    print(f"companion: started, admin/tablet bound to {ip}:8000.")
    print("  Admin GUI shares this port. Restrict who reaches it with a Tailscale ACL.")


def _companion_stop_linux(cc, cl, unit):
    if not _companion_running(cc):
        print("companion is not running.")
        return
    if subprocess.run(["sudo", "-n", "systemctl", "stop", unit]).returncode != 0:
        sys.exit("companion: passwordless stop failed. Run `racecast companion "
                 "enable-control`, or stop manually: `sudo systemctl stop companion`.")
    print("companion stopped.")


def companion_start(rest):
    if simulation.active():
        print(simulation.skipped("companion"))
        return
    cc = _companion()
    import companion_linux as cl
    if not sys.platform.startswith("win") and sys.platform != "darwin":
        unit = cl.detect_unit()
        if unit:
            _companion_start_linux(cc, cl, unit, rest)
            return
    cmds = _companion_cmds(cc)
    if cmds is None:
        sys.exit(_companion_unsupported_msg())
    bind_arg = rest[0] if rest else "auto"
    cfg_path = cc.companion_config_path(sys.platform)
    if not os.path.exists(cfg_path):
        # First launch: Companion creates its config on startup, so start it
        # plainly now, bind on the next run (the bind edit needs the file).
        print(f"companion: first launch (no config at {cfg_path} yet). Starting Companion as-is.")
        print("  When it is up, run `racecast companion restart` to bind it to the Tailscale IP.")
        # Same frozen-environment handling as the other GUI launches (#572):
        # Companion links the system libraries too.
        _gui_spawn(cmds["start"], None, _gui_child_env("companion")[0],
                   "companion")
        return
    with open(cfg_path, encoding="utf-8") as fh:
        text = fh.read()
    cfg = json.loads(text)
    current, port = cfg.get("bind_ip", "127.0.0.1"), cfg.get("http_port", 8000)
    ts = _tailscale_ip()
    desired = cc.desired_bind_ip(bind_arg, ts)
    if bind_arg == "auto" and not ts:
        print("companion: no Tailscale IP. The tablet will be reachable on this machine only.")
    plan = cc.plan_companion_action(current, desired, _companion_running(cc))
    if plan["stop_first"]:
        print("Stopping Companion to change its bind address…")
        subprocess.run(cmds["quit"], capture_output=True)
        for _ in range(30):
            if not _companion_running(cc):
                break
            time.sleep(0.5)
        else:
            sys.exit("companion: did not stop in time; aborting (config untouched).")
    if plan["edit"]:
        shutil.copy2(cfg_path, cfg_path + ".racecast-bak")
        tmp = cfg_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(cc.config_with_bind_ip(text, desired))
        os.replace(tmp, cfg_path)
        print(f"Set Companion bind_ip {current} -> {desired} (backup: {cfg_path}.racecast-bak)")
    if plan["start"]:
        print("Starting Companion…")
        # Same frozen-environment handling as the other GUI launches (#572):
        # Companion links the system libraries too.
        _gui_spawn(cmds["start"], None, _gui_child_env("companion")[0],
                   "companion")
    else:
        print(f"Companion already bound to {desired} and running.")
    host = desired if desired != "0.0.0.0" else (ts or "<this-machine-ip>")
    print(f"Companion buttons (tablet): http://{host}:{port}/tablet")
    print("  Admin GUI shares this port. Restrict who reaches it with a Tailscale ACL.")
    return

def companion_stop(rest):
    if simulation.active():
        print(simulation.skipped("companion"))
        return
    cc = _companion()
    import companion_linux as cl
    if not sys.platform.startswith("win") and sys.platform != "darwin":
        unit = cl.detect_unit()
        if unit:
            _companion_stop_linux(cc, cl, unit)
            return
    cmds = _companion_cmds(cc)
    if cmds is None:
        sys.exit(_companion_unsupported_msg())
    if not _companion_running(cc):
        print("companion is not running.")
        return
    print("Stopping Companion…")
    subprocess.run(cmds["quit"], capture_output=True)
    for _ in range(30):
        if not _companion_running(cc):
            print("companion stopped.")
            return
        time.sleep(0.5)
    hint = ("taskkill /F /IM Companion.exe" if sys.platform.startswith("win")
            else "pkill -f Companion")
    print(f"companion may still be running. Force-quit: {hint}")
    return

def companion_restart(rest):
    companion_stop([])
    companion_start(rest)


def companion_enable_control(rest):
    import companion_linux as cl

    raise SystemExit(cl.enable_control())


def companion_status_payload(supported, running, cfg, why=""):
    """Pure: shape the companion status dict from probed facts."""
    url = None
    if running and cfg:
        url = f"http://{cfg.get('bind_ip', '127.0.0.1')}:{cfg.get('http_port', 8000)}/tablet"
    return {"supported": supported, "running": running, "url": url, "why": why}


def companion_status_data():
    """Probe Companion and shape the result (best effort, a broken probe
    reports as unsupported, never raises)."""
    try:
        cc = _companion()
        cmds = _companion_cmds(cc)
        if cmds is None:
            why = ("(Companion.exe not found, set RACECAST_COMPANION_EXE in .env)"
                   if sys.platform.startswith("win") else f"(manual on {sys.platform})")
            return companion_status_payload(False, False, None, why)
        running = _companion_running(cc)
        cfg = None
        if running:
            try:
                with open(cc.companion_config_path(sys.platform), encoding="utf-8") as fh:
                    cfg = json.load(fh)
            except Exception:
                cfg = None
        return companion_status_payload(True, running, cfg)
    except Exception as exc:
        return companion_status_payload(False, False, None, f"check failed: {exc}")


def companion_status(rest):
    d = companion_status_data()
    print(sv.status_line("companion", "?" if d["running"] else None,
                         d["running"], d["url"] or d["why"]))

def _companion_log_path():
    """Newest Companion log file, or None (no logs / unsupported platform)."""
    try:
        cc = _companion()
        logdir = os.path.join(os.path.dirname(cc.companion_config_path(sys.platform)), "logs")
        logs = sorted(glob.glob(os.path.join(logdir, "*")), key=os.path.getmtime)
        return logs[-1] if logs else None
    except Exception:
        return None


def companion_logs(rest):  _logs_cmd("companion", rest)
def obs_logs(rest):        _logs_cmd("obs", rest)
def tailscale_logs(rest):  _logs_cmd("tailscale", rest)


def _streams_static_dir():
    return os.path.join(_runtime_dir(), "static")

def streams_start(rest):
    if simulation.active():
        sys.exit("racecast: static streams serve on the product feed ports 53001/53002, "
                 "so they do not start in simulation mode.")
    _append_tailscale_snapshot()
    raise SystemExit(_run_script("scripts/start-streams.py",
                                 ["--state-dir", _streams_static_dir()] + rest))

def streams_stop(rest):
    # Static feeds serve the same OBS media sources as the relay (same ports),
    # so OBS must drop them here too, but only if feeds actually ran.
    had_feeds = bool(glob.glob(os.path.join(_streams_static_dir(), "feed_*.pid")))
    # No SystemExit: streams_restart() must continue into streams_start().
    _run_script("scripts/stop-streams.py",
                ["--state-dir", _streams_static_dir()] + rest)
    if had_feeds:
        _release_obs_feeds()                # AFTER the kill, see the helper

def streams_run_feed(rest):
    raise SystemExit(_run_script("scripts/loopstream.py", rest))

def streams_restart(rest):
    streams_stop([])
    streams_start(rest)

def streams_status_data(pidfiles=None):
    """Structured per-feed state of the static-streams mode."""
    if pidfiles is None:
        pidfiles = sorted(glob.glob(os.path.join(_streams_static_dir(), "feed_*.pid")))
    feeds = []
    for pf in pidfiles:
        pid = sv.read_pid(pf)
        feeds.append({"label": os.path.basename(pf)[len("feed_"):-len(".pid")],
                      "pid": pid, "alive": sv.pid_alive(pid)})
    return feeds


def streams_status(rest):
    feeds = streams_status_data()
    if not feeds:
        print(sv.status_line("streams", None, False, "(no feeds started)"))
        return
    for f in feeds:
        print(sv.status_line("streams:" + f["label"], f["pid"], f["alive"]))


def streams_logs(rest):    _logs_cmd("streams", rest)


def _http_url(host, port, path):
    return f"http://{host}:{port}{path}"

# The URL openers we will spawn ourselves, in preference order. `gio` takes the
# URL after an `open` verb; the others take it directly.
URL_OPENERS = ("xdg-open", "gio", "kde-open", "gnome-open")
URL_OPENER_SCHEMES = ("http://", "https://")
URL_OPENER_GRACE_S = 1.5      # long enough to catch a dynamic-linker death


def url_opener_argv(platform, url, which=shutil.which):
    """argv for the OS's URL opener, or None when there is nothing to spawn.

    A frozen build cannot use `webbrowser.open()`: it starts the browser as a
    child of THIS process, which inherits the PyInstaller extraction dir on
    LD_LIBRARY_PATH and dies in the dynamic linker before main(). The #572
    failure class, at a site #573 did not cover. Measured on the broadcast box:
    under `LD_LIBRARY_PATH=/tmp/_MEI…` even `/bin/bash` dies with "undefined
    symbol: rl_print_keybinding", so the browser never starts, and `webbrowser`
    sends the child's stderr to devnull so nothing says why. Spawning the opener
    ourselves is what lets us hand it a de-PyInstaller environment.

    Only ever for a real http(s) URL: `open` and `gio open` launch a FILE with
    its default application, so a caller handing over a path, or a `-`-leading
    string an opener would read as a flag, must never reach them. Windows has
    no library-path problem, so it returns None and keeps `webbrowser`, as does
    a box with none of these openers installed.
    """
    if not url.startswith(URL_OPENER_SCHEMES):
        return None
    if platform.startswith("win"):
        return None
    if platform == "darwin":
        return [which("open") or "open", url]
    for tool in URL_OPENERS:
        path = which(tool)
        if path:
            # `--` ends option parsing before the URL, as CPython's webbrowser does.
            return [path, "open", "--", url] if tool == "gio" else [path, url]
    return None


def _spawn_url_opener(argv, env, popen=None, sleep=None):
    """Run the URL opener; return its complaint, or "" when it worked.

    NOT `_gui_spawn`, deliberately. That helper reads "gone after the grace
    period" as death, which is right for a GUI app and wrong here: a URL opener
    HANDS THE URL OVER AND EXITS, so every success would be reported as a death
    and would trigger a second browser. The exit CODE is the signal instead.

    stderr is captured for the same reason `_gui_spawn` captures it. A silent
    dynamic-linker death on stderr=DEVNULL is exactly what kept #572 invisible,
    and this function exists because of that bug. Raises OSError like Popen.
    """
    popen = subprocess.Popen if popen is None else popen
    sleep = time.sleep if sleep is None else sleep
    with tempfile.TemporaryFile() as fh:
        proc = popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=fh,
                     **sv.spawn_kwargs(os.name))
        sleep(URL_OPENER_GRACE_S)
        rc = None if proc is None else proc.poll()
        if rc in (None, 0):
            return ""              # still running, or handed the URL over cleanly
        fh.seek(0)
        text = fh.read().decode("utf-8", "replace")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:3]
    return " / ".join(lines)[:400] or f"exit {rc}"


def _open_url(url, which=shutil.which, platform=None, popen=None, sleep=None,
              browser=None):
    """Open `url` in the producer's browser. `which`/`platform`/`popen`/`sleep`/
    `browser` are test seams (the `_gui_spawn` pattern), so a unit test never has
    to patch the stdlib modules this reaches for."""
    print(f"Opening {url}")
    env = sv.external_tool_env()            # None off the frozen binary
    plat = sys.platform if platform is None else platform
    argv = url_opener_argv(plat, url, which=which) if env is not None else None
    if argv is not None:
        try:
            note = _spawn_url_opener(argv, env, popen=popen, sleep=sleep)
        except OSError as exc:
            note = str(exc)
        if not note:
            return
        print(f"  {argv[0]}: {note}")
        # Last resort only. webbrowser starts the browser as OUR child, which is
        # the very thing that fails on a frozen build, so promise nothing.
        print(f"  falling back to the default browser. If no window appears, "
              f"open {url} yourself")
    (browser or webbrowser.open)(url)


def relay_open_panel(rest):
    _open_url(_http_url("127.0.0.1", _relay_port(), "/panel"))

def relay_open_hud(rest):
    _open_url(_http_url("127.0.0.1", _relay_port(), "/hud"))

def relay_open_status(rest):
    _open_url(_http_url("127.0.0.1", _relay_port(), "/status"))

def _companion_open(path):
    # Companion listens on its bind_ip (the Tailscale IP), not 127.0.0.1. Open that.
    cc = _companion()
    cfg_path = cc.companion_config_path(sys.platform)
    if not os.path.exists(cfg_path):
        sys.exit(f"companion: config not found at {cfg_path}. Launch Companion once, then retry.")
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    _open_url(_http_url(cfg.get("bind_ip", "127.0.0.1"), cfg.get("http_port", 8000), path))

def companion_open_buttons(rest):
    _companion_open("/tablet")

def companion_open_admin(rest):
    _companion_open("/")


def _stint_args(rest):
    """Extract + validate a --stint flag ("--stint 4" or "--stint=4") from an
    argv. Returns the fragment to forward to the relay launch; exits on an
    invalid value (fail fast BEFORE a detached daemon is spawned, its own
    error would only land in the log file)."""
    for i, tok in enumerate(rest):
        val = None
        if tok == "--stint" and i + 1 < len(rest):
            val = rest[i + 1]
        elif tok.startswith("--stint="):
            val = tok.split("=", 1)[1]
        if val is not None:
            if not val.isdigit() or int(val) < 1:
                sys.exit(f"--stint must be a 1-based stint number (got {val!r}).")
            return ["--stint", val]
    return []


def _qualifying_args(rest):
    """['--qualifying'] when the flag is present in argv, else []. Forwarded to
    the relay launch so 'event start --qualifying' brings the stack up in
    qualifying mode (Feed A serves the Qualifying tab). Switch live afterwards via
    the panel / /mode endpoints."""
    return ["--qualifying"] if "--qualifying" in rest else []


def _title_args(rest):
    """['--event-title', VALUE] when `event start` was given --title (or --title=),
    else []: forwarded to the relay launch so 'event start --title "…"' brings the
    stack up with that free-text event title and persists it (#207). Free text: no
    validation beyond presence (the relay sanitizes); an explicit empty value clears
    the title. A bare '--title' whose next token is another flag is NOT consumed."""
    for i, tok in enumerate(rest):
        if tok.startswith("--title="):
            return ["--event-title", tok.split("=", 1)[1]]
        if tok == "--title" and i + 1 < len(rest) and not rest[i + 1].startswith("--"):
            return ["--event-title", rest[i + 1]]
    return []


_EVENT_FLAGS = {
    "start": (("--stint", "--part", "--title", "--driver-telemetry"), ("--qualifying", "--force", "--no-color")),
    "stop": ((), ("--no-report",)),
}


def _check_event_flags(verb, rest):
    """Exit on an argument `event <verb>` does not know: a mistyped --stint would start at stint 1."""
    valued, plain = _EVENT_FLAGS[verb]
    i = 0
    while i < len(rest):
        tok = rest[i]
        name = tok.split("=", 1)[0]
        if name in valued and "=" in tok:
            i += 1
        elif tok in valued:
            if i + 1 >= len(rest) or rest[i + 1].startswith("--"):
                sys.exit(f"event {verb}: {tok} needs a value.")
            i += 2
        elif tok in plain:
            i += 1
        else:
            sys.exit(f"event {verb}: unknown argument {tok!r}. See: racecast event --help")
    return rest


def _event_modules():
    """event/preflight are plain sibling modules of services (scripts/ is on
    sys.path; frozen: hidden-imports in tools/build-binary.py)."""
    import event as ev
    import preflight as pf
    return ev, pf


def _load_relay_module(rel):
    """Load a relay script (hyphenated filename) as a module, repo + package +
    frozen alike: module-level code only defines functions, no side effects."""
    import importlib.util
    path = resource_path(rel)
    name = os.path.splitext(os.path.basename(path))[0].replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _asset_dirs():
    """Where `racecast graphics`/`racecast media` write: always the active profile's
    runtime dir (the one-shot injection points --out there in every run mode --
    see _oneshot_extra)."""
    return (os.path.join(_runtime_dir(), "graphics"),
            os.path.join(_runtime_dir(), "media"))


def _asset_state(ev):
    """Sheet-driven asset facts shared by `racecast event status` and `racecast init`:
    (g_dir, m_dir, missing_g, missing_m). missing_* follow ev.check_assets()
    semantics and are None when the sheet could not be read (fetch_assets_rows
    absorbs fetch errors into None, it never raises). Only module-load /
    directory-resolution failures raise: callers classify/fall back.

    Note: the CLI injects RACECAST_SHEET_ID from the active profile before this
    runs (get-graphics' load_dotenv still fills machine vars from .env)."""
    gg = _load_relay_module("relay/get-graphics.py")
    gm = _load_relay_module("relay/get-media.py")
    gg.load_dotenv(os.path.dirname(os.path.abspath(gg.__file__)))
    g_dir, m_dir = _asset_dirs()
    rows = ev.fetch_assets_rows(gg, os.environ.get("RACECAST_SHEET_ID"))
    missing_g = ev.check_assets(ev.required_graphics(gg, rows), g_dir) if rows else None
    missing_m = ev.check_assets(ev.required_media(gm, rows), m_dir) if rows else None
    return g_dir, m_dir, missing_g, missing_m


def _event_sections(ev, pf):
    """Gather all event-day facts and classify them into report sections."""
    # Apps
    import discord_web
    sim = simulation.active()
    obs_running = _obs_up(ev)
    def skip(name):
        return ev.Result(ev.INFO, name, simulation.SKIPPED)
    if sim:
        apps = [ev.Result(ev.PASS, "OBS", "simulated OBS answering") if obs_running
                else skip("OBS"), skip("Discord"), skip("Tailscale")]
    else:
        discord_web_mode = discord_web.use_web(sys.platform, os.environ)
        apps = [ev.classify_app("obs", obs_running),
                ev.classify_app("discord", ev.app_running("discord"), web=discord_web_mode),
                ev.classify_tailscale(_tailscale_ip())]
    # Scene-collection line: only probe obs-websocket when OBS is actually up
    # (no point paying the connect timeout otherwise). Best effort: a broken
    # probe must never traceback the readiness report.
    if obs_running:
        try:
            import obs_ws
            status, note = obs_ws.get_scene_collection(expected=_active_obs_collection())
            apps.append(ev.classify_scene_collection(status, note))
        except Exception as exc:                     # noqa: BLE001  best effort
            apps.append(ev.Result(ev.WARN, "OBS scene collection",
                                  f"check failed: {exc}"))
    # Services
    pid = _relay_pid()
    alive = sv.pid_alive(pid)
    http_ok = _relay_http_ok() if alive else False
    services = [ev.classify_relay(alive, http_ok, _relay_port(),
                                  starting=alive and not http_ok and _relay_starting())]
    try:
        if sim:
            services.append(skip("Companion"))
        else:
            cc = _companion()
            supported = _companion_cmds(cc) is not None
            services.append(ev.classify_companion(
                _companion_running(cc) if supported else False, supported,
                "" if supported else _companion_unsupported_msg()))
    except Exception as exc:
        services.append(ev.Result(ev.WARN, "Companion", f"check failed: {exc}"))
    # Assets: a broken probe must never traceback the report.
    assets = [_cookies_result(pf)]
    try:
        g_dir, m_dir, missing_g, missing_m = _asset_state(ev)
        assets += [ev.classify_assets("Graphics", missing_g, ev.local_count(g_dir),
                                      ev.FAIL, "run `racecast graphics`"),
                   ev.classify_assets("Media", missing_m, ev.local_count(m_dir),
                                      ev.WARN, "run `racecast media`")]
    except Exception as exc:
        assets.append(ev.Result(ev.WARN, "Graphics/Media", f"check failed: {exc}"))
    config = [ev.classify_env(os.environ.get("RACECAST_SHEET_ID"),
                              os.environ.get("RACECAST_SHEET_PUSH_URL"))]
    lines = True
    st = gt7_data_status_data()
    if st.get("ok"):
        config.append(ev.classify_track_data(st, time.time()))
        lines = ev.has_track_lines(st)
    else:
        config.append(ev.Result(ev.WARN, "GT7 track data", st.get("error") or "check failed"))
    try:
        config.append(ev.classify_track_pick(event_track_read_data()["pick"], lines=lines))
    except Exception as exc:  # noqa: BLE001  a broken probe must never traceback the report
        config.append(ev.Result(ev.WARN, "GT7 track layout", f"check failed: {exc}"))
    return [("Apps", apps), ("Services", services), ("Assets", assets),
            ("Config", config), ("Go-live reminders", [ev.GO_LIVE_REMINDER])]


def event_status(rest):
    ev, pf = _event_modules()
    color = pf.enable_color("--no-color" in rest)
    raise SystemExit(pf.report(_event_sections(ev, pf), color))


def _event_track_path():
    """The active profile's picked GT7 layout file (#1129), read by the relay at start."""
    import gt7_track_pick
    return gt7_track_pick.path_in(_runtime_dir())


def _event_track_db():
    import gt7_tracks
    return gt7_tracks.TrackDB.load(_runtime_base_dir(), resource_path("assets/gt7"))


def _relay_runs_active_profile(alive, foreign):
    """True when a relay answers and runs the active profile, not another one."""
    return bool((alive or _relay_is_alive)()) and not (foreign or _foreign_relay_profile)()


def event_track_read_data(alive=None, fetch=None, path=None, tracks=None, layouts=True,
                          foreign=None):
    """The event's GT7 layout (#1129), with the layout list unless `layouts` is False.
    A relay of this profile -> its live pick plus what recognition named; otherwise the
    persisted pick. Never raises."""
    import gt7_track_pick
    is_alive = _relay_runs_active_profile(alive, foreign)
    if is_alive:
        fetch = fetch or _relay_fetch_json
        try:
            st = fetch(f"http://127.0.0.1:{_relay_port()}/event/track"
                       + ("?layouts=1" if layouts else ""))
            if isinstance(st, dict) and "pick" in st:
                return {"ok": True, "source": "relay", "relay_alive": True,
                        "pick": st.get("pick"), "recognised": st.get("recognised"),
                        "mismatch": bool(st.get("mismatch")),
                        "layouts": st.get("layouts") or []}
        except Exception:  # noqa: BLE001  an older or busy relay: read the file instead
            pass
    try:
        tracks = tracks if tracks is not None else _event_track_db()
        pick = gt7_track_pick.describe(tracks, gt7_track_pick.read_id(path or _event_track_path()))
        return {"ok": True, "source": "file", "relay_alive": is_alive, "pick": pick,
                "recognised": None, "mismatch": False,
                "layouts": gt7_track_pick.layouts(tracks) if layouts else []}
    except Exception as exc:  # noqa: BLE001  surface as a clean error
        return {"ok": False, "error": f"could not read the track layouts: {exc}"}


def event_track_write_data(value, alive=None, post=None, path=None, tracks=None,
                           foreign=None):
    """Pick the event's GT7 layout by id, or clear it with ""/None. A relay of this
    profile -> POST /event/track (live telemetry and the open recording follow at once);
    otherwise the file the profile's next relay start reads. Returns {"ok", "pick",
    "applied"} or {"ok": False, "error"}; never raises."""
    import gt7_track_pick
    official_id = (value or "").strip() if isinstance(value, str) else None
    if value is not None and not isinstance(value, str):
        return {"ok": False, "error": "the layout must be a layout id"}
    official_id = official_id or None
    try:
        tracks = tracks if tracks is not None else _event_track_db()
        if official_id is not None and gt7_track_pick.describe(tracks, official_id) is None:
            return {"ok": False, "error": f"unknown track layout {official_id!r}: "
                                          "see `racecast event track --list`"}
        if _relay_runs_active_profile(alive, foreign):
            post = post or _relay_post_json
            try:
                res = post(f"http://127.0.0.1:{_relay_port()}/event/track", {"id": official_id})
            except Exception as exc:  # noqa: BLE001  surface as a clean error to the UI
                return {"ok": False, "error": f"relay rejected the layout: {exc}"}
            if not isinstance(res, dict) or res.get("error"):
                return {"ok": False, "error": f"relay rejected the layout: "
                                              f"{(res or {}).get('error', res)}"}
            return {"ok": True, "pick": res.get("pick"), "applied": "relay"}
        gt7_track_pick.write_id(path or _event_track_path(), official_id)
        return {"ok": True, "pick": gt7_track_pick.describe(tracks, official_id),
                "applied": "file"}
    except OSError as exc:
        return {"ok": False, "error": f"could not save the layout: {exc}"}
    except Exception as exc:  # noqa: BLE001  surface as a clean error
        return {"ok": False, "error": f"could not set the layout: {exc}"}


def _track_pick_line(pick):
    import gt7_track_pick
    if pick is None:
        return "GT7 track layout: none picked (the track is recognised after the first complete lap)"
    return (f"GT7 track layout: {gt7_track_pick.label(pick)} [{pick['id']}]"
            + (f"\nwarning: {pick['warning']}" if pick.get("warning") else ""))


def _driver_race_path():
    import driver_race
    return driver_race.path_in(_runtime_dir())


def _driver_race_league_path():
    """The league's driver race file in the active profile directory, or None."""
    import driver_race
    active = _active_profile_name()
    if not active:
        return None
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    return os.path.join(pcfg.profiles_dir(root), active, driver_race.FILENAME)


def event_race_read_data(path=None, league_path=None):
    """The driver race's event settings (#1112): formation lap, finish mode, lap count,
    and the league's red flag restart default (#1113) and lap time seconds."""
    import driver_race
    league = driver_race.read_league(league_path or _driver_race_league_path())
    return {"ok": True, "settings": dict(driver_race.read_settings(path or _driver_race_path()), **league)}


def event_race_write_data(changes, alive=None, post=None, path=None, foreign=None,
                          league_path=None):
    """Change the driver race settings. A relay of this profile applies them live
    (POST /drivers/race/settings, which also saves them); otherwise the file the next
    relay start reads. Returns {ok, settings, applied} or {ok: False, error}."""
    import driver_race
    if not isinstance(changes, dict):
        return {"ok": False, "error": "settings must be an object"}
    league_changes = {k: changes[k] for k in ("restart", "last_lap_s") if changes.get(k) is not None}
    try:
        changes = driver_race.validate(changes)
        driver_race.validate_league(league_changes)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    league = league_path or _driver_race_league_path()
    if league_changes and league is None:
        return {"ok": False, "error": "no active profile for the league settings"}

    def save_league():
        """The league's settings, written only once the rest is applied."""
        if not league_changes:
            return None
        try:
            driver_race.write_league(league, league_changes)
        except OSError as exc:
            return {"ok": False, "error": f"could not save the league settings: {exc}"}
        return None
    if not changes:
        return save_league() or {"ok": True, "settings": event_race_read_data(path, league_path)["settings"],
                                 "applied": "profile"}
    if _relay_runs_active_profile(alive, foreign):
        post = post or _relay_post_json
        try:
            res = post(f"http://127.0.0.1:{_relay_port()}/drivers/race/settings", changes)
        except Exception as exc:  # noqa: BLE001  surface as a clean error to the UI
            return {"ok": False, "error": f"relay rejected the settings: {exc}"}
        if not isinstance(res, dict) or not res.get("ok"):
            return {"ok": False, "error": f"relay rejected the settings: {(res or {}).get('error', res)}"}
        saved, applied = res["settings"], "relay"
    else:
        try:
            saved, applied = driver_race.write_settings(path or _driver_race_path(), changes), "file"
        except OSError as exc:
            return {"ok": False, "error": f"could not save the settings: {exc}"}
    failed = save_league()
    if failed:
        return failed
    return {"ok": True, "settings": dict(saved, **driver_race.read_league(league)), "applied": applied}


def _race_line(s):
    finish = (f"after {s['lap_count']} laps" if s["finish_mode"] == "laps" and s["lap_count"]
              else "by lap count (no count set yet)" if s["finish_mode"] == "laps"
              else "by time: Final lap ends it")
    return (f"Driver race: formation lap {'on' if s['formation'] else 'off'}, finish {finish}, "
            f"red flag restart {'staggered release' if s.get('restart', 'keep') == 'keep' else 'release together'}, "
            f"a new lap shows {s.get('last_lap_s', 5)} s on the tower")


def event_race_cmd(rest):
    """racecast event race [--formation on|off] [--laps N | --time] [--restart MODE]
    [--last-lap-seconds N]: show or change the driver telemetry race settings (#1112)."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event race",
        description="Show or change how the driver telemetry race starts and finishes.")
    parser.add_argument("--formation", choices=("on", "off"),
                        help="distance starts after a formation lap (on) or at lap 1 (off)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--laps", type=int, metavar="N",
                      help="finish when the leader completes N laps (GT7 lap counter)")
    mode.add_argument("--time", action="store_true",
                      help="timed race: Race Control or the director triggers Final lap")
    parser.add_argument("--restart", choices=("keep", "neutralise"),
                        help="league default after a red flag: keep = staggered release (each car "
                             "its gap after the leader), neutralise = release together (saved in "
                             "the profile)")
    parser.add_argument("--last-lap-seconds", type=int, metavar="N",
                        help="how long the OBS tower shows a car's new lap time, 1 to 30 "
                             "(saved in the profile)")
    args = parser.parse_args(rest)
    _apply_active_profile_env()
    changes = {}
    if args.formation:
        changes["formation"] = args.formation == "on"
    if args.laps is not None:
        changes.update(finish_mode="laps", lap_count=args.laps)
    if args.time:
        changes["finish_mode"] = "time"
    if args.restart:
        changes["restart"] = args.restart
    if args.last_lap_seconds is not None:
        changes["last_lap_s"] = args.last_lap_seconds
    if not changes:
        print(_race_line(event_race_read_data()["settings"]))
        return
    d = event_race_write_data(changes)
    if not d["ok"]:
        sys.exit(d["error"])
    print(_race_line(d["settings"]))
    if d["applied"] == "file":
        print("No relay runs this profile: its next relay start uses these settings.")
    elif d["applied"] == "profile":
        print("Saved in the profile: the relay uses it at once.")


def _driver_invite_path():
    import driver_invite
    return driver_invite.path_in(_runtime_dir())


_INVITE_HOSTS = {"at": None, "magic": "", "ip": None}


def _invite_hosts(clock=time.monotonic):
    """MagicDNS name and Tailscale IP, looked up at most once a minute: the Control
    Center polls the invite every few seconds and each lookup runs `tailscale`. A
    lookup that found neither is retried 5 s after it ended. `clock` is a test seam.
    In simulation there is no Tailscale: the links name the relay's own loopback address."""
    if simulation.active():
        return "", "127.0.0.1"
    ttl = 60 if _INVITE_HOSTS["magic"] or _INVITE_HOSTS["ip"] else 5
    if _INVITE_HOSTS["at"] is None or clock() - _INVITE_HOSTS["at"] > ttl:
        magic, ip = _tailscale_magicdns(), _tailscale_ip()
        _INVITE_HOSTS.update(at=clock(), magic=magic, ip=ip)   # a hanging lookup takes seconds
    return _INVITE_HOSTS["magic"], _INVITE_HOSTS["ip"]


def _invite_links(invite_id, magic=None, host=None):
    """Funnel and tailnet invite URLs; None for one whose host Tailscale does not know."""
    if magic is None and host is None:
        magic, host = _invite_hosts()
    return {"funnel": f"https://{magic}/console/drive?i={invite_id}" if magic else None,
            "tailnet": f"http://{host}:{_relay_port()}/console/drive?i={invite_id}" if host else None}


def event_invite_data(new=False, path=None, links=None):
    """The event's driver telemetry invite (#1111): {ok, active, funnel, tailnet,
    created}. `new` regenerates it, which revokes every driver code of the old one.
    `path` and `links` are test seams."""
    import driver_invite
    path = path or _driver_invite_path()
    invite = driver_invite.current(path)
    if new and invite is None:
        return {"ok": False, "error": "No event is running: Start event creates the invite"}
    if new:
        invite = driver_invite.create(path, event_at=invite["event_at"])
    if invite is None:
        return {"ok": True, "active": False}
    return dict({"ok": True, "active": True, "created": invite["created"]},
                **(links or _invite_links)(invite["id"]))


def _start_driver_invite(fresh, path=None, race_data=True, links=True):
    """A fresh event gets a new invite, a new public timing link and a driver race
    without the last event's corrections; a takeover, recovery restart or continued
    event keeps them. `race_data` False leaves the corrections and the recording to a
    running relay, which holds them in memory and writes them back. Without `links`
    (driver telemetry off, #1572) the event gets no timing link; the invite still marks
    the running event, and the relay refuses its routes."""
    import driver_invite
    import driver_race
    import race_recording
    import timing_link
    path = path or _driver_invite_path()
    runtime = os.path.dirname(os.path.abspath(path))
    if fresh and race_data:
        driver_race.clear_actions(runtime)
        race_recording.rotate(runtime)
        driver_race.append_audit(runtime, "producer", "new_event")   # the race review's audit window starts here
    if fresh or driver_invite.current(path) is None:
        if not fresh:
            _write_session_joined(runtime)
        driver_invite.create(path)
    timing = timing_link.path_in(runtime)
    if fresh:
        timing_link.clear(timing)       # a new event also starts on the default served path
    if links and (fresh or timing_link.current(timing) is None):
        timing_link.create(timing)
    _sync_public_desk(runtime, fresh=fresh)


def _sync_public_desk(runtime, fresh=False, on=None):
    """Give the running event its public desk link (#1714) when the league's switch is on,
    else none. `fresh` replaces the last event's."""
    import public_desk
    path = public_desk.path_in(runtime)
    if on is None:
        on = _profile_has_telemetry() and public_desk.league_on(_driver_telemetry_env(_active_config()))
    if not on:
        public_desk.clear(path)
    elif fresh or public_desk.current(path) is None:
        public_desk.create(path)


def _stopping_event_mode(alive):
    """The mode of the event being stopped: the one event start recorded in part.json,
    else (a part.json from before `event_mode`) the live relay's, else part.json's
    `mode`; None when none says."""
    doc = _read_on_air(_part_path())
    if doc.get("event_mode") in ("race", "qualifying"):
        return doc["event_mode"]
    mode = _relay_schedule_mode() if alive else None
    if mode is None:
        mode = doc.get("mode") if doc.get("mode") in ("race", "qualifying") else None
    return mode


def _clear_qualifying_result():
    """Drop the last qualifying result, so no later race takes its grid from it."""
    import qualifying_result
    runtime = os.path.dirname(os.path.abspath(_driver_invite_path()))
    try:
        qualifying_result.clear(qualifying_result.path_in(runtime))
    except OSError as exc:
        print(f"qualifying result: not removed ({exc}).")


def _relay_new_event(qualifying=False):
    """Ask the running relay to drop the last event's race data and start a new
    recording, for a new `qualifying` event also the qualifying result; returns what
    the output line says about it."""
    try:
        reply = _relay_post_json(f"http://127.0.0.1:{_relay_port()}/drivers/race/new-event",
                                 {"qualifying": True} if qualifying else {})
        if reply.get("ok"):
            return "race data cleared and a new race recording"
        note = reply.get("error") or "refused"
    except Exception as exc:  # noqa: BLE001  best effort, the start goes on
        note = str(exc)
    return (f"the running relay kept the last race's data ({note}): Stop event and Start "
            "event clear it")


def _stop_driver_invite(path=None):
    """Event stop ends the invite, the drivers' requests, the public timing link and
    the loaded league event."""
    import driver_invite
    import driver_requests
    import league_service
    import public_desk
    import timing_link
    path = path or _driver_invite_path()
    folder = os.path.dirname(os.path.abspath(path))
    failed = []
    for what, clear in (("driver invite", lambda: driver_invite.clear(path)),
                        ("driver requests", lambda: driver_requests.clear(driver_requests.path_in(folder))),
                        ("public timing link", lambda: timing_link.clear(timing_link.path_in(folder))),
                        ("public desk link", lambda: public_desk.clear(public_desk.path_in(folder))),
                        ("league event", lambda: league_service.clear(league_service.path_in(folder)))):
        try:
            clear()
        except OSError as exc:
            failed.append(f"{what}: {exc}")
    if failed:
        raise OSError("; ".join(failed))


def _driver_telemetry_env(rc):
    return os.path.join(rc.profile_dir, pcfg.PROFILE_ENV_NAME) if rc is not None and rc.profile_dir else ""


def driver_telemetry_data(choice=None, league=None, rc=None, runtime=None, alive=None):
    """The driver telemetry switch (#1572): {ok, on, league, event}. `event` is the
    running event's own choice (None: the league's value counts). `choice` 'on' or 'off'
    sets it, 'league' drops it; `league` True or False writes DRIVER_TELEMETRY to
    profile.env. Turned on while the relay runs, a running event gets its timing link; off,
    the relay refuses the invite and timing routes."""
    import driver_invite
    import driver_telemetry
    rc = _active_config() if rc is None else rc
    env = _driver_telemetry_env(rc)
    if not env:
        return {"ok": False, "error": "no active profile"}
    runtime = runtime or _runtime_dir()
    if choice not in (None, "on", "off", "league"):
        return {"ok": False, "error": "choose on, off or league"}
    if league is not None and not isinstance(league, bool):
        return {"ok": False, "error": "league must be true or false"}
    before = driver_telemetry.effective(env, runtime)
    if league is not None:
        written = _set_env_key(env, driver_telemetry.KEY, "on" if league else "off")
        if not written.get("ok"):
            return {"ok": False, "error": written.get("error") or "could not write profile.env"}
    if choice == "league":
        driver_telemetry.clear_event(runtime)
    elif choice is not None:
        driver_telemetry.set_event(runtime, choice == "on")
    on = driver_telemetry.effective(env, runtime)
    invite = os.path.join(runtime, "driver-invite.json")
    if (on and not before and driver_invite.current(invite) is not None   # the invite marks a running event
            and (_relay_is_alive() if alive is None else alive)):
        _start_driver_invite(False, path=invite, race_data=False)
    return {"ok": True, "on": on, "league": driver_telemetry.league_on(env),
            "event": driver_telemetry.event_choice(runtime)}


def _driver_telemetry_off_note():
    """Says so and returns True when the event runs without driver telemetry: its links lead nowhere."""
    import driver_telemetry
    if driver_telemetry.effective(_driver_telemetry_env(_active_config()), _runtime_dir()):
        return False
    print("Driver telemetry is off for this event: no invite and no public timing "
          "(`racecast event telemetry on` turns it on).")
    return True


def _driver_telemetry_flag(rest):
    """True or False from `--driver-telemetry on|off`, None without it."""
    for i, tok in enumerate(rest):
        value = tok.split("=", 1)[1] if tok.startswith("--driver-telemetry=") else (
            rest[i + 1] if tok == "--driver-telemetry" and i + 1 < len(rest) else None)
        if value is None:
            continue
        if value not in ("on", "off"):
            sys.exit("racecast: --driver-telemetry takes on or off")
        return value == "on"
    return None


def event_telemetry_cmd(rest):
    """racecast event telemetry [on|off|league] [--league on|off] (#1572)."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event telemetry",
        description="Show whether the event runs the driver telemetry features (driver invite, "
                    "Race Control driver areas, timing tower, live timing, public timing, race review). "
                    "on or off sets it for this event, league goes back to the league's DRIVER_TELEMETRY; "
                    "Stop event drops the event's choice.")
    parser.add_argument("choice", nargs="?", choices=("on", "off", "league"))
    parser.add_argument("--league", choices=("on", "off"), help="write DRIVER_TELEMETRY in the league's profile.env")
    args = parser.parse_args(rest)
    _apply_active_profile_env()
    d = driver_telemetry_data(choice=args.choice,
                              league=None if args.league is None else args.league == "on")
    if not d["ok"]:
        print(d["error"])
        sys.exit(1)
    source = "the league's DRIVER_TELEMETRY" if d["event"] is None else "this event's choice"
    print(f"Driver telemetry: {'on' if d['on'] else 'off'} ({source}; league: {'on' if d['league'] else 'off'}).")


def flag_signals_data(choice=None, rc=None):
    """What Race Control's flag signals put on air (#1579): {ok, on_air}. `choice` writes
    FLAG_ON_AIR to the league's profile.env; a running relay reads it at the next signal."""
    import flag_signal
    rc = _active_config() if rc is None else rc
    env = _driver_telemetry_env(rc)
    if not env:
        return {"ok": False, "error": "no active profile"}
    if choice is not None:
        if choice not in flag_signal.CHOICES:
            return {"ok": False, "error": "choose graphic, chip, both or off"}
        written = _set_env_key(env, flag_signal.KEY, choice)
        if not written.get("ok"):
            return {"ok": False, "error": written.get("error") or "could not write profile.env"}
    return {"ok": True, "on_air": flag_signal.on_air(env)}


def event_flags_cmd(rest):
    """racecast event flags [graphic|chip|both|off] (#1579)."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event flags",
        description="Show or set what Race Control's flag signals put on air (RED FLAG, SAFETY CAR, VSC, "
                    "the chequered flag at the leader's finish, green at a release): the flag graphic "
                    "from the Sheet Assets, the HUD flag chip, both, or nothing. FLAG_ON_AIR in "
                    "profile.env, default chip.")
    parser.add_argument("choice", nargs="?", choices=("graphic", "chip", "both", "off"))
    args = parser.parse_args(rest)
    d = flag_signals_data(args.choice)
    if not d["ok"]:
        print(d["error"])
        sys.exit(1)
    print(f"Flag signals on air: {d['on_air']}.")


def _timing_links(link_id, magic=None, host=None):
    """Funnel and tailnet URLs of the public timing page; None for an unknown host."""
    if magic is None and host is None:
        magic, host = _invite_hosts()
    return {"funnel": f"https://{magic}/console/timing?l={link_id}" if magic else None,
            "tailnet": f"http://{host}:{_relay_port()}/console/timing?l={link_id}" if host else None}


def timing_link_mod():
    import timing_link
    return timing_link


def _relay_timing_link():
    """The running relay's /drivers/timing-link (served path, hosted link, host status)."""
    try:
        return _relay_fetch_json(f"http://127.0.0.1:{_relay_port()}/drivers/timing-link", timeout=2)
    except Exception:
        return None


def _nudge_relay_timing_host():
    """Let a running relay's timing host publisher act on a change now (best effort)."""
    try:
        _relay_post_json(f"http://127.0.0.1:{_relay_port()}/drivers/timing-host/reload", {}, timeout=2)
    except Exception:
        pass  # no relay running: it reads the files at start


TIMING_END_WAIT_S = 6.0   # covers the publisher's own bounded connect to an old room


def _wait_timing_host_end(relay=None, sleep=time.sleep, clock=time.monotonic):
    """After the timing link was cleared: give a running relay's publisher a bounded
    moment to send `end` to the host before the relay stops."""
    reads = [relay] if relay else [_relay_timing_link, _relay_public_desk]
    deadline = clock() + TIMING_END_WAIT_S
    while True:
        hosts = [(read() or {}).get("host") or {} for read in reads]
        if not any(host.get("configured") and host.get("room") for host in hosts):
            return
        if clock() >= deadline:
            return
        sleep(0.2)


def event_timing_data(new=False, serve=None, path=None, links=None, relay=None, nudge=None,
                      funnel_on=None):
    """The event's public live timing link (#1128): {ok, active, funnel, tailnet, created,
    served, hosted, host}. `new` replaces it, so the old link stops working. `serve`
    (hosted|funnel, #1161) picks the link the producer hands out. `path`, `links`,
    `relay`, `nudge` and `funnel_on` are test seams."""
    import timing_host
    timing_link = timing_link_mod()
    path = path or timing_link.path_in(_runtime_dir())
    link = timing_link.current(path)
    if (new or serve) and link is None:
        return {"ok": False, "error": "No event is running: Start event creates the timing link"}
    if serve is not None and serve not in timing_link.PATHS:
        return {"ok": False, "error": f"serve must be one of {', '.join(timing_link.PATHS)}"}
    if new:
        link = timing_link.create(path)
        (nudge or _nudge_relay_timing_host)()     # the publisher ends the old room now
    if link is None:
        return {"ok": True, "active": False}
    urls = (links or _timing_links)(link["id"])
    live = (relay or _relay_timing_link)()
    if serve == "funnel":
        # The running relay's view wins: it is the one that would send viewers there.
        if live:
            serving = bool(live.get("funnel_url"))
        else:
            import tailscale
            serving = bool(urls.get("funnel")) and (funnel_on or (lambda: tailscale.funnel_on("/console")))()
        if not serving:
            return {"ok": False, "error": "Funnel is not serving /console: turn Funnel on first "
                                          "(racecast funnel on), then switch."}
    if serve is not None:
        timing_link.set_served(path, serve)
        (nudge or _nudge_relay_timing_host)()
        live = (relay or _relay_timing_link)() if live else None
    if live:
        served, hosted, host = live.get("served"), live.get("hosted_url"), live.get("host")
    else:
        host_url = os.environ.get("RACECAST_TIMING_HOST_URL", "")
        hosted = timing_host.viewer_url(host_url, link["id"]) if host_url else None
        served = (timing_link.served(path) or "hosted") if hosted else "funnel"
        host = None
    return dict({"ok": True, "active": True, "created": link["created"], "served": served,
                 "hosted": hosted, "host": host}, **urls)


def event_timing_cmd(rest):
    """racecast event timing [--new] [--serve hosted|funnel]: show the public live timing
    link, replace it, or pick the link to hand out."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event timing",
        description="Show the event's public live timing link (no login, timing data only). "
                    "--new replaces it while an event runs: the old link stops working. "
                    "--serve picks the link to hand out when the league has a timing host; "
                    "viewers on the other page are moved over.")
    parser.add_argument("--new", action="store_true", help="regenerate the timing link")
    parser.add_argument("--serve", choices=("hosted", "funnel"),
                        help="hand out the timing host link or the Funnel link")
    args = parser.parse_args(rest)
    _apply_active_profile_env()
    if _driver_telemetry_off_note():
        return
    d = event_timing_data(new=args.new, serve=args.serve)
    if not d["ok"]:
        print(d["error"])
        sys.exit(1)
    if not d["active"]:
        print("No public timing link: `racecast event start` creates one.")
        return
    print("New public timing link (the old one no longer works):" if args.new
          else "Public timing link:")
    funnel = d["funnel"] or "unknown (is Tailscale up with MagicDNS?)"
    if d.get("hosted"):
        print(f"  hand out ({d['served']}): {d['hosted'] if d['served'] == 'hosted' else funnel}")
        print(f"  hosted:  {d['hosted']}")
        host = d.get("host") or {}
        if host:
            state = "connected" if host.get("connected") else (host.get("last_error") or "not connected")
            print(f"  host:    {state}, {host.get('viewers', 0)} viewers")
    print(f"  funnel:  {funnel}\n"
          f"  tailnet: {d['tailnet'] or 'unknown (is Tailscale up?)'}")


def _relay_public_desk():
    """The running relay's /engineer/public-desk (hosted link, host status), or None."""
    try:
        return _relay_fetch_json(f"http://127.0.0.1:{_relay_port()}/engineer/public-desk", timeout=2)
    except Exception:  # noqa: BLE001  no relay, or one that is starting
        return None


def event_desk_data(choice=None, new=False, env=None, runtime=None, relay=None, nudge=None, available=None):
    """The public read-only Race Engineer desk (#1714): {ok, available, on, configured,
    active, url, created, host}. `choice` "on" or "off" writes the league's switch, `new`
    replaces the running event's link. `env` to `available` are test seams."""
    import driver_invite
    import public_desk
    import timing_host
    env = env or _driver_telemetry_env(_active_config())
    if not env:
        return {"ok": False, "error": "no active profile"}
    available = _profile_has_telemetry() if available is None else available
    runtime = runtime or _runtime_dir()
    path, event = public_desk.path_in(runtime), os.path.join(runtime, "driver-invite.json")
    if choice not in (None, "on", "off"):
        return {"ok": False, "error": "choose on or off"}
    if choice == "on" and not available:
        return {"ok": False, "error": "The public desk needs a solo POV profile with telemetry."}
    if choice is not None:
        written = _set_env_key(env, public_desk.KEY, choice)
        if not written.get("ok"):
            return {"ok": False, "error": written.get("error") or "could not write profile.env"}
    on, running = public_desk.league_on(env), driver_invite.current(event) is not None
    if new:
        if not on or not running:
            return {"ok": False, "error": "No public desk is open: turn it on and start the event first"}
        public_desk.create(path)
    elif choice is not None:
        _sync_public_desk(runtime, on=on and running)
    if new or choice is not None:
        (nudge or _nudge_relay_timing_host)()
    settings, link = timing_host.read_settings(env, timing_host.TELEMETRY), public_desk.current(path)
    return {"ok": True, "available": available, "on": on, "configured": settings is not None,
            "active": link is not None, "created": link["created"] if link else None,
            "url": timing_host.desk_viewer_url(settings.url, link["id"]) if settings and link else None,
            "host": ((relay or _relay_public_desk)() or {}).get("host")}


def event_desk_cmd(rest):
    """racecast event public-desk [on|off] [--new]."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event public-desk",
        description="Show the public read-only Race Engineer desk's link, for anyone, without a login. "
                    "It runs on the league's timing host. on or off sets RACE_ENGINEER_PUBLIC in the "
                    "league's profile.env; --new replaces the running event's link.")
    parser.add_argument("choice", nargs="?", choices=("on", "off"))
    parser.add_argument("--new", action="store_true", help="replace the link: the old one stops working")
    args = parser.parse_args(rest)
    _apply_active_profile_env()
    d = event_desk_data(args.choice, new=args.new)
    if not d["ok"]:
        print(d["error"])
        sys.exit(1)
    print(f"Public Race Engineer desk: {'on' if d['on'] else 'off'}.")
    if not d["on"]:
        return
    if not d["configured"]:
        print("  No timing host: set it up first (`racecast timing-host deploy`).")
    elif not d["active"]:
        print("  No link: `racecast event start` creates one.")
    else:
        print(f"  link: {d['url']}")
        host = d["host"] or {}
        if host:
            state = "connected" if host.get("connected") else (host.get("last_error") or "not connected")
            print(f"  host: {state}, {host.get('viewers', 0)} viewers")


NO_LEAGUE_SERVICE = "No league service: set LEAGUE_SERVICE_URL and LEAGUE_SERVICE_KEY in the profile."


def _league_settings(rc):
    """(Settings or None, problem) of the active league's service."""
    import league_service
    if rc is None:
        return None, "no active profile: create or select one first"
    return league_service.settings(rc.league_service_url, rc.league_service_key)


def league_event_data(rc=None, path=None):
    """The league service, the event loaded from it, the result statuses and the race
    recordings that hold a result, for `racecast event league`/`result` and the Control
    Center. Names the URL, never the key. Never raises."""
    import league_result
    import league_service
    rc = _active_config() if rc is None else rc
    cfg, problem = _league_settings(rc)
    path = path or league_service.path_in(_runtime_dir())
    runtime = os.path.dirname(os.path.abspath(path))
    try:
        event = league_service.read(path)
        results = league_result.read_statuses(league_result.results_path(runtime))
        recordings = _league_recordings(runtime)
    except Exception:  # noqa: BLE001  a status read never fails the page
        event, results, recordings = None, [], []
    return {"ok": True, "configured": cfg is not None, "problem": problem,
            "url": (rc.league_service_url if rc is not None else "") or "",
            "key_set": bool(rc is not None and rc.league_service_key), "event": event,
            "results": results[:LEAGUE_RESULTS_SHOWN], "recordings": recordings,
            "timing_widgets": _league_timing_on(rc)}


def _league_timing_env(rc):
    return os.path.join(rc.profile_dir, pcfg.PROFILE_ENV_NAME) if rc is not None and rc.profile_dir else None


def _league_timing_on(rc):
    import league_widgets
    path = _league_timing_env(rc)
    return bool(path) and league_widgets.timing_switch(path)


def league_timing_data(on, rc=None):
    """Switch the league widgets on the public timing page (LEAGUE_WIDGETS_TIMING in
    profile.env); a running relay picks it up on its next timing tick."""
    import league_widgets
    rc = _active_config() if rc is None else rc
    if not isinstance(on, bool):
        return {"ok": False, "error": "on must be true or false"}
    path = _league_timing_env(rc)
    if not path:
        return {"ok": False, "error": "no active profile"}
    written = _set_env_key(path, league_widgets.TIMING_KEY, "1" if on else "0")
    if not written.get("ok"):
        return {"ok": False, "error": written.get("error") or "could not write profile.env"}
    return {"ok": True, "timing_widgets": _league_timing_on(rc)}


LEAGUE_RESULTS_SHOWN = 12
LEAGUE_RECORDINGS_SHOWN = 10


def _league_recordings(runtime):
    """The newest race recordings that hold a league result: [{file, results}], each
    result {index, ref, race, finished_at}."""
    import glob
    import race_recording
    files = sorted(glob.glob(os.path.join(glob.escape(runtime), "race-recording-*.sqlite")),
                   key=os.path.getmtime, reverse=True)
    out = []
    for path in files:
        try:
            docs = race_recording.stored_results(path)
        except OSError:
            continue
        if docs:
            out.append({"file": os.path.basename(path), "results": [
                {"index": i, "ref": d.get("ref"), "race": d.get("race"), "finished_at": d.get("finished_at")}
                for i, d in enumerate(docs, 1)]})
        if len(out) >= LEAGUE_RECORDINGS_SHOWN:
            break
    return out


def _league_recording_path(recording, runtime):
    """A recording named by the operator: a path, or a file name in the profile's runtime
    folder; without one the current recording. (path, error)."""
    import race_recording
    if not recording:
        path = race_recording.current_path(runtime)
        return (path, "") if path and os.path.isfile(path) else (None, "no current race recording")
    path = os.path.join(runtime, recording) if recording == os.path.basename(recording) else recording
    if os.path.isfile(path):
        return path, ""
    return None, f"no such recording: {recording}"


def _pick_stored_result(docs, race=None, index=None):
    """(doc, error) of the result to send from a recording's stored results."""
    if not docs:
        return None, "this recording holds no finished race result"
    if index is not None:
        if not 1 <= index <= len(docs):
            return None, f"the recording holds {len(docs)} results: pick 1 to {len(docs)}"
        return docs[index - 1], ""
    if race:
        named = [d for d in docs if d.get("race") == race]
        if named:
            return named[-1], ""
        loose = [d for d in docs if not d.get("race")]
        if len(loose) == 1:
            return loose[0], ""
        return None, f"no result of race {race} in this recording: pick one with --index"
    return docs[-1], ""


def _relay_league_send(race):
    """The relay's answer to a resend, its refusal reason included."""
    try:
        return _relay_post_json(f"http://127.0.0.1:{_relay_port()}/league/result/send",
                                {"race": race} if race else {}, timeout=5)
    except http_util.HTTPError as e:
        try:
            reply = json.loads(e.read().decode("utf-8"))
        except ValueError:
            reply = None
        finally:
            e.close()
        if isinstance(reply, dict) and reply.get("error"):
            return {"ok": False, "error": str(reply["error"])}
        raise


def league_result_send_data(race=None, recording=None, index=None, ref=None, rc=None, runtime=None,
                            relay_running=None, relay_send=None, post=None, fetch=None):
    """Send a race's result to the league service; a resend replaces its draft. For the
    current event a running relay rebuilds and sends it (it holds the corrections made
    since the finish); otherwise, or with `recording`, the result a race recording keeps
    goes out. {ok, ...} or {ok: false, error}. The keywords after `ref` are test seams."""
    import league_result
    import league_service
    import race_recording
    rc = _active_config() if rc is None else rc
    cfg, problem = _league_settings(rc)
    if cfg is None:
        return {"ok": False, "error": problem or NO_LEAGUE_SERVICE}
    if race is not None and not isinstance(race, str):
        return {"ok": False, "error": "race must be text"}
    runtime = runtime or _runtime_dir()
    if not recording and index is None and not ref and \
            (relay_running or _relay_already_running_for_active_profile)():
        try:
            reply = (relay_send or _relay_league_send)(race)
        except Exception as exc:  # noqa: BLE001  the relay's answer is reported, never raised
            return {"ok": False, "error": f"the relay did not take the result: {exc}"}
        return dict(reply, via="relay") if reply.get("ok") else reply
    path, problem = _league_recording_path(recording, runtime)
    if path is None:
        return {"ok": False, "error": problem}
    try:
        docs = race_recording.stored_results(path)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    doc, problem = _pick_stored_result(docs, race, index)
    if doc is None:
        return {"ok": False, "error": problem}
    event = league_service.read(league_service.path_in(runtime))
    ref = ref or doc.get("ref") or (event or {}).get("ref")
    race = race or doc.get("race") or (event or {}).get("current")
    if not ref or not race:
        return {"ok": False, "error": "this result names no league race: give the race and the reference"}
    problem = league_service.ref_problem(ref)
    if problem or not league_service.RACE_RE.fullmatch(race):
        return {"ok": False, "error": problem or f"{race} is no race id"}
    body = dict(league_result.clean_body(doc.get("body")), ref=ref, race=race)
    try:
        status = league_result.send(cfg, body, runtime, post=post, fetch=fetch)
    except league_service.ServiceError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "via": os.path.basename(path), "ref": ref, "race": race, "status": status}


def league_result_refresh_data(race=None, ref=None, rc=None, runtime=None, get=None, fetch=None):
    """Ask the league service again for the status of a result sent earlier (default:
    the loaded event's current race)."""
    import league_result
    import league_service
    rc = _active_config() if rc is None else rc
    cfg, problem = _league_settings(rc)
    if cfg is None:
        return {"ok": False, "error": problem or NO_LEAGUE_SERVICE}
    runtime = runtime or _runtime_dir()
    event = league_service.read(league_service.path_in(runtime)) or {}
    ref, race = ref or event.get("ref"), race or event.get("current")
    if not isinstance(ref, str) or not isinstance(race, str) or not ref or not race:
        return {"ok": False, "error": "no league event loaded: give the race and the reference"}
    problem = league_service.ref_problem(ref)
    if problem or not league_service.RACE_RE.fullmatch(race):
        return {"ok": False, "error": problem or f"{race} is no race id"}
    try:
        status = league_result.refresh(cfg, ref, race, runtime, get=get, fetch=fetch)
    except league_service.ServiceError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "status": status}


def _obs_expected_graphics():
    """The '<name>.png' graphics the bundled OBS collection references, or [] without one."""
    import placeholders
    tpl = placeholders.find_obs_template(resource_path("obs"))
    if not tpl:
        return []
    try:
        with open(tpl, encoding="utf-8") as fh:
            return placeholders.expected_graphics_from_template(fh.read())
    except OSError:
        return []


def league_event_load_data(ref, rc=None, path=None, fetch=None, widgets_path=None, graphics_dir=None,
                           graphics_path=None, expected=None, fetch_graphic=None, reload_obs=None):
    """Load the event behind `ref` from the league service into league-event.json, its
    widget list into the profile's league-widgets.json for the scene builders, every
    leg's graphics into league-graphics.json, and the current leg's graphics into the
    Sheet slots their names match. {ok, event, installed, warnings} or {ok: false, error}.
    Every argument after `ref` is a test seam."""
    import league_graphics
    import league_service
    import league_widgets
    rc = _active_config() if rc is None else rc
    cfg, problem = _league_settings(rc)
    if cfg is None:
        return {"ok": False, "error": problem or NO_LEAGUE_SERVICE}
    problem = league_service.ref_problem(ref)
    if problem:
        return {"ok": False, "error": problem}
    ref = ref.strip()
    try:
        event = (fetch or league_service.fetch_event)(cfg, ref)
    except league_service.ServiceError as exc:
        return {"ok": False, "error": str(exc)}
    try:
        doc = league_service.store(path or league_service.path_in(_runtime_dir()), ref, event)
        league_service.store_graphics(graphics_path or league_service.graphics_path_in(_runtime_dir()),
                                      ref, event.get("graphics") or {})
    except OSError as exc:
        return {"ok": False, "error": f"could not save the league event: {exc}"}
    widgets_path = widgets_path or (league_widgets.path_in(rc.profile_dir) if rc.profile_dir else None)
    try:
        if widgets_path:
            league_widgets.remember(widgets_path, event["widgets"])
    except OSError as exc:
        return {"ok": False, "event": doc, "error": "loaded the event, but could not save its widget list "
                f"for the scene builders: {exc}"}
    current = (event.get("graphics") or {}).get(doc["current"], {}) if doc else {}
    result = league_graphics.install(cfg, ref, doc["current"] if doc else None, current,
                                     graphics_dir or os.path.join(_runtime_dir(), "graphics"),
                                     _obs_expected_graphics() if expected is None else expected,
                                     fetch=fetch_graphic, reload_obs=reload_obs)
    return {"ok": True, "event": doc, "installed": result["installed"], "warnings": result["warnings"]}


def league_events_data(rc=None, fetch=None):
    """The events the league service can load, for the Control Center's list and
    `racecast event league`: {ok, configured, supported, events} or {ok: false, error}.
    `supported` is false for a service without the list (HTTP 404). `fetch` is a test seam."""
    import league_service
    rc = _active_config() if rc is None else rc
    cfg, problem = _league_settings(rc)
    if cfg is None:
        return {"ok": False, "configured": False, "error": problem or NO_LEAGUE_SERVICE}
    try:
        events = (fetch or league_service.fetch_events)(cfg)
    except league_service.ServiceError as exc:
        if exc.code == 404:
            return {"ok": True, "configured": True, "supported": False, "events": []}
        return {"ok": False, "configured": True, "error": str(exc)}
    return {"ok": True, "configured": True, "supported": True, "events": events}


def _local_start(instant):
    """A UTC instant `YYYY-MM-DDTHH:MM:SSZ` in this machine's local time, or ""."""
    import datetime
    try:
        t = datetime.datetime.strptime(instant, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return ""
    return t.astimezone().strftime("%a %d %b %H:%M")


def _league_events_lines(d):
    if not d["ok"]:
        return [d["error"]]
    if not d["supported"]:
        return ["The league service lists no events: enter the reference from its match page."]
    if not d["events"]:
        return ["The league service has no event to load right now."]
    lines = ["Events on the league service (`racecast event league REF` loads one):"]
    for e in d["events"]:
        start = _local_start(e["starts_at"])
        lines.append(f"  {e['ref']}  " + "  ".join(x for x in (start, e["title"]) if x))
    return lines


def _league_load_lines(r):
    """The CLI lines of a load result after the event itself: what went where, and each warning."""
    lines = [f"{name} -> {slot}.png" for name, slot in r.get("installed", {}).items()]
    return lines + list(r.get("warnings", []))


def _league_event_lines(d):
    if not d["configured"]:
        return [d["problem"] or NO_LEAGUE_SERVICE]
    lines = [f"League service: {d['url']}"]
    event = d.get("event")
    if not event:
        lines.append("No league event loaded: `racecast event league REF` loads one.")
        return lines
    lines.append(f"Event {event['ref']}: {event['title'] or '(no title)'}")
    for i, race in enumerate(event["races"], 1):
        mark = "  <- current" if race["race"] == event["current"] else ""
        lines.append(f"  {i}. {race['race']} {race['title']}".rstrip() + mark)
    for w in event["widgets"]:
        lines.append(f"  widget {w['id']} ({w['form']}): {w['title']}")
    return lines


def _league_result_lines(d):
    if not d["configured"]:
        return [d["problem"] or NO_LEAGUE_SERVICE]
    lines = []
    for r in d["results"]:
        head = f"  {r.get('ref')} / {r['race']}: "
        if r.get("state") == "failed":
            head += f"not sent ({r.get('error') or 'failed'})"
        elif r.get("state") == "sending":
            head += "sending"
        else:
            head += r.get("status") or "sent"
            if r.get("message"):
                head += f", {r['message']}"
        lines.append(head)
        if r.get("link"):
            lines.append(f"    {r['link']}")
        if r.get("graphic"):
            lines.append(f"    graphic ready for the Director: {r['graphic']}")
        elif r.get("graphic_error"):
            lines.append(f"    graphic refused: {r['graphic_error']}")
    lines.insert(0, "Results:" if lines else "No result sent yet.")
    for rec in d["recordings"]:
        lines.append(f"Recording {rec['file']}:")
        for r in rec["results"]:
            lines.append(f"  {r['index']}. {r['race'] or '(no league race)'}"
                         f"{' of ' + r['ref'] if r['ref'] else ''}")
    return lines


def event_result_cmd(rest):
    """racecast event result [send|refresh] [RACE]: the league result export (#1254)."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event result",
        description="The race result for the league service. The relay sends it when the race "
                    "finishes and retries after a failure. Without an action, show what was sent "
                    "and which race recordings hold a result. `send` sends a race's result again "
                    "(a resend replaces the draft): through the running relay for the current "
                    "event, or from a race recording with --recording. `refresh` asks the service "
                    "for the status of a result sent earlier.")
    parser.add_argument("action", nargs="?", choices=("show", "send", "refresh"), default="show")
    parser.add_argument("race", nargs="?", help="the race id from the event's list (default: the current race)")
    parser.add_argument("--recording", help="a race-recording-*.sqlite file, or its name in the profile's runtime folder")
    parser.add_argument("--index", type=int, help="which result of the recording, as `racecast event result` lists it")
    parser.add_argument("--ref", help="the event reference, when the result names none")
    args = parser.parse_args(rest)
    _apply_active_profile_env()
    if args.action == "send":
        r = league_result_send_data(args.race, args.recording, args.index, args.ref)
        if not r["ok"]:
            print(r["error"])
            sys.exit(1)
        if r.get("via") == "relay":
            print(f"The relay sends the result of {r['race']} now"
                  f"{' (rebuilt from the live race)' if r.get('rebuilt') else ' (from the race recording)'}.")
        else:
            st = r["status"]
            print(f"Sent {r['race']} of {r['ref']} from {r['via']}: {st.get('status')}"
                  f"{', ' + st['message'] if st.get('message') else ''}")
    elif args.action == "refresh":
        r = league_result_refresh_data(args.race, args.ref)
        if not r["ok"]:
            print(r["error"])
            sys.exit(1)
    for line in _league_result_lines(league_event_data()):
        print(line)


def _review_title(recording, runtime):
    """The event title for the review of `recording`: only the current recording belongs
    to the event in event.json."""
    import race_recording
    current = race_recording.current_path(runtime)
    if current and os.path.basename(current) == os.path.basename(recording):
        return _report_event_title()
    return ""


def _event_review_window(runtime):
    """(start, end) of the current event for a review without a race recording, or None
    when no event start is on record: the audit's last `new_event`, else session.json."""
    import race_review
    try:
        with open(os.path.join(runtime, "session.json"), encoding="utf-8") as fh:
            session = json.load(fh)
        stopped = session.get("stop")
        started = max((float(session[k]) for k in ("start", "joined") if session.get(k) is not None),
                      default=None)
    except (OSError, ValueError, TypeError, AttributeError):
        started = stopped = None
    start = race_review.event_start(race_review.audit_records(runtime), started)
    if start is None:
        return None
    ended = isinstance(stopped, (int, float)) and not isinstance(stopped, bool) and stopped > start
    return start, stopped if ended else time.time()


def race_review_make_data(recording=None, runtime=None, rc=None):
    """Write the race review of a recording (default: the current one, and for an event
    without one the review of the event itself) under runtime/<profile>/reviews/ and copy
    it into the profile's folder when set. {ok, path, size, copy, warning} or
    {ok: false, error}."""
    import race_review
    runtime = runtime or _runtime_dir()
    if recording is not None and (not isinstance(recording, str) or recording != os.path.basename(recording)
                                  or not race_review.RECORDING_RE.match(recording)):
        return {"ok": False, "error": "name a race-recording-*.sqlite file of this profile"}
    path, problem = _league_recording_path(recording, runtime)
    if path is None and recording is not None:
        return {"ok": False, "error": problem}
    try:
        rc = _active_config() if rc is None else rc
    except Exception:  # noqa: BLE001  the league name only labels the page
        rc = None
    league = (rc.name if rc is not None else "") or ""
    try:
        if path is None:
            window = _event_review_window(runtime)
            if window is None:
                return {"ok": False, "error": "no event to review: none was started on this machine"}
            import report_telemetry
            got = race_review.write_event(
                runtime, window[0], sessions=report_telemetry.session_laps(_report_telemetry(*window)),
                title=_report_event_title(), league=league)
        else:
            got = race_review.write(runtime, path, title=_review_title(path, runtime), league=league)
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"no race review: {exc}"}
    return dict(got, ok=True)


def race_review_list_data(runtime=None):
    """The profile's race recordings and reviews and the copy folder, for the Control Center."""
    import race_review
    try:
        return dict(race_review.listing(runtime or _runtime_dir()), ok=True, profile=_active_profile_name())
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def race_review_folder_data(folder, runtime=None):
    """Set the profile's race review folder on this machine ("" clears it)."""
    import race_review
    if not isinstance(folder, str):
        return {"ok": False, "error": "folder must be text"}
    runtime = runtime or _runtime_dir()
    try:
        kept = race_review.set_folder(runtime, folder)
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "folder": kept, "folder_ok": bool(kept) and os.path.isdir(kept),
            "warning": f"{kept} does not exist now: reviews stay under runtime until it does"
            if kept and not os.path.isdir(kept) else ""}


def race_review_file(name, runtime=None):
    """The path of a review the Control Center may download, or None."""
    import race_review
    return race_review.review_path(runtime or _runtime_dir(), name)


def _human_size(n):
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, n // 1024)} KB"


def _print_review(r):
    print(f"Race review written -> {r['path']} ({_human_size(r['size'])})")
    if r.get("copy"):
        print(f"Copied -> {r['copy']}")
    if r.get("warning"):
        print(f"warning: {r['warning']}")


def event_review_cmd(rest):
    """racecast event review list|make|folder: the race review file (#1440)."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event review",
        description="The race review: one HTML file per race recording with the standings over "
                    "the whole event, lap times, DC events and the log of decisions, for the "
                    "stewards. An event without a race recording gets the file with its log "
                    "and, on a solo profile with telemetry, the driver's own laps. It opens in "
                    "a browser without the relay. `event stop` makes it; "
                    "`make` makes it for any recording. It lands under the profile's runtime "
                    "folder and, when set, as a copy in the folder `folder PATH` sets on this "
                    "machine. Nothing is sent anywhere.")
    parser.add_argument("action", nargs="?", choices=("list", "make", "folder"), default="list")
    parser.add_argument("target", nargs="?",
                        help="make: a race-recording-*.sqlite name (default: the current one, "
                             "without one the current event); "
                             "folder: the folder to copy reviews into")
    parser.add_argument("--clear", action="store_true", help="folder: stop copying reviews")
    args = parser.parse_args(rest)
    _apply_active_profile_env()
    if args.action == "make":
        r = race_review_make_data(args.target)
        if not r["ok"]:
            print(r["error"])
            sys.exit(1)
        _print_review(r)
        return
    if args.action == "folder" and (args.target is not None or args.clear):
        r = race_review_folder_data("" if args.clear else args.target)
        if not r["ok"]:
            print(r["error"])
            sys.exit(1)
        if r.get("warning"):
            print(f"warning: {r['warning']}")
    d = race_review_list_data()
    if not d["ok"]:
        print(d["error"])
        sys.exit(1)
    print(f"Copy folder: {d['folder']}{'' if d['folder_ok'] else ' (missing)'}" if d["folder"]
          else "Copy folder: none (`racecast event review folder PATH` sets one)")
    if args.action == "folder":
        return
    if not d["items"]:
        print("No race recordings and no reviews.")
    for item in d["items"]:
        review = f"{item['review']} ({_human_size(item['size'])})" if item["review"] else "no review yet"
        source = item["recording"] or ("(event without a race recording)" if item.get("event") else "(recording gone)")
        print(f"  {source}: {review}")


def event_league_cmd(rest):
    """racecast event league [REF]: load the event REF from the league service, or show
    the loaded one (#1253)."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event league",
        description="Load the event behind REF from the league's own service (LEAGUE_SERVICE_URL "
                    "and LEAGUE_SERVICE_KEY in the profile): its races in order and its widgets. "
                    "Without REF, show the loaded event and the events the service offers. "
                    "`racecast event stop` clears it.")
    parser.add_argument("ref", nargs="?", help="the reference the league service shows on its "
                                               "match or event page")
    args = parser.parse_args(rest)
    _apply_active_profile_env()
    if args.ref is not None:
        r = league_event_load_data(args.ref)
        if not r["ok"]:
            print(r["error"])
            sys.exit(1)
        for line in _league_load_lines(r):
            print(line)
    status = league_event_data()
    for line in _league_event_lines(status):
        print(line)
    if args.ref is None and status["configured"]:
        for line in _league_events_lines(league_events_data()):
            print(line)


def event_invite_cmd(rest):
    """racecast event invite [--new]: show the driver telemetry invite link, or
    regenerate it (#1111)."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="racecast event invite",
        description="Show the event's driver telemetry invite link. --new replaces it while an "
                    "event runs: every driver then registers again on the new link.")
    parser.add_argument("--new", action="store_true", help="regenerate the invite link")
    args = parser.parse_args(rest)
    _apply_active_profile_env()
    if _driver_telemetry_off_note():
        return
    d = event_invite_data(new=args.new)
    if not d["ok"]:
        print(d["error"])
        sys.exit(1)
    if not d["active"]:
        print("No driver invite: `racecast event start` creates one.")
        return
    print(("New driver invite link (the old one no longer works):" if args.new
           else "Driver invite link:"))
    print(f"  funnel:  {d['funnel'] or 'unknown (is Tailscale up with MagicDNS?)'}\n"
          f"  tailnet: {d['tailnet'] or 'unknown (is Tailscale up?)'}")


def event_track_cmd(rest):
    """racecast event track [ID | --clear | --list]: show, pick or clear the event's
    GT7 layout (#1129)."""
    import argparse
    import gt7_track_pick
    parser = argparse.ArgumentParser(
        prog="racecast event track",
        description="Show, pick or clear the GT7 track layout of the event.")
    parser.add_argument("layout", nargs="?", help="layout id from --list")
    parser.add_argument("--clear", action="store_true", help="remove the pick")
    parser.add_argument("--list", action="store_true", help="list every GT7 layout")
    args = parser.parse_args(rest)
    if args.list:
        d = event_track_read_data()
        if not d["ok"]:
            sys.exit(d["error"])
        for row in d["layouts"]:
            print(f"{row['id']}  {gt7_track_pick.label(row)}"
                  + ("" if row["line"] else "  (no downloaded line)"))
        return
    if args.clear or args.layout:
        if args.clear and args.layout:
            sys.exit("racecast event track: give a layout id or --clear, not both")
        d = event_track_write_data(None if args.clear else args.layout)
        if not d["ok"]:
            sys.exit(d["error"])
        print(_track_pick_line(d["pick"]))
        if d["applied"] == "file":
            print("No relay runs this profile: its next relay start uses this layout.")
        return
    d = event_track_read_data()
    if not d["ok"]:
        sys.exit(d["error"])
    print(_track_pick_line(d["pick"]))
    if d.get("mismatch") and d.get("recognised"):
        print(f"warning: the lap matches {gt7_track_pick.label(d['recognised'])}, "
              "not the picked layout")


def takeover_plan(status, stint_override=None, qualifying_flag=False):
    """Derive event-start params for a producer takeover from A's /status (a dict,
    or None when A was unreachable) plus operator overrides. Pure. Returns
    {stint, qualifying, source}: --stint always wins (source 'override'); else A's
    live block (source 'relay'); else, no override and A unreachable / an older
    relay without a live block, stint is None (source 'sheet') and the CLI asks
    for --stint rather than silently starting at stint 1 mid-race. --qualifying
    forces qualifying regardless of A."""
    if stint_override is not None:
        return {"stint": stint_override, "qualifying": bool(qualifying_flag),
                "source": "override"}
    live = status.get("live") if isinstance(status, dict) else None
    if isinstance(live, dict) and live.get("stint") is not None:
        return {"stint": live["stint"],
                "qualifying": bool(qualifying_flag) or live.get("mode") == "qualifying",
                "source": "relay"}
    return {"stint": None, "qualifying": bool(qualifying_flag), "source": "sheet"}


def league_guard(a_sheet_id, b_sheet_id, force):
    """Block a takeover into the wrong league: a message when both league ids
    (SHEET_ID) are known, differ, and not force; else None (match, forced, or one
    id unknown -> cannot verify, allow). Pure."""
    if force or not a_sheet_id or not b_sheet_id or a_sheet_id == b_sheet_id:
        return None
    return (f"league mismatch: producer A is league {a_sheet_id}, but your active "
            f"profile is league {b_sheet_id}. Wrong profile? re-run with --force "
            f"to take over anyway")


def _takeover_event_title(status):
    """Producer A's on-air event title (#207) to adopt at takeover, or None to leave
    the local title untouched. A unreachable (status None) or an older relay whose
    /status omits the field. An empty string is a valid value (A has no title -> clear
    ours to match). Pure."""
    if not isinstance(status, dict) or "event_title" not in status:
        return None
    title = status.get("event_title")
    return title if isinstance(title, str) else None


def _announce_takeover(status, plan, a_title):
    """Announce a producer takeover (#317): a Discord push + a Health-Monitor marker
    on THIS machine, both naming the producers (B = us via _resolve_producer_name,
    A = the outgoing one from /status). Fully best-effort. Any failure prints one
    note and returns, never blocking the bring-up. Own function so the takeover
    tests stub its network/DB I/O."""
    try:
        b_name = _resolve_producer_name()
        a_name = _takeover_producer(status)
        mode_label = "qualifying mode" if plan["qualifying"] else "race mode"
        webhook, _league = _active_discord_webhook()
        if webhook:
            _post_discord_webhook(webhook, notify.takeover_discord_payload(
                b_name, a_name, plan["stint"], mode_label,
                event_title=(a_title or "")))
        conn = hsmod.open_db(_health_db_path()); hsmod.migrate(conn)
        hsmod.record_event(conn, time.time(), "takeover",
                           label=(f"{b_name} took over from {a_name}" if a_name
                                  else f"{b_name} took over"),
                           producer=b_name,
                           metadata={"from": a_name, "stint": plan["stint"]})
        conn.close()
    except Exception as exc:  # noqa: BLE001  best-effort, never blocks the bring-up
        print(f"note: takeover announcement failed ({type(exc).__name__}). Continuing.")


def _event_gate_results(ev, pf):
    """The static preconditions `racecast event start` cannot fix by launching
    services: the active league's .env/SHEET_ID, the broadcast graphics/media,
    and the YouTube cookies. (Relay/OBS/Companion/Tailscale are exactly what
    event start brings up, so they are deliberately excluded, gating on them
    would abort every bring-up.) Mirrors the classifiers used in
    _event_sections so the gate and the readiness report agree."""
    results = [ev.classify_env(os.environ.get("RACECAST_SHEET_ID"),
                               os.environ.get("RACECAST_SHEET_PUSH_URL")),
               _cookies_result(pf)]
    try:
        g_dir, m_dir, missing_g, missing_m = _asset_state(ev)
        results += [ev.classify_assets("Graphics", missing_g, ev.local_count(g_dir),
                                       ev.FAIL, "run `racecast graphics`"),
                    ev.classify_assets("Media", missing_m, ev.local_count(m_dir),
                                       ev.WARN, "run `racecast media`")]
    except Exception as exc:                          # noqa: BLE001  best effort
        results.append(ev.Result(ev.WARN, "Graphics/Media", f"check failed: {exc}"))
    return results


GUI_LAUNCH_GRACE_S = 1.5      # long enough to catch a dynamic-linker death


def _gui_child_env(app, ev=None):
    """Environment for spawning a GUI app: the de-PyInstaller base, plus the
    headless session overrides on top.

    A GUI app links the SYSTEM libraries, so it must not inherit the frozen
    binary's LD_LIBRARY_PATH: it points at our extracted _MEI bundle and the app
    loads our libssl instead, dying with "version `OPENSSL_x.y.z' not found"
    (#572). `external_tool_env()` returns None off the frozen binary, so a source
    run is unchanged. Returns (env, overrides).
    """
    ev = _event_modules()[0] if ev is None else ev
    overrides = ev.launch_env(app, sys.platform)
    env = sv.external_tool_env()
    if overrides:
        env = dict(os.environ if env is None else env)
        env.update(overrides)
    return env, overrides


OBS_EXIT_WAIT_S = 30


def _wait_for_obs_exit(timeout=OBS_EXIT_WAIT_S):
    ev = _event_modules()[0]
    return ev.wait_for_app_exit("obs", timeout=timeout,
        progress=lambda: print("obs: waiting for the existing process to exit (up to 30 seconds)...",
                               flush=True))


def _gui_spawn(argv, cwd, env, app, popen=None, sleep=None):
    """Launch a GUI app and surface an IMMEDIATE death in its own words.

    stderr used to go straight to DEVNULL, so an app that died in the dynamic
    linker left no trace on any surface and the bring-up could only report
    "still not up": which is why #572 stayed invisible. Capture into a temp
    file and, if the process is already gone a moment later, print what it said.
    A survivor's buffer is dropped: a live GUI app's stderr is not ours to keep.
    Raises OSError like Popen; returns the note it printed ("" when the app is
    still alive).
    """
    if simulation.active():
        raise OSError(f"{app} not launched in simulation mode")
    if app == "obs" and not _wait_for_obs_exit():
        raise OSError("OBS is still running or shutting down after 30 seconds; "
                      "no second instance started. Wait for OBS to exit and try again")
    popen = subprocess.Popen if popen is None else popen
    sleep = time.sleep if sleep is None else sleep
    with tempfile.TemporaryFile() as fh:
        proc = popen(argv, cwd=cwd, env=env, stdout=subprocess.DEVNULL,
                     stderr=fh, **sv.spawn_kwargs(os.name))
        sleep(GUI_LAUNCH_GRACE_S)
        if proc is None or proc.poll() is None:
            return ""                    # still running, nothing to report
        fh.seek(0)
        text = fh.read().decode("utf-8", "replace")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:3]
    note = " / ".join(lines)[:400]
    print(f"{app}: exited immediately"
          + (f". {note}" if note else " (no output)."))
    return note


def _event_launch(ev, app, popen=None, sleep=None):
    """Best-effort GUI-app launch: report and continue on every failure path.
    Returns True iff a launch was actually attempted."""
    if simulation.active():
        print(simulation.skipped(app))
        return False
    import install_apps
    if not install_apps.app_present(app, sys.platform):
        print(f"{app}: not installed. Run `racecast install-apps`.")
        return False
    cmd = ev.launch_command(app, sys.platform)
    if cmd is None:
        hint = ("run `sudo tailscale up`" if app == "tailscale"
                else "launch it manually")
        print(f"{app}: cannot launch automatically. {hint}.")
        return False
    argv, cwd = cmd
    child_env, overrides = _gui_child_env(app, ev)
    if overrides:
        print("{}: targeting the autologin session ({}).".format(
            app, ", ".join("{}={}".format(k, v) for k, v in sorted(overrides.items()))))
    print(f"{app}: launching…")
    try:
        _gui_spawn(argv, cwd, child_env, app, popen=popen, sleep=sleep)
    except OSError as exc:
        print(f"{app}: launch failed ({exc}).")
        return False
    return True


def _tailscale_login_hint(platform=None):
    """How to complete a first-time Tailscale sign-in, per OS. Linux has no GUI
    app: the one-time auth is `sudo tailscale up`, which prints a
    https://login.tailscale.com/… URL to open in a browser. macOS/Windows have
    the GUI app that drives the login."""
    platform = sys.platform if platform is None else platform
    if platform.startswith("linux"):
        return ("run `sudo tailscale up` in a terminal, then open the printed "
                "https://login.tailscale.com/… URL in a browser to sign in")
    return "open the Tailscale app and sign in"


def _tailscale_operator_hint(verb, platform=None):
    """Suffix for a failed Linux `tailscale up/down`: those need root to write
    prefs ("Access denied: prefs write access denied"). The one-time fix that
    ALSO makes the Control Center Connect/Disconnect buttons work without sudo is
    `sudo tailscale set --operator=$USER`. Empty off Linux (no suffix needed)."""
    platform = sys.platform if platform is None else platform
    if not platform.startswith("linux"):
        return ""
    return (f". Linux needs root for this. One-time fix so up/down (and the "
            f"Control Center buttons) work WITHOUT sudo: `sudo tailscale set "
            f"--operator=$USER`. Or run `sudo tailscale {verb}` now.")


def _tailscale_connect(ev=None):
    """Best-effort connect: argument-less `tailscale up` keeps all settings
    ("the opposite of tailscale down"). Launches the app first when no backend
    answers (macOS: the backend only lives while the app runs); never runs `up`
    in NeedsLogin: that would trigger the interactive browser login. Shared by
    `racecast tailscale up` and `racecast event start`; returns the tailnet IP or None."""
    if simulation.active():
        print(simulation.skipped("tailscale"))
        return None
    import tailscale as ts
    binary, state, ip = ts.tailscale_backend()
    if ts.plan_tailscale_up(state) == "launch-app":
        ev = ev or _event_modules()[0]
        if not _event_launch(ev, "tailscale"):
            return None  # _event_launch already printed the actionable hint
        for _ in range(20):  # ~10 s for the backend to come up
            time.sleep(0.5)
            binary, state, ip = ts.tailscale_backend()
            if state:
                break
    action = ts.plan_tailscale_up(state)
    if action == "connected":
        print(f"tailscale: already connected ({ip or 'no IPv4 yet'}).")
        return ip
    if action == "needs-login":
        print(f"tailscale: logged out. {_tailscale_login_hint()}.")
        return None
    if action == "launch-app":  # the backend never came up
        print("tailscale: not running. Start the Tailscale app manually.")
        return None
    ok, detail = ts.tailscale_up(binary)
    if not ok:
        print(f"tailscale: `up` failed: {detail}{_tailscale_operator_hint('up')}")
        return None
    for _ in range(20):  # ~10 s for the tailnet to come up
        ip = ts.detect_tailscale_ip()
        if ip:
            break
        time.sleep(0.5)
    print(f"tailscale: connected ({ip})." if ip
          else "tailscale: `up` succeeded but no tailnet IP yet.")
    return ip


def tailscale_up_cmd(_rest):
    raise SystemExit(0 if _tailscale_connect() or simulation.active() else 1)


def tailscale_down_cmd(_rest):
    if simulation.active():
        print(simulation.skipped("tailscale"))
        return
    import tailscale as ts
    binary, state, _ip = ts.tailscale_backend()
    if state != "Running":
        print("tailscale: not connected.")
        return
    ok, detail = ts.tailscale_down(binary)
    if not ok:
        sys.exit(f"tailscale: `down` failed: {detail}{_tailscale_operator_hint('down')}")
    print("tailscale: disconnected.")


def tailscale_status_cmd(_rest):
    import tailscale as ts
    _binary, state, ip = ts.tailscale_backend()
    if state is None:
        print("Tailscale: backend not running. `racecast tailscale up` starts and connects it.")
    elif state == "Running":
        print(f"Tailscale: connected ({ip or 'no IPv4 yet'}).")
    elif state in ("NeedsLogin", "NeedsMachineAuth"):
        print(f"Tailscale: {state}. {_tailscale_login_hint()}.")
    else:
        print(f"Tailscale: {state}. Run `racecast tailscale up` to connect.")
    _append_tailscale_snapshot()


def _obs_up(ev):
    """Whether OBS is there to talk to: the process, or in simulation the simulated
    OBS WebSocket answering."""
    if not simulation.active():
        return ev.app_running("obs")
    import obs_ws
    return obs_ws.wait_until_ready(timeout=0)[0]


OBS_READY_TIMEOUT_S = 30      # OBS loading a big scene collection is not quick
# An OBS that is already running answers at once; this bound only stops a hung OBS from
# holding up the relay start (#1038). The late check after the launches still runs.
OBS_EARLY_READY_TIMEOUT_S = 5


def _wait_for_obs_ready(timeout=OBS_READY_TIMEOUT_S, early=False):
    """Give a just-launched OBS time to answer obs-websocket. Best effort: a
    timeout is a note, never a blocked bring-up (OBS may simply not be there).
    Returns True when OBS answers. `early` marks event start's probe before the relay
    starts: the late probe after the launches follows it, so its note says so."""
    try:
        import obs_ws
        ok, note = obs_ws.wait_until_ready(timeout=timeout)
    except Exception as exc:                         # noqa: BLE001  best effort
        print(f"obs: readiness check skipped ({exc}).")
        return False
    if not ok and early:
        print(f"obs: not answering obs-websocket after {timeout:.0f}s yet. The scene "
              f"collection check will retry after the launches ({note}).")
    elif not ok:
        print(f"obs: not answering obs-websocket after {timeout:.0f}s. "
              f"The scene collection, page refresh and Standby switch may be "
              f"skipped ({note}).")
    return ok


def _check_scene_collection():
    """At `event start`, align OBS's scene collection with the active profile.
    Default-on auto-switch (RACECAST_OBS_COLLECTION_SWITCH=0 -> warn-only, the old
    behaviour). Best-effort: never blocks bring-up. Safe to automate here because OBS
    refuses a collection switch while an output is active (set_scene_collection returns
    (False, ...)), and no output is active during bring-up. The manual fallback stays
    `racecast obs collection set` / the Control Center OBS row.
    Returns True when it switched the collection, False when OBS answered but no
    switch happened (already correct, switch off or refused, collection missing), and
    None when OBS was not reached."""
    try:
        import obs_ws
        status, note = obs_ws.get_scene_collection(expected=_active_obs_collection())
    except Exception as exc:                         # noqa: BLE001  best effort
        print(f"obs: scene collection check skipped ({exc}).")
        return None
    action, detail = obs_ws.scene_collection_action(
        status, note, _collection_switch_enabled())
    if action == "skip":
        print(f"obs: scene collection check skipped. {detail}.")
        return None
    elif action == "ok":
        print(f"obs: scene collection '{detail}' active. Correct.")
    elif action == "switch":
        ok, snote = obs_ws.set_scene_collection(name=detail)
        if ok:
            print(f"obs: scene collection switched to '{detail}' "
                  f"(was '{status['current']}').")
            return True
        else:
            print(f"obs: WARNING. Could not switch to scene collection '{detail}'. "
                  f"{snote}. Switch with `racecast obs collection set` (or the OBS row "
                  f"in the Control Center) before going live.")
    elif action == "warn_present":
        print(f"obs: WARNING. Scene collection '{detail['current']}' active, expected "
              f"'{detail['expected']}'. Switch with `racecast obs collection set` (or the "
              f"OBS row in the Control Center) before going live.")
    else:  # warn_absent
        print(f"obs: WARNING. Scene collection '{detail['current']}' active, expected "
              f"'{detail['expected']}' not found in OBS. Import it with `racecast setup` "
              f"before going live.")
    return False


# #1038: how racecast.py recognises, in the relay's /status `last_error`, a local
# capture feed that gave up because the card was busy. Both are substrings of the
# relay's own strings (LOCAL_DEVICE_BUSY and the dead-serve pause message);
# t_local_busy_marks_match_the_relay pins them.
LOCAL_BUSY_MARK = "capture device busy"
FEED_PAUSED_MARK = "paused after"
# Relay.reload() re-reads the Sheet (source.refresh(timeout=6)) before it answers.
RELAY_RELOAD_TIMEOUT_S = 10


def busy_paused_local_feeds(status):
    """Feed letters the relay paused because the capture card was busy: idle (the
    dead-serve pause), never serving or operator-stopped, and the error names both
    the pause and the busy card. Anything malformed yields []."""
    feeds = status.get("feeds") if isinstance(status, dict) else None
    if not isinstance(feeds, dict):
        return []
    out = []
    for name, feed in sorted(feeds.items()):
        if not isinstance(feed, dict) or feed.get("state") != "idle":
            continue
        err = feed.get("last_error") or ""
        if LOCAL_BUSY_MARK in err and FEED_PAUSED_MARK in err:
            out.append(name)
    return out


def _reload_busy_local_feeds(fetch=None):
    """After a scene-collection switch freed the capture card, retry every feed the
    relay paused on a busy card, once, through the same GET /reload/<feed> route as
    the Director Panel's RELOAD button. A playing feed is never touched. Best effort:
    each failure prints one line and nothing raises. Returns the reloaded feeds."""
    fetch = fetch or _relay_fetch_json
    base = f"http://127.0.0.1:{_relay_port()}"
    try:
        status = fetch(f"{base}/status")
    except Exception as exc:                         # noqa: BLE001  best effort
        print(f"relay: busy capture feed check skipped ({exc}).")
        return []
    reloaded = []
    for name in busy_paused_local_feeds(status):
        try:
            fetch(f"{base}/reload/{name}", timeout=RELAY_RELOAD_TIMEOUT_S)
        except Exception as exc:                     # noqa: BLE001  best effort
            print(f"relay: could not retry Feed {name} after the collection switch "
                  f"({exc}). Press RELOAD {name} on the Director Panel.")
            continue
        print(f"relay: Feed {name} retried: the collection switch freed the capture card.")
        reloaded.append(name)
    return reloaded


def _align_scene_collection(relay_up=None):
    """Align OBS's scene collection; when that actually switched it, retry the local
    feeds a card held by the previous collection had paused (#1038). `relay_up` gates
    the retry (no relay yet = nothing can be paused). Returns _check_scene_collection's
    outcome (None = OBS not reached)."""
    outcome = _check_scene_collection()
    if outcome and (relay_up is None or relay_up()):
        _reload_busy_local_feeds()
    return outcome


def _switch_to_standby():
    """After bring-up, park OBS on the Standby scene (Director Guide: start on
    Standby, then Start Streaming). Default-on; RACECAST_OBS_STANDBY_ON_START=0
    disables. Best-effort: never blocks bring-up, and NEVER cuts a live program
    (switch_to_scene_if_idle skips when OBS output is active)."""
    if not _standby_on_start_enabled():
        return
    try:
        import obs_ws
    except Exception as exc:                          # noqa: BLE001  best effort
        print(f"obs: standby switch skipped ({exc}).")
        return
    action, note = obs_ws.switch_to_scene_if_idle(STANDBY_SCENE)
    if action == "switched":
        print(f"obs: switched to the '{STANDBY_SCENE}' scene. Ready to Start Streaming.")
    elif action == "live":
        print(f"obs: '{STANDBY_SCENE}' switch skipped. {note}.")
    else:  # error
        print(f"obs: '{STANDBY_SCENE}' switch skipped. {note}. "
              f"Switch to Standby manually before going live.")


def _event_start_telemetry(rest, fresh):
    """Whether the starting event runs driver telemetry: a new event drops the last
    event's choice, `--driver-telemetry on|off` sets this one's, else the league's counts."""
    import driver_telemetry
    flag = _driver_telemetry_flag(rest)
    runtime = _runtime_dir()
    if fresh:
        driver_telemetry.clear_event(runtime)
    if flag is not None:
        driver_telemetry.set_event(runtime, flag)
    return driver_telemetry.effective(_driver_telemetry_env(_active_config()), runtime)


def _event_start_relay(rest, _new_session):
    """The relay step of `event start`. What it resets depends on whether a relay runs, so
    it holds the start lock from that question until the relay is up."""
    with _relay_start_turn(rest):
        _event_start_relay_locked(rest, _new_session)


def _event_start_relay_locked(rest, _new_session):
    # A takeover forwards --stint so the feeds
    # start at the stint on air right now, --qualifying brings the stack up in
    # qualifying mode, and --title sets the event title. Reset the broadcast-Part
    # pointer before the relay starts, so its PartStore comes up on the right Part.
    part = _part_index(rest)
    fresh = _new_session and not _is_continuation_start(rest)
    relay_was_running = _relay_running_after_boot(bool(_stint_args(rest))) if _new_session else False
    continuing = _new_session and _unstopped_event_continues()
    fresh = fresh and not continuing
    mode = "qualifying" if _qualifying_args(rest) else "race"
    resume_stint = None
    if continuing and not relay_was_running:   # resume whatever --stint/--part did not set
        resume_stint, saved_part = _resume_point(mode)
        resume_stint = None if _stint_args(rest) else resume_stint
        saved_part = None if _has_part_flag(rest) else saved_part
        part = saved_part or part
        resumed = ([f"stint {resume_stint}"] if resume_stint else []) + \
            ([f"Part {saved_part}"] if saved_part else [])
        if resumed:
            print("event: resuming " + ", ".join(resumed) + ".")
        elif not (_stint_args(rest) and _has_part_flag(rest)):
            print("event: nothing recorded to resume: the unset stint or Part starts at 1.")
    if fresh and not relay_was_running:
        _clear_on_air_record()
    if fresh and mode == "qualifying":
        _clear_qualifying_result()
    if not relay_was_running:   # a running relay owns the live pointer
        _write_part_reset(part, mode)
    elif fresh:
        _write_part_mode(mode)
    telemetry = _event_start_telemetry(rest, fresh)
    try:
        # Start event again on a running event (OBS or Companion back up) keeps the
        # drivers' codes; only a new event gets a new link.
        _start_driver_invite(fresh, race_data=not relay_was_running, links=telemetry)
        if fresh and relay_was_running:
            print("event: relay already running: new event: " + _relay_new_event(mode == "qualifying")
                  + ", a new report window starts here.")
        if not telemetry:
            print("event: driver telemetry off: the drivers' invite and the public timing link stay closed "
                  "(`racecast event telemetry on` opens them).")
        elif continuing:
            print("event: continuing today's event: driver codes and timing link kept "
                  "(Stop event first to start a new one).")
        elif fresh and not relay_was_running:
            print("event: new event: new driver codes and timing link.")
        elif fresh and relay_was_running:
            print("event: new driver codes and timing link.")
        elif _new_session:
            print("event: mid-event start: driver codes and timing link kept.")
    except OSError as exc:
        print(f"driver invite: not created ({exc}).")
    # Mark THIS event's start so the report window begins here: a restart within
    # report_build.SESSION_GAP_S must not merge the previous event's health samples
    # into this report. A fresh broadcast only, since a takeover or a mid-event
    # recovery restart keeps the existing window so the report stays continuous.
    if fresh:
        was_running = relay_was_running
        _write_session_start()
        _reset_telemetry_record()
        _reset_race_setup()
        if was_running:   # same relay, same profile: it won't re-read the file itself
            _sync_live_telemetry_record()
    note = _event_gt7_lines_fetch()
    if note:
        print(note)
    stint_args = _stint_args(rest) or (["--stint", str(resume_stint)] if resume_stint else [])
    relay_start(stint_args + _qualifying_args(rest) + _title_args(rest))
    if relay_was_running:   # relay_start left it as it was: bring it to the mode asked for
        note = _align_running_relay_mode(mode)
        if note:
            print(note)
    elif _qualifying_args(rest):   # verify the relay actually came up in qualifying mode
        _mm = qualifying_mode_mismatch_note(True, _relay_schedule_mode())
        if _mm:
            print("WARNING: " + _mm)


def _refuse_solo_qualifying(rest):
    """Exit on --qualifying in a solo profile: its sessions share one event."""
    if _qualifying_args(rest) and _profile_is_solo():
        sys.exit("racecast: a solo event has no --qualifying. Practice, qualifying and race run in "
                 "one event; switch between them in the Director Panel.")


def _refuse_in_solo(what):
    """Exit when the active profile is solo: `what` needs the stints of an endurance league."""
    if _profile_is_solo():
        sys.exit(f"racecast: a solo profile has no {what}.")


def event_start(rest, _autojoin=True, _new_session=True):
    """Bring the event stack up. Order matters: Tailscale first (the Companion
    bind needs its IP), relay before OBS (the HUD browser source then connects
    against a live relay on OBS's first load). Every step is best effort.

    `_autojoin` gates the Discord voice auto-join (best-effort) at the end of
    the success path: True for the top-level `event start` verb, False when
    `event_takeover` reuses this function internally (auto-join there would
    fire twice across a handover and is not part of the takeover contract).

    `_new_session` gates the report session-window reset: True marks a fresh
    broadcast (record a new session start), False keeps the existing window.
    `event_takeover` passes False so a handover continues A's report window on B
    rather than resetting it; a mid-event recovery restart (--stint/--part) keeps
    it too (see `_is_continuation_start`), and so does a plain start on an unstopped,
    recent event (`_unstopped_event_continues`), which also resumes its Part and race
    stint (`_resume_point`)."""
    _check_event_flags("start", rest)
    _refuse_solo_qualifying(rest)
    ev, pf = _event_modules()
    # 0. Pre-flight gate: refuse to bring the stack up when a static
    # precondition is broken (missing SHEET_ID, missing graphics): those never
    # self-heal and would otherwise surface as black sources / unresolved feeds
    # mid-broadcast. WARNs (stale cookies, missing media) do not block. `--force`
    # skips the gate for a deliberate degraded start.
    action, _kill, reason = relay_start_plan(**_relay_start_signals())
    if action == "refuse":   # before any launch: the relay start would refuse anyway
        sys.exit(f"racecast: {reason}")
    if "--force" not in rest:
        blockers = ev.gate_blockers(_event_gate_results(ev, pf))
        if blockers:
            color = pf.enable_color("--no-color" in rest)
            print("Pre-flight gate: cannot start the event. These must be fixed "
                  "first (or re-run with --force to start anyway):")
            for r in blockers:
                print(pf.fmt_result(r, color))
            raise SystemExit(1)
    sim = simulation.active()
    # 1. Tailscale: connect a stopped backend; launch the app when needed.
    if _tailscale_connect(ev) is None and not sim:
        print("tailscale: continuing local-only (OBS keeps working).")
    # 2. Discord
    if not sim and ev.app_running("discord"):
        print("discord: already running.")
    else:
        _event_launch(ev, "discord")
    # 2b. OBS already running: align its scene collection BEFORE the relay arms a
    # local capture feed. A collection that still holds the capture card (e.g. the
    # Solo one) would otherwise make the feed spend its retries on a busy card and
    # pause (#1038). The short bound keeps a hung OBS from holding up bring-up; the
    # late check after the launches below still runs.
    early_collection = None      # None = step 2b did not reach OBS
    if _obs_up(ev) and _wait_for_obs_ready(timeout=OBS_EARLY_READY_TIMEOUT_S, early=True):
        early_collection = _align_scene_collection(relay_up=_relay_http_ok)
    # 3. Relay, before OBS (see docstring).
    _event_start_relay(rest, _new_session)
    # 4. OBS
    if not sim and ev.app_running("obs"):
        print("obs: already running.")
    else:
        _event_launch(ev, "obs")
    # 5. Companion (companion_start sys.exits on unsupported setups, keep going)
    try:
        companion_start(["auto"])
    except SystemExit as exc:
        print(exc.code if isinstance(exc.code, str)
              else f"companion: start failed (exit {exc.code}).")
    # Give the launches time to settle: OBS and the relay take a few seconds,
    # and a too-early report shows FAILs that are already resolving. Only the
    # dynamic probes are waited on; static problems never self-heal.
    import install_apps
    probes = {"relay": _relay_http_ok}
    if sim:
        if simulation.obs_target():
            probes["obs"] = lambda: _obs_up(ev)
    elif install_apps.app_present("obs", sys.platform):
        probes["obs"] = lambda: ev.app_running("obs")
    # Companion is an Electron app, so its HTTP server takes a few seconds to
    # come up. Wait for it too, or the readiness report below races the launch
    # and prints a spurious "Companion: not running" right after starting it.
    cc = _companion()
    if not sim and _companion_cmds(cc) is not None:   # controllable on this OS (not Linux)
        probes["companion"] = lambda: _companion_running(cc)
    print("\nWaiting for the launched services to come up (max 60 s)…")
    for name, up in sorted(ev.wait_until_up(probes).items()):
        print(f"  {name}: {'up' if up else 'still not up: see the report below'}")
    # Funnel (opt-OUT via RACECAST_FUNNEL=false): publish /console publicly once
    # the relay is up. On by default, since the Funnel is the preferred path.
    # Best-effort: a funnel failure (e.g. missing nodeAttr) must never abort the
    # event; print one concise line.
    if sim or _funnel_auto_enabled():
        try:
            funnel_cmd(["on"])
        except SystemExit as exc:
            msg = exc.code if isinstance(exc.code, str) else "failed"
            print("funnel: skipped. " + msg.splitlines()[0])
    # OBS may not have been running when relay_start's refresh hook fired, since
    # event start launches OBS after the relay. This also guarantees
    # _sync_pov_transform runs.
    # OBS accepts the WebSocket several seconds before it can answer a request,
    # replying 207 "not ready" meanwhile, and the three steps below skip silently
    # inside that window. (#572)
    _wait_for_obs_ready()
    # Step 2b already reached OBS: checking again would only repeat its result (e.g. a
    # refused switch on a recovery restart while OBS streams would warn twice).
    if early_collection is None:
        _align_scene_collection()
    _refresh_obs_pages()
    _switch_to_standby()          # park OBS on Standby, ready to Start Streaming
    print()
    for line in ev.director_urls(_tailscale_ip(), _companion_tablet_port(),
                                 relay_port=_relay_port()):
        print(line)
    # Discord voice auto-join (default on, RACECAST_DISCORD_AUTOJOIN=0 kills it):
    # best-effort, only for the top-level `event start` verb (see _autojoin docstring).
    if _autojoin:
        _discord_autojoin()
    print("\nEvent readiness:")
    event_status(rest)  # exit code: 0 = ready, 1 = FAILs remain


def event_stop(rest):
    """Stop racecast-managed services only, never the GUI apps (a mistyped command
    must not be able to kill a live broadcast). Generates + sends the post-event
    report BEFORE the teardown (default-on; --no-report skips). While the relay is
    still up, so commentator names resolve. Report failure is non-fatal.

    Idempotent (#524): if the relay is already gone the event was already stopped.
    E.g. the last-part auto-stop (STOP PART Q) already ran the report + teardown, and
    the operator then clicks Control Center "Stop Event" too. Regenerating the report
    now would resolve NO commentator names and drop the qualifying marker (both need
    the live relay), overwriting/re-sending a strictly worse report. So a stop with no
    live relay only ends the driver invite, the drivers' requests and the public timing
    link, clears a race event's qualifying result (the mode from part.json) and nudges
    the relay's timing host. The good report stands."""
    _check_event_flags("stop", rest)
    if _relay_is_alive():
        _refuse_live_relay_in_simulation()
    import driver_telemetry
    try:
        _stop_driver_invite()          # the invite link dies with the event
    except OSError as exc:
        print(f"event files: not all removed ({exc}).")
    _nudge_relay_timing_host()         # the timing host's room ends with it
    if not _relay_is_alive():
        driver_telemetry.clear_event(_runtime_dir())   # the next event starts on the league's value
        if _stopping_event_mode(False) == "race":
            _clear_qualifying_result()
        _stop_simulcast()
        print("Event already stopped: nothing to do "
              "(the last-part auto-stop already ran the report + teardown; the "
              "existing report stands). Stop any lingering app with `racecast "
              "companion stop` / `racecast relay stop`.")
        return
    if _stopping_event_mode(True) == "race":   # read while the relay runs, like the report title
        _clear_qualifying_result()
    if "--no-report" not in rest:
        try:
            r = _build_report_file()
            print(r["summary"])
            try:
                _send_report_core(r["path"], report=r.get("report"),
                                  window=r.get("window"))
                print("Report sent to Discord.")
            except Exception as exc:  # noqa: BLE001  best-effort; still tear down
                print(f"report: Discord send failed ({exc}).")
        except Exception as exc:  # noqa: BLE001  no health data etc.; still tear down
            print(f"report: skipped ({exc}).")
        _event_stop_review()
    _write_session_stop()
    # Leave the Discord voice channel we auto-joined at event start (default on,
    # RACECAST_DISCORD_AUTOLEAVE=0 kills it). Best-effort, never blocks teardown.
    _discord_autoleave()
    # Tear down companion + streams BEFORE the relay. On Windows the panel-spawned
    # `event stop` is a child of the relay process, and relay_stop runs
    # `taskkill /F /T`, which walks the parent-PID tree and would kill this very
    # process mid-teardown. Stopping the relay LAST means companion/streams cleanup
    # has already run; report generation above still saw the relay up (for names).
    try:
        companion_stop([])
    except SystemExit as exc:
        print(exc.code if isinstance(exc.code, str)
              else f"companion: stop failed (exit {exc.code}).")
    if glob.glob(os.path.join(_streams_static_dir(), "feed_*.pid")):
        streams_stop([])
    _wait_timing_host_end()
    driver_telemetry.clear_event(_runtime_dir())   # after the review: the relay recorded until here
    _stop_simulcast()
    relay_stop([])
    print("OBS/Discord/Tailscale keep running: quit them manually if needed.")


def _event_stop_review():
    """The race review of the event, before the teardown: on Windows a panel-spawned
    stop dies with the relay. An event without a race recording gets its own review."""
    import race_recording
    try:
        path = race_recording.current_path(_runtime_dir())
        if path and os.path.isfile(path):
            try:   # the laps still waiting for GT7's verdict, so the review has every lap
                reply = _relay_post_json(f"http://127.0.0.1:{_relay_port()}/drivers/race/recording",
                                         {"action": "flush"}, timeout=10)
                if not reply.get("ok"):
                    print(f"race review: the last laps may be missing ({reply.get('error') or 'flush refused'}).")
            except Exception:  # noqa: BLE001  no relay: the recording is complete as it is
                pass
        r = race_review_make_data()
        if r["ok"]:
            _print_review(r)
        else:
            print(f"race review: skipped ({r['error']}).")
    except Exception as exc:  # noqa: BLE001  the review never blocks the teardown
        print(f"race review: skipped ({exc}).")


def _takeover_port(args):
    """--port N from a takeover arg list, default _relay_port()."""
    if "--port" in args:
        i = args.index("--port")
        if i + 1 >= len(args):
            sys.exit("racecast: --port requires an integer value")
        try:
            port = int(args[i + 1])
        except ValueError:
            sys.exit(f"racecast: --port must be an integer, got {args[i + 1]!r}")
        problem = simulation.control_port_problem(port, name="--port")
        if problem:
            sys.exit(f"racecast: simulation mode: {problem}")
        return port
    return _relay_port()


def _remote_relay_port(host, args):
    """The port of another producer's relay a pull reads from. In simulation the host
    must be loopback and the port one a simulated relay may use."""
    if simulation.active() and not simulation.is_loopback_host(host):
        sys.exit(f"racecast: simulation mode: {host} is not a loopback host; "
                 "a rehearsal pulls only from a simulated relay on this machine.")
    return _takeover_port(args)


def event_takeover(rest):
    """`racecast event takeover <A-ip> [--stint N] [--qualifying] [--port N] [--force]`.
    Take the broadcast over from another producer (A) in one step: read A's
    on-air stint + league from /status, refuse a wrong-league takeover (unless
    --force), warn if the timer will not carry, pull A's chat, then bring the
    stack up at that stint via `event start`. The broadcast-output switch (stream
    key) stays a crew procedure."""
    _refuse_in_solo("producer takeover: it has one producer")
    if not rest or rest[0].startswith("-"):
        sys.exit("usage: racecast event takeover <A-tailscale-ip> [--funnel] [--stint N] "
                 "[--qualifying] [--port N] [--force]")
    host, args = rest[0], rest[1:]
    _refuse_solo_qualifying(args)
    force = "--force" in args
    qualifying_flag = "--qualifying" in args
    funnel = "--funnel" in args
    port = _takeover_port(args)
    stint_tokens = _stint_args(args)        # validates 1-based int (sys.exit on bad)
    stint_override = int(stint_tokens[1]) if stint_tokens else None
    if simulation.active() and (funnel or not simulation.is_loopback_host(host)):
        sys.exit("racecast: a simulated takeover reads producer A on 127.0.0.1, "
                 "never over the tailnet or the Funnel.")

    secret = _active_console_secret() if funnel else None
    if funnel and not secret:
        sys.exit("racecast: --funnel takeover needs the league CONSOLE_SECRET in your "
                 "active profile (same league as A). Set it, or use the tailnet IP.")
    base = _funnel_takeover_base(host) if funnel else None

    status = None
    if funnel:
        try:
            fetched = _takeover_get(base + "/status", secret)
            status = fetched if isinstance(fetched, dict) else None
        except Exception as exc:
            code = getattr(exc, "code", None)
            if code == 403:
                sys.exit("racecast: producer A rejected the step-up secret (HTTP 403). "
                         "The league CONSOLE_SECRET in your active profile does not "
                         "match A's. Re-export the profile from A and import it here.")
            if code == 401:
                sys.exit("racecast: producer A returned HTTP 401 for the takeover pull. "
                         "A is running an older relay that still requires a console "
                         "token. Update A to this version, or take over from the "
                         "tailnet IP instead (racecast event takeover <100.x-ip>).")
            status = None                 # network/unreachable -> fall back to --stint
    else:
        try:
            fetched = _relay_fetch_json(f"http://{host}:{port}/status")
            status = fetched if isinstance(fetched, dict) else None
        except Exception:
            status = None

    a_sheet = (status.get("league") or {}).get("sheet_id") if status else None
    block = league_guard(a_sheet, os.environ.get("RACECAST_SHEET_ID"), force)
    if block:
        sys.exit(f"racecast: {block}")
    if status is None:
        if funnel:
            print(f"note: producer A at {host} not reachable via Funnel. Relying on "
                  f"--stint and the shared sheet.")
        else:
            print(f"note: producer A at {host}:{port} not reachable. Relying on "
                  f"--stint and the shared sheet.")
    elif not a_sheet:
        print("note: could not verify A's league (older relay?). Proceeding.")

    if not os.environ.get("RACECAST_SHEET_PUSH_URL"):
        print("WARNING: no SHEET_PUSH_URL in the active profile. The race timer "
              "will NOT carry over from producer A. Set it for handover-safe timing.")

    plan = takeover_plan(status, stint_override, qualifying_flag)
    if plan["stint"] is None:
        sys.exit("racecast: producer A is unreachable and no --stint was given. "
                 "Read the on-air stint off A's panel and re-run with --stint N.")

    # best-effort: a chat failure must not abort the takeover. Per branch so the
    # tailnet path keeps its original `except SystemExit`-only contract (chat_cmd
    # exits on failure); the funnel pull raises real exceptions (HTTP/URL/ValueError).
    if funnel:
        try:
            payload = _takeover_get(base + "/chat", secret)
            n = ca.apply_pulled(_chat_path(), payload)
            _chat_reload_if_running()
            print(f"Pulled {n} messages from A (funnel).")
        except Exception as exc:
            print(f"note: chat pull failed ({type(exc).__name__}). Continuing takeover.")
    else:
        try:
            chat_cmd(["pull", host, "--port", str(port)])
        except SystemExit:
            print("note: chat pull failed. Continuing takeover.")

    # best-effort: a console-versions failure must not abort (same per-branch split).
    if funnel:
        try:
            payload = _takeover_get(base + "/versions", secret)
            count = cpadm.apply_pulled(_console_versions_path(), payload)
            print(f"pulled {count} console version record(s) from A (funnel).")
        except Exception as exc:
            print(f"note: console-versions pull failed ({type(exc).__name__}). Continuing.")
    else:
        try:
            console_cmd(["pull-versions", host, "--port", str(port)])
        except SystemExit:
            print("note: console-versions pull failed. Continuing takeover.")

    # Adopt A's active cues like the chat pull. Best-effort, never aborts. (#243)
    try:
        if funnel:
            payload = _takeover_get(base + "/cues", secret)
        else:
            payload = _takeover_get("http://%s:%d/cues/data" % (host, port))
        n = cue.apply_pulled(_cues_path(), payload, time.time())
        _cues_reload_if_running()
        print(f"Pulled {n} cue(s) from A.")
    except Exception as exc:
        print(f"note: cue pull failed ({type(exc).__name__}). Continuing takeover.")

    # Adopt A's health history like the chat pull. Best-effort, never aborts.
    try:
        if funnel:
            body = _takeover_get_text(base + "/health", secret)
        else:
            with http_util.open_url("http://%s:%d/health/raw" % (host, port), timeout=5) as r:
                body = r.read().decode("utf-8")
        conn = hsmod.open_db(_health_db_path()); hsmod.migrate(conn)
        n = hsmod.import_jsonl(conn, body.splitlines()); conn.close()
        print(f"Pulled {n} health samples from A.")
    except Exception as exc:
        print(f"note: health pull failed ({type(exc).__name__}). Continuing takeover.")

    # Adopt A's on-air event title (#207), persisted to event.json BEFORE bring-up
    # so the new relay loads it (mirrors the chat pull). Best-effort, never aborts.
    a_title = _takeover_event_title(status)
    if a_title is not None:
        try:
            path = _event_title_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"title": a_title}, fh)
            print(f"Adopted A's event title: “{a_title}”." if a_title
                  else "Cleared the event title to match producer A.")
        except OSError as exc:
            print(f"note: could not persist A's event title ({exc}). Continuing.")

    print(f"Taking over at stint {plan['stint']} (from A's "
          f"{plan['source']})" + (", qualifying mode" if plan["qualifying"] else "") + ".")
    print("When ready, switch the broadcast output (stream key) to this machine "
          "per your crew procedure.\n")

    # Announce the takeover (#317) BEFORE event_start (which exits with the readiness
    # code). Its own helper so the takeover tests stub the network/DB I/O cleanly.
    _announce_takeover(status, plan, a_title)

    es_args = ["--stint", str(plan["stint"])]
    if plan["qualifying"]:
        es_args.append("--qualifying")
    a_telemetry = (status or {}).get("driver_telemetry")   # A's choice for this event (#1572)
    if isinstance(a_telemetry, bool):
        es_args += ["--driver-telemetry", "on" if a_telemetry else "off"]
        print(f"Driver telemetry {'on' if a_telemetry else 'off'}, like producer A.")
    # _new_session=False: a takeover continues A's broadcast, so keep the report window
    # (B's local health DB starts fresh, so its contiguity heuristic covers B's part).
    event_start(es_args, _autojoin=False, _new_session=False)   # bring-up; exits with readiness code


def _relay_is_alive():
    """True when the relay daemon is up (its PID file names a live process)."""
    pid = _relay_pid()
    return bool(pid and sv.pid_alive(pid))


def _streams_is_alive():
    """True when any tracked static-streams feed is currently running."""
    return any(f["alive"] for f in streams_status_data())


def parse_freeport_args(rest, default_ports=pt.FEED_PORTS):
    """`freeport [PORT...] [--force]` -> (ports, force). No ports given = the three
    feed ports. Raises ValueError on a bad option or a non-port token."""
    force = False
    chosen = []
    for arg in rest:
        if arg in ("--force", "-f"):
            force = True
        elif arg.startswith("-"):
            raise ValueError(f"unknown option: {arg}")
        elif not arg.isdigit() or not (1 <= int(arg) <= 65535):
            raise ValueError(f"not a valid port: {arg}")
        else:
            chosen.append(int(arg))
    return (chosen or list(default_ports), force)


def freeport_owner(port, relay_alive, static_alive_ports):
    """Which RUNNING racecast service legitimately owns `port` right now (so freeing
    it would cut a live feed): 'relay' (it binds the feed ports + control port),
    'streams' (a tracked static feed is alive on it), or None (orphan/foreign)."""
    if relay_alive and (port in pt.FEED_PORTS or port == _relay_port()):
        return "relay"
    if port in static_alive_ports:
        return "streams"
    return None


def _simulated_freeport(ports):
    """Simulation mode frees ports only by stopping this app home's own simulation relay
    (its PID file, stamped simulation, a relay process); it never kills a port holder it
    cannot prove is its own. Returns the exit code."""
    pid = _relay_pid()
    if sv.pid_alive(pid) and _relay_identity(pid) == "relay" and _running_relay_run_mode() == "simulation":
        print(f"simulation: stopping this install's simulation relay (PID {pid}) to free "
              f"its ports instead of killing port holders.")
        relay_stop([])
        return 0
    held = [(port, pt.pids_on_port(port)) for port in ports]
    held = [(port, pids) for port, pids in held if pids]
    for port, pids in held:
        print(f"port {port}: held by PID {', '.join(map(str, pids))}, which this simulation "
              f"cannot prove is its own relay; left alone. Stop it where it was started.")
    if not held:
        print("simulation: no port held and no simulation relay of this install running.")
    return 1 if held else 0


def freeport_cmd(rest):
    """Free stuck feed ports: kill whatever LISTENS on each, unless a running relay
    or static-streams owns it (then refuse, stop that service, or --force). Default
    targets 53001-53003. Exit 1 if any port was refused, else 0."""
    try:
        chosen, force = parse_freeport_args(rest, default_ports=_feed_ports())
    except ValueError as exc:
        sys.exit(f"racecast: {exc}")
    if simulation.active():
        raise SystemExit(_simulated_freeport(chosen))
    if set(chosen) & ({_relay_port()} | set(_feed_ports())):
        guard = _relay_start_lock(busy="a relay start is running, so its ports stay as they are. "
                                       "Wait for it, or abort it with: racecast relay stop")
    else:
        guard = contextlib.nullcontext()
    with guard:
        refused = _freeport(chosen, force)
    raise SystemExit(1 if refused else 0)


def _freeport(chosen, force):
    """Free each port; True when a running service kept one."""
    relay_alive = _relay_is_alive()
    static_alive = {int(f["label"]) for f in streams_status_data()
                    if f["alive"] and str(f["label"]).isdigit()}
    refused = False
    for port in chosen:
        pids = pt.pids_on_port(port)
        owner = freeport_owner(port, relay_alive, static_alive)
        action, found = pt.decide_free(pids, owned=bool(owner), force=force)
        shown = ", ".join(str(p) for p in found)
        if action == "clear":
            print(f"port {port}: already free")
        elif action == "refuse":
            refused = True
            who = "relay" if owner == "relay" else "static streams"
            stop = "racecast relay stop" if owner == "relay" else "racecast streams stop"
            print(f"port {port}: held by the running {who} (PID {shown}). "
                  f"{stop}, or re-run with --force")
        else:
            for pid in found:
                pt.kill_pid(pid)
            left = pt.pids_on_port(port)
            if left:
                print(f"port {port}: STILL in use after kill (PID {', '.join(map(str, left))})")
            else:
                print(f"port {port}: freed (was PID {shown})")
    return refused


def fonts_cmd(rest):
    """`racecast fonts restore [--force]`: re-seed the bundled overlay fonts."""
    extra = [a for a in rest[1:] if a not in ("--force", "-f")]
    if extra:
        sys.exit(f"racecast: unknown option: {extra[0]}")
    force = any(a in ("--force", "-f") for a in rest[1:])
    d = restore_bundled_fonts_data(force=force)
    if not d["ok"]:
        sys.exit(f"racecast: {d['error']}")
    print(f"font library: {len(d['library'])} bundled font(s) "
          f"{'restored' if force else 'added'}.")
    for name, files in sorted(d["profiles"].items()):
        print(f"profile {name}: replaced {', '.join(files)}")
    if force and (d["library"] or d["profiles"]):
        print("Reload the OBS browser sources to show them: racecast obs refresh")
    return None


def _radio_tts_key():
    if simulation.active():
        return ""
    value = os.environ.get("RACECAST_GCLOUD_TTS_KEY", "")
    if value:
        return value
    try:
        with open(_env_file(), encoding="utf8") as stream:
            raw = stream.read(131073)
    except (OSError, UnicodeError):
        return ""
    return parse_env_text(raw).get("RACECAST_GCLOUD_TTS_KEY", "") if len(raw) <= 131072 else ""


def radio_provision_cmd(rest):
    import argparse
    from driver_radio_models import provision as provision_voice_models
    parser = argparse.ArgumentParser(prog="racecast radio provision")
    parser.add_argument("--whisper", action="store_true", help="also download multilingual tiny weights; install whisper-cli separately")
    parser.add_argument("--kokoro", action="store_true", help="install only the local Kokoro speech runtime (about 400 MB)")
    args = parser.parse_args(rest)
    try:
        if args.kokoro:
            import driver_radio_kokoro
            print(json.dumps(driver_radio_kokoro.provision(_runtime_base_dir())))
            return
        print(json.dumps(provision_voice_models(_runtime_base_dir(), whisper=args.whisper)))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Native voice provisioning failed ({exc}); verify network, disk space and the local model directory")


def radio_smoke_cmd(rest):
    import argparse
    import driver_radio_providers
    parser = argparse.ArgumentParser(prog="racecast radio smoke")
    parser.add_argument("--allow-cloud", action="store_true",
                        help="Allow two short, potentially billed Google Studio-Q requests")
    parser.add_argument("--kokoro", action="store_true", help="Test the installed local Kokoro speech instead; no network")
    args = parser.parse_args(rest)
    if args.kokoro:
        import driver_radio_kokoro
        from driver_radio_process import ProviderError
        if not driver_radio_kokoro.ready(_runtime_base_dir()):
            sys.exit("Install the local Kokoro speech first: racecast radio provision --kokoro")
        try:
            print(json.dumps(driver_radio_kokoro.smoke(_runtime_base_dir())))
        except ProviderError as exc:
            sys.exit("racecast radio speech check: " + exc.code)
        return
    if not args.allow_cloud:
        sys.exit("racecast radio smoke requires --allow-cloud for two configured Google requests")
    try:
        print(json.dumps(driver_radio_providers.smoke(True, key=_radio_tts_key)))
    except driver_radio_providers.ProviderError as exc:
        if exc.code == "unconfigured":
            sys.exit("Configure RACECAST_GCLOUD_TTS_KEY in the machine .env before this check")
        sys.exit("racecast radio speech check: " + exc.code)


DISPATCH = {
    ("radio", "smoke"): radio_smoke_cmd,
    ("radio", "provision"): radio_provision_cmd,
    ("relay", "start"): relay_start, ("relay", "stop"): relay_stop,
    ("relay", "restart"): relay_restart, ("relay", "status"): relay_status,
    ("relay", "logs"): relay_logs, ("relay", "run"): relay_run,
    ("relay", "open-panel"): relay_open_panel, ("relay", "open-hud"): relay_open_hud,
    ("relay", "open-status"): relay_open_status,
    ("companion", "start"): companion_start, ("companion", "stop"): companion_stop,
    ("companion", "restart"): companion_restart, ("companion", "status"): companion_status,
    ("companion", "logs"): companion_logs,
    ("companion", "open-buttons"): companion_open_buttons,
    ("companion", "open-admin"): companion_open_admin,
    ("companion", "enable-control"): companion_enable_control,
    ("streams", "start"): streams_start, ("streams", "stop"): streams_stop,
    ("streams", "restart"): streams_restart, ("streams", "status"): streams_status,
    ("streams", "logs"): streams_logs, ("streams", "run-feed"): streams_run_feed,
    ("event", "status"): event_status, ("event", "start"): event_start,
    ("event", "stop"): event_stop, ("event", "takeover"): event_takeover,
    ("event", "track"): event_track_cmd,
    ("event", "invite"): event_invite_cmd,
    ("event", "telemetry"): event_telemetry_cmd,
    ("event", "flags"): event_flags_cmd,
    ("event", "timing"): event_timing_cmd,
    ("event", "public-desk"): event_desk_cmd,
    ("event", "race"): event_race_cmd,
    ("event", "league"): event_league_cmd,
    ("event", "result"): event_result_cmd,
    ("event", "review"): event_review_cmd,
    ("tailscale", "up"): tailscale_up_cmd, ("tailscale", "down"): tailscale_down_cmd,
    ("tailscale", "status"): tailscale_status_cmd,
    ("obs", "refresh"): obs_refresh_cmd, ("obs", "collection"): obs_collection_cmd,
    ("obs", "stream-target"): obs_stream_target_cmd, ("obs", "benchmark"): obs_benchmark_cmd,
    ("obs", "logs"): obs_logs, ("tailscale", "logs"): tailscale_logs,
    ("sheet", "url"): sheet_url_cmd, ("sheet", "open"): sheet_open_cmd,
    ("telemetry", "replay"): telemetry_replay_cmd, ("telemetry", "import"): telemetry_import_cmd,
    ("telemetry", "record"): telemetry_record_cmd, ("telemetry", "list"): telemetry_list_cmd,
    ("telemetry", "export"): telemetry_export_cmd, ("telemetry", "delete"): telemetry_delete_cmd,
    ("telemetry", "index"): telemetry_index_cmd,
    ("telemetry", "analyze"): telemetry_analyze_cmd,
    ("telemetry", "ui"): telemetry_ui_cmd,
    ("telemetry", "shifts"): telemetry_shifts_cmd,
    ("telemetry", "shift-update"): telemetry_shift_update_cmd,
    ("telemetry", "setups"): telemetry_setups_cmd,
    ("gt7-data", "update"): gt7_data_update_cmd, ("gt7-data", "status"): gt7_data_status_cmd,
    ("simulcast", "status"): simulcast_status_cmd, ("simulcast", "stop"): simulcast_stop_cmd,
    ("simulcast", "title"): simulcast_title_cmd,
    ("simulcast", "run"): simulcast_run_cmd,
    ("timing-host", "deploy"): timing_host_deploy_cmd, ("timing-host", "status"): timing_host_status_cmd,
    ("app", "launch"): app_launch_cmd, ("app", "quit"): app_quit_cmd,
}

ONESHOT_MAP = {
    "preflight":     "scripts/preflight.py",
    "speedtest":     "scripts/speedtest.py",
    "cookies":       "relay/get-cookies.py",
    "graphics":      "relay/get-graphics.py",
    "media":         "relay/get-media.py",
    "brands":        "relay/get-brands.py",
    "setup":         "setup-assets.py",
    "install-tools": "scripts/install_tools.py",
    "install-apps":  "scripts/install_apps.py",
    "obs-browser":   "scripts/obs_browser_linux.py",
    "update":        "scripts/update.py",
}

# Forward --runtime-dir only to one-shot scripts whose argparse defines it.
# Verified against each script: preflight.py + get-cookies.py accept it; get-graphics.py
# and get-media.py (they use --out) and setup-assets.py do not. install-tools takes it
# for the machine-level managed speedtest bin dir (<runtime>/bin).
RUNTIME_DIR_ONESHOTS = ("preflight", "speedtest", "cookies", "install-tools")


def _cookies_oneshot_args(rest):
    """Translate `cookies` subcommand args. A leading 'twitch' selects the Twitch
    export (--platform twitch); anything else is the YouTube browser as before."""
    rest = list(rest)
    if rest and rest[0] == "twitch":
        return ["--platform", "twitch"] + rest[1:]
    return rest


def _oneshot_code(command, rest):
    """Run a one-shot and return its exit code (the seam `racecast init` uses to
    chain steps, oneshot() below keeps the exit-the-CLI behavior)."""
    if command == "preflight":
        # The sheet check reads RACECAST_SHEET_ID from the environment. Frozen mode
        # already loads .env (_load_env_frozen); in repo/package mode preflight
        # runs as a subprocess, which inherits os.environ, so merge the .env file
        # in (real environment wins, same semantics as the scripts' load_dotenv).
        for key, val in _read_env_file().items():
            os.environ.setdefault(key, val)
    if command == "cookies":
        if simulation.active():   # the cookie jar is machine-wide, not the rehearsal's
            print(simulation.skipped("cookies"))
            return 0
        rest = _cookies_oneshot_args(rest)
    _od = _active_overlay_dir()
    extra = _oneshot_extra(command, rest, _runtime_dir(), _runtime_base_dir(),
                           overlay_css=os.path.join(_od, "hud.css") if _od else None,
                           profile_graphics=_active_profile_graphics_dir())
    if command == "setup" and _od and "--overlay-dir" not in rest:
        extra += ["--overlay-dir", _od]
    if command == "update" and "--current" not in rest:
        extra += ["--current", version()]
    kwargs = {"services": update_services.Services(sys.modules[__name__])} \
        if command == "update" and IS_FROZEN else {}
    return _run_script(ONESHOT_MAP[command], list(rest) + extra, **kwargs)


def _update_live_reason():
    """Why `racecast update` must not replace the running parts now, "" when it may."""
    import obs_ws
    relay = relay_status_data()
    status = (_relay_status_probe() or {}) if relay["http_ok"] else {}
    outputs, note = obs_ws.outputs_active()
    return update_services.live_reason(
        relay=relay, active_profile=_active_profile_name(), streams=_streams_is_alive(),
        simulcast=update_services.simulcast.client_status(_runtime_base_dir()),
        outputs=outputs, obs_note=note, obs_running=_obs_up(_event_modules()[0]),
        part_live=status.get("part_live") is True)


def _own_ui_port():
    """The port of a running Control Center of THIS install, else 0."""
    srv = _ui_modules()[0]
    port = srv.ui_port(os.environ)
    if srv.probe_instance("127.0.0.1", port) != "ours":
        return 0
    home = os.path.normcase(os.path.realpath(_app_home(_real_executable())))
    for pid in pt.pids_on_port(port):
        path = update_services.process_path(pid)
        if path and os.path.normcase(os.path.realpath(_app_home(path))) == home:
            return port
    print(f"note: the Control Center on port {port} belongs to another install and keeps running.")
    return 0


def _update_hidden(argv):
    """The steps an update runs in the NEW binary (update_services)."""
    if argv[0] == update_services.RESUME_SIMULCAST:
        st, note = update_services.simulcast.ensure_running(_runtime_base_dir())
        print("simulcast: started" if st is not None else f"simulcast: {note}")
        return 0 if st is not None else 1
    home = _app_home(_real_executable())
    ui_mod = {"win": "racecast-ui.exe", "dar": "racecast-ui.app/Contents/MacOS/racecast-ui"}
    ui = os.path.join(home, *ui_mod.get(sys.platform[:3], "racecast-ui").split("/"))
    ui_argv = [ui] if os.path.isfile(ui) else [_real_executable(), "ui"]

    def cleaned():
        cleanup_old_binary(home)
        return not _old_binaries(home)
    return update_services.finish_main(
        argv[1:], home=home, ui_argv=ui_argv + ["--no-browser"], cleanup=cleaned,
        port_free=lambda port: not pt.pids_on_port(port))


def oneshot(command, rest):
    raise SystemExit(_oneshot_code(command, rest))


def version():
    """Build version via the shared app_version helper (single source of truth).
    A VERSION file is stamped into the bundle by tools/build-binary.py; a repo
    checkout has none -> 'dev'."""
    return _app_version.read_version(resource_path(""))


def update_check_data(fetch=None, current=None, platform=None, frozen=None):
    """Check-only view of the self-updater for the Home dashboard: is a newer
    GitHub release out? Thin wrapper over scripts/update.py. The single source
    of truth for the version compare and release lookup (the `racecast update`
    command installs it). Never downloads or replaces anything here. Network
    call; served on demand via /api/update (cached), never from the status poll.
    Never raises; {"ok": False} when offline / rate-limited / the tag is
    malformed. A non-frozen 'dev' checkout reports ok with no update; a frozen
    versioned preview compares against its release number. Incomparable frozen
    versions, such as legacy previews or a local 'dev' build, retain the CLI's
    latest-release fallback (see #70). `fetch`/
    `current`/`platform`/`frozen` are test seams."""
    import update as upd
    frozen = IS_FROZEN if frozen is None else frozen
    cur = current or version()
    out = {"ok": True, "current": cur, "latest": None, "update_available": False,
           "notes": "",
           "releases_url": f"https://github.com/{upd.REPO}/releases/latest"}
    if upd.parse_version(cur) is None and not frozen:   # source checkout, use `git pull`
        out["note"] = "development build: update check skipped"
        return out
    if os.environ.get("RACECAST_UPDATE_CHECK") == "0":
        out["note"] = "update check off (RACECAST_UPDATE_CHECK=0)"
        return out
    if simulation.active():
        out["note"] = "update check " + simulation.SKIPPED
        return out
    try:
        release = (fetch or upd.fetch_latest)()
    except Exception:
        out["ok"] = False
        return out
    try:
        kind, detail, _url = upd.classify(release, platform or sys.platform, cur, frozen)
    except Exception:
        out["ok"] = False
        return out
    if kind == "error":
        out["ok"] = False
        return out
    out["latest"] = detail                    # tag for up-to-date / update / building
    out["update_available"] = kind in ("update", "building")
    # Release notes are GitHub-authored (untrusted); the dialog renders them as
    # plaintext (#101), so return the raw body and never pre-render HTML here.
    out["notes"] = release.get("body") or ""
    return out


def preview_list_data(fetch=None, platform=None):
    """On-demand list of installable preview builds for the Control Center's
    Help view. Network call (the GitHub releases list); never downloads an
    asset. Thin wrapper over scripts/update.py's pure classifier. {"ok": False}
    when offline / rate-limited. `fetch`/`platform` are test seams."""
    import update as upd
    out = {"ok": True, "previews": []}
    try:
        releases = (fetch or upd.fetch_releases)()
    except Exception:
        out["ok"] = False
        return out
    try:
        rows = upd.classify_prereleases(releases, platform or sys.platform)
    except Exception:
        out["ok"] = False
        return out
    # Preview notes are untrusted; the Help view shows them as plaintext (#101).
    out["previews"] = rows
    return out


def export_companion(rest):
    """Write the bundled (password-stripped) Companion config for import.
    Default: runtime/. The same home as the localized OBS collection."""
    out = None
    if rest[:1] == ["--out"] and len(rest) == 2:
        out = rest[1]
    elif rest:
        sys.exit("usage: racecast export companion [--out PATH]")
    dst = out or os.path.join(_runtime_dir(), "racecast-buttons.companionconfig")
    if os.path.isdir(dst):
        dst = os.path.join(dst, "racecast-buttons.companionconfig")
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    with open(resource_path("companion/racecast-buttons.companionconfig"), encoding="utf-8") as fh:
        config = intermission_live.companion_config(json.load(fh), _profile_is_solo())
    with open(dst, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=1)
        fh.write("\n")
    print(f"Wrote {dst}: import it in Companion (Import / Export -> Import).")


def aggregate_status(_rest=None):
    relay_status([])
    companion_status([])
    streams_status([])


def running_apps_data(probe=None):
    """OBS/Discord process running-state for the Event overview (cheap
    pgrep/tasklist per app). Never raises. Both False on any failure."""
    try:
        if probe is None:
            probe = _event_modules()[0].app_running
        return {"obs": bool(probe("obs")), "discord": bool(probe("discord"))}
    except Exception:
        return {"obs": False, "discord": False}


def relay_live_data(fetch=None, started=None):
    """Screenshot-safe live relay stats for the Home dashboard: race-timer
    state and each feed's stint + coarse phase, pulled from the relay control
    server on localhost. Deliberately omits stream URLs/channels, only the
    1-based stint index and the state label leave the process. Network call to
    localhost; served on demand via /api/relay-live, never from the status poll.
    Never raises; {"ok": False} when the relay is unreachable. `fetch`/`started`
    are test seams."""
    fetch = fetch or _relay_fetch_json
    try:
        status = fetch(f"http://127.0.0.1:{_relay_port()}/status")
        timer = fetch(f"http://127.0.0.1:{_relay_port()}/timer/data")
    except Exception:
        return {"ok": False}
    if not isinstance(status, dict):
        return {"ok": False}
    feeds = []
    for name in ("A", "B"):
        f = (status.get("feeds") or {}).get(name)
        if isinstance(f, dict):
            feeds.append({"feed": name, "stint": f.get("stint"),
                          "state": f.get("state"), "down": bool(f.get("down"))})
    t = timer if isinstance(timer, dict) else {}
    try:
        get = started or (lambda: os.path.getmtime(_relay_pid_path()))
        uptime = max(0, int(time.time() - get()))
    except Exception:
        uptime = None
    health = status.get("health") if isinstance(status.get("health"), dict) else None
    return {"ok": True, "schedule_len": status.get("schedule_len"),
            "uptime_s": uptime, "feeds": feeds, "health": health,
            "timer": {"mode": t.get("mode"), "visible": t.get("visible"),
                      "remaining_s": t.get("remaining_s"),
                      "duration_s": t.get("duration_s"),
                      "end": t.get("end"), "server_now": t.get("server_now")}}


def event_title_read_data(alive=None, fetch=None, path=None, default=None):
    """Current free-text event title (#207) for the Control Center Home. Relay up
    -> the authoritative live value from /status. Relay down (or unreachable) ->
    runtime/<profile>/event.json, falling back to the active profile's EVENT_TITLE
    default. Never raises. alive/fetch/path/default are test seams."""
    alive = alive or _relay_is_alive
    fetch = fetch or _relay_fetch_json
    path = path or _event_title_path()
    is_alive = bool(alive())
    if is_alive:
        try:
            st = fetch(f"http://127.0.0.1:{_relay_port()}/status")
            if isinstance(st, dict) and isinstance(st.get("event_title"), str):
                return {"ok": True, "title": st["event_title"],
                        "source": "relay", "relay_alive": True}
        except Exception:  # noqa: BLE001  relay reachable check is best-effort
            pass           # fall through to the persisted file / default
    try:
        with open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
        if isinstance(saved, dict) and isinstance(saved.get("title"), str):
            return {"ok": True, "title": saved["title"],
                    "source": "file", "relay_alive": is_alive}
    except (OSError, ValueError):
        pass               # no/corrupt file -> the profile default
    dflt = _profile_event_default() if default is None else default
    return {"ok": True, "title": dflt or "", "source": "default",
            "relay_alive": is_alive}


def _profile_event_default():
    """The active profile's EVENT_TITLE default ("" when unset/unresolvable).
    Best-effort: the Home field degrades to empty, never errors."""
    try:
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        rc = pcfg.resolve_config(root, runtime_root=_runtime_base_dir())
        return rc.event_title or ""
    except Exception:  # noqa: BLE001  best effort
        return ""


def event_title_write_data(value, alive=None, post=None, path=None, sanitize=None):
    """Set the live event title (#207) from the Control Center Home. Relay up ->
    POST /event/title (updates the live store AND persists event.json in one place).
    Relay down -> write event.json directly (the next `event start` adopts it via
    EventTitleStore precedence; mirrors takeover()). Sanitized with the relay's one
    rule. Returns {"ok", "title", "applied"} or {"ok": False, "error"}; never raises.
    alive/post/path/sanitize are test seams."""
    alive = alive or _relay_is_alive
    path = path or _event_title_path()
    sanitize = sanitize or _event_title_sanitizer()
    title = sanitize(value)
    if alive():
        post = post or _relay_post_json
        try:
            res = post(f"http://127.0.0.1:{_relay_port()}/event/title", {"title": title})
            stored = res.get("title", title) if isinstance(res, dict) else title
            return {"ok": True, "title": stored, "applied": "relay"}
        except Exception as exc:  # noqa: BLE001  surface as a clean error to the UI
            return {"ok": False, "error": f"relay rejected the title: {exc}"}
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"title": title}, fh)
        return {"ok": True, "title": title, "applied": "file"}
    except OSError as exc:
        return {"ok": False, "error": f"could not write event.json: {exc}"}


def obs_collection_data(get=None):
    """Live OBS scene-collection check for the Control Center Apps view (on-demand
    /api/obs-collection). Best effort: {"ok": True, **status} when OBS answered,
    else {"ok": False, "note": reason}. Never raises (the route wraps it too).
    `get` is a test seam (defaults to obs_ws.get_scene_collection)."""
    if get is None:
        try:
            import obs_ws
            expected = _active_obs_collection()
            def get():
                return obs_ws.get_scene_collection(expected=expected)
        except Exception as exc:                     # noqa: BLE001  best effort
            return {"ok": False, "note": str(exc)}
    status, note = get()
    if status is None:
        return {"ok": False, "note": note}
    return {"ok": True, **status}


def obs_stream_target_data(part):
    """Control Center action: set OBS's stream service+key for a Producer Part.
    Wraps _apply_stream_target -> {"ok", "note"} (note never carries the key)."""
    ok, note = _apply_stream_target(part or "")
    return {"ok": ok, "note": note}


_LOGO_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")


def servable_logo_path(logo_path):
    """Return `logo_path` only when it is a web-image file (by extension),
    else "". Pure extension gate: keeps the /api/profile/logo route from
    serving a non-image file someone put in LOGO (e.g. profile.env). Existence
    is validated upstream in config.py (ResolvedConfig.logo_path)."""
    if logo_path and os.path.splitext(logo_path)[1].lower() in _LOGO_EXTS:
        return logo_path
    return ""


def profile_logo():
    """Absolute path to the ACTIVE profile's logo when it is a servable web
    image, else None. Best-effort (never raises) -- the header logo is optional.
    Served by GET /api/profile/logo."""
    try:
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        rc = pcfg.resolve_config(root, runtime_root=_runtime_base_dir())
        return servable_logo_path(rc.logo_path) or None
    except Exception:  # noqa: BLE001  best effort
        return None


def solo_template(rc):
    """The OBS template a profile builds: "pov" or "commentary" for solo (a blank or
    unknown TEMPLATE builds commentary, as setup-assets does), "" for endurance."""
    if rc.kind != "solo":
        return ""
    return "pov" if rc.template.strip().lower() == "pov" else "commentary"


def profiles_data():
    """Control Center profile switcher data: the effective active profile plus
    every available profile with its display NAME and whether SHEET_ID is set.
    {ok, active, logo, profiles:[{name, display, sheet_set, kind, template}]} or
    {ok:false, error}. Never raises."""
    try:
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        runtime_root = _runtime_base_dir()
        active = _active_profile_name()
        out = []
        logo = False
        for n in pcfg.list_profiles(root):
            try:
                rc = pcfg.resolve_config(root, override=n, runtime_root=runtime_root)
                out.append({"name": n, "display": rc.name,
                            "sheet_set": bool(rc.sheet_id),
                            "kind": rc.kind, "template": solo_template(rc)})
                if n == active:
                    logo = bool(servable_logo_path(rc.logo_path))
            except pcfg.ProfileError:
                out.append({"name": n, "display": n, "sheet_set": False,
                            "kind": pcfg.DEFAULT_KIND, "template": ""})
        return {"ok": True, "active": active, "logo": logo, "profiles": out}
    except Exception as exc:
        return {"ok": False, "error": f"could not read profiles: {exc}"}


def profile_use_data(name, set_active=None):
    """Switch the active profile (synchronous pointer write, like env_write_data).
    {ok, active} or {ok:false, error}. `set_active` is a test seam."""
    try:
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        runtime_root = _runtime_base_dir()
        forced = os.environ.get("RACECAST_PROFILE")
        if forced and forced != name:
            return {"ok": False, "error": f"RACECAST_PROFILE={forced} overrides the switch. Remove "
                    "it from .env, or start the Control Center without --profile, then restart it"}
        before = _active_profile_name()
        (set_active or pa.set_active_profile)(root, runtime_root, name)
        logging.getLogger("racecast.app").info("active profile: %s -> %s", before or "(none)", name)
        return {"ok": True, "active": name}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": f"could not switch profile: {exc}"}


def profile_new_data(name, source="example", create=None, kind=None,
                     template=None):
    """Create a new profile by copying `source` (endurance) or generating a
    solo profile.env (kind="solo"). Does NOT switch to it.
    {ok, name, path} or {ok:false, error}. `create` seam."""
    try:
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        target = (create or pa.create_profile)(
            root, name, source or "example",
            kind=kind or pcfg.DEFAULT_KIND, template=template)
        # return the directory slug (what `profile use` / the active pointer need),
        # which may differ from a typed display name like "Demo League" -> "demo-league".
        return {"ok": True, "name": os.path.basename(target), "path": target}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": f"could not create profile: {exc}"}


def ui_status_payload(relay=None, companion=None, streams=None, tailscale=None,
                      cookies=None, apps_running=None):
    """Aggregate health for the Control Center dashboard (/api/status).
    Each parameter is an optional zero-arg callable override (None = real
    probe). Cheap, local-only probes. The sheet-fetching asset check lives
    in assets_status_data() behind the on-demand /api/assets.
    apps_running: OBS/Discord running-state used by the Event overview."""
    return {"version": version(),
            "active_profile": _active_profile_name(),
            "os": sys.platform,            # lets the UI hide OS-inapplicable app actions
            "relay": (relay or relay_status_data)(),
            "companion": (companion or companion_status_data)(),
            "streams": (streams or streams_status_data)(),
            "tailscale_ip": (tailscale or _tailscale_ip)(),
            "cookies": (cookies or cookies_status_data)(),
            "apps_running": (apps_running or running_apps_data)(),
            "simulation": simulation.active()}


_resource_monitor = None


def resources_data():
    """Latest machine-resource snapshot + color levels for the Control Center System card.
    {available:false} until the monitor has a first sample; never raises."""
    if _resource_monitor is None:
        return {"available": False}
    snap = _resource_monitor.latest()
    if snap is None:
        return {"available": False}
    return {"available": True,
            "cpu_pct": snap["cpu_pct"],
            "cpu_level": resources.cpu_level(snap["cpu_pct"]),
            "mem_used": snap["mem_used"],
            "mem_total": snap["mem_total"],
            "mem_pct": snap["mem_pct"],
            "mem_level": resources.mem_level(snap["mem_pct"]),
            "net_up_bps": snap["net_up_bps"],
            "net_down_bps": snap["net_down_bps"],
            "disk_free": snap["disk_free"],
            "disk_level": resources.disk_level(snap["disk_free"])}


def _cookies_needed():
    """Does a feed need the YouTube cookies (#1091)? The running relay's verdict when
    one runs (loopback only), else the profile kind; None = unknown. Never raises."""
    try:
        pf = _event_modules()[1]
        alive = sv.pid_alive(_relay_pid())
        status = pf.relay_status(f"http://127.0.0.1:{_relay_port()}/status") if alive else None
        return pf.cookies_needed(os.environ.get("RACECAST_KIND"), status)
    except Exception:                           # noqa: BLE001  unknown keeps today's warning
        return None


def _cookies_result(pf, path=None, needed=None):
    """preflight.cookies_status for the shared jar, judged by whether a feed needs it."""
    return pf.cookies_status(path or _cookies_path(), needed=(needed or _cookies_needed)())


def cookies_status_data(status=None, path=None, needed=None):
    """Local cookie-jar freshness (loopback only, safe for the 3 s poll;
    never raises, a broken probe must not 500 the status poll).
    *needed*: optional zero-arg override of _cookies_needed (tests)."""
    try:
        if status is None:
            pf = _event_modules()[1]

            def status():
                return _cookies_result(pf, path, needed)
        res = status()
        return {"level": res.level, "detail": res.detail}
    except Exception as exc:
        return {"level": "WARN", "detail": f"check failed: {exc}"}


PRODUCER_TAB = "Producer"   # read-only league Sheet tab: Part | Producer | MagicDNS


def _producer_fetch(url):
    """Fetch the Producer-tab CSV as text. Covered side -> http_util (UA-stamped),
    never a bare urllib call (tests/test_http_util.py enforces this)."""
    return http_util.get_bytes(url, timeout=15).decode("utf-8", "replace")


def producer_schedule_data(fetch=None, self_name=None, refresh_env=None):
    """Read-only producer handover schedule from the active league Sheet's
    `Producer` tab (`Part | Producer | MagicDNS`), for the Control Center Home
    view. Network: a gviz CSV fetch (seconds). Served on demand via
    /api/producer-schedule, never from the status poll (like assets_status_data).

    Each row is tagged `self` (exact-FQDN match of its MagicDNS against this
    machine's own MagicDNS name) so the Home view disables takeover against this
    machine. `self_known` is False when our own MagicDNS can't be detected
    (Tailscale off/logged out). The UI then locks ALL takeover actions.

    Tolerant: any fetch/parse failure returns empty rows (the card hides), never
    raises. `fetch`/`self_name`/`refresh_env` are test seams."""
    import producer as prod
    import tailscale as ts
    (refresh_env or _apply_active_profile_env)()
    own = ts.detect_magicdns_name() if self_name is None else self_name
    base = {"rows": [], "self_name": own, "self_known": bool(own)}
    sheet_id = os.environ.get("RACECAST_SHEET_ID") or ""
    if not sheet_id:
        return base
    # headers=1 pins sheet row 1 as the header. Without it gviz auto-detects and,
    # when the Part column mixes text + numbers (an empty/"Q" qualifying label
    # beside numbered parts), merges the header into row 1 -> parse_producer_rows
    # finds no header and returns [] -> this card silently hides. (erf-nls: 4 rows.)
    url = simulation.sheet_csv_url(sheet_id, PRODUCER_TAB, headers=True)
    try:
        text = (fetch or _producer_fetch)(url)
        rows = prod.parse_producer_rows(text)
    except Exception:
        return base
    for r in rows:
        r["self"] = ts.magicdns_is_self(r.get("magicdns", ""), own)
    base["rows"] = rows
    return base


def assets_status_data(state=None, refresh_env=None):
    """Sheet-driven graphics/media readiness (network: sheet fetch, takes
    seconds, served on demand via /api/assets, never from the status poll).
    Re-injects the active profile's league env first (RACECAST_SHEET_ID etc.) so a
    profile changed while the Control Center runs is reflected. See preflight_data."""
    try:
        (refresh_env or _apply_active_profile_env)()
        ev = _event_modules()[0]
        g_dir, m_dir, missing_g, missing_m = (state or _asset_state)(ev)
    except Exception as exc:
        return {"ok": False, "error": f"asset check failed: {exc}"}
    g = ev.classify_assets("Graphics", missing_g, ev.local_count(g_dir), ev.FAIL,
                           "run `racecast graphics`")
    m = ev.classify_assets("Media", missing_m, ev.local_count(m_dir), ev.WARN,
                           "run `racecast media`")
    return {"ok": True,
            "graphics": {"level": g.level, "detail": g.detail},
            "media": {"level": m.level, "detail": m.detail}}


def assets_files_data(roots=None, profile=None):
    """Local graphics/media files actually present in runtime/ (cheap listdir,
    no sheet, no network). Returns {"ok": True, "profile": name, "graphics":
    [{name, v}], "media": [{name, v}]} with sorted basenames, or {"ok": False,
    "error": ...}; never raises. Each `v` is a per-profile, per-mtime cache token
    (`<profile>-<mtime>`) the Control Center appends to the gallery <img>/<video>
    src so the browser's decode-cache busts on a profile switch or a re-download
    (#274, profiles typically share filenames like Overlay.png with different
    bytes). `roots` (a {"graphics": dir, "media": dir} dict) and `profile` are the
    test seams."""
    IMG = (".png", ".jpg", ".jpeg", ".webp", ".gif")
    VID = (".mp4", ".webm", ".mov")
    # Media is not only video: the Intermission Music track is an MP3 (#398).
    # List audio too and tag each media item kind=audio|video so the Control
    # Center renders an <audio> vs a <video> tile.
    AUD = (".mp3", ".m4a", ".aac", ".ogg", ".oga", ".wav", ".flac")
    try:
        if profile is None:
            profile = _active_profile_name() or ""
        if roots is None:
            rt = _runtime_dir()
            roots = {"graphics": os.path.join(rt, "graphics"),
                     "media": os.path.join(rt, "media"),
                     "brands": os.path.join(rt, "brands")}

        def listing(d, exts, media=False):
            if not os.path.isdir(d):
                return []
            import league_graphics
            league_files = set() if media else league_graphics.loaded_files(d)
            out = []
            for f in sorted(os.listdir(d)):
                full = os.path.join(d, f)
                if f.lower().endswith(exts) and os.path.isfile(full):
                    item = {"name": f,
                            "v": f"{profile}-{int(os.path.getmtime(full))}"}
                    if media:
                        item["kind"] = ("audio" if f.lower().endswith(AUD)
                                        else "video")
                    import asset_metadata
                    canonical = asset_metadata.file_identity(f, "media" if media else "graphics")
                    label = asset_metadata.display_name(d, canonical, os.path.splitext(f)[0])
                    if label != os.path.splitext(f)[0]:
                        item["displayName"] = label
                    if f in league_files:
                        item["source"] = "ctc"
                    out.append(item)
            return out
        return {"ok": True,
                "profile": profile,
                "graphics": listing(roots["graphics"], IMG),
                "media": listing(roots["media"], VID + AUD, media=True),
                "brands": listing(roots.get("brands", ""), IMG)}
    except Exception as exc:
        return {"ok": False, "error": f"asset listing failed: {exc}"}


def asset_roots_data():
    """The active profile's graphics/media dirs the asset-file route serves from,
    resolved LIVE on every call (NOT snapshotted when the Control Center starts).
    /api/assets/files lists from the same _runtime_dir(); freezing this one at
    startup let the two diverge: the gallery LISTED files (live, correct) that
    serving then 404'd from a stale root. That bit a Finder-launched (App-
    Translocated) .app, where early-startup path resolution differs from the
    settled per-request value, and would also bite a runtime profile switch (#55)."""
    rt = _runtime_dir()
    return {"graphics": os.path.join(rt, "graphics"),
            "media": os.path.join(rt, "media"),
            "brands": os.path.join(rt, "brands")}


_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def env_entries_data(path=None):
    """The active .env as ordered {key, value} entries for the Settings editor.
    Missing file -> empty list (not an error). Never raises. Writes nothing.
    `path` is a test seam; production resolves _env_file()."""
    try:
        p = path or _env_file()
        text = ""
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                text = fh.read()
        entries = [{"key": k, "value": v} for k, v in parse_env_text(text).items()]
        return {"ok": True, "path": p, "entries": entries}
    except Exception as exc:
        return {"ok": False, "error": f"could not read .env: {exc}"}


def _validate_env_entries(entries):
    """(cleaned [(key,value)], None) on success, (None, error_str) on failure.
    Blank rows (no key) are dropped; keys must be valid env identifiers, unique;
    values must not contain line breaks."""
    seen, pairs = set(), []
    for e in entries or []:
        key = str(e.get("key", "")).strip()
        val = str(e.get("value", ""))
        if not key:
            continue
        if not _ENV_KEY_RE.match(key):
            return None, (f"invalid key: {key!r}. Use letters, digits and "
                          "underscore, not starting with a digit")
        if "\n" in val or "\r" in val:
            return None, f"value for {key} must not contain line breaks"
        if key in seen:
            return None, f"duplicate key: {key}"
        seen.add(key)
        pairs.append((key, val.strip()))
    return pairs, None


def merge_env_text(original, pairs):
    """Rewrite .env `original` text with `pairs` (ordered [(key,value)]):
    update each existing key line in place (keeping its position and the
    comments/blank lines around it), drop keys the user removed, append brand
    new keys at the end. Comment and blank lines are always preserved."""
    wanted = dict(pairs)
    written = set()
    out = []
    for line in original.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in wanted:
                out.append(f"{key}={wanted[key]}")
                written.add(key)
                continue
            if _ENV_KEY_RE.match(key):          # a real key the user removed
                continue
        out.append(line)                        # comment / blank / non-key kept
    extra = [f"{k}={v}" for k, v in pairs if k not in written]
    if extra:
        if out and out[-1].strip():
            out.append("")
        out.extend(extra)
    return "\n".join(out) + "\n"


def _write_env_file(path, entries):
    """Validate `entries`, merge into the file at `path` (preserving comments),
    write atomically (tmp + os.replace). {ok, path} or {ok:false, error}. Never
    raises. Shared by the machine .env and profile.env editors."""
    try:
        pairs, err = _validate_env_entries(entries)
        if err:
            return {"ok": False, "error": err}
        original = ""
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                original = fh.read()
        text = merge_env_text(original, pairs)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
        return {"ok": True, "path": path}
    except Exception as exc:
        return {"ok": False, "error": f"could not write {os.path.basename(path)}: {exc}"}


MACHINE_ENV_PREFIX = "RACECAST_"


def env_write_data(entries, path=None):
    """Validate the Settings editor's entries and persist them to the machine
    .env, preserving comments. Atomic. Writes ONLY the server-resolved path (or
    the test-supplied `path`), never a client value. {ok,path} or {ok:false,error}.

    Machine .env keys are restricted to the RACECAST_ prefix (defense-in-depth
    for #1): the file is documented to hold only RACECAST_* knobs, so the editor
    must not write a process-loader var (LD_PRELOAD / DYLD_INSERT_LIBRARIES /
    PATH) that spawned children would inherit. The shared validator runs first so
    a malformed key still reports the precise syntax error; the profile.env
    editor (un-prefixed league keys) goes through profile_env_write_data and is
    unaffected."""
    pairs, err = _validate_env_entries(entries)
    if err:
        return {"ok": False, "error": err}
    foreign = [k for k, _ in pairs if not k.startswith(MACHINE_ENV_PREFIX)]
    if foreign:
        return {"ok": False, "error": (f"machine .env keys must start with "
                                       f"{MACHINE_ENV_PREFIX}: {foreign[0]!r} is not allowed")}
    target = path or _env_file()
    before = _parse_env_path(target)
    res = _write_env_file(target, entries)
    if res.get("ok") and os.path.abspath(target) == os.path.abspath(_env_file()):
        _sync_environ_with_env_file(before, dict(pairs))
    return res


def _parse_env_path(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return parse_env_text(fh.read())
    except OSError:
        return {}


def _sync_environ_with_env_file(before, after, environ=None):
    """Carry a machine .env edit into this process's environment. The Control Center
    loaded the file at start with setdefault, and the services it starts inherit that
    copy: without this a saved value reached a restarted relay only after the Control
    Center restarted. A value the real environment set (it differs from the file) wins."""
    environ = os.environ if environ is None else environ
    for key, old in before.items():
        if key not in after and environ.get(key) == old:
            environ.pop(key, None)
    for key, new in after.items():
        if key not in environ or environ[key] == before.get(key):
            environ[key] = new


def env_upsert_data(updates, path=None):
    """Set each key in `updates` (dict) in the machine .env WITHOUT dropping any other
    key. env_write_data treats its entries as the COMPLETE set (unlisted real keys are
    removed), so read the current entries, overlay `updates`, and write the union.
    {ok,path} or {ok:false,error}. Never raises beyond the underlying helpers' contract."""
    target = path or _env_file()
    read = env_entries_data(path=target)          # {ok, path, entries:[{key,value}]}
    if not read.get("ok"):
        return read
    merged = {e["key"]: e["value"] for e in read["entries"]}
    merged.update({k: str(v) for k, v in updates.items()})
    entries = [{"key": k, "value": v} for k, v in merged.items()]
    res = env_write_data(entries, path=target)
    if not res.get("ok") and "must start with" in (res.get("error") or ""):
        return {"ok": False, "error": (
            "the machine .env contains a non-RACECAST_ key, so the device selection "
            "could not be saved (nothing was written); the machine .env must hold only "
            f"RACECAST_* keys: fix it in the .env editor, then retry. [{res['error']}]")}
    return res


def devices_enumerate_data():
    """Control Center General-Settings data: the OBS video-capture devices
    (webcam/capture share one device list) and microphones (#307), each
    enumerated by a throwaway-scene OBS probe (no collection needs importing).
    {ok, devices:[{name,value}], note, mic:[{name,value}], mic_note,
    output:[{name,value}]} (playback devices for the driver radio voice). ok reflects
    the video enumeration only (webcam/capture, unchanged contract); mic_note
    explains a failed/empty mic list independently. The front-end disables each
    dropdown on its own signal. Never raises (obs_ws.probe_device_options is
    best-effort)."""
    import obs_ws
    res = obs_ws.probe_device_options()
    return {"ok": not res["note"],
            "devices": [{"name": d["name"], "value": d["value"]} for d in res["devices"]],
            "note": res["note"],
            "mic": [{"name": d["name"], "value": d["value"]} for d in res["mic"]],
            "mic_note": res["mic_note"],
            "output": radio_output_choices(res.get("output"))}


def ps_discover_data():
    """Control Center General-Settings data: discover the PS4/PS5 running GT7 on the
    LAN (a running relay's latched console, else a broadcast scan). Never raises."""
    res = resolve_console()
    return {"ok": bool(res["consoles"]), "consoles": res["consoles"],
            "note": res["note"], "from_relay": res["from_relay"]}


def devices_write_data(webcam, capture, mic=None, tyres=None, path=None, mic_name=None,
                       radio_output=None):
    """Upsert the chosen webcam/capture/mic/tyres device ids into the machine .env
    (RACECAST_WEBCAM/RACECAST_CAPTURE/RACECAST_MIC/RACECAST_TYRES_CAPTURE; mic added
    #307, tyres/fuel capture added in the commentary-HUD work; unset or equal to the
    capture card = the crop reuses the capture card's source, #597) and the driver radio
    voice's playback device name (RACECAST_RADIO_OUTPUT). A blank/None
    value leaves that key unchanged; all blank -> {ok:false, error} (nothing to
    save). `path` is a test seam (mirrors env_upsert_data's), unused in production
    (resolves the real machine .env)."""
    updates = {}
    if (webcam or "").strip():
        updates["RACECAST_WEBCAM"] = webcam.strip()
    if (capture or "").strip():
        updates["RACECAST_CAPTURE"] = capture.strip()
    if (mic or "").strip():
        updates["RACECAST_MIC"] = mic.strip()
        if (mic_name or "").strip():                  # #668: re-find a changed OS id
            updates["RACECAST_MIC_NAME"] = mic_name.strip()
    if (tyres or "").strip():
        updates["RACECAST_TYRES_CAPTURE"] = tyres.strip()
    if (radio_output or "").strip():
        updates["RACECAST_RADIO_OUTPUT"] = radio_output.strip()
    if not updates:
        return {"ok": False, "error": "no device selected"}
    return env_upsert_data(updates, path=path)


def _active_profile_env_strict():
    """(active_name, profile.env path) for the active profile, or (None, None)
    when no profile resolves. Distinct from _active_profile_env_path(), which
    falls back to the machine .env. The Profile editor must never edit .env."""
    active = _active_profile_name()
    if not active:
        return None, None
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    return active, os.path.join(pcfg.profiles_dir(root), active, pcfg.PROFILE_ENV_NAME)


def profile_env_entries_data():
    """The active profile's profile.env as {key,value} entries for the Profile
    editor. {ok, path, active, entries} or {ok:false, error}. Never raises."""
    try:
        active, path = _active_profile_env_strict()
        if not active:
            return {"ok": False, "error": "no active profile: create or select one first"}
        text = ""
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        entries = [{"key": k, "value": v} for k, v in parse_env_text(text).items()]
        return {"ok": True, "path": path, "active": active, "entries": entries,
                "revision": _env_revision(path)}
    except Exception as exc:
        return {"ok": False, "error": f"could not read profile.env: {exc}"}


def _timing_host_values(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return {k: v for k, v in parse_env_text(fh.read()).items() if k.startswith(("TIMING_HOST_", "TELEMETRY_HOST_"))}


def _league_url_problem(entries):
    """Why the LEAGUE_SERVICE_URL among `entries` cannot be saved, or ""."""
    import league_service
    for e in entries or []:
        if str(e.get("key", "")).strip() == "LEAGUE_SERVICE_URL":
            value = parse_env_text("LEAGUE_SERVICE_URL=" + str(e.get("value", ""))).get("LEAGUE_SERVICE_URL", "")
            return league_service.url_problem(value) if value else ""
    return ""


def _env_revision(path):
    """A fingerprint of the file's bytes ("" when it does not exist)."""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except FileNotFoundError:
        return ""


def profile_env_write_data(entries, nudge=None, revision=None):
    """Persist the Profile editor entries to the active profile's profile.env
    (validate + comment-preserving merge, atomic). {ok,path} or {ok:false,error}.
    Server resolves the path from the active profile, never a client value. A changed
    timing host key reaches a running relay at once (`nudge` is a test seam). A
    LEAGUE_SERVICE_URL that is not http or https is refused. A `revision` other than
    the file's current one (another control wrote it since the editor loaded) is refused."""
    active, path = _active_profile_env_strict()
    if not active:
        return {"ok": False, "error": "no active profile: create or select one first"}
    if revision is not None and revision != _env_revision(path):
        return {"ok": False, "error": "profile.env changed since the editor loaded it "
                                      "(a switch saved it). Reload, then edit again"}
    problem = _league_url_problem(entries)
    if problem:
        return {"ok": False, "error": problem}
    before = _timing_host_values(path)
    result = _write_env_file(path, entries)
    if result.get("ok") and _timing_host_values(path) != before:
        (nudge or _nudge_relay_timing_host)()
    return result


def _machine_env_value(name):
    """A machine .env value (real env wins, then the .env file). '' when unset."""
    v = os.environ.get(name)
    if v:
        return v
    path = _env_file()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return parse_env_text(fh.read()).get(name, "")
    return ""


def _collection_switch_enabled():
    """Opt-OUT: `event start` auto-switches OBS to the active profile's scene
    collection by default. Setting the machine flag RACECAST_OBS_COLLECTION_SWITCH to a
    falsey value (0/false/no/off) restores the old warn-only behaviour; absent/empty
    means enabled. Mirrors the RACECAST_FEED_FANOUT parse convention."""
    return _machine_env_value("RACECAST_OBS_COLLECTION_SWITCH").strip().lower() \
        not in {"0", "false", "no", "off"}


def _standby_on_start_enabled():
    """Opt-OUT: `event start` parks OBS on the Standby scene by default. Setting the
    machine flag RACECAST_OBS_STANDBY_ON_START to a falsey value (0/false/no/off)
    disables it; absent/empty means enabled. Mirrors _collection_switch_enabled."""
    return _machine_env_value("RACECAST_OBS_STANDBY_ON_START").strip().lower() \
        not in {"0", "false", "no", "off"}


def _ts_api_err(exc):
    """Compact message for a Tailscale API failure, including the HTTP error body."""
    import urllib.error
    if isinstance(exc, urllib.error.HTTPError):
        try:
            detail = exc.read().decode("utf-8", "replace").strip()[:300]
        except Exception:
            detail = ""
        return f"HTTP {exc.code} {detail}".strip()
    return f"{type(exc).__name__}: {exc}"


def _console_setup_funnel(args):
    """`racecast console setup-funnel [--apply] [--target T]`. Automate the
    one-time tailnet prerequisites via the Tailscale Admin API: enable MagicDNS +
    add the 'funnel' nodeAttr. Auth via a Tailscale API access token
    (RACECAST_TS_API_KEY). Dry-run unless --apply. HTTPS certificate enablement has
    no API: reminder only."""
    import funnel_setup as fset
    api_key = _machine_env_value("RACECAST_TS_API_KEY")
    if not api_key:
        sys.exit(
            "racecast: no Tailscale API access token configured.\n"
            "Admin console -> Settings -> Keys -> 'API access tokens' -> Generate "
            "access token, then set in .env:\n  RACECAST_TS_API_KEY=tskey-api-...\n"
            "(One-off: revoke it + clear the line after setup-funnel succeeds.)")
    apply = "--apply" in args
    target = fset.DEFAULT_TARGET
    if "--target" in args:
        i = args.index("--target")
        if i + 1 < len(args):
            target = args[i + 1]
    try:
        token = api_key
        prefs = fset.get_dns_prefs(token)
        acl, etag = fset.get_acl(token)
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(f"racecast: Tailscale API error: {_ts_api_err(exc)}")
    plan = fset.setup_plan(prefs, acl)
    if not plan:
        print("Funnel prerequisites already satisfied: MagicDNS on, 'funnel' nodeAttr "
              "present.\nReminder: also enable HTTPS Certificates (DNS page). No API "
              "for that.\nThen: racecast funnel on")
        return None
    print("Funnel setup: changes needed:")
    for step in plan:
        print(f"  - {step}")
    if not apply:
        print("\n(dry-run) re-run with --apply to perform these via the Tailscale API.")
        print("Note: applying the nodeAttr rewrites the policy via the API, which "
              "drops HuJSON comments: the current policy is backed up first.")
        return None
    try:
        if not fset.magicdns_enabled(prefs):
            fset.enable_magicdns(token)
            print("  ✓ MagicDNS enabled")
        if not fset.acl_has_funnel(acl):
            backup = os.path.join(_runtime_base_dir(),
                                  f"ts-acl-backup-{int(time.time())}.json")
            with open(backup, "w", encoding="utf-8") as fh:
                json.dump(acl, fh, indent=2)
            new_acl, _changed = fset.add_funnel_nodeattr(acl, target=target)
            fset.put_acl(token, new_acl, etag)
            print(f"  ✓ 'funnel' nodeAttr added (target {target}); "
                  f"previous policy saved to {backup}")
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(f"racecast: Tailscale API write failed: {_ts_api_err(exc)}\n"
                 "(MagicDNS may have applied; the policy was not changed if the ACL "
                 "step failed. Re-run, or finish in the admin console.)")
    print("\nDone. Reminder: enable HTTPS Certificates in the admin console (DNS "
          "page) if not already.\nThen: racecast funnel on")
    return None


def _funnel_auto_enabled():
    """Opt-OUT: bring the public /console Funnel up on `event start` by default.
    The Funnel is the preferred way to produce, so it auto-enables unless the
    machine flag RACECAST_FUNNEL (legacy RACECAST_COCKPIT_FUNNEL still honored) is
    explicitly set to a falsey value (false/0/no/off); an absent/empty key means
    enabled. Still requires the cockpit actually usable (a per-league secret
    exists): reads on-disk truth via console_status_data()."""
    flag = ""
    epath = _env_file()
    if os.path.exists(epath):
        with open(epath, encoding="utf-8") as fh:
            env = parse_env_text(fh.read())
        flag = env.get("RACECAST_FUNNEL", env.get("RACECAST_COCKPIT_FUNNEL", ""))
    if flag.strip().lower() in ("0", "false", "no", "off"):
        return False
    st = console_status_data()
    # Zero-config console has no separate "enable" flag: usability == a league
    # secret exists. (console_status_data() returns ok/has_secret, never an
    # "enabled" key; gating on the latter silently dead-ended this path. #216.)
    return bool(st.get("ok") and st.get("has_secret"))


def _console_roster_safe():
    """_console_roster() that returns [] instead of raising when the relay is
    down (the Control Center status poll must never 500)."""
    try:
        return _console_roster()
    except Exception:
        return []


def _console_internal_host(ip):
    """Host for the 'internal' console link the Control Center offers alongside the
    public Funnel link: the producer's Tailscale IP when the tailnet is up, else
    loopback. Mirrors the relay panel's own link rule (relay --bind auto binds the
    Tailscale IP + 127.0.0.1)."""
    return ip or "127.0.0.1"


def engineer_request_data(write=False, payload=None):
    """Local producer controls; Console clients never reach this API."""
    import race_engineer_access

    payload = payload or {}
    try:
        profile = _active_profile_name()
        if not profile or payload.get("profile") != profile:
            raise race_engineer_access.AccessError(
                "profile_changed",
                "Select the active profile explicitly and reload Engineer settings",
            )
        store = race_engineer_access.Store(
            _profile_runtime(_runtime_base_dir(), profile),
            available=_profile_has_telemetry(),
        )
        if _active_profile_name() != profile:
            raise race_engineer_access.AccessError(
                "profile_changed", "Active profile changed; reload Engineer settings"
            )
        doc = (
            store.update(**{
                k: payload[k]
                for k in ("enabled", "grant", "revoke", "label", "expected")
                if k in payload
            })
            if write
            else store.read()
        )
        return dict(
            ok=True,
            profile=profile,
            available=store.available,
            enabled=doc["enabled"],
            revision=doc["revision"],
            analysis_available=False,
            grants=[
                dict(id=ident, label=g["label"], context_shared=True)
                for ident, g in doc["grants"].items()
            ],
            recordings=store.recordings(),
        )
    except race_engineer_access.AccessError as exc:
        return dict(ok=False, error=dict(code=exc.code, message=str(exc)))
    except (OSError, ValueError, TypeError):
        return dict(
            ok=False,
            error=dict(
                code="access_failed",
                message="Engineer settings could not be read or saved",
            ),
        )


def crew_entries_data():
    """Crew roster for the Control Center, read live from the running relay's
    /crew/data. {ok, entries:[{row,name,director,producer}]} or {ok:false, error}."""
    try:
        data = _relay_fetch_json("http://127.0.0.1:%d/crew/data" % _relay_port())
    except Exception as exc:
        return {"ok": False,
                "error": "relay not reachable (start the relay): %s" % exc}
    # Each entry carries its 1-based crew DATA-row index (the Crew tab order, header
    # excluded) so the editor can address it on Save/Delete. The relay's /crew/data
    # is index-free, and crew_set/crew_delete are keyed by this row.
    entries = [{"row": i,
                "name": row.get("name", ""),
                "director": bool(row.get("director")),
                "producer": bool(row.get("producer")),
                "commentator": bool(row.get("commentator")),
                "race_control": bool(row.get("race_control")),
                "race_engineer": bool(row.get("race_engineer")),
                "discord": row.get("discord") or ""}
               for i, row in enumerate(data.get("rows") or [], start=1)]
    return {"ok": True, "entries": entries}


def crew_write_data(row, name, director, producer, commentator=False,
                    race_control=False, discord="", race_engineer=None):
    """Write one crew row via the relay's /crew/set (the relay holds the webhook
    URL, the Control Center never POSTs to SHEET_PUSH_URL directly)."""
    try:
        extra={} if race_engineer is None else {"race_engineer":bool(race_engineer)}
        return _relay_post_json(
            "http://127.0.0.1:%d/crew/set" % _relay_port(),
            {"row": row, "name": name,
             "director": bool(director), "producer": bool(producer),
             "commentator": bool(commentator), "race_control": bool(race_control),
             "discord": (discord or "").strip(), **extra})
    except Exception as exc:
        return {"ok": False,
                "error": "relay not reachable (start the relay): %s" % exc}


def crew_delete_data(row):
    """Delete one crew row via the relay's /crew/delete."""
    try:
        return _relay_post_json("http://127.0.0.1:%d/crew/delete" % _relay_port(),
                                {"row": row})
    except Exception as exc:
        return {"ok": False,
                "error": "relay not reachable (start the relay): %s" % exc}


def console_status_data():
    """Console state for the Control Center: per-league secret presence and the
    per-commentator links. The console is zero-config. The secret is auto-provisioned
    here so links populate without an explicit enable step. Reads on-disk truth so a
    profile switch reflects without a Control Center restart. {ok, ...}; never raises."""
    try:
        menv = {}
        epath = _env_file()
        if os.path.exists(epath):
            with open(epath, encoding="utf-8") as fh:
                menv = parse_env_text(fh.read())
        # Opt-OUT: the checkbox is on by default; only an explicit falsey value
        # (false/0/no/off) unchecks it. Mirrors _funnel_auto_enabled().
        funnel_auto = menv.get("RACECAST_FUNNEL", menv.get(
            "RACECAST_COCKPIT_FUNNEL", "")).strip().lower() not in (
            "0", "false", "no", "off")
        secret = _ensure_active_console_secret() or ""
        magic = _tailscale_magicdns()
        links = []
        if secret:
            host = _console_internal_host(_tailscale_ip())
            versions = cpadm.load_versions(_console_versions_path())
            seen_keys = set()
            roster = []
            for name in list(_console_roster_safe()) + list(_crew_roster_safe()):
                key = cpa.streamer_key(name)
                if key and key not in seen_keys:
                    seen_keys.add(key)
                    roster.append(name)
            for name in roster:
                key = cpa.streamer_key(name)
                tok = cpa.mint_token(secret, key, cpadm.current_version(versions, key))
                links.append({
                    "name": name,
                    "internal": f"http://{host}:{_relay_port()}/console?t={tok}",
                    "funnel": (f"https://{magic}/console?t={tok}" if magic
                               else f"https://<magicdns-host>/console?t={tok}")})
        funnel_on = funnel_capable = False
        try:
            import tailscale as ts
            funnel_capable = ts.funnel_capable()
            funnel_on = ts.funnel_on() if funnel_capable else False
        except Exception:
            pass  # best-effort: tailnet down / CLI missing -> report both False
        return {"ok": True, "has_secret": bool(secret),
                "funnel_auto": funnel_auto, "funnel_capable": funnel_capable,
                "funnel_on": funnel_on, "links": links,
                "console_url": (f"https://{magic}/console" if magic else "")}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def console_set_funnel_auto_data(auto):
    """Persist the 'bring the public Funnel up on event start' flag (machine-local
    RACECAST_FUNNEL). Opt-OUT default: unchecking writes an explicit `false`;
    checking writes `true`. {ok}|{ok:false,error}."""
    try:
        res = _set_env_key(_env_file(), "RACECAST_FUNNEL",
                           "true" if auto else "false")
        return {"ok": True} if res.get("ok") else res
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def console_funnel_data(on):
    try:
        funnel_cmd(["on" if on else "off"])
        return {"ok": True}
    except SystemExit as exc:
        return {"ok": False, "error": str(exc)}


def console_revoke_data(streamer):
    try:
        _console_token(["revoke", streamer])
        return {"ok": True}
    except SystemExit as exc:
        return {"ok": False, "error": str(exc)}


def _active_discord_webhook():
    """(webhook_url, league_name) for the active profile; ("","") on any
    failure. Best-effort: the webhook stays server-side, never in the browser."""
    try:
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        rc = pcfg.resolve_config(root, runtime_root=_runtime_base_dir())
        return rc.discord_webhook_url or "", rc.name or ""
    except Exception:  # noqa: BLE001  best effort
        return "", ""


_PRODUCER_NAME_CACHE = None


def _resolve_producer_name():
    """This machine's producer display name for events (#317): the `Producer` Sheet
    tab reverse-resolved from our own MagicDNS name, else a manual
    RACECAST_PRODUCER_NAME override, else the hostname. Best-effort + cached (one
    Sheet fetch per process); never raises. Injected as RACECAST_PRODUCER_NAME into
    the relay child at start, and used for the takeover announcement."""
    global _PRODUCER_NAME_CACHE
    if _PRODUCER_NAME_CACHE is not None:
        return _PRODUCER_NAME_CACHE
    import socket
    name = ""
    try:
        data = producer_schedule_data()
        for r in data.get("rows", []):
            if r.get("self") and r.get("producer"):
                name = r["producer"]
                break
    except Exception:  # noqa: BLE001  best-effort (no sheet / Tailscale down)
        name = ""
    if not name:
        name = (os.environ.get("RACECAST_PRODUCER_NAME") or "").strip()
    if not name:
        try:
            name = socket.gethostname() or ""
        except OSError:
            name = ""
    _PRODUCER_NAME_CACHE = name
    return _PRODUCER_NAME_CACHE


def _takeover_producer(status):
    """Producer A's display name from its /status (tailnet) or redacted takeover
    status (funnel), or "" when absent (older relay / unreachable)."""
    if not isinstance(status, dict):
        return ""
    return (status.get("producer") or "").strip()


def _post_discord_webhook(url, payload):
    """POST a Discord incoming-webhook JSON body. Raises on HTTP/network error
    (callers catch and report)."""
    # Discord sits behind Cloudflare, which 403s the default urllib
    # "Python-urllib/x.y" User-Agent. Without an explicit UA the POST is
    # rejected and the link never arrives (matches the relay's health-alert
    # poster).
    with http_util.open_url(url, data=json.dumps(payload).encode(),
                            headers={"Content-Type": "application/json",
                                     "User-Agent": "racecast/1.0"},
                            method="POST", timeout=5) as r:
        r.read()


def console_post_link_data():
    """Post the shared /console landing-page link to the league's Discord
    webhook (with an @here ping). The link is computed server-side from MagicDNS.
    Never supplied by the client. {ok}|{ok:false,error}; never raises."""
    try:
        magic = _tailscale_magicdns()
        if not magic:
            return {"ok": False, "error": "MagicDNS unavailable: is Tailscale up?"}
        webhook, league = _active_discord_webhook()
        if not webhook:
            return {"ok": False,
                    "error": "No DISCORD_WEBHOOK_URL configured for this league"}
        payload = cpadm.console_link_discord_payload(f"https://{magic}/console", league)
        _post_discord_webhook(webhook, payload)
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001  best effort, surface the message
        return {"ok": False, "error": str(exc)}


def _active_profile_overlay_path(page):
    """(active, abs path to overlay/<page>.css) for the active profile, or
    (None, None) when no profile resolves or `page` is not an overlay page.
    Server-resolved; never a client path. Mirrors _active_profile_env_strict."""
    if page not in OVERLAY_BUILDER_PAGES or (page == "splitscreen" and _profile_is_solo()):
        return None, None
    active = _active_profile_name()
    if not active:
        return None, None
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    od = os.path.join(pcfg.profiles_dir(root), active, "overlay")
    return active, os.path.join(od, f"{page}.css")


def overlay_read_data(page):
    """The active profile's overlay/<page>.css text for the editor.
    {ok, page, active, css, path} or {ok:false, error}. Never raises."""
    try:
        active, path = _active_profile_overlay_path(page)
        if not active:
            return {"ok": False, "error": "no active profile or invalid page"}
        css = ""
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                css = fh.read()
        return {"ok": True, "page": page, "active": active, "css": css, "path": path}
    except Exception as exc:
        return {"ok": False, "error": f"could not read overlay css: {exc}"}


def overlay_write_data(page, content):
    """Persist editor content to the active profile's overlay/<page>.css
    (creates overlay/ if needed, atomic tmp+replace). {ok,path} or
    {ok:false,error}. Server resolves the path, never a client value."""
    try:
        active, path = _active_profile_overlay_path(page)
        if not active:
            return {"ok": False, "error": "no active profile or invalid page"}
        if not isinstance(content, str):
            return {"ok": False, "error": "content must be a string"}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.replace(tmp, path)
        return {"ok": True, "path": path}
    except Exception as exc:
        return {"ok": False, "error": f"could not write overlay css: {exc}"}


# --- Visual overlay builder (issue #114): layout model -> generated override.css.
# The builder OWNS <page>.css (generated); layout-<page>.json is the source of
# truth. The relay serves the generated CSS unchanged, so no relay change. ---

def _atomic_write_text(path, text):
    """Write text to path via tmp+os.replace (mirrors overlay_write_data)."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _overlay_raw_html(page):
    """Text of the base overlay page (src/obs/<page>.html), or '' on error."""
    if page not in OVERLAY_BUILDER_PAGES or (page == "splitscreen" and _profile_is_solo()):
        return ""
    try:
        with open(_overlay_page_path(page), encoding="utf-8") as fh:
            html = fh.read()
        return (split_layout.builder_html(_overlay_raw_html("hud"), html)
                if page == "splitscreen" else html)
    except OSError:
        return ""


def audience_read_data():
    try:
        active = _active_profile_name()
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        directory = os.path.join(pcfg.profiles_dir(root), active, "overlay") if active else None
        if not directory:
            return {"ok": False, "error": "No active profile"}
        widgets = audience_widgets.Store(os.path.join(os.path.dirname(directory), "audience.json")).read()["widgets"]
        placements = {}
        for page in ("hud", "intermission", "splitscreen"):   # audience widgets: not the dashboard
            path = os.path.join(directory, f"layout-{page}.json")
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as source:
                    placements[page] = list(json.load(source).get("slots", {}))
        return {"ok": True, "active": active, "widgets": widgets, "placements": placements}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"ok": False, "error": "Could not read audience configuration"}


def _audience_provider_client(active, provider="youtube"):
    # The profile stamp and owned process are checked before any localhost I/O.
    pid = _relay_pid()
    if not active or _running_relay_profile() != active or not pid or not sv.pid_is_relay(pid):
        raise ValueError("Start the relay for this profile before connecting audience metrics")
    return audience_proxy.Client(active, _relay_port(), provider=provider)


def _audience_connection_data(provider, body=None):
    try:
        active = _active_profile_name()
        if body is not None and (not isinstance(body, dict) or body.get("expectedProfile") != active):
            raise ValueError("Active profile changed; reopen connection settings")
        client = _audience_provider_client(active, provider)
        result = client.status() if body is None else client.command(body)
        if _active_profile_name() != active:
            raise ValueError("Active profile changed; reopen connection settings")
        return result
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def driver_radio_data(body=None, native=False, coach=False):
    import driver_radio_admin
    import ai_agents
    try:
        active = _active_profile_name()
        pid = _relay_pid()
        if not active or _running_relay_profile() != active or not pid or not sv.pid_is_relay(pid):
            raise ValueError("Start the relay for this profile before changing driver radio")
        if body is not None and (not isinstance(body, dict) or body.get("expectedProfile") != active):
            raise ValueError("Active profile changed; reload driver radio settings")
        client = driver_radio_admin.Client(active, _relay_port())
        settings = client.request()
        if coach:
            if _active_profile_name() != active:
                raise ValueError('Active profile changed; reload coaching controls')
            value = None if body is None else {k:v for k,v in body.items() if k != 'expectedProfile'}
            result = client.request(coach=True, body=value)
            if _active_profile_name() != active:
                raise ValueError('Active profile changed; reload coaching controls')
            return dict(ok=True, profile=active, result=result)
        if body is not None:
            if _active_profile_name() != active:
                raise ValueError("Active profile changed; reload driver radio settings")
            result = client.request(native=native, body={k:v for k,v in body.items() if k != "expectedProfile"})
            if _active_profile_name() != active:
                raise ValueError("Active profile changed; reload driver radio settings")
            return dict(ok=True, profile=active, result=result)
        state = client.request(native=True)
        try:
            ai = ai_agents.Settings(_runtime_base_dir()).read()
            agents = [dict(id=a['id'],name=a['name']) for a in ai['agents']
                      if ai['enabled'] and a['mode'] == 'isolated']
        except (OSError,ValueError):
            agents = []
        if _active_profile_name() != active:
            raise ValueError("Active profile changed; reload driver radio settings")
        return dict(ok=True,profile=active,settings=settings,native=state,agents=agents)
    except driver_radio_admin.AdminError as exc:
        return dict(ok=False,error=str(exc),code=exc.code)
    except ValueError as exc:
        return dict(ok=False,error=str(exc))


def audience_youtube_data(body=None):
    return _audience_connection_data("youtube", body)


def audience_twitch_data(body=None):
    return _audience_connection_data("twitch", body)


def _audience_provider_sample(active, widget):
    if widget["source"] not in ("youtube", "twitch"):
        raise ValueError("Audience provider is not connected")
    client = _audience_provider_client(active, widget["source"])
    return client.sample(widget["metric"])


def audience_write_data(body):
    try:
        active = _active_profile_name()
        if not isinstance(body, dict) or body.get("expectedProfile") != active:
            return {"ok": False, "error": "Active profile changed; reopen audience widgets"}
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        directory = os.path.join(pcfg.profiles_dir(root), active, "overlay") if active else None
        if not directory:
            return {"ok": False, "error": "No active profile"}
        store = audience_widgets.Store(os.path.join(os.path.dirname(directory), "audience.json"))
        action, ident = body.get("action"), body.get("id")
        if action == "create":
            widget = store.create(body.get("fields"))
        elif action == "update":
            widget = store.update(ident, body.get("fields"))
        elif action in ("reset", "capture"):
            current = next((w for w in store.read()["widgets"] if w["id"] == ident), None)
            if current is None:
                raise ValueError("Unknown audience identity")
            if current["source"] == "manual":
                widget = store.reset(ident) if action == "reset" else store.capture(ident)
            else:
                sample = _audience_provider_sample(active, current)
                received = time.monotonic()
                # Source/cache RPC can race a profile switch. Do not write after it.
                if _active_profile_name() != active:
                    raise ValueError("Active profile changed; reopen audience widgets")
                def observed_sample():
                    if sample.age_seconds is None:
                        return sample  # never polled: capture rejects it as not fresh
                    return dc_replace(sample, age_seconds=sample.age_seconds + max(0, time.monotonic() - received))
                widget = store.capture(ident, observed_sample, expected_source=(current["source"], current["metric"]))
        elif action == "delete":
            store.delete(ident)
            widget = None
        else:
            raise ValueError("Unknown audience action")
        return {"ok": True, "widget": widget}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except OSError:
        return {"ok": False, "error": "Could not save audience configuration"}


def league_widgets_read_data():
    """The league service widgets the active profile keeps for the scene builders, with
    the scenes each is placed in. {ok, active, widgets, placements}; never raises."""
    import league_widgets
    try:
        active = _active_profile_name()
        if not active:
            return {"ok": False, "error": "No active profile"}
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        folder = os.path.join(pcfg.profiles_dir(root), active)
        return {"ok": True, "active": active, "widgets": league_widgets.read(league_widgets.path_in(folder)),
                "placements": league_widgets.placements(os.path.join(folder, "overlay"))}
    except OSError:
        return {"ok": False, "error": "Could not read the league widgets"}


def _overlay_base_html(page, audience=None, league=None):
    import league_widgets
    base = _overlay_raw_html(page)
    if not base:
        return base
    data = audience_read_data() if audience is None else audience
    widgets = data.get("widgets", []) if data.get("ok") else []
    base = audience_widgets.enhance_html(base, widgets, {widget["id"]: {} for widget in widgets})
    if page not in league_widgets.PAGES:
        return base
    league = league_widgets_read_data() if league is None else league
    kept = league.get("widgets", []) if league.get("ok") else []
    return league_widgets.enhance_html(base, kept, {league_widgets.slot_id(w["id"]): {} for w in kept})


def _overlay_layout_path(page):
    """(active, abs path to overlay/layout-<page>.json) or (None, None)."""
    active, css_path = _active_profile_overlay_path(page)
    if not active:
        return None, None
    return active, os.path.join(os.path.dirname(css_path), f"layout-{page}.json")


def _css_has_rules(text):
    """True if `text` has real CSS once comments + whitespace are stripped."""
    return bool(re.sub(r"/\*.*?\*/", "", text or "", flags=re.S).strip())


def _active_config():
    """The active profile's resolved config, or None when no profile resolves."""
    try:
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        return pcfg.resolve_config(root, runtime_root=_runtime_base_dir())
    except Exception:  # noqa: BLE001  best effort
        return None


def _profile_is_solo():
    """Whether the active profile is a solo profile. False when no profile resolves."""
    rc = _active_config()
    return rc is not None and rc.kind == "solo"


def _profile_has_telemetry():
    """Whether the active profile's relay serves GT7 telemetry: a solo POV
    profile (the relay's telemetry_active gate, minus the machine opt-out). The
    opt-out is left out on purpose: the overlay layout belongs to the profile and
    travels with `profile export`, so another machine may air the telemetry block.
    Best effort: False when no profile resolves."""
    rc = _active_config()
    return rc is not None and solo_template(rc) == "pov"


def overlay_slots_data(page):
    """The base page's editable slots + base <style> + slot markup + sample data,
    so the Control Center renders a same-origin WYSIWYG canvas. `telemetry` says
    whether the canvas should show the telemetry block the live HUD self-gates.
    {ok, page, slots, css, body, sample, flagPresets, telemetry} or {ok:false, error}."""
    try:
        if page not in OVERLAY_BUILDER_PAGES or (page == "splitscreen" and _profile_is_solo()):
            return {"ok": False, "error": "invalid page"}
        audience = audience_read_data()
        league = league_widgets_read_data()
        html = _overlay_base_html(page, audience, league)
        if not html:
            return {"ok": False, "error": "base page not bundled"}
        active = _active_profile_name()
        import asset_metadata
        background = "Intermission.png" if page == "intermission" else "Overlay.png"
        graphics = os.path.join(_profile_runtime(_runtime_base_dir(), active), "graphics")
        frame = {"file": background, "displayName": asset_metadata.display_name(
            graphics, os.path.splitext(background)[0])}
        from urllib.parse import quote
        logo = (f"/api/profile/logo?p={quote(active, safe='')}"
                if active and profile_logo() else None)
        solo = _profile_is_solo()
        body = ob.base_body(html)
        if page == "intermission" and not solo:
            body = re.sub(r'<div[^>]*data-solo="true"[^>]*></div>', '', body)
        if page == "hud" and not solo:        # only a solo collection has the webcam source
            body = re.sub(r'<div id="webcam"[^>]*></div>', '', body)
        return {"ok": True, "page": page, "background": frame, "slots": [slot for slot in ob.extract_slots(html)
                          if (page != "intermission" or solo
                              or slot["id"] == "ichat" or slot["id"].startswith(("audience-", "league-widget-")))
                          and (page != "hud" or solo or slot["id"] != "webcam")],
                "audience": audience, "league": league,
                "css": ob.base_style(html), "body": ob.canvas_logo(body, logo),
                "sample": ({**ob.SAMPLE["hud"], "split-left": "Current", "split-right": "Next"}
                           if page == "splitscreen" else ob.SAMPLE.get(page, {})),
                "flagPresets": [dict(p) for p in ob.FLAG_PRESETS] if page in ("hud", "splitscreen") else [],
                "telemetry": page == "hud" and _profile_has_telemetry(),
                "solo": _profile_is_solo(),
                "templates": (intermission_live.starter_layouts(_profile_is_solo())
                              if page == "intermission" else split_layout.starter_layouts()
                              if page == "splitscreen" else []),
                "defaults": ({"intermission-capture": {"visible": False},
                              "intermission-webcam": {"visible": _profile_has_telemetry()}}
                             if page == "intermission" else {})}
    except Exception as exc:
        return {"ok": False, "error": f"could not read overlay slots: {exc}"}


def overlay_layout_read_data(page):
    """The active profile's layout-<page>.json for the builder. First use of a
    profile with a hand-written <page>.css and no layout imports that CSS verbatim
    into customCss (migration, never reverse-parsed).
    {ok, page, active, layout, migrated} or {ok:false, error}."""
    try:
        active, lpath = _overlay_layout_path(page)
        if not active:
            return {"ok": False, "error": "no active profile or invalid page"}
        if os.path.exists(lpath):
            with open(lpath, encoding="utf-8") as fh:
                layout = json.load(fh)
            if isinstance(layout, dict):
                layout = ob.drop_unsafe_fonts(layout)
            result = {"ok": True, "page": page, "active": active,
                      "layout": layout, "migrated": False}
        else:
            _, css_path = _active_profile_overlay_path(page)
            existing = ""
            if os.path.exists(css_path):
                with open(css_path, encoding="utf-8") as fh:
                    existing = fh.read()
            migrated = bool(existing.strip())
            layout = (ob.migrate_layout(page, existing) if migrated
                      else ob.empty_layout(page))
            if page == "splitscreen":
                seed = overlay_layout_read_data("hud")
                if not seed.get("ok"):
                    return seed
                layout = json.loads(json.dumps(seed["layout"]))
                layout["page"] = page
                prior = layout.get("customCss") or ""
                layout["customCss"] = prior + ("\n" if prior and existing else "") + existing
                migrated = migrated or bool(layout.get("slots") or prior or layout.get("fonts"))
            result = {"ok": True, "page": page, "active": active,
                      "layout": layout, "migrated": migrated}
        # Fold a legacy timer.css into the HUD layout's customCss so a
        # league's timer styling is not silently dropped after the timer→HUD merge.
        # A comment-only scaffold is ignored.
        if page == "hud" and lpath:
            timer_css = os.path.join(os.path.dirname(lpath), "timer.css")
            if os.path.exists(timer_css):
                with open(timer_css, encoding="utf-8") as fh:
                    legacy = fh.read()
                cur = layout.get("customCss") or ""
                if _css_has_rules(legacy) and legacy.strip() not in cur:
                    layout["customCss"] = (cur + ("\n" if cur else "")
                                           + "/* merged from legacy timer.css */\n"
                                           + legacy)
                    result["migrated"] = True
        return result
    except Exception as exc:
        return {"ok": False, "error": f"could not read overlay layout: {exc}"}


def _validate_layout(layout, page):
    """Structural gate before compile: (ok, error)."""
    if not isinstance(layout, dict):
        return False, "layout must be an object"
    if layout.get("page") not in (page, None):
        return False, "layout page mismatch"
    if not isinstance(layout.get("slots", {}), dict):
        return False, "slots must be an object"
    if not isinstance(layout.get("fonts", []), list):
        return False, "fonts must be a list"
    if not isinstance(layout.get("customCss", ""), str):
        return False, "customCss must be a string"
    if any(not ob.valid_aspect_settings(slot) for slot in layout.get("slots", {}).values()):
        return False, "aspect ratio must contain two positive finite numbers; lockAspect must be a boolean"
    if ob.drop_unsafe_fonts(layout) != layout:
        return False, "font names may hold only letters, digits, spaces, dots, dashes and underscores"
    return True, None


def _materialize_overlay_fonts(layout):
    """Copy fonts the layout references (slot fontFamily + bodyFont) from the
    machine library into the active profile's overlay/fonts/ when not already
    there, then return the authoritative profile font filename list. Library
    fonts are .woff2; profile uploads keep their own extension and are left as-is."""
    fdir = _overlay_fonts_dir()
    if not fdir:
        return _list_fonts(fdir)
    present_stems = {f.rsplit(".", 1)[0] for f in _list_fonts(fdir)}
    referenced = set()
    for ov in (layout.get("slots") or {}).values():
        if isinstance(ov, dict) and ov.get("fontFamily"):
            referenced.add(ov["fontFamily"])
    if layout.get("bodyFont"):
        referenced.add(layout["bodyFont"])
    lib = _machine_fonts_dir()
    lib_files = _list_fonts(lib)
    for stem in referenced:
        # Copy the base file AND any cut siblings (-Bold/-Italic/-BoldItalic) of the
        # referenced family, so `profile export` carries the full family (true
        # bold/italic offline) and the generated CSS can group them.
        for fn in lib_files:
            cut = ob.font_cut(fn)
            base = cut[0] if cut else ob.font_family(fn)
            if base != stem or ob.font_family(fn) in present_stems:
                continue
            src = _font_path(lib, fn)
            if src:
                os.makedirs(fdir, exist_ok=True)
                shutil.copy2(src, os.path.join(fdir, fn))
    return _list_fonts(fdir)


def overlay_layout_write_data(page, layout):
    """Validate + compile the layout to <page>.css and persist layout-<page>.json
    and <page>.css atomically. The slot list comes from the base page (never the
    client) and the compiler drops unknown slots/props, so only customCss is
    verbatim. {ok, path, css} or {ok:false, error}."""
    try:
        active, lpath = _overlay_layout_path(page)
        if not active:
            return {"ok": False, "error": "no active profile or invalid page"}
        ok, err = _validate_layout(layout, page)
        if not ok:
            return {"ok": False, "error": err}
        layout = dict(layout)
        layout["version"], layout["page"] = 1, page
        # Copy-on-save: any font the design references that lives in the machine
        # library (not yet in the profile) is copied into overlay/fonts/, so the
        # relay serves it and `profile export` stays self-contained. layout.fonts
        # is then made authoritative from the profile dir (client value advisory).
        layout["fonts"] = _materialize_overlay_fonts(layout)
        slots = ob.extract_slots(_overlay_base_html(page))
        css = ob.compile_overlay_css(layout, slots)
        _, css_path = _active_profile_overlay_path(page)
        os.makedirs(os.path.dirname(lpath), exist_ok=True)
        _atomic_write_text(lpath, json.dumps(layout, indent=2))
        _atomic_write_text(css_path, css)
        return {"ok": True, "path": css_path, "css": css}
    except Exception as exc:
        return {"ok": False, "error": f"could not write overlay layout: {exc}"}


def _overlay_fonts_dir():
    od = _active_overlay_dir()
    return os.path.join(od, "fonts") if od else None


def _machine_fonts_dir():
    """Machine-wide overlay font library (runtime/fonts/), shared across profiles.
    Managed in General Settings; the builder copies what a design uses into the
    profile on save (so exports stay self-contained)."""
    return os.path.join(_runtime_base_dir(), "fonts")


def _font_name_ok(name):
    """True for a safe overlay font filename (whitelisted name + extension)."""
    return (isinstance(name, str) and bool(ob.FONT_NAME_RE.match(name))
            and "." in name and name.rsplit(".", 1)[1].lower() in ob.FONT_EXTS)


def _list_fonts(dirpath):
    """Sorted valid font filenames in dirpath (empty when absent)."""
    out = []
    if dirpath and os.path.isdir(dirpath):
        for n in sorted(os.listdir(dirpath)):
            if _font_name_ok(n):
                out.append(n)
    return out


def _font_path(dirpath, name):
    """Resolve an existing font to a contained path, or None when unsafe/missing."""
    if not dirpath or not _font_name_ok(name):
        return None
    base = os.path.realpath(dirpath)
    # Containment its own statement so CodeQL recognizes the traversal barrier.
    path = os.path.realpath(os.path.join(base, name))
    if not path.startswith(base + os.sep) or not os.path.isfile(path):
        return None
    return path


def _write_font(dirpath, name, data):
    """Validate + atomically write a font into dirpath. (ok, name|error)."""
    if not _font_name_ok(name):
        return False, "invalid font name"
    if not isinstance(data, (bytes, bytearray)) or not data:
        return False, "empty font data"
    os.makedirs(dirpath, exist_ok=True)
    base = os.path.realpath(dirpath)
    path = os.path.realpath(os.path.join(base, name))
    if not path.startswith(base + os.sep):
        return False, "invalid font name"
    with open(path + ".tmp", "wb") as fh:
        fh.write(data)
    os.replace(path + ".tmp", path)
    return True, name


def overlay_fonts_list_data():
    """Fonts the builder can pick: the active profile's own overlay/fonts/ plus
    the machine-wide library. {ok, active, fonts, library} or {ok:false, error}."""
    try:
        active = _active_profile_name()
        if not active:
            return {"ok": False, "error": "no active profile"}
        return {"ok": True, "active": active,
                "fonts": _list_fonts(_overlay_fonts_dir()),
                "library": _list_fonts(_machine_fonts_dir())}
    except Exception as exc:
        return {"ok": False, "error": f"could not list fonts: {exc}"}


def overlay_font_upload_data(name, data):
    """Persist an uploaded font into the active profile's overlay/fonts/ after
    whitelist validation. {ok, name} or {ok:false, error}."""
    try:
        if not _active_profile_name():
            return {"ok": False, "error": "no active profile"}
        ok, res = _write_font(_overlay_fonts_dir(), name, data)
        return {"ok": True, "name": res} if ok else {"ok": False, "error": res}
    except Exception as exc:
        return {"ok": False, "error": f"could not upload font: {exc}"}


def overlay_bg_path(page="hud"):
    """The active profile's Overlay.png (canvas background), or None if absent."""
    g_dir, _ = _asset_dirs()
    name = {"hud": "Overlay.png", "splitscreen": "Overlay.png",
            "intermission": "Intermission.png"}.get(page)
    if not name:
        return None
    path = os.path.join(g_dir, name)
    return path if os.path.isfile(path) else None


def _sync_scene_layouts(set_transform=None, set_enabled=None, solo=None,
                        page="intermission", explicit=False):
    """Sync only the selected scene. Automatic refresh never reveals a camera."""
    import obs_ws
    if solo is None:
        solo = _profile_is_solo()
    result = {"ok": True, "page": page, "applied": [], "warnings": []}
    if page not in ob.SCENE_NAMES or (page == "intermission" and not solo) or (page == "splitscreen" and solo):
        return result
    od = _active_overlay_dir()
    css_path = os.path.join(od, page + ".css") if od else None
    if not css_path or not os.path.isfile(css_path):
        return result
    try:
        with open(css_path, encoding="utf-8") as fh:
            css = fh.read()
        base_css = ob.base_style(_overlay_base_html(page))
        set_transform = set_transform or obs_ws.set_scene_item_transform
        set_enabled = set_enabled or obs_ws.set_scene_item_enabled
        _, live_video, _ = intermission_live.read_overrides(
            os.path.join(_runtime_dir(), "intermission-live.json"))
        scene = ob.SCENE_NAMES[page]
        covers = None
        for sid, box in ob.scene_boxes(page, base_css, css).items():
            source = ob.SCENE_SLOT_OBS_SOURCES[page][sid]
            # Unedited legacy CSS must not change the template's video defaults.
            if not ob.slot_has_rule(css, sid):
                continue
            ok, note = set_transform(scene, source, obs_ws.pov_scene_item_transform(box))
            if not ok:
                result["warnings"].append(f"{source}: {note or 'item unavailable; update the OBS collection'}")
                continue
            if page == "splitscreen":
                result["applied"].append(source)
                if covers is None:
                    covers, cover_note = obs_ws.get_scene_items(scene)
                    if cover_note:
                        result["warnings"].append(cover_note)
                cover = source + " Cover"
                if cover in (covers or {}):
                    ok, note = set_transform(scene, cover, obs_ws.pov_scene_item_transform(box))
                    if not ok:
                        result["warnings"].append(f"{cover}: {note or 'cover geometry unavailable'}")
                continue
            visible = not ob.slot_hidden(css, sid)
            if not explicit and sid.removeprefix("intermission-") in live_video:
                visible = live_video[sid.removeprefix("intermission-")]
            if explicit or not visible:
                ok, note = set_enabled(scene, source, visible)
                if not ok:
                    result["warnings"].append(f"{source}: {note or 'visibility unavailable'}")
            result["applied"].append(source)
    except Exception as exc:  # noqa: BLE001  automatic refresh is best effort
        result["warnings"].append(str(exc))
    if result["warnings"]:
        result.update(ok=False, error="; ".join(result["warnings"]))
    return result


def overlay_apply_data(page, set_transform=None, set_enabled=None, refresh=None, restore=None):
    """Explicit producer action: apply one saved scene without a cut/audio change."""
    if not _active_profile_overlay_path(page)[0]:
        return {"ok": False, "error": "no active profile or invalid page"}
    foreign = _foreign_relay_profile()
    if foreign:
        return {"ok": False, "error": f"Relay runs profile {foreign!r}; restart it for the active profile before Apply"}
    import obs_ws
    if refresh is None and not _relay_http_ok():
        return {"ok": False, "error": "Relay not responding; start the relay before Apply in OBS"}
    refresh = refresh or obs_ws.refresh_browser_inputs
    try:
        if page in ("hud", "drivers"):
            _refresh_obs_pages()
            return {"ok": True, "page": page}
        if page == "splitscreen":
            # Preflight (list only), then geometry, then reload: a failed sync must
            # not leave OBS half-updated with new pages over old feed bounds.
            needle = f"127.0.0.1:{_relay_port()}/splitscreen"
            names, note = refresh(needle=needle, press=False)
            if note or not {"Splitscreen Labels", split_layout.HUD_SOURCE} <= set(names):
                return {"ok": False, "page": page, "refreshed": [],
                        "error": note or "Splitscreen browser sources missing; update the OBS collection"}
            result = _sync_scene_layouts(set_transform, set_enabled, page=page, explicit=True)
            result["refreshed"] = []
            if not result["ok"]:
                return result
            names, note = refresh(needle=needle)
            result["refreshed"] = names
            if note:
                result.update(ok=False, error=f"Layout applied, but the page refresh failed: {note}")
            return result
        result = _sync_scene_layouts(set_transform, set_enabled, page=page, explicit=True)
        names, note = refresh(needle=f"127.0.0.1:{_relay_port()}/intermission")
        result["refreshed"] = names
        if note or not names:
            result.update(ok=False, error=note or "Intermission browser source missing; update the OBS collection")
        if result["ok"]:
            restored = (restore or (lambda: _relay_post_json(
                f"http://127.0.0.1:{_relay_port()}/obs/intermission", {"action": "restore"})))()
            if not restored.get("ok"):
                result.update(ok=False, error=restored.get("error") or "Could not restore Intermission defaults")
        return result
    except Exception as exc:  # noqa: BLE001  return a usable operator diagnostic
        return {"ok": False, "error": f"could not apply scene: {exc}"}


def overlay_font_serve(name):
    """(path, content_type) for an overlay font the canvas references: the active
    profile's overlay/fonts/ first, then the machine library (so a builder can
    preview a library font before it is copied into the profile on save). None
    when unsafe/missing."""
    if not _font_name_ok(name):
        return None
    path = _font_path(_overlay_fonts_dir(), name) or _font_path(_machine_fonts_dir(), name)
    if not path:
        return None
    return path, ob.FONT_CTYPES[name.rsplit(".", 1)[1].lower()]


# Bundled HUD asset resolution for the offline builder canvas (flags + brand
# logos). Mirrors the relay's resolve_asset: strict key + subdir whitelist +
# realpath containment so a request value can never escape src/assets/.
_OV_ASSET_EXTS = (("png", "image/png"), ("svg", "image/svg+xml"),
                  ("jpg", "image/jpeg"), ("jpeg", "image/jpeg"),
                  ("webp", "image/webp"))
_OV_ASSET_KEY_RE = re.compile(r"^[a-z0-9-]+$")


def overlay_asset_serve(sub, key):
    """(path, content_type) for a bundled HUD asset the builder canvas previews
    offline: src/assets/flags/<key>.<ext> or src/assets/brands/<key>.<ext> (tries
    known image extensions in order). None when the subdir/key is unsafe or no
    file matches: never raises on a bad request."""
    if sub not in ("flags", "brands") or not _OV_ASSET_KEY_RE.match(key or ""):
        return None
    base = os.path.realpath(resource_path(os.path.join("assets", sub)))
    for ext, ctype in _OV_ASSET_EXTS:
        path = os.path.realpath(os.path.join(base, f"{key}.{ext}"))
        if not path.startswith(base + os.sep):
            return None
        if os.path.exists(path):
            return path, ctype
    return None


# A modern-browser UA so Google's css2 endpoint serves woff2 (not legacy ttf).
_GOOGLE_FONT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0.0.0 Safari/537.36")


def _http_get(url, headers=None, binary=False, timeout=15):
    data = http_util.get_bytes(url, headers=headers or None, timeout=timeout)
    return data if binary else data.decode("utf-8", "replace")


def machine_fonts_list_data():
    """The machine-wide font library (runtime/fonts/), pre-seeded from the bundled
    curated set and extendable via the Settings typeahead. Machine-scoped (no active
    profile needed). {ok, fonts}."""
    try:
        return {"ok": True, "fonts": _list_fonts(_machine_fonts_dir())}
    except Exception as exc:
        return {"ok": False, "error": f"could not list fonts: {exc}"}


def machine_font_download_data(name, css_fetch=None, bin_fetch=None):
    """Self-host a Google font (curated or any typed family) into the machine-wide
    library (runtime/fonts/). {ok, name} or {ok:false, error}. SSRF-safe: `name`
    must match ob.GOOGLE_FONT_NAME_RE (letters/digits/spaces only), the css host is
    the fixed googleapis endpoint, and the downloaded woff2 must be on gstatic. The
    fetchers are injectable for tests."""
    try:
        if not ob.is_google_font_name(name):
            return {"ok": False, "error": "invalid font name"}
        css_fetch = css_fetch or (lambda u: _http_get(
            u, headers={"User-Agent": _GOOGLE_FONT_UA}))
        bin_fetch = bin_fetch or (lambda u: _http_get(u, binary=True))
        fdir = _machine_fonts_dir()
        # Preferred: fetch the four overlay cuts (regular/bold/italic/bold-italic) and
        # self-host EACH latin face, so a slot renders TRUE bold/italic instead of the
        # browser synthesizing them from one mislabeled cut (the issue this fixes).
        try:
            cuts_css = css_fetch(ob.google_font_cuts_url(name))
        except Exception:
            cuts_css = ""
        saved = []
        for (style, weight), url in sorted(ob.parse_google_font_cuts(cuts_css or "").items()):
            try:
                data = bin_fetch(url)
            except Exception:
                continue
            if not data:
                continue
            ok, res = _write_font(fdir, ob.google_font_cut_filename(name, style, weight), data)
            if ok:
                saved.append(res)
        if saved:
            base = ob.google_font_filename(name)
            return {"ok": True, "name": base if base in saved else saved[0]}
        # Fallback: a single-cut fetch for families/edge cases the cuts request can't
        # satisfy. Try the bold weight first, then the family's default face.
        m = None
        for url in (ob.google_font_css_url(name),
                    ob.google_font_css_url(name, weight=None)):
            try:
                css = css_fetch(url)
            except Exception:                     # a 400 for a missing weight, etc.
                continue
            # The woff2 must live on the fixed Google CDN host (defense in depth).
            m = ob.google_font_woff2_url(css)
            if m:
                break
        if not m:
            return {"ok": False, "error": "no latin woff2 face in Google CSS (unknown font or subset?)"}
        data = bin_fetch(m)
        if not data:
            return {"ok": False, "error": "empty font download"}
        ok, res = _write_font(fdir, ob.google_font_filename(name), data)
        return {"ok": True, "name": res} if ok else {"ok": False, "error": res}
    except Exception as exc:
        return {"ok": False, "error": f"google font download failed: {exc}"}


def machine_font_delete_data(name):
    """Remove a font family from the machine-wide library. Deleting a base file also
    removes its cut siblings (-Bold/-Italic/-BoldItalic) so a family is never left
    half-deleted (which would strip a slot's bold/italic faces). {ok, removed} or
    {ok:false, error}."""
    try:
        fdir = _machine_fonts_dir()
        path = _font_path(fdir, name)
        if not path:
            return {"ok": False, "error": "font not found"}
        cut = ob.font_cut(name)
        family = cut[0] if cut else ob.font_family(name)
        removed = []
        for fn in _list_fonts(fdir):
            fcut = ob.font_cut(fn)
            fbase = fcut[0] if fcut else ob.font_family(fn)
            if fbase != family:
                continue
            fp = _font_path(fdir, fn)
            if fp:
                os.remove(fp)
                removed.append(fn)
        return {"ok": True, "removed": removed}
    except Exception as exc:
        return {"ok": False, "error": f"could not delete font: {exc}"}


def restore_bundled_fonts_data(force=False):
    """Re-seed the machine font library from the bundled fonts.zip, re-adding any
    missing bundled font. force=True also overwrites same-named library files and
    the same-named copies in every profile's overlay/fonts/. Fonts outside the
    bundle are never touched. {ok, library:[names], profiles:{name:[names]}}."""
    zip_path = _bundled_fonts_zip()
    if not zip_path:
        return {"ok": False, "error": "this install has no bundled fonts.zip"}
    try:
        res = fb.extract_bundled(zip_path, _machine_fonts_dir(), overwrite=force,
                                 gated=False)
        profiles = {}
        if force:
            root = _env_base(IS_FROZEN, _real_executable(), HERE)
            for name in pcfg.list_profiles(root):
                fdir = os.path.join(pcfg.profiles_dir(root), name, "overlay", "fonts")
                replaced = fb.replace_bundled_copies(zip_path, fdir)
                if replaced:
                    profiles[name] = replaced
        return {"ok": True, "library": res["extracted"], "profiles": profiles}
    except Exception as exc:
        return {"ok": False, "error": f"could not restore bundled fonts: {exc}"}


# Keyless full Google-fonts family list (the metadata endpoint the fonts.google.com
# site itself uses, so no API key and no secret to manage). Powers the Settings
# free-text typeahead; cached by the caller and falling back to the curated list.
_GOOGLE_FONTS_METADATA_URL = "https://fonts.google.com/metadata/fonts"


def google_font_catalog_data(fetch=None):
    """All Google font family names for the typeahead, via the keyless metadata
    endpoint. Falls back to the curated catalog on any failure (so the datalist is
    never empty). {ok, families:[...], source:"google"|"curated"}. `fetch` injectable."""
    try:
        fetch = fetch or (lambda: _http_get(
            _GOOGLE_FONTS_METADATA_URL, headers={"User-Agent": _GOOGLE_FONT_UA}))
        raw = fetch()
        data = json.loads(raw.lstrip(")]}'\n ") if isinstance(raw, str) else raw)
        fams = sorted({f["family"] for f in data.get("familyMetadataList", [])
                       if isinstance(f, dict) and ob.is_google_font_name(f.get("family", ""))})
        if fams:
            return {"ok": True, "families": fams, "source": "google"}
    except Exception:  # network/parse failure -> the curated list still works
        pass
    return {"ok": True, "families": list(ob.GOOGLE_FONTS), "source": "curated"}


def backup_list_data():
    """{ok, active, items:[...]} for the Control Center Looks card."""
    try:
        import backup_admin as ba
        active = _active_profile_name()
        if not active:
            return {"ok": False, "error": "no active profile"}
        return {"ok": True, "active": active,
                "items": ba.list_backups(_backup_sources()["backups"])}
    except Exception as exc:
        return {"ok": False, "error": f"could not list backups: {exc}"}


def backup_create_data(label, force=False):
    """Create a named look backup. {ok, path} or {ok:false, error}."""
    try:
        import backup_admin as ba
        if not _active_profile_name():
            return {"ok": False, "error": "no active profile"}
        if not isinstance(label, str) or not label.strip():
            return {"ok": False, "error": "label required"}
        path = ba.create_backup(label, _backup_sources(),
                                profile=_active_profile_name(), force=bool(force))
        return {"ok": True, "path": path}
    except FileExistsError:
        return {"ok": False, "error": "a backup with that name exists (use force)"}
    except Exception as exc:
        return {"ok": False, "error": f"could not create backup: {exc}"}


def backup_restore_data(slug):
    """Restore a look backup by slug. {ok} or {ok:false, error}."""
    try:
        import backup_admin as ba
        src = _backup_sources()
        zip_path = os.path.join(src["backups"], f"{ba.sanitize_label(slug)}.zip")
        ba.restore_backup(zip_path, src)
        try:
            _refresh_obs_pages()
        except Exception:
            pass   # OBS refresh is best-effort; the restore already succeeded
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": f"restore failed: {exc} (live look unchanged)"}


def backup_delete_data(slug):
    """Delete a look backup by slug. {ok, removed} or {ok:false, error}."""
    try:
        import backup_admin as ba
        removed = ba.delete_backup(_backup_sources()["backups"], slug)
        return {"ok": True, "removed": removed}
    except Exception as exc:
        return {"ok": False, "error": f"could not delete backup: {exc}"}


def profile_export_data(name=None, include_assets=True, dest=None):
    """Build a portable profile bundle for `name` (default the active profile).
    {ok, path, slug} or {ok:false, error}. `dest` default is a temp .zip the UI
    streams then deletes; the CLI passes a directory or an --out path."""
    try:
        created_tmp = None
        import profile_io as pio
        slug = name or _active_profile_name()
        if not slug:
            return {"ok": False, "error": "no profile to export"}
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        profile_dir = os.path.join(root, "profiles", slug)
        rt = _profile_runtime(_runtime_base_dir(), slug)
        sources = {"profile_dir": profile_dir,
                   "graphics": os.path.join(rt, "graphics"),
                   "media": os.path.join(rt, "media"),
                   "brands": os.path.join(rt, "brands")}
        if dest is None:
            fd, dest = tempfile.mkstemp(prefix="profexport-", suffix=".zip")
            os.close(fd)
            created_tmp = dest
        path = pio.export_profile(slug, sources, bool(include_assets), dest)
        return {"ok": True, "path": path, "slug": pio.slugify(slug)}
    except Exception as exc:
        if created_tmp:
            try:
                os.unlink(created_tmp)
            except OSError:  # best-effort temp cleanup
                pass
        return {"ok": False, "error": f"could not export profile: {exc}"}


def profile_import_data(src_path, force=False):
    """Import a profile bundle file. {ok, name, display, includes_assets} or
    {ok:false, error}. Does NOT switch the active profile."""
    try:
        import profile_io as pio
        root = _env_base(IS_FROZEN, _real_executable(), HERE)
        roots = {"profiles_root": os.path.join(root, "profiles"),
                 "runtime_root": _runtime_base_dir()}
        info = pio.import_profile(src_path, roots, force=bool(force))
        return {"ok": True, **info}
    except FileExistsError:
        return {"ok": False,
                "error": "a profile with that name exists (use force to replace)"}
    except Exception as exc:
        return {"ok": False, "error": f"could not import profile: {exc}"}


def _streams_config_path():
    return os.path.join(_streams_static_dir(), "streams.json")


def _default_stream_feeds():
    """The built-in FEEDS from start-streams.py as editor entries, so the UI
    opens pre-seeded the first time (before any streams.json is saved)."""
    ss = _load_relay_module("scripts/start-streams.py")
    return [{"label": f"Feed {chr(65 + i)}", "channel": ch, "port": port}
            for i, (ch, port) in enumerate(ss.FEEDS)]


def streams_config_data(path=None, default=None):
    """static-stream feeds for the Control Center: the saved streams.json, or the
    built-in defaults when none exists yet. {"ok": True, "path", "entries":
    [{label, channel, port}]}, never raises. `path`/`default` are test seams."""
    try:
        p = path or _streams_config_path()
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                data = json.load(fh)
            entries = [{"label": str(e.get("label", "")),
                        "channel": str(e.get("channel", "")),
                        "port": str(e.get("port", ""))}
                       for e in data if isinstance(e, dict)]
        else:
            entries = (default or _default_stream_feeds)()
        return {"ok": True, "path": p, "entries": entries}
    except Exception as exc:
        return {"ok": False, "error": f"could not read streams config: {exc}"}


def _validate_streams_entries(entries):
    """(cleaned [{label,channel,port}], None) or (None, error). Rows with neither
    channel nor port are dropped; a present row needs a channel and a numeric,
    unique port (ports map 1:1 to OBS media sources)."""
    seen, out = set(), []
    for e in entries or []:
        label = str(e.get("label", "")).strip()
        channel = str(e.get("channel", "")).strip()
        port = str(e.get("port", "")).strip()
        if not channel and not port:
            continue
        if not channel:
            return None, "every feed needs a channel ID"
        if not port.isdigit():
            return None, f"port for {channel} must be a number"
        if port in seen:
            return None, f"duplicate port: {port}"
        seen.add(port)
        out.append({"label": label, "channel": channel, "port": port})
    return out, None


def streams_config_write_data(entries, path=None):
    """Validate and persist the static-stream feed list to streams.json (atomic
    tmp + os.replace). Writes ONLY the server-resolved path. {"ok": True, "path"}
    or {"ok": False, "error"}; never raises."""
    try:
        cleaned, err = _validate_streams_entries(entries)
        if err:
            return {"ok": False, "error": err}
        p = path or _streams_config_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cleaned, fh, indent=2)
        os.replace(tmp, p)
        return {"ok": True, "path": p}
    except Exception as exc:
        return {"ok": False, "error": f"could not write streams config: {exc}"}


def tools_status_data(which=None, version=None):
    """Per-tool install presence (+ version when present). On-demand: the
    version probe shells out once per tool. Returns {"ok": True, "tools":[...]}
    or {"ok": False, "error": ...}; never raises."""
    try:
        import install_tools as it
        pf = _event_modules()[1]
        which = which or shutil.which
        version = version or pf.tool_version
        tools = []
        for name in it.TOOLS:
            present = bool(which(name))
            tools.append({"name": name, "installed": present,
                          "version": version(name) if present else None})
        # speedtest is a first-class tool in the overview, but resolved via its own
        # finder (PATH or the managed bin dir) and never gates readiness.
        import speedtest as st
        st_bin = st.find_binary(_runtime_base_dir(), which)
        # Probe the resolved binary BY PATH (tool_version's which() accepts an
        # absolute path), so a managed-dir install, which is not on PATH, still
        # reports its version, like the PATH-installed tools above.
        tools.append({"name": "speedtest", "installed": bool(st_bin),
                      "version": version(st_bin) if st_bin else None})
        return {"ok": True, "tools": tools}
    except Exception as exc:
        return {"ok": False, "error": f"tool check failed: {exc}"}


def _companion_version_cache_path():
    """Machine-wide cache of the last-seen Companion version (companion-version.json
    next to the cookie jar). Companion has no local version file on Linux/host
    setups, so the running server is the only source. Caching it lets the
    Control Center still show the last-known version while Companion is stopped."""
    return os.path.join(_runtime_base_dir(), "companion-version.json")


def _read_companion_version_cache(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh).get("version") or None
    except (OSError, ValueError):
        return None   # absent/corrupt cache -> simply unknown


def _write_companion_version_cache(path, version):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"version": version}, fh)
    except OSError:
        return   # cache is best-effort; never break the apps route over it


def apps_status_data(present=None, version=None):
    """Per-app install presence (+ version when present and probeable). The
    presence probe is instant (filesystem/PATH); the version probe is best-effort
    per OS (macOS Info.plist; Windows exe metadata/Squirrel folder; Linux
    dpkg-query/build_info + `tailscale version`; Companion also via its running
    web server) and may shell out / make one localhost request on Windows/Linux.
    Fine for this on-demand route, not the status poll. The Companion version is
    cached so it still shows while Companion is stopped. Returns {"ok": True,
    "apps":[...]} or {"ok": False, "error": ...}; never raises."""
    try:
        import install_apps as ia
        present = present or (lambda app: ia.app_present(app, sys.platform))
        base_version = version or (lambda app: ia.app_version(app, sys.platform))

        def resolve_version(app):
            v = base_version(app)
            if app != "companion":
                return v
            cache = _companion_version_cache_path()
            if v:
                _write_companion_version_cache(cache, v)
                return v
            return _read_companion_version_cache(cache)

        apps = []
        for a in ia.APPS:
            installed = bool(present(a))
            apps.append({"name": a, "installed": installed,
                         "version": resolve_version(a) if installed else None})
        return {"ok": True, "apps": apps}
    except Exception as exc:
        return {"ok": False, "error": f"app check failed: {exc}"}


def preflight_data(gather=None, refresh_env=None):
    """Full preflight checklist as structured sections (on-demand: runs hardware
    probes, per-tool version calls, and a Google-Sheet fetch when configured.
    Can take several seconds). Returns {"ok": True, "sections":[{"title","results":
    [{"level","name","detail"}]}]} or {"ok": False, "error": ...}; never raises.

    Re-injects the active profile's league env first: the Control Center process
    holds os.environ for its whole lifetime, but the active profile can change
    underneath it (a `racecast profile import`/`use` from the CLI, or the in-UI
    import/switch). Without this refresh the sheet probe reads the RACECAST_SHEET_ID
    captured at UI startup, empty on a fresh install whose profile was imported
    afterwards, and warns "not set" though SHEET_ID is configured."""
    try:
        (refresh_env or _apply_active_profile_env)()
        pf = _event_modules()[1]
        run = gather or (lambda: pf.gather(resource_path("scripts/preflight.py"),
                                           _runtime_base_dir()))
        sections = [{"title": title,
                     "results": [{"level": r.level, "name": r.name,
                                  "detail": r.detail} for r in results]}
                    for title, results in run()]
        return {"ok": True, "sections": sections}
    except Exception as exc:
        return {"ok": False, "error": f"preflight failed: {exc}"}


def speedtest_data(base_dir=None):
    """Latest + recent speed-test history for the Control Center Preflight view.
    Read-only (the *run* goes through the `speedtest` op/job). Never raises."""
    try:
        import speedtest as st  # noqa: PLC0415  lazy to mirror preflight_data pattern
        base = base_dir or _runtime_base_dir()
        # Ship the thresholds so the UI badge never drifts from the documented
        # constants (single source: speedtest.py mirrors the wiki table).
        thresholds = {"min_down": st.MIN_DOWN_MBPS, "min_up": st.MIN_UP_MBPS,
                      "rec_down": st.REC_DOWN_MBPS, "rec_up": st.REC_UP_MBPS}
        return {"ok": True, "latest": st.load_latest(base),
                "history": st.load_history(base), "thresholds": thresholds}
    except Exception as exc:  # never let a failed speedtest read surface to the UI as a crash
        return {"ok": False, "error": f"speedtest read failed: {exc}"}


# Bundled operator docs the Control Center's Help page can open (allowlist:
# only these keys map to a file, so the HTTP layer can serve nothing else).
# The role cheat sheet + the visual onboarding decks live on GitHub Pages (one
# central place) and are reached via `decks_url`, not served locally.
DOCS_FILES = {
    "setup-guide":  "docs/Broadcast_Setup_Guide.md",
    "setup-readme": "docs/README_SETUP.md",
}
_DOC_TITLES = {
    "setup-guide":  ("Setup guide", "Full broadcast-PC install & configuration walkthrough."),
    "setup-readme": ("Setup README", "Quick setup notes and command reference."),
}


def _wiki_repo():
    try:
        import update
        return update.REPO
    except Exception:
        return "jegr78/gt-racing-broadcast"


def _pages_url():
    """The GitHub Pages root for the visual onboarding decks (incl. the role cheat
    sheet): `https://<owner>.github.io/<repo>/`. The decks are the central, always-
    current entry point the Control Center links to instead of serving the cheat
    sheet locally."""
    owner, _, name = _wiki_repo().partition("/")
    return f"https://{owner}.github.io/{name}/"


def _resolve_doc(rel, resolve):
    """Path of a bundled doc, or None. Checks src/docs/<f> (repo + binary, where
    docs keep their docs/ prefix) AND the bare basename (the distributed package:
    build.py copies the doc files to the package root)."""
    for cand in (rel, os.path.basename(rel)):
        try:
            p = resolve(cand)
            if os.path.isfile(p):
                return p
        except Exception:
            pass                # this candidate didn't resolve; try the next
    return None


def docs_data(resolve=None):
    """Help/Docs resources for the Control Center: the bundled local docs that
    are actually present (served via /api/docs/file/<key>) plus the canonical
    GitHub wiki URLs for the rendered guides. Never raises. `resolve` is a test
    seam."""
    resolve = resolve or resource_path
    repo = _wiki_repo()
    wiki = f"https://github.com/{repo}/wiki"
    local = []
    for key, rel in DOCS_FILES.items():
        if _resolve_doc(rel, resolve):
            title, desc = _DOC_TITLES[key]
            local.append({"key": key, "title": title, "desc": desc,
                          "kind": "html" if rel.endswith(".html") else "markdown"})
    # The onboarding decks (incl. the cheat sheet) ship bundled under
    # src/docs/slides, so the Control Center can open them OFFLINE in addition to
    # the always-current GitHub Pages copy.
    decks_local = "/docs/slides/" if docs_slides_serve("index.html", resolve) else None
    return {"ok": True, "wiki_url": wiki,
            "decks_url": _pages_url(),
            "decks_local_url": decks_local,
            "setup_url": f"{wiki}/Set-up-the-broadcast-PC",
            "director_url": f"{wiki}/Director-Setup",
            "event_url": f"{wiki}/Run-an-event",
            "issues_url": f"https://github.com/{repo}/issues",
            "local": local}


def docs_file_path(key, resolve=None):
    """Absolute path of an allowlisted bundled doc, or None for an unknown key
    or a missing file. The HTTP layer serves only what this returns."""
    rel = DOCS_FILES.get(key)
    if not rel:
        return None
    return _resolve_doc(rel, resolve or resource_path)


_SLIDES_CTYPES = {
    ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
    ".ico": "image/x-icon", ".json": "application/json; charset=utf-8",
    ".map": "application/json; charset=utf-8",
    ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf",
    ".txt": "text/plain; charset=utf-8",
}


def docs_slides_serve(relpath, resolve=None):
    """(path, content_type) for a file in the bundled onboarding-decks tree
    (`src/docs/slides`, the offline copy of the GitHub Pages hub, incl. the role
    cheat sheet). An empty/`/` path serves `index.html`. Returns None for a missing
    file or any path that escapes the slides dir (traversal guard). Never raises.
    `resolve` is a test seam."""
    resolve = resolve or resource_path
    try:
        base = os.path.realpath(resolve("docs/slides"))
        rel = (relpath or "").strip("/") or "index.html"
        target = os.path.realpath(os.path.join(base, rel))
        if target != base and not target.startswith(base + os.sep):
            return None
        if not os.path.isfile(target):
            return None
        ext = os.path.splitext(target)[1].lower()
        return target, _SLIDES_CTYPES.get(ext, "application/octet-stream")
    except Exception:
        return None


def docs_content(key, resolve=None):
    """(content_type, body_bytes) for an allowlisted Help doc, or None. HTML docs
    are served as-is; Markdown docs are rendered to a styled, self-contained HTML
    page (mdrender) so they read properly in a browser tab instead of as raw
    text. Never raises. Returns None on any failure."""
    path = docs_file_path(key, resolve)
    if not path:
        return None
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        if path.lower().endswith((".html", ".htm")):
            return ("text/html; charset=utf-8", raw)
        import mdrender
        title = _DOC_TITLES.get(key, (key, ""))[0]
        doc = mdrender.page(title, mdrender.render(raw.decode("utf-8", "replace")))
        return ("text/html; charset=utf-8", doc.encode("utf-8"))
    except Exception:
        return None


def _read_env_file():
    try:
        with open(_env_file(), encoding="utf-8") as fh:
            return parse_env_text(fh.read())
    except OSError:
        return {}

def _init_pause(message):
    ins.gate_pause(message, sys.stdin.isatty())

def _active_sheet_id(root, base, active):
    """The active profile's SHEET_ID, or '' if no profile / unresolvable."""
    if not active:
        return ""
    try:
        return pcfg.resolve_config(root, override=active,
                                   runtime_root=base).sheet_id
    except pcfg.ProfileError:
        return ""


def _active_obs_collection():
    """The active profile's OBS scene-collection name, or the obs_ws default
    constant when no profile resolves. Tolerant: any resolution failure -> the
    constant, so the check/switch still work on a profile-less machine."""
    import obs_ws
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    active = _active_profile_name()
    if active:
        try:
            return pcfg.resolve_config(root, override=active,
                                       runtime_root=_runtime_base_dir()).obs_collection
        except pcfg.ProfileError:  # unresolvable profile -> use the default name
            pass
    return obs_ws.EXPECTED_SCENE_COLLECTION


def _active_profile_env_path():
    """profiles/<active>/profile.env for the active profile. Falls back to the
    machine .env when no profile is active -- used by the setup freshness probe;
    in practice the profile step gates before setup, so the fallback is only hit
    on a direct `racecast setup` without a profile (intentional, do not 'fix')."""
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    active = _active_profile_name()
    if not active:
        return _env_file()
    return os.path.join(pcfg.profiles_dir(root), active, pcfg.PROFILE_ENV_NAME)


def _init_profile_done():
    """Wizard done-probe for the profile step."""
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    base = _runtime_base_dir()
    active = _active_profile_name()
    return ins.profile_done(active, _active_sheet_id(root, base, active))


def _init_profile_run():
    """Ensure a league profile is active with its SHEET_ID filled. Creates one
    from the example template (prompting for a name) when none exists, pauses
    until SHEET_ID is set, then re-injects the profile's config for the steps
    that follow (graphics/media/setup)."""
    root = _env_base(IS_FROZEN, _real_executable(), HERE)
    base = _runtime_base_dir()
    if not pcfg.list_profiles(root):
        while True:
            name = ins.prompt_value(
                "Name your league profile (e.g. Demo League)", sys.stdin.isatty())
            slug = pa.slugify(name)
            if pa.valid_profile_name(slug) and slug != "example":
                break
            print(f"  '{name}' has no usable profile name (needs at least one "
                  "letter or digit; not 'example')")
        try:
            target = pa.create_profile(root, name)
        except ValueError as e:
            sys.exit(f"racecast: {e}")
        slug = os.path.basename(target)
        try:
            pa.set_active_profile(root, base, slug)
        except ValueError as e:
            sys.exit(f"racecast: profile created at profiles/{slug}/ but could not "
                     f"set it active ({e}). Run: racecast profile use {slug}")
        print(f"  created profile '{slug}' (profiles/{slug}/profile.env)")
    while True:
        active = _active_profile_name()
        if active is None:
            _init_pause("Select a league profile: run `racecast profile use <name>`")
            continue
        if _active_sheet_id(root, base, active):
            break
        path = os.path.join(pcfg.profiles_dir(root), active, pcfg.PROFILE_ENV_NAME)
        _init_pause(f"Fill in SHEET_ID in {path} (SHEET_PUSH_URL is optional)")
    _apply_active_profile_env()
    return 0


def _init_env_run():
    """Machine .env: create it from the template if missing (optional machine
    vars + the default profile). No gate -- league config lives in the profile."""
    path = _env_file()
    example = os.path.join(os.path.dirname(path), ".env.example")
    if not os.path.exists(path) and os.path.exists(example):
        shutil.copyfile(example, path)
        print(f"  created {path} from .env.example")
    for key, val in _read_env_file().items():
        os.environ.setdefault(key, val)
    return 0

def _init_cookies_run(browser):
    """Gate (YouTube login) + the cookies one-shot. The gate only fires when
    the cookies are actually missing/stale. Under --force a fresh cookie jar
    skips the pause but still re-exports."""
    if simulation.active():
        return _oneshot_code("cookies", [browser])
    _pf = _event_modules()[1]
    res = _pf.cookies_status(_cookies_path())
    if ins.cookies_done(res.level, res.detail) is None:
        _init_pause(f"Log in to YouTube in {browser}. The cookie export "
                    "needs that browser session")
    return _oneshot_code("cookies", [browser])

def _init_assets_done(kind):
    """Done-probe for the graphics/media steps. Any probe failure counts as
    not-done: the step runs and its own error message is the actionable one."""
    try:
        ev = _event_modules()[0]
        g_dir, m_dir, missing_g, missing_m = _asset_state(ev)
    except Exception:
        return None
    if kind == "graphics":
        return ins.assets_done(missing_g, ev.local_count(g_dir))
    return ins.assets_done(missing_m, ev.local_count(m_dir))

def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None

def _init_import_json():
    return os.path.join(_runtime_dir(), _setup_import_name())

def _init_companion_cfg():
    return os.path.join(_runtime_dir(), "racecast-buttons.companionconfig")

def _init_export_run():
    export_companion([])
    return 0

def _init_steps(opts):
    """The full step list: `build_plan()` (honoring --skip-installs) selects
    and orders the subset that runs."""
    pf = _event_modules()[1]
    import install_apps
    cookies_path = _cookies_path()
    def cookies_skip():
        res = pf.cookies_status(cookies_path)
        return ins.cookies_done(res.level, res.detail)
    by_key = {
        "profile": {"done": _init_profile_done,
                    "run": _init_profile_run},
        "env": {"done": lambda: ".env present"
                if os.path.exists(_env_file()) else None,
                "run": _init_env_run},
        "install-tools": {"done": lambda: ins.tools_done(shutil.which,
                                                         pf.REQUIRED_TOOLS),
                          "run": lambda: _oneshot_code("install-tools", ["--yes"])},
        "install-apps": {"done": lambda: ins.apps_done(
                             lambda a: install_apps.app_present(a, sys.platform),
                             install_apps.APPS),
                         "run": lambda: _oneshot_code("install-apps", ["--yes"])},
        "cookies": {"done": cookies_skip,
                    "run": lambda: _init_cookies_run(opts["browser"])},
        "graphics": {"done": lambda: _init_assets_done("graphics"),
                     "run": lambda: _oneshot_code("graphics", [])},
        "media": {"done": lambda: _init_assets_done("media"),
                  "run": lambda: _oneshot_code("media", [])},
        # The import JSON must be newer than .env (its values are baked in). The
        # bundled OBS template is a dependency ONLY in dev (a real, stable file):
        # in the frozen binary it lives in _MEIPASS, re-extracted with a fresh
        # mtime on every launch, which would make `setup` look stale after every
        # start. So frozen compares against .env alone.
        "setup": {"done": lambda: ins.setup_done(
                      _mtime(_init_import_json()),
                      [_mtime(_active_profile_env_path())] if IS_FROZEN else
                      [_mtime(resource_path("obs/GT_Racing_Endurance.json")),
                       _mtime(_active_profile_env_path())]),
                  "run": lambda: _oneshot_code("setup",
                                               ["--out", _init_import_json()])},
        "export-companion": {"done": lambda: ins.export_done(
                                 os.path.exists(_init_companion_cfg())),
                             "run": _init_export_run},
        "preflight": {"done": lambda: None,   # always runs; it IS the verification
                      "run": lambda: _oneshot_code("preflight", [])},
    }
    return [{"key": k, "label": ins.STEP_LABELS[k], **by_key[k]}
            for k in ins.build_plan(opts["skip_installs"])]


def init_plan_data(steps, kinds, browser="firefox", next_steps=None):
    """Wizard plan for the Control Center: each step's current done/skip state
    plus how the UI runs it (kind/op/instruction from ins.STEP_KINDS). Pure +
    never-raise: a broken done-probe reads as 'not done' (the step then runs
    and surfaces its own error), never a 500. `steps` is the _init_steps()-shaped
    list; `next_steps` is the closing manual checklist."""
    out = []
    for st in steps:
        meta = kinds.get(st["key"], {"kind": "action", "op": None})
        try:
            reason = st["done"]()
        except Exception:
            reason = None
        instr = meta.get("instruction")
        if instr:
            instr = instr.replace("{browser}", browser)
        out.append({"key": st["key"], "label": st["label"],
                    "kind": meta["kind"], "op": meta.get("op"),
                    "done": reason is not None, "skip_reason": reason,
                    "instruction": instr})
    return {"ok": True, "steps": out, "next_steps": list(next_steps or [])}


def init_step_action_data(key):
    """Run one non-job wizard step in-process and report its new state.
    Handled here: 'profile' gate (re-probes the active profile's SHEET_ID),
    'env' action (creates .env from template if missing), and
    'export-companion' action. Job steps run through /api/op/<op>.
    Never raises -- returns {ok: False, error} instead."""
    try:
        if key == "profile":
            reason = _init_profile_done()
            return {"ok": True, "key": key, "done": reason is not None,
                    "skip_reason": reason}
        if key == "env":
            path = _env_file()
            example = os.path.join(os.path.dirname(path), ".env.example")
            if not os.path.exists(path) and os.path.exists(example):
                shutil.copyfile(example, path)
            reason = ".env present" if os.path.exists(path) else None
            return {"ok": True, "key": key, "done": reason is not None,
                    "skip_reason": reason}
        if key == "export-companion":
            _init_export_run()
            reason = ins.export_done(os.path.exists(_init_companion_cfg()))
            return {"ok": True, "key": key, "done": reason is not None,
                    "skip_reason": reason}
        return {"ok": False, "error": f"step '{key}' is not a UI action step"}
    except Exception as exc:
        return {"ok": False, "error": f"init step '{key}' failed: {exc}"}


def _init_plan(browser="firefox"):
    """ctx['init_plan'] wrapper: the wizard's view of the init steps. Preflight is
    dropped, the Control Center has a dedicated Preflight page, and as the one
    step with no persistent done-state it only ever read as 'pending' here, and
    surfaced as a closing reminder instead. (The `racecast init` CLI still runs it.)"""
    opts = {"browser": browser or "firefox", "skip_installs": False, "force": False}
    steps = [s for s in _init_steps(opts) if s["key"] != "preflight"]
    nxt = ins.manual_next_steps(_init_import_json(), _init_companion_cfg())
    nxt.append("Open the Preflight page (left menu) to verify hardware, tools, "
               "and ports before going live.")
    return init_plan_data(steps, ins.STEP_KINDS,
                          browser=opts["browser"], next_steps=nxt)


def _ui_modules():
    """src/ui modules: path-inserted like scripts/ (kept out of the module-level
    insert: only `racecast ui` needs them)."""
    ui_dir = resource_path("ui")
    if ui_dir not in sys.path:
        sys.path.insert(0, ui_dir)
    import ui_jobs, ui_ops, ui_server
    return ui_server, ui_jobs, ui_ops


def _rc_job_executable(frozen=IS_FROZEN, executable=None, win=None):
    """Path to the `racecast` binary that runs Control Center jobs. When the
    server is launched by racecast-ui (a sibling binary), jobs must still invoke
    `racecast`, not racecast-ui. Frozen: the sibling racecast/racecast.exe next
    to the running executable. Dev: the interpreter itself (paired with
    racecast.py by job_argv)."""
    executable = _real_executable() if executable is None else executable
    win = (os.name == "nt") if win is None else win
    if frozen:
        # Join with the TARGET platform's separator (driven by `win`), not the
        # host's: os.path.join emits '\' on a Windows runner and would corrupt
        # the POSIX sibling path on a non-Windows target (and the unit tests).
        sep = "\\" if win else "/"
        return _app_home(executable) + sep + ("racecast.exe" if win else "racecast")
    return executable


def ui_cmd(rest):
    """Run the Control Center web server in the foreground (Ctrl+C stops it).
    Spec: docs/superpowers/specs/2026-06-07-control-center-design.md."""
    return run_ui(rest, fail=sys.exit, open_browser="--no-browser" not in rest)



def run_ui(rest, fail=sys.exit, open_browser=True, destination="/"):
    """Shared Control Center server core for both entrypoints. `fail(msg)` is
    called on a fatal startup error (port taken / bind failure): the CLI passes
    sys.exit; racecast_ui passes a native-dialog variant. Returns None when the
    server has stopped."""
    srv, jobs_mod, ops_mod = _ui_modules()
    for key, val in _read_env_file().items():
        os.environ.setdefault(key, val)        # RACECAST_UI_PORT from .env (env wins)
    port = srv.ui_port(os.environ)
    instance = srv.probe_instance("127.0.0.1", port)
    if instance == "ours":
        if destination.startswith("/telemetry"):
            try:
                supported = "telemetry-workspace" in http_util.get_json(_http_url("127.0.0.1", port, "/api/ping"), timeout=2).get("features", [])
            except Exception:
                supported = False
            if not supported:
                return fail("racecast: restart the running UI service to load the Telemetry workspace. Closing its browser window does not restart it.")
        print(f"Control Center already running on port {port}. Opening the browser.")
        if open_browser:
            _open_url(_http_url("127.0.0.1", port, destination))
        return None
    if instance == "foreign":
        return fail(f"racecast: port {port} is in use by another application. Set "
                    "RACECAST_UI_PORT in .env to a free port and retry.")

    # The GitHub release check is one network round-trip, so cache a good result
    # for an hour so the Home dashboard can call it freely (and so we never spam
    # the unauthenticated API into a rate limit). Failures aren't cached.
    _upd = {"at": 0.0, "data": None}

    def update_check_cached(force=False):
        now = time.time()
        if not force and _upd["data"] is not None and now - _upd["at"] <= 3600:
            return _upd["data"]
        fresh = update_check_data()
        if fresh.get("ok"):
            _upd["data"], _upd["at"] = fresh, now
            return fresh
        return _upd["data"] or fresh       # keep the last good result on a failed refresh

    _prev = {"at": 0.0, "data": None}

    def preview_list_cached(force=False):
        now = time.time()
        if not force and _prev["data"] is not None and now - _prev["at"] <= 600:
            return _prev["data"]
        fresh = preview_list_data()
        if fresh.get("ok"):
            _prev["data"], _prev["at"] = fresh, now
            return fresh
        return _prev["data"] or fresh

    # The Google-fonts catalog is a ~2.6 MB fetch -> cache the name list for a day.
    _fontcat = {"at": 0.0, "data": None}

    def font_catalog_cached():
        now = time.time()
        if _fontcat["data"] is not None and now - _fontcat["at"] <= 86400:
            return _fontcat["data"]
        fresh = google_font_catalog_data()
        if fresh.get("source") == "google":
            _fontcat["data"], _fontcat["at"] = fresh, now
        return _fontcat["data"] or fresh

    # Control Center action output -> a timestamped, rotating machine-wide app.log
    # (same logsetup machinery as the relay). to_stdout=False: file only, never
    # double-write to the UI's own console. Prune on start, like the daemons.
    import logsetup
    _app_logger = logsetup.configure_logging("racecast.app", _ui_app_log_path(),
                                             to_stdout=False)
    logsetup.prune_old_logs(_ui_app_log_dir())

    ctx = {
        "version": version(),
        "page_path": resource_path("ui/control-center.html"),
        "favicon_path": resource_path("assets/app-icon.svg"),
        "status": ui_status_payload,
        "relay_live": relay_live_data,
        "event_title_read": event_title_read_data,
        "event_title_write": event_title_write_data,
        "event_track_read": event_track_read_data,
        "event_invite": event_invite_data,
        "event_timing": event_timing_data,
        "event_desk": event_desk_data,
        "event_race_read": event_race_read_data,
        "event_race_write": event_race_write_data,
        "event_track_write": event_track_write_data,
        "tailscale_peers": _tailscale_peers,
        "obs_collection": obs_collection_data,
        "obs_stream_target": obs_stream_target_data,
        "update_check": update_check_cached,
        "previews": preview_list_cached,
        "streams_read": streams_config_data,
        "streams_write": streams_config_write_data,
        "docs": docs_data,
        "docs_content": docs_content,
        "docs_slides_serve": docs_slides_serve,
        "init_plan": _init_plan,
        "init_step": init_step_action_data,
        "ops": ops_mod.OPS,
        "build_argv": ops_mod.build_argv,
        "profile_ops": ops_mod.PROFILE_OPS,
        "active_profile": _active_profile_name,
        "assets": assets_status_data,
        "producer_schedule": producer_schedule_data,
        "simulcast_status": simulcast_status_data,
        "asset_files": assets_files_data,
        "asset_roots": asset_roots_data,
        "tools": tools_status_data,
        "apps": apps_status_data,
        "preflight": preflight_data,
        "speedtest": speedtest_data,
        "env_read": env_entries_data,
        "env_write": env_write_data,
        "devices_enumerate": devices_enumerate_data,
        "devices_write": devices_write_data,
        "ps_discover": ps_discover_data,
        "ps_write": ps_ip_write_data,
        "gt7_forward_write": gt7_forward_write_data,
        "feed_arm_write": feed_arm_write_data,
        "profiles": profiles_data,
        "profile_logo": profile_logo,
        "profile_use": profile_use_data,
        "profile_new": profile_new_data,
        "profile_env_read": profile_env_entries_data,
        "profile_env_write": profile_env_write_data,
        "crew_read": crew_entries_data,
        "crew_write": crew_write_data,
        "crew_delete": crew_delete_data,
        "engineer_read": lambda data:engineer_request_data(False,data),
        "engineer_write": lambda data:engineer_request_data(True,data),
        "console_status": console_status_data,
        "console_funnel": console_funnel_data,
        "console_set_funnel_auto": console_set_funnel_auto_data,
        "console_revoke": console_revoke_data,
        "console_post_link": console_post_link_data,
        "overlay_read": overlay_read_data,
        "overlay_write": overlay_write_data,
        "audience_read": audience_read_data,
        "driver_radio": driver_radio_data,
        "race_setups": race_setups_data,
        "audience_youtube": audience_youtube_data,
        "audience_twitch": audience_twitch_data,
        "audience_write": audience_write_data,
        "overlay_slots": overlay_slots_data,
        "overlay_layout_read": overlay_layout_read_data,
        "overlay_layout_write": overlay_layout_write_data,
        "overlay_fonts": overlay_fonts_list_data,
        "overlay_font_upload": overlay_font_upload_data,
        "overlay_bg": overlay_bg_path,
        "overlay_apply": overlay_apply_data,
        "overlay_font_serve": overlay_font_serve,
        "overlay_asset_serve": overlay_asset_serve,
        "machine_fonts": machine_fonts_list_data,
        "font_catalog": font_catalog_cached,
        "machine_font_download": machine_font_download_data,
        "machine_font_delete": machine_font_delete_data,
        "fonts_restore": restore_bundled_fonts_data,
        "gt7_data_status": gt7_data_status_data,
        "timing_host_status": timing_host_status_data,
        "league_event": league_event_data,
        "race_review_list": race_review_list_data,
        "race_review_file": race_review_file,
        "race_review_folder": race_review_folder_data,
        "league_event_load": league_event_load_data,
        "league_events": league_events_data,
        "league_timing_set": league_timing_data,
        "driver_telemetry": driver_telemetry_data,
        "flag_signals": flag_signals_data,
        "twitch_title": twitch_title_data,
        "league_result_send": league_result_send_data,
        "league_result_refresh": league_result_refresh_data,
        "backup_list": backup_list_data,
        "backup_create": backup_create_data,
        "backup_restore": backup_restore_data,
        "backup_delete": backup_delete_data,
        "profile_export": profile_export_data,
        "profile_import": profile_import_data,
        "report_read": report_read_data,
        "report_send": report_send_data,
        "report_latest": report_latest_data,
        "ai_request": ai_request_data,
        "telemetry_recordings": telemetry_recordings_data,
        "telemetry_profile_scope": telemetry_profile_scope,
        "telemetry_default_profile": _active_profile_name,
        "shutdown_state": lambda: {"ai_busy": bool(_ai_controller().status().get("busy"))},
        "telemetry_laps": telemetry_laps_data,
        "telemetry_lap": telemetry_lap_data,
        "telemetry_channels": telemetry_channels_data,
        'telemetry_definition_read': telemetry_track_definition_read_data,
        'telemetry_definition_layouts': telemetry_definition_layouts_data,
        'telemetry_definition_write': telemetry_track_definition_write_data,
        "telemetry_shifts": telemetry_shifts_data,
        "telemetry_shift_references": telemetry_shift_references_data,
        "telemetry_tracks": telemetry_tracks_data,
        "telemetry_learn": telemetry_learn_data,
        "telemetry_delete": telemetry_delete_data,
        "telemetry_context_read": telemetry_context_read_data,
        "telemetry_context_write": telemetry_context_write_data,
        "jobs": jobs_mod.JobManager(
            lambda op_args: ops_mod.job_argv(op_args, IS_FROZEN,
                                             _rc_job_executable(),
                                             os.path.join(HERE, "racecast.py")),
            env=_frozen_child_env, logger=_app_logger),
        "log_sources": _log_sources(),
        "resources": resources_data,
    }
    # Load the AI modules the quit check needs now: after an in-place update the
    # frozen build reads lazy imports from the swapped exe and they fail.
    import ai_control   # noqa: F401
    import ai_reports   # noqa: F401
    global _resource_monitor
    _resource_monitor = resources.ResourceMonitor(interval=2.0)
    _resource_monitor.start()
    try:
        httpd = srv.serve(ctx, "127.0.0.1", port)
    except OSError as exc:
        return fail(f"racecast: could not bind port {port} ({exc}). Set RACECAST_UI_PORT "
                    "in .env to a free port and retry.")
    url = _http_url("127.0.0.1", port, destination)
    print(f"Local UI service: {url}  (Ctrl+C or Stop UI service stops both interfaces)")
    if open_browser:
        _open_url(url)
    import ai_jobs
    ai_jobs.interrupt_on_termination()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass                    # Ctrl+C is the intended way to stop the server
    finally:
        try:
            import ai_jobs
            ai_jobs.shutdown_background()
        finally:
            httpd.server_close()
    print("Control Center stopped: relay/companion/streams keep running.")
    return None


def init_cmd(rest):
    """Guided first-time setup: every automatable step in dependency order,
    pausing only at the manual gates. Spec:
    docs/superpowers/specs/2026-06-06-racecast-init-design.md."""
    try:
        opts = ins.parse_init_args(rest)
    except ValueError as e:
        sys.exit(f"racecast: {e}")
    code, finished = ins.run_wizard(_init_steps(opts), opts["force"], print)
    if finished:   # incl. a preflight FAIL; the machine is set up either way
        print("\nManual next steps:")
        for i, line in enumerate(ins.manual_next_steps(
                _init_import_json(), _init_companion_cfg()), 1):
            print(f"  {i}. {line}")
    raise SystemExit(code)


SIMULATION_EXEMPT = ("profile", "help", "-h", "--help", "--version", "-V")


def _apply_simulation_flag(argv, environ=None):
    """Consume a global `--simulation` and turn the mode on for this process and its
    children; the machine .env may set RACECAST_SIMULATION and RACECAST_SIM_* too.
    In the mode, a `--force` before the command is the profile override. Returns
    (argv, force)."""
    environ = os.environ if environ is None else environ
    machine = pcfg.load_machine_env(_env_base(IS_FROZEN, _real_executable(), HERE))
    for key, value in machine.items():
        if key == simulation.FLAG or key.startswith("RACECAST_SIM_") and key != simulation.FORCE:
            environ.setdefault(key, value)
    out = [a for a in argv if a != "--simulation"]
    if len(out) != len(argv):
        environ[simulation.FLAG] = "1"
    force = False
    if simulation.active(environ):
        head = 0
        while head < len(out) and out[head].startswith("-"):
            head += 1
        force = "--force" in out[:head]
        out = [a for a in out[:head] if a != "--force"] + out[head:]
    return out, force


def _simulation_profile_values(name):
    try:
        return pcfg.parse_profile(_env_base(IS_FROZEN, _real_executable(), HERE), name)
    except (OSError, pcfg.ProfileError):
        return {}


def _simulation_force_dir():
    return os.path.join(_runtime_base_dir(), "simulation-force")


def _force_holder(pid):
    return {"pid": pid, "started": simulation.process_started(pid)}


def _holder_alive(holder):
    """The holder's process still runs, and is the same process where the OS can tell."""
    if not isinstance(holder, dict) or not sv.pid_alive(holder.get("pid")):
        return False
    started = holder.get("started")
    return started is None or simulation.process_started(holder["pid"]) in (None, started)


FORCE_LOCK_WAIT_S = 2.0      # how long a force-record update waits for the lock
FORCE_LOCK_STALE_S = 10.0    # a lock older than this was left by a crashed process
FORCE_IO_RETRIES = 10        # Windows refuses a replace while another process reads


@contextmanager
def _force_lock(force_dir):
    """Serialize force-record updates across processes with an O_EXCL lock file."""
    os.makedirs(force_dir, exist_ok=True)
    lock = os.path.join(force_dir, ".lock")
    deadline = time.monotonic() + FORCE_LOCK_WAIT_S
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - os.path.getmtime(lock) > FORCE_LOCK_STALE_S:
                    os.remove(lock)
                    continue
            if time.monotonic() >= deadline:
                raise OSError(f"force record lock {lock} is held") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.remove(lock)


def _retry_io(fn, *args):
    for _ in range(FORCE_IO_RETRIES - 1):
        try:
            return fn(*args)
        except FileNotFoundError:
            raise
        except PermissionError:
            time.sleep(0.05)
    return fn(*args)


def _load_force_record(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _read_force_record(path):
    """The record, or None when it is missing or malformed. Other OSErrors raise."""
    try:
        record = _retry_io(_load_force_record, path)
    except (FileNotFoundError, ValueError):
        return None
    ok = isinstance(record, dict) and isinstance(record.get("holders"), list)
    return record if ok else None


def _write_force_record(path, record):
    """Keep only live holders; a record without one is removed. Call under the lock."""
    record["holders"] = [h for h in record["holders"] if _holder_alive(h)]
    if not record["holders"]:
        with contextlib.suppress(OSError):
            os.remove(path)
        return None
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(record, fh)
    _retry_io(os.replace, tmp, path)
    return record


def _prune_simulation_force(force_dir):
    if not os.path.isdir(force_dir):
        return
    with _force_lock(force_dir):
        for path in glob.glob(os.path.join(force_dir, "*.json")):
            record = _read_force_record(path)
            if record is None:
                with contextlib.suppress(OSError):
                    os.remove(path)
            else:
                _write_force_record(path, record)


def _release_simulation_force(path, pid):
    """Drop `pid` as a holder of the pass in `path` (the forcing run's normal exit)."""
    with contextlib.suppress(OSError), _force_lock(os.path.dirname(path)):
        record = _read_force_record(path)
        if record is not None:
            record["holders"] = [h for h in record["holders"] if h.get("pid") != pid]
            _write_force_record(path, record)


def _grant_simulation_force(name, environ, force_dir):
    """Record this forced run so its children pass for `name` while it, or a relay it
    started, lives."""
    import secrets
    nonce = secrets.token_hex(16)
    with contextlib.suppress(OSError):
        _prune_simulation_force(force_dir)
    path = os.path.join(force_dir, nonce + ".json")
    with _force_lock(force_dir):
        _write_force_record(path, {"profile": name, "holders": [_force_holder(os.getpid())]})
    atexit.register(_release_simulation_force, path, os.getpid())
    environ[simulation.FORCE] = f"{name}:{nonce}"


def _force_record_path(environ, force_dir):
    name, _, nonce = (environ.get(simulation.FORCE) or "").partition(":")
    if not (name and re.fullmatch(r"[0-9a-f]{32}", nonce)):
        return None, None
    return name, os.path.join(force_dir, nonce + ".json")


def _hold_simulation_force(pid, environ=None, force_dir=None):
    """A relay started under a pass keeps it alive, so its own `event stop` passes."""
    environ = os.environ if environ is None else environ
    force_dir = force_dir or _simulation_force_dir()
    name, path = _force_record_path(environ, force_dir)
    if not path:
        return
    with _force_lock(force_dir):
        record = _read_force_record(path)
        if record is not None and record.get("profile") == name:
            record["holders"].append(_force_holder(pid))
            _write_force_record(path, record)


def _force_pass_problem(environ=None, force_dir=None):
    """Why a relay started now could not hold this run's --force pass, or ""."""
    environ = os.environ if environ is None else environ
    force_dir = force_dir or _simulation_force_dir()
    _name, path = _force_record_path(environ, force_dir)
    if not path:
        return ""
    try:
        with _force_lock(force_dir):
            _read_force_record(path)
    except OSError as exc:
        return f"simulation mode: the force record is not usable ({exc}); the relay was not started."
    return ""


def _simulation_forced_profile(environ, force_dir):
    """The profile an inherited RACECAST_SIM_FORCE allows, or None. It counts only while
    a holder of its record (the forcing run or its relay) is alive. Raises OSError when
    the record exists but cannot be read."""
    with contextlib.suppress(OSError):
        _prune_simulation_force(force_dir)
    name, path = _force_record_path(environ, force_dir)
    record = _read_force_record(path) if path else None
    if record is None or record.get("profile") != name:
        return None
    return name if any(_holder_alive(h) for h in record["holders"]) else None


def _simulation_gate(argv, environ=None, profile=None, values=None, force=False,
                     force_dir=None):
    """In simulation mode: None when this command may run, else why not. A forced run
    (`racecast --simulation --force ...`) grants its children a pass for its profile,
    valid while it runs. A subcommand's own `--force` does not count."""
    environ = os.environ if environ is None else environ
    if simulation.flag_problem(environ):
        return "simulation mode: " + simulation.flag_problem(environ) + "."
    if not simulation.active(environ) or argv[:1] and argv[0] in SIMULATION_EXEMPT:
        return None
    problems = simulation.problems(environ)
    if problems:
        return "simulation mode: " + "; ".join(problems) + "."
    name = _active_profile_name() if profile is None else profile
    force_dir = force_dir or _simulation_force_dir()
    if name and force:
        try:
            _grant_simulation_force(name, environ, force_dir)
        except OSError as exc:
            return f"simulation mode: the force record could not be written ({exc}); no pass granted."
        return None
    values = _simulation_profile_values(name) if values is None and name else (values or {})
    try:
        forced = _simulation_forced_profile(environ, force_dir)
    except OSError as exc:
        return f"simulation mode: the force record could not be read ({exc}); no pass granted."
    return simulation.profile_refusal(name, values, forced)


def _bootstrap(argv):
    """Shared process startup for BOTH binaries: the `racecast` CLI (main) and the
    windowed `racecast-ui` launcher (racecast_ui.main). It lives in one place on
    purpose: the two used to duplicate this sequence and drifted, so the launcher
    shipped without _ensure_tool_path (#46, tools shown missing) and then without
    _apply_active_profile_env (#54, the active profile's SHEET_ID was never injected
    so preflight/asset checks read an empty env). Runs UTF-8 IO setup, .env +
    example-profile seeding, stale-binary cleanup, frozen env load, SSL certs, and
    tool PATH; consumes a global --profile; injects the active profile's league env
    for the in-process providers and any children. Returns argv with --profile
    removed. Raises ValueError on a malformed --profile (each entrypoint renders
    that fatally in its own way: CLI -> stderr exit, launcher -> native dialog)."""
    _force_utf8_io()    # UTF-8 stdout/stderr before anything prints (issue #24)
    home = _app_home(_real_executable())   # plain CLI binary: == dirname(exe)
    ensure_env_file(home)
    ensure_example_profile(home)   # seed profiles/example so `profile new` works (#45)
    ensure_bundled_fonts()         # seed runtime/fonts/ from the bundled curated set
    cleanup_old_binary(home)
    _load_env_frozen()
    _ensure_ssl_certs()
    _ensure_tool_path()    # Finder/Dock launch truncates PATH past Homebrew (#38)
    argv, profile = pa.split_profile_flag(argv)
    argv, sim_force = _apply_simulation_flag(argv)
    global _telemetry_launch_profile
    _telemetry_launch_profile = profile if argv[:2] == ["telemetry", "ui"] else None
    if profile and _telemetry_launch_profile is None:
        os.environ["RACECAST_PROFILE"] = profile   # M3 consumers read this
    _apply_active_profile_env()   # inject the active profile's sheet config for children
    refusal = _simulation_gate(argv, force=sim_force)
    if refusal:
        raise ValueError(refusal)
    if simulation.install_network_guard():
        os.environ.update(simulation.with_stream_bin(os.environ))
        os.environ.update(simulation.env_overrides())
    return argv


# Post-update smoke test: verifies the event core still works after a toolchain
# update. It drives a real event through the normal event_start/event_stop path
# rather than re-implementing the relay's tool invocations, because a
# re-implementation would only ever test itself. Pure logic lives in
# scripts/smoketest.py. (#570)
# Spec: docs/superpowers/specs/2026-08-27-post-update-smoketest-design.md

SMOKE_TAB = "Smoke"                 # optional sheet tab overriding the vocabulary
SMOKE_ARM_WAIT_S = 60               # a feed must deliver bytes within this after ARM
SMOKE_STEP_PAUSE_S = 1.5            # let OBS settle before the read-back
SMOKE_READBACK_S = 120              # sheet CSV must show the new URLs within this
SMOKE_SEARCH_LIMIT = 10             # candidates pulled per query before filtering


def _sm():
    """scripts/ is on sys.path (frozen: hidden-import in tools/build-binary.py)."""
    import smoketest
    return smoketest


def _smoke_post_json(url, obj, headers=None, timeout=20):
    """POST + parse. `http_util.post_json` returns the RAW body (only `get_json`
    parses), so every POST site has to decode. The sibling of the existing
    `_relay_post_json`. Callers that treated the bytes as a dict silently turned
    every successful write into a reported failure."""
    body = http_util.post_json(url, obj, headers=headers, timeout=timeout)
    return json.loads(body.decode("utf-8"))


def _smoke_capture(argv, timeout=90):
    """(returncode, combined output) for a probe subprocess. Never raises.

    `env=sv.external_tool_env()` is not optional here: yt-dlp and streamlink run
    under the SYSTEM python, and the frozen bootloader leaves our bundled
    libcrypto on their library path, so they die on import. Without it the
    fingerprint reported both as missing on every frozen run. Which is every
    run that matters. Returns None off the frozen binary, leaving source runs
    untouched. Same call the preflight tool check and the daemon spawns make."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, errors="replace",
                           timeout=timeout,
                           check=False, env=sv.external_tool_env())
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError:
        return 127, f"{argv[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]}: timed out after {timeout}s"
    except OSError as exc:                       # noqa: BLE001  probe, never fatal
        return 1, f"{argv[0]}: {exc}"


def _smoke_fingerprint():
    """Tool versions. Not a check: the note a red run gets compared against, so
    "what moved since the last green run" is a diff instead of a guess. The
    JS-runtime line is filled in later by `_smoke_js_runtime`."""
    out = {}
    for name, args in (("yt-dlp", ["--version"]), ("streamlink", ["--version"]),
                       ("ffmpeg", ["-version"]), ("deno", ["--version"])):
        rc, txt = _smoke_capture([simulation.tool(name)] + args, timeout=30)
        first = (txt.strip().splitlines() or [""])[0].strip()
        # Distinguish absent from broken: reporting a tool that IS installed as
        # "not on PATH" sends the operator hunting for the wrong problem.
        out[name] = first if rc == 0 else ("MISSING" if rc == 127
                                           else f"BROKEN (exit {rc})")
    out["js_runtime"] = "unknown"
    return out


def _smoke_js_runtime(url):
    """yt-dlp's `JS runtimes:` line, read off a stream we ALREADY know is live.

    Deno is the only JS challenge provider on the broadcast box, so if that line
    changes or disappears the YouTube bot-check has no fallback. Worth
    recording. Reading it off a discovered URL rather than a hardcoded video id
    keeps the run from depending on one stranger's clip staying up, and spends no
    extra request when discovery found nothing."""
    if not _sm().stream_host(url or ""):
        return "unknown"
    _rc, txt = _smoke_capture(
        [simulation.tool("yt-dlp"), "-v", "--simulate", "--no-warnings", "--", url], timeout=60)
    return _sm().parse_js_runtimes(txt) or "unknown"


def _smoke_vocab(sheet_id):
    """(queries, categories): built-in defaults, overridden by an optional
    `Smoke` tab (`Platform | Query`) so the vocabulary can change without a
    release. A missing tab is normal and silent."""
    sm = _sm()
    queries, categories = list(sm.YOUTUBE_QUERIES), list(sm.TWITCH_CATEGORIES)
    import csv
    if not sheet_id:
        return queries, categories
    try:
        body = http_util.get_bytes(_gviz_csv_url(sheet_id, SMOKE_TAB), timeout=15)
        rows = list(csv.reader(io.StringIO(body.decode("utf-8", "replace"))))
    except Exception:                            # noqa: BLE001  optional tab
        return queries, categories
    yt, tw = [], []
    for row in rows[1:]:
        if len(row) < 2:
            continue
        platform, value = row[0].strip().lower(), row[1].strip()
        if not value:
            continue
        if platform.startswith("you"):
            yt.append(value)
        elif platform.startswith("twi"):
            tw.append(value)
    return (yt or queries), (tw or categories)


def _smoke_yt_candidates(query):
    """Live-filtered YouTube search, flattened. yt-dlp is the reader, so the
    search path uses the same tool the feed path does."""
    sm = _sm()
    rc, txt = _smoke_capture(
        [simulation.tool("yt-dlp"), "--flat-playlist", "--no-warnings", "--playlist-end",
         str(SMOKE_SEARCH_LIMIT), "--print", "%(url)s\t%(title)s\t%(channel)s",
         "--", sm.youtube_live_search_url(query)], timeout=120)
    if rc != 0:
        return []
    out = []
    for line in txt.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].startswith("http"):
            out.append({"url": parts[0], "title": parts[1],
                        "channel": parts[2] if len(parts) > 2 else ""})
    return out


def _smoke_yt_probe(url, cookies):
    """Resolve a candidate in the relay's OWN command form. Passing this is the
    proof that the live path works. It is the exact operation the relay runs on
    air. Returns (height, note)."""
    sm = _sm()
    cmd = [simulation.tool("yt-dlp"), "-g", "-f", "b[height<=1080]/b", "--no-warnings",
           "--no-playlist", "--print", "rcq %(height)s %(fps)s"]
    if cookies and os.path.exists(cookies):
        cmd += ["--cookies", cookies]
    cmd += ["--", url]
    rc, txt = _smoke_capture(cmd, timeout=120)
    if rc != 0:
        return None, txt.strip().splitlines()[-1][:160] if txt.strip() else "resolve failed"
    rcq = sm.parse_rcq(txt)
    if rcq:
        return rcq[0], ""
    # Exit 0 with no rcq line: an empty note here let the generic "not live"
    # reason win and hid a parser bug behind a plausible-sounding rejection.
    return None, "yt-dlp exited 0 but printed no rcq line"


def _smoke_twitch_candidates(category):
    """Live channels in a Twitch category via the public web-player Client-ID.
    The same one streamlink embeds, so this needs no API key and no new
    dependency. yt-dlp has no Twitch directory extractor."""
    sm = _sm()
    try:
        data = _smoke_post_json(sm.TWITCH_GQL_URL, sm.twitch_category_query(category),
                                headers={"Client-ID": sm.TWITCH_CLIENT_ID})
        game = ((data or {}).get("data") or {}).get("game") or {}
        edges = (game.get("streams") or {}).get("edges") or []
    except Exception:                            # noqa: BLE001  discovery is best effort
        return []
    out = []
    for edge in edges:
        node = edge.get("node") or {}
        login = ((node.get("broadcaster") or {}).get("login") or "").strip().lower()
        # The login is interpolated into a URL that reaches streamlink and the
        # league sheet, so it is validated against Twitch's own charset first.
        if login and sm.twitch_login_ok(login):
            out.append({"login": login, "title": node.get("title") or "",
                        "viewers": node.get("viewersCount") or 0})
    return out


def _smoke_twitch_probe(login):
    """streamlink's own view of a channel. Plugin, quality ladder, category.
    Pulls no bytes. Returns (plugin, qualities, category, note)."""
    rc, txt = _smoke_capture(
        [simulation.tool("streamlink"), "--json", f"https://www.twitch.tv/{login}"], timeout=60)
    try:
        data = json.loads(txt)
    except ValueError:
        return None, [], "", (txt.strip()[:160] or f"streamlink exit {rc}")
    if data.get("error"):
        return None, [], "", str(data["error"])[:160]
    meta = data.get("metadata") or {}
    return (data.get("plugin"), list((data.get("streams") or {}).keys()),
            meta.get("category") or "", "")


def _smoke_discover(cookies, queries, categories, say):
    """(youtube_urls, twitch_urls, attempted_youtube). At most
    MAX_ATTEMPTS_PER_PLATFORM probes per platform. The cap is the brake: an
    uncapped walk down a poor result list is exactly how the IP gets throttled.

    The attempted URLs come back so the JS-runtime line can be read even when
    every candidate was REJECTED: a failing YouTube resolve is precisely when
    "which JS challenge provider did yt-dlp use" is the question."""
    sm = _sm()
    yt_urls, seen, attempted = [], set(), []
    attempts = 0
    for query in queries:
        if len(yt_urls) >= 2 or attempts >= sm.MAX_ATTEMPTS_PER_PLATFORM:
            break
        for cand in _smoke_yt_candidates(query):
            if len(yt_urls) >= 2 or attempts >= sm.MAX_ATTEMPTS_PER_PLATFORM:
                break
            if cand["url"] in seen:
                continue
            seen.add(cand["url"])
            if not sm.stream_host(cand["url"]):
                continue          # host allow-list, same gate the relay applies
            if not sm.topical_match(f"{cand['title']} {cand['channel']}"):
                continue          # a pre-filter, so an attempt is never spent on a webcam
            attempts += 1
            attempted.append(cand["url"])
            height, note = _smoke_yt_probe(cand["url"], cookies)
            ok, why = sm.accept_youtube(height, cand["title"], cand["channel"])
            # The probe's own error beats the generic reason: "Requested format
            # is not available" (the bot check hiding the formats) reads as "not
            # live" otherwise, and that cost a full diagnosis cycle on the box.
            say(f"  youtube {cand['title'][:44]!r}: "
                + (f"accepted ({height}p)" if ok else f"rejected: {(note or why)!r}"))
            if ok:
                yt_urls.append(cand["url"])
    tw_urls, attempts = [], 0
    cands = []
    for category in categories:
        cands += _smoke_twitch_candidates(category)
    for cand in sm.rank_by_viewers(cands):
        if tw_urls or attempts >= sm.MAX_ATTEMPTS_PER_PLATFORM:
            break
        attempts += 1
        plugin, qualities, category, note = _smoke_twitch_probe(cand["login"])
        ok, why = sm.accept_twitch(plugin, qualities, category)
        say(f"  twitch {cand['login']!r}: "
            + (f"accepted ({sm.ladder_max_height(qualities)}p, {category!r})"
               if ok else f"rejected: {(note or why)!r}"))
        if ok:
            url = f"https://www.twitch.tv/{cand['login']}"
            if sm.stream_host(url):
                tw_urls.append(url)
    return yt_urls, tw_urls, attempted


def _smoke_push(push_url, row, url):
    """One `schedule` webhook write. Its HTTP result is a WEAK signal: Apps
    Script answers through a redirect whose target 404s intermittently AFTER the
    script has already run. Observed on the box with the URL sitting in the
    sheet afterwards. So callers must not treat a reported failure as proof that
    nothing was written; `_smoke_write_schedule` confirms against the sheet.

    Writes the URL column ONLY. Streamer and Stint are never sent, mirroring the
    panel's CLEAR URL button ("keep Streamer + Stint so the slot survives").
    Those fields are vocabulary-constrained against the Configuration tab, so a
    discovered channel name is not a legal value there."""
    try:
        body = _smoke_post_json(push_url, {"action": "schedule", "row": int(row),
                                           "url": url}, timeout=30)
    except http_util.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except ValueError:
        # A Google error page instead of JSON: its body can carry script ids and
        # would land in stdout, --json and the history file. Report the shape.
        return False, "webhook did not answer with JSON"
    except Exception as exc:                     # noqa: BLE001  reported, not raised
        # The CLASS only, never str(exc): http.client.InvalidURL puts the whole
        # Apps Script path, the sheet's write capability, into its message, and
        # it does not inherit from ValueError, so the guard above misses it.
        return False, type(exc).__name__
    if isinstance(body, dict) and body.get("ok"):
        return True, ""
    note = (body or {}).get("error") if isinstance(body, dict) else None
    return False, str(note or "webhook rejected the write")[:160]


def _smoke_schedule_rows(sheet_id):
    """The Schedule tab parsed by csv.reader. The shape smoketest's layout
    helpers expect. Physical, header included; they locate the URL column."""
    import csv
    body = http_util.get_bytes(_gviz_csv_url(sheet_id, "Schedule"), timeout=20)
    return list(csv.reader(io.StringIO(body.decode("utf-8", "replace"))))


def _smoke_await_rows(sheet_id, expected, what):
    """Poll the Schedule tab until it serves EXACTLY `expected` ({row: url}).

    Returns (ok, note). Used twice: once after clearing (every target row must
    read back EMPTY) and once after writing (every row must carry ITS url). The
    cleared-then-written transition is the point. A single end-state check
    cannot tell a successful write from a sheet that already happened to hold
    those URLs, which is what a repeat run against a dead webhook looks like.
    """
    sm = _sm()
    deadline = time.time() + SMOKE_READBACK_S
    while True:
        try:
            served = sm.schedule_urls(_smoke_schedule_rows(sheet_id))
            if sm.rows_match(served, expected):
                return True, ""
        except Exception:                        # noqa: BLE001  transient, keep polling
            pass
        if time.time() >= deadline:
            return False, (f"the sheet did not serve the {what} rows after "
                           f"{SMOKE_READBACK_S}s")
        time.sleep(5)


def _smoke_write_schedule(push_url, sheet_id, rows, clear, say):
    """Clear the URL column, write the discovered URLs, and CONFIRM both against
    the sheet itself.

    A reported push failure never aborts: the webhook's HTTP result does not say
    whether the write happened (Apps Script answers through a redirect that 404s
    intermittently after the script has run). The sheet is the authority, and it
    is read twice: the cleared rows must come back empty before the write, and
    afterwards every row must carry its own URL. Anything less would let a run
    that changed nothing at all look successful.

    Either confirmation timing out is a hard abort: silently testing whatever the
    previous run left behind is worse than not testing.
    """
    push_notes = []
    for row in clear:
        ok, note = _smoke_push(push_url, row, "")
        if not ok:
            # Kept as diagnostic detail, deliberately not retried, because the
            # confirmation below decides whether it actually mattered.
            push_notes.append(f"clear row {row}: {note}")
            say(f"  clearing row {row} reported {note!r}. The sheet decides")
    ok, note = _smoke_await_rows(sheet_id, {row: "" for row in clear}, "cleared")
    if not ok:
        return False, _smoke_note_with(note, push_notes), push_notes
    say("  cleared rows confirmed empty")
    for row, url in rows:
        ok, note = _smoke_push(push_url, row, url)
        if not ok:
            push_notes.append(f"write row {row}: {note}")
            say(f"  write of row {row} reported {note!r}. The sheet decides")
    ok, note = _smoke_await_rows(sheet_id, dict(rows), "written")
    if not ok:
        return False, _smoke_note_with(note, push_notes), push_notes
    say("  schedule read back OK"
        + (" (a push had reported an error)" if push_notes else ""))
    return True, "", push_notes


def _smoke_note_with(note, push_notes):
    return note + (f" ({'; '.join(push_notes)})" if push_notes else "")


def _smoke_error_payload(exc):
    """The relay's own JSON error body out of an HTTPError, else the status.

    It answers a dead OBS with 503 + `{"error": "obs unavailable"}`, but urllib
    raises on 5xx, so without reading the body back the run only ever sees
    "HTTP Error 503": and `step_error_verdict` could not tell an unreachable OBS
    (a machine fact) from a real failure."""
    try:
        payload = json.loads(exc.read().decode("utf-8"))
    except Exception:                            # noqa: BLE001  not JSON, use the code
        payload = None
    if isinstance(payload, dict) and payload.get("error"):
        return {"error": str(payload["error"])[:160]}
    return {"error": f"HTTP {exc.code}"}


def _smoke_relay_get(path, timeout=15):
    try:
        return http_util.get_json(f"http://127.0.0.1:{_relay_port()}/{path}", timeout=timeout)
    except http_util.HTTPError as exc:
        return _smoke_error_payload(exc)
    except Exception as exc:                     # noqa: BLE001  reported as a check
        return {"error": str(exc)[:160]}


def _smoke_relay_post(path, body, timeout=20):
    try:
        return _smoke_post_json(f"http://127.0.0.1:{_relay_port()}/{path}", body,
                                timeout=timeout)
    except http_util.HTTPError as exc:
        return _smoke_error_payload(exc)
    except Exception as exc:                     # noqa: BLE001  reported as a check
        return {"error": str(exc)[:160]}


def _smoke_program_audio_sample(want=16384, timeout=25):
    """A BOUNDED read of the endless MP3 stream: enough bytes to prove the real
    ffmpeg encoder produced frames, then disconnect. Reading to EOF would never
    return, and `?probe=1` only reports that the endpoint exists. It explicitly
    does not start the encoder, which is the thing an ffmpeg major bump puts in
    doubt. Returns (bytes, note)."""
    url = f"http://127.0.0.1:{_relay_port()}/preview/program-audio"
    try:
        with http_util.open_url(url, timeout=timeout) as resp:
            return resp.read(want) or b"", ""
    except http_util.HTTPError as exc:
        return b"", f"HTTP {exc.code}"
    except Exception as exc:                     # noqa: BLE001  reported as a check
        return b"", str(exc)[:120]


def _smoke_feed_bytes(which):
    """True when the relay reports this feed actually delivering (shape handled
    by the tested smoketest.feed_serving)."""
    return _sm().feed_serving(_smoke_relay_get("status"), which)


def _smoke_wait_bytes(which, say):
    deadline = time.time() + SMOKE_ARM_WAIT_S
    while time.time() < deadline:
        if _smoke_feed_bytes(which):
            return True
        time.sleep(3)
    say(f"  feed {which} delivered no bytes within {SMOKE_ARM_WAIT_S}s")
    return False


def _smoke_apply(step):
    """Send one rundown step. Scene first, then visibility, then audio. The
    order the panel's macros use. A relay-resolved SPLIT (#591) or STINT sends its
    sources as one call, like the panel and the Companion buttons."""
    if step.relay:
        return _smoke_relay_get(step.relay)
    if step.scene and step.kind == "macro":
        _smoke_relay_post("obs/scene", {"scene": step.scene})
    if step.relay_split:
        return _smoke_relay_post("obs/split", {})
    if step.relay_stint:
        return _smoke_relay_post("obs/stint", {"feed": step.relay_stint})
    for scene, source in step.show:
        _smoke_relay_post("obs/source", {"scene": scene, "source": source, "on": True})
    for scene, source in step.hide:
        _smoke_relay_post("obs/source", {"scene": scene, "source": source, "on": False})
    for name in step.unmute:
        _smoke_relay_post("obs/audio", {"input": name, "mute": False})
    for name in step.mute:
        _smoke_relay_post("obs/audio", {"input": name, "mute": True})
    return {"ok": True}


def _smoke_rundown(say):
    """Run the director rundown, reading OBS back after every step."""
    sm = _sm()
    results, on_air = [], "Feed A"
    # Manual arm is a machine setting (`RACECAST_MANUAL_FEED_ARM`). With it off the
    # feeds pre-warm themselves and the relay REFUSES feed/X/activate, so the arm
    # call is skipped and the byte wait alone decides. See sm.arm_verdict.
    manual_arm = bool(_smoke_relay_get("status").get("manual_feed_arm"))
    if not manual_arm:
        say("  note: the relay auto-arms. Feeds self-arm, ARM steps skip the call")
    for i, step in enumerate(sm.RUNDOWN, start=1):
        name = f"step{i:02d}_{step.label.lower().replace(' ', '_')}"
        if step.label == "STINT A":
            on_air = "Feed A"
        elif step.label == "STINT B":
            on_air = "Feed B"
        res = {} if step.kind == "arm" and not manual_arm else _smoke_apply(step)
        if isinstance(res, dict) and res.get("error"):
            status, note = sm.step_error_verdict(res["error"])
            results.append(sm.Result(name, status, note))
            say(f"  {step.label}: {status}. {note}")
            continue
        if step.wait_for_bytes:
            which = "B" if "B" in step.label else "A"
            ok = _smoke_wait_bytes(which, say)
            status, note = sm.arm_verdict(manual_arm, ok)
            results.append(sm.Result(name, status, note))
            say(f"  {step.label}: " + ("ok" if ok else "NO BYTES"))
            # An ARM step is fully judged here. Falling through reached the
            # scene-less branch below and appended a SECOND result under the same
            # name: every arm was counted twice, and a failing one would have
            # been half-reported as a PASS.
            continue
        if step.label == "NEXT":
            # The handover moves the on-air feed; confirm the relay agrees rather
            # than assuming the rundown's bookkeeping is right.
            time.sleep(SMOKE_STEP_PAUSE_S)
            live = sm.on_air_feed(_smoke_relay_get("status"))
            moved = live == "Feed B"
            if live:
                on_air = live
            results.append(sm.Result(name, sm.PASS if moved else sm.FAIL,
                                     f"on air: {live or 'unknown'}"))
            say(f"  NEXT: on air is now {live or 'unknown'}")
            continue
        if not step.scene:
            results.append(sm.Result(name, sm.PASS, ""))
            continue
        time.sleep(SMOKE_STEP_PAUSE_S)
        observed = _smoke_relay_post("obs/state", sm.state_probe(step, on_air))
        if observed.get("error"):
            results.append(sm.Result(name, sm.severity_for("obs_standby", False),
                                     f"OBS unreadable: {observed['error']}"))
            continue
        bad = sm.state_mismatches(sm.expected_after(step, on_air), observed)
        results.append(sm.Result(name, sm.PASS if not bad else sm.FAIL,
                                 "; ".join(bad)[:200]))
        say(f"  {step.label}: " + ("ok" if not bad else "MISMATCH. " + "; ".join(bad)))
    return results


def _smoke_observe(minutes, say):
    """Watch the live relay for the observation window. Feed bytes, HUD, program
    audio and the feed logs are toolchain-attributable and fail hard; OBS and
    Companion degrade to a warning (a headless session is not a regression), and a
    missing program-audio endpoint skips (see `program_audio_verdict`)."""
    sm = _sm()
    results = []
    mp3, note = _smoke_program_audio_sample()
    status, detail = sm.program_audio_verdict(len(mp3), note)
    results.append(sm.Result("program_audio", status, detail))
    hud = _smoke_relay_get("hud/data")
    results.append(sm.Result("hud_data", sm.severity_for("hud_data",
                                                         bool(hud.get("teams") is not None)),
                             str(hud.get("error") or "")[:120]))
    deadline = time.time() + minutes * 60
    drops = 0
    say(f"  observing for {minutes} min…")
    while time.time() < deadline:
        if sm.is_drop_sample(_smoke_relay_get("status")):
            drops += 1
        time.sleep(15)
    results.append(sm.Result("health_no_drop", sm.severity_for("health_no_drop",
                                                               drops == 0),
                             "" if drops == 0 else f"{drops} DROP sample(s)"))
    for which in ("A", "B"):
        ok = _smoke_feed_bytes(which)
        results.append(sm.Result(f"feed_{which.lower()}_bytes",
                                 sm.severity_for(f"feed_{which.lower()}_bytes", ok),
                                 "" if ok else "no bytes at end of window"))
    return results


def _smoke_history_path():
    return os.path.join(_runtime_dir(), "smoketest-history.jsonl")


def _smoke_append_history(entry):
    """One JSONL line per run, like runtime/speedtest-history.jsonl. Best effort:
    a run that produced a verdict must not fail because the log is unwritable."""
    try:
        os.makedirs(os.path.dirname(_smoke_history_path()), exist_ok=True)
        with open(_smoke_history_path(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:                       # noqa: BLE001  never fatal
        print(f"smoketest: history not written ({exc})")


def _smoke_minutes(rest):
    sm = _sm()
    if "--minutes" not in rest:
        return sm.DEFAULT_MINUTES
    i = rest.index("--minutes")
    if i + 1 >= len(rest):
        raise SystemExit("racecast: --minutes requires an integer value")
    try:
        return max(1, min(120, int(rest[i + 1])))
    except ValueError:
        # `raise` rather than sys.exit(): identical behaviour, but it makes the
        # path explicitly terminating (CodeQL py/mixed-returns).
        raise SystemExit(
            f"racecast: --minutes must be an integer, got {rest[i + 1]!r}") from None


def _smoke_confirm(profile, rest):
    """The typed phrase names the profile on purpose: the accident this guards
    against is the right command in the WRONG league. There is deliberately no
    --yes bypass: a bypass flag lands in a wrapper script and the guard becomes
    ceremony."""
    sm = _sm()
    phrase = sm.confirm_phrase(profile)
    # stderr, not stdout: --json advertises machine-readable output and a prompt
    # in the middle of it is not parseable.
    print(f"\nThis CLEARS the URL column of the '{profile}' Schedule tab and "
          f"overwrites its first stint rows.\nType exactly:  {phrase}",
          file=sys.stderr)
    try:
        print("> ", end="", flush=True, file=sys.stderr)
        typed = input()
    except (EOFError, KeyboardInterrupt):
        typed = ""
    if not sm.phrase_ok(profile, typed):
        sys.exit("racecast: not confirmed. Nothing was changed.")


def smoketest_cmd(rest):
    """`racecast smoketest`: post-update verification of the event core.

    Stands up a real event on the active profile with discovered live sources,
    drives the director rundown against it and asserts every step, then tears the
    event down again. See the design spec for why this drives the production path
    instead of re-implementing the tool invocations."""
    _refuse_in_solo("smoke test: it runs stints from the Schedule tab")
    sm = _sm()
    rest = list(rest)
    as_json = "--json" in rest
    minutes = _smoke_minutes(rest)
    lines = []

    def say(msg):
        lines.append(msg)
        if not as_json:
            print(msg, flush=True)

    profile = _active_profile_name()
    if not profile:
        # The typed phrase names the profile; that IS the guard. A generic
        # fallback name would let you confirm "CLEAR SCHEDULE default" while
        # standing in a real league, which is the exact accident being guarded
        # against. No resolvable profile, no run.
        sys.exit("racecast: no active league profile. Pick one with "
                 "`racecast profile use <name>` or --profile NAME.")
    sheet_id = os.environ.get("RACECAST_SHEET_ID") or ""
    push_url = os.environ.get("RACECAST_SHEET_PUSH_URL") or ""
    if not push_url:
        sys.exit("racecast: this profile has no SHEET_PUSH_URL. The smoke test "
                 "needs the webhook to place its discovered streams "
                 "(wiki: Sheet-Webhook).")
    # Never probe outward while a broadcast is live: the run pulls real streams
    # and a 429 mid-event is the most expensive way to lose trust in a tool.
    if "--force" not in rest and (_relay_is_alive()
                                  or glob.glob(os.path.join(_streams_static_dir(),
                                                            "feed_*.pid"))):
        sys.exit("racecast: a relay or static streams are running. Refusing "
                 "(this would pull streams and switch OBS). Use --force if you "
                 "are sure nothing is on air.")
    _smoke_confirm(profile, rest)
    # The confirmation blocks on input() for an unbounded time. Re-check before
    # the destructive write: a broadcast that started in the meantime must not
    # have its schedule cleared.
    if "--force" not in rest and _relay_is_alive():
        sys.exit("racecast: a relay came up while the confirmation was pending "
                 "and this run refuses to touch the schedule.")

    results = []
    say(f"\nSmoke test: profile '{profile}', {minutes} min observation\n")
    say("Toolchain")
    tools = _smoke_fingerprint()
    for name, ver in tools.items():
        say(f"  {name:<11s} {ver}")
        if ver == "MISSING" or ver.startswith("BROKEN"):
            results.append(sm.Result(f"tool_{name}", sm.FAIL,
                                     "not on PATH" if ver == "MISSING"
                                     else "on PATH but fails to run"))

    say("\nDiscovery")
    cookies = _cookies_path()
    if not os.path.isfile(cookies):
        # Without the jar YouTube's bot check hides every format and each probe
        # fails as "not available", a setup fact worth naming before the run
        # spends its three attempts discovering it the hard way.
        results.append(sm.Result("cookies", sm.severity_for("cookies", False),
                                 "no YouTube cookie jar. Resolves will hit the "
                                 "bot check (racecast cookies firefox)"))
        say("  note: no yt-cookies.txt. YouTube candidates will not resolve")
    queries, categories = _smoke_vocab(sheet_id)
    yt_urls, tw_urls, attempted_yt = _smoke_discover(cookies, queries, categories, say)
    # Read this BEFORE the skip branch: when YouTube found nothing, the JS runtime
    # is the first thing to look at, and reporting it only on success hides it in
    # exactly the case that needs it.
    tools["js_runtime"] = _smoke_js_runtime((yt_urls or attempted_yt or [""])[0])
    say(f"  js_runtime  {tools['js_runtime']}")
    # The stint rows come from the sheet, never from an assumption: a Schedule
    # tab with a `URL` header starts its data at physical row 2, and writing to
    # row 1 overwrites that header (which also drops the tab out of header mode).
    try:
        schedule_rows = _smoke_schedule_rows(sheet_id)
        data_rows = sm.schedule_data_rows(schedule_rows)
    except Exception as exc:                     # noqa: BLE001  reported as a check
        results.append(sm.Result("sheet_layout", sm.FAIL, str(exc)[:160]))
        return _smoke_finish(results, tools, [], minutes, as_json, lines)
    if len(data_rows) < len(sm.SOURCE_PLAN):
        results.append(sm.Result("sheet_layout", sm.FAIL,
                                 f"the Schedule tab has {len(data_rows)} stint "
                                 f"row(s), need {len(sm.SOURCE_PLAN)}"))
        return _smoke_finish(results, tools, [], minutes, as_json, lines)
    rows = sm.plan_rows(yt_urls, tw_urls, data_rows)
    if rows is None:
        # Not a failure: "nobody suitable is streaming right now" is a fact about
        # the world, and reddening for it teaches the operator to ignore red.
        results.append(sm.Result("discovery", sm.SKIP,
                                 f"found {len(yt_urls)} YouTube + {len(tw_urls)} "
                                 f"Twitch, need 2 + 1"))
        return _smoke_finish(results, tools, [], minutes, as_json, lines)
    sources = [{"row": r, "url": u, "platform": sm.platform_of(u)}
               for r, u in rows]
    results.append(sm.Result("discovery", sm.PASS,
                             ", ".join(f"row {s['row']}: {s['platform']}" for s in sources)))

    say("\nSheet")
    # The webhook writes `colOf('url') || 1`: with a `URL` header its column,
    # WITHOUT one always column A. A tab whose stream column is elsewhere would
    # get column A blanked, real data, while the read-back watches the other
    # column and never matches. Refuse before anything is written.
    layout_note = sm.writable_layout_note(schedule_rows)
    if layout_note:
        results.append(sm.Result("sheet_layout", sm.FAIL, layout_note))
        return _smoke_finish(results, tools, [], minutes, as_json, lines)
    clearing = sm.clear_rows(data_rows)
    # Nothing is restored, and the cleared cells are gone for good, so print them
    # and put them in the history to make a manual restore possible.
    served = sm.schedule_urls(schedule_rows)
    cleared = {r: served.get(r, "") for r in clearing if served.get(r)}
    if cleared:
        say("  previous URLs (kept only in the history file):")
        for row in sorted(cleared):
            say(f"    row {row}: {cleared[row]}")
    ok, note, push_notes = _smoke_write_schedule(push_url, sheet_id, rows,
                                                 clearing, say)
    if not ok:
        results.append(sm.Result("sheet_write", sm.FAIL, note))
        return _smoke_finish(results, tools, sources, minutes, as_json, lines, cleared)
    # The push errors belong in the RESULT, not only in say(): say() is silent
    # under --json, so a machine-readable run would never learn that the webhook
    # complained while the sheet came out right.
    results.append(sm.Result("sheet_write", sm.PASS,
                             "URL column only, rows "
                             + ", ".join(str(r) for r, _u in rows)
                             + (f"; pushes reported: {'; '.join(push_notes)}"
                                if push_notes else "")))

    try:
        import tailscale as _ts
        funnel_was_off = not _ts.funnel_on()
    except Exception:                            # noqa: BLE001  best effort
        funnel_was_off = False
    title = "Smoketest " + time.strftime("%Y-%m-%d %H:%M")
    say(f"\nEvent: starting as {title!r}")
    # The teardown below is UNCONDITIONAL: `event start` brings services up one by
    # one and exits non-zero when its readiness report has a FAIL, so a partial
    # stack is already live by then. Arming it only on a successful bring-up would
    # leave the public Funnel running with no verdict printed.
    aborted = ""
    try:
        try:
            event_start(["--title", title])
        except SystemExit as exc:
            # event_start ALWAYS ends through event_status, which exits 0 when the
            # stack is ready and 1 when FAILs remain, so only a NON-ZERO code is
            # an aborted bring-up. Treating every SystemExit as one skipped the
            # entire rundown on a perfectly healthy stack.
            if exc.code not in (0, None):
                aborted = str(exc.code)[:160] or "NOT READY"
        if aborted:
            results.append(sm.Result("event_start", sm.FAIL, aborted))
            say("  event start reported NOT READY. Skipping the rundown")
        else:
            say("\nRundown")
            results += _smoke_rundown(say)
            say("\nObservation")
            results += _smoke_observe(minutes, say)
    finally:
        # An aborted run must never leave a live relay, an open Funnel or a
        # switched OBS behind.
        say("\nEvent: stopping")
        try:
            event_stop(["--no-report"] if "--no-report" in rest else [])
        except (Exception, SystemExit) as exc:   # noqa: BLE001  SystemExit incl.
            # A teardown failure has to reach the VERDICT, not just the console:
            # say() is suppressed under --json, so reporting it there alone let a
            # run print PASS and exit 0 with the relay still pulling streams.
            # KeyboardInterrupt is deliberately NOT caught: Ctrl+C during a
            # hung teardown must abort, not turn into a note.
            results.append(sm.Result("teardown", sm.FAIL, str(exc)[:160]
                                     or "event stop failed"))
            say(f"  teardown FAILED: {exc}")
        # `event start` turns the Funnel on by default, and no stop path turns it
        # off. A maintenance command must not leave public ingress behind that it
        # opened itself, so revert only what THIS run switched on.
        if funnel_was_off:
            try:
                import tailscale as _ts
                if _ts.funnel_on():
                    funnel_cmd(["off"])
                    say("  funnel closed again (this run had opened it)")
            except (Exception, SystemExit) as exc:   # noqa: BLE001  best effort
                say(f"  funnel note: {exc}")
    return _smoke_finish(results, tools, sources, minutes, as_json, lines, cleared)


def _smoke_finish(results, tools, sources, minutes, as_json, lines, cleared=None):
    """Render the verdict, append the history line, return the exit code."""
    sm = _sm()
    summary = sm.summarize(results)
    entry = sm.history_entry(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), summary["verdict"], tools, sources,
                             minutes, results, cleared=cleared)
    _smoke_append_history(entry)
    if as_json:
        print(json.dumps({**entry, "counts": summary["counts"]}, ensure_ascii=False))
    else:
        print("\nChecks")
        for r in results:
            print(f"  [{r.severity}] {r.name}" + (f": {r.note}" if r.note else ""))
        c = summary["counts"]
        print(f"\nSummary: {c[sm.FAIL]} FAIL, {c[sm.WARN]} WARN, {c[sm.SKIP]} SKIP, "
              f"{c[sm.PASS]} PASS  ->  {summary['verdict']}")
        print(f"History: {_smoke_history_path()}")
    # main() does not act on a returned value (see `oneshot`, which raises), so a
    # FAIL has to exit non-zero itself; a check that always exits 0 is not a check.
    raise SystemExit(sm.exit_code(summary["verdict"]))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    sv.hold_bundle()
    if argv[:1] and argv[0].startswith("_radio-"):
        simulation.install_network_guard()   # private workers return before _bootstrap
    if argv[:1] == ["_radio-model-check"]:
        from driver_radio_models import main as model_check
        return model_check(argv[1:])
    if argv[:1] == ["_radio-voice-worker"]:
        if len(argv) != 1:
            sys.exit("Private voice worker takes no arguments")
        from driver_radio_voice_worker import main as voice_worker
        return voice_worker()
    if argv[:1] == ["_radio-speech-worker"]:
        if len(argv) != 1:
            sys.exit("Private speech worker takes no arguments")
        from driver_radio_tts_worker import main as speech_worker
        return speech_worker()
    if argv[:1] in ([update_services.FINISH], [update_services.RESUME_SIMULCAST]):
        _force_utf8_io()
        raise SystemExit(_update_hidden(argv))
    try:
        argv = _bootstrap(argv)
    except ValueError as e:
        sys.exit(f"racecast: {e}")
    try:
        action = route(argv)
    except ValueError as e:
        sys.exit(f"racecast: {e}")
    try:
        return _run_action(action)
    except simulation.PortError as e:
        sys.exit(f"racecast: {e}")


def _run_action(action):
    if action["kind"] == "help":
        print(usage_for(action.get("topic")))
        return None
    if action["kind"] == "version":
        print(f"racecast {version()}")
        return None
    if action["kind"] == "export":
        export_companion(action["rest"])
        return None
    if action["kind"] == "service":
        fn = DISPATCH.get((action["command"], action["verb"]))
        if not fn:
            sys.exit(f"racecast: {action['command']} {action['verb']} not implemented yet")
        result = fn(action["rest"])
        if fn in (relay_start, relay_restart) and result == 1:
            sys.exit(1)
        return result
    if action["kind"] == "ui":
        return ui_cmd(action["rest"])
    if action["kind"] == "freeport":
        return freeport_cmd(action["rest"])
    if action["kind"] == "fonts":
        return fonts_cmd(action["rest"])
    if action["kind"] == "device-scan":
        return device_scan_cmd(action["rest"])
    if action["kind"] == "gt7-discover":
        return gt7_discover_cmd(action["rest"])
    if action["kind"] == "init":
        return init_cmd(action["rest"])
    if action["kind"] == "profile":
        return profile_cmd(action["rest"])
    if action["kind"] == "chat":
        return chat_cmd(action["rest"])
    if action["kind"] == "discord":
        return discord_cmd(action["rest"])
    if action["kind"] == "health":
        return health_cmd(action["rest"])
    if action["kind"] == "report":
        return report_cmd(action["rest"])
    if action["kind"] == "console":
        return console_cmd(action["rest"])
    if action["kind"] == "funnel":
        return funnel_cmd(action["rest"])
    if action["kind"] == "links":
        return links_cmd(action["rest"])
    if action["kind"] == "smoketest":
        return smoketest_cmd(action["rest"])
    if action["kind"] == "backup":
        return backup_cmd(action["rest"])
    if action["kind"] == "oneshot":
        return oneshot(action["command"], action["rest"])
    if action["kind"] == "aggregate":
        aggregate_status()
        return None
    raise SystemExit(f"racecast: {action['kind']} not implemented")


if __name__ == "__main__":
    main()
