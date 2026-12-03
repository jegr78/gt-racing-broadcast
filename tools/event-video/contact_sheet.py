"""The contact sheet of a record run (`tools/film-contact-sheet.py`): for each captioned step
one frame of the program recording and one of each view the step focuses on, at the moment
the step ended, on one HTML page. It shows a wrong picture before the film is rendered.

Times are the timeline's engine clock, as film_plan reads them: a view's frame at engine
time t is its recording at t minus the recording's `start`."""
import html
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

from film_plan import PROGRAM, clock, label

WIDTH = 640
JPEG_QUALITY = 4          # ffmpeg's -q:v, 2 (best) to 31
WORKERS = 4
FRAME_TIMEOUT_S = 60
LAST_FRAME_S = 0.5        # a page that closed during its step shows this long before its end
PAST_END = "received no packets"   # ffmpeg's error for a seek past the file's last frame
PAGE = "contact-sheet.html"
FRAMES = "contact-sheet"


def step_views(step):
    """The views a step's frames show: the program, then its focus, or its own role."""
    focus = [v for v in step.get("focus") or [] if v != PROGRAM] or [step["role"]]
    return [PROGRAM] + [v for v in focus if v != PROGRAM]


def moment(step):
    """When a step's result shows: once its checks passed."""
    return step.get("end", step.get("acted", step["start"]))


def recording_at(recordings, view, t, since=None):
    """(recording, seconds into it) of `view` at engine time `t`: its latest recording that
    started by then. A page that closed before `t` but after `since` (the step's start)
    gives its last frame; None when the view has no recording then."""
    recs = sorted((r for r in recordings if r.get("view") == view and r.get("file") and r["start"] <= t),
                  key=lambda r: r["start"])
    if not recs:
        return None
    rec = recs[-1]
    end = rec.get("end")
    if end is not None and t >= end:
        if since is None or end < since:
            return None
        t = max(rec["start"], end - LAST_FRAME_S)
    return rec, round(t - rec["start"], 3)


def _safe(view):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", view)


def plan(timeline):
    """[(entry, jobs)]: one entry per captioned step with its chapter, caption, time and a
    frame per view, and the extraction jobs {(file, offset): image name}, one per distinct frame."""
    entries, jobs, chapter = [], {}, ""
    recordings = timeline.get("recordings") or []
    for step in sorted((s for s in timeline.get("steps") or [] if s.get("start") is not None),
                       key=lambda s: s["start"]):
        chapter = step.get("chapter") or chapter
        if not step.get("caption"):
            continue
        t = moment(step)
        frames = []
        for view in step_views(step):
            found = recording_at(recordings, view, t, since=step["start"])
            if found is None:
                frames.append({"view": view, "image": None})
                continue
            rec, offset = found
            key = (rec["file"], offset)
            if key not in jobs:
                jobs[key] = f"{len(jobs) + 1:04d}-{_safe(view)}.jpg"
            frames.append({"view": view, "image": jobs[key], "offset": offset})
        entries.append({"id": step["id"], "chapter": chapter, "caption": step["caption"], "status": step.get("status", ""),
                        "time": t, "frames": frames})
    return entries, jobs


def extract_argv(ffmpeg, src, offset, out, width=WIDTH, from_end=False):
    """ffmpeg writing the frame at `offset` seconds of `src` as a JPEG `width` wide; the seek
    before the input jumps to the nearest keyframe instead of decoding from the start.
    `from_end` takes the frame LAST_FRAME_S before the file's end instead."""
    seek = ["-sseof", f"-{LAST_FRAME_S:.3f}"] if from_end else ["-ss", f"{offset:.3f}"]
    return [*ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *seek, "-i", src,
            "-frames:v", "1", "-an", "-sn", "-vf", f"scale={width}:-2", "-q:v", str(JPEG_QUALITY), out]


def extract(jobs, rec_dir, frames_dir, ffmpeg=("ffmpeg",), workers=WORKERS, width=WIDTH, run=subprocess.run):
    """Run every job; returns {image name: problem} of the frames that could not be made."""
    os.makedirs(frames_dir, exist_ok=True)

    def one(item):
        (rel, offset), name = item
        src, out = os.path.join(rec_dir, rel), os.path.join(frames_dir, name)
        if not os.path.isfile(src):
            return name, f"no file {rel}"
        # A page's file can end up to 2 s before the timeline's end for it: past it, its last frame.
        for from_end in (False, True):
            try:
                done = run(extract_argv(list(ffmpeg), src, offset, out, width, from_end), capture_output=True,
                           text=True, errors="replace", timeout=FRAME_TIMEOUT_S, check=False)
            except (OSError, subprocess.SubprocessError) as exc:
                return name, f"ffmpeg: {exc}"
            if (done.returncode == 0 and os.path.isfile(out)) or PAST_END not in (done.stderr or ""):
                break
        if done.returncode != 0 or not os.path.isfile(out):
            return name, f"no frame at {offset:.1f}s of {rel}: {(done.stderr or '').strip()[-200:] or 'past its end'}"
        return name, None

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(one, jobs.items()))
    return {name: why for name, why in results if why}


STYLE = """
:root { --bg: #f4f5f7; --fg: #1b1f24; --muted: #5b6570; --card: #ffffff; --line: #d8dde3; --bad: #b3261e; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #14171b; --fg: #e8ebef; --muted: #9aa4ae; --card: #1d2127; --line: #2c323a; --bad: #ff8a80; }
}
body { margin: 0; padding: 16px; background: var(--bg); color: var(--fg); font: 15px/1.4 system-ui, sans-serif; }
h1 { font-size: 20px; margin: 0 0 4px; }
h2 { font-size: 17px; margin: 28px 0 8px; border-bottom: 1px solid var(--line); padding-bottom: 4px; }
.step { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; margin: 10px 0; }
.step.failed { border-color: var(--bad); }
.meta { color: var(--muted); font-size: 13px; }
.meta .bad { color: var(--bad); font-weight: 600; }
.frames { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 8px; }
figure { margin: 0; max-width: 100%; }
figure img { display: block; width: 320px; max-width: 100%; height: auto; border: 1px solid var(--line); }
figcaption { font-size: 12px; color: var(--muted); }
.none { width: 320px; max-width: 100%; aspect-ratio: 16 / 9; display: flex; align-items: center; justify-content: center;
        border: 1px dashed var(--line); color: var(--muted); font-size: 12px; text-align: center; }
"""


def page(entries, title, problems=None):
    """The contact sheet's HTML: chapters, then each step with its frames. Images are
    files in FRAMES next to the page."""
    problems = problems or {}
    esc = html.escape
    out = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           f"<title>Contact sheet</title><style>{STYLE}</style></head><body>",
           f"<h1>Contact sheet: {esc(title)}</h1>",
           f'<p class="meta">{len(entries)} captioned steps, each at the moment its checks passed. '
           "Times are seconds since the run started.</p>"]
    chapter = None
    for e in entries:
        if e["chapter"] != chapter:
            chapter = e["chapter"]
            out.append(f"<h2>{esc(chapter or 'Before the first chapter')}</h2>")
        failed = e["status"] not in ("", "ok")
        status = f' <span class="bad">{esc(e["status"])}</span>' if failed else ""
        out.append(f'<section class="step{" failed" if failed else ""}" id="{esc(e["id"])}">'
                   f"<div>{esc(e['caption'])}</div>"
                   f'<div class="meta">{esc(e["id"])} at {clock(max(0.0, e["time"]))} ({e["time"]:.1f} s){status}</div>'
                   '<div class="frames">')
        for f in e["frames"]:
            name = label(f["view"]) or f["view"]
            why = problems.get(f["image"]) if f["image"] else "not recorded at this moment"
            if why:
                out.append(f'<figure><div class="none">{esc(why)}</div><figcaption>{esc(name)}</figcaption></figure>')
            else:
                src = f"{FRAMES}/{f['image']}"
                out.append(f'<figure><a href="{esc(src)}"><img src="{esc(src)}" alt="{esc(name)}" loading="lazy"></a>'
                           f"<figcaption>{esc(name)}, {f['offset']:.1f} s into its recording</figcaption></figure>")
        out.append("</div></section>")
    out.append("</body></html>")
    return "\n".join(out) + "\n"


def build(timeline, rec_dir, out_dir, ffmpeg=("ffmpeg",), workers=WORKERS, width=WIDTH, run=subprocess.run):
    """Write out_dir/contact-sheet.html and its frames; returns (path, frames, problems)."""
    entries, jobs = plan(timeline)
    problems = extract(jobs, rec_dir, os.path.join(out_dir, FRAMES), ffmpeg, workers, width, run)
    path = os.path.join(out_dir, PAGE)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(page(entries, timeline.get("scenario") or os.path.basename(os.path.normpath(rec_dir)), problems))
    return path, len(jobs), problems
