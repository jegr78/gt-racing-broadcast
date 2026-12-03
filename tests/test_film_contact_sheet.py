#!/usr/bin/env python3
"""The contact sheet of a record run (tools/film-contact-sheet.py): which frame of which
recording each captioned step shows, and the page from a tiny recording made with ffmpeg
(skipped without ffmpeg, like the film's stage tests).
Run: python3 tests/test_film_contact_sheet.py"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools", "event-video"))
import contact_sheet as cs  # noqa: E402

_spec = importlib.util.spec_from_file_location("film_contact_sheet", os.path.join(ROOT, "tools", "film-contact-sheet.py"))
cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cli)
_spec = importlib.util.spec_from_file_location("build_event_video", os.path.join(ROOT, "tools", "build-event-video.py"))
film = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(film)

RED, BLUE = (255, 0, 0), (0, 0, 255)


def _step(sid, role, start, end, **extra):
    return {"id": sid, "role": role, "action": "x", "status": "ok", "start": start, "acted": start + 0.1, "end": end,
            **extra}


def timeline():
    """The program started 1 s before the engine, the director's page 2 s after it; each
    recording is red for its first 3 s, then blue."""
    return {"scenario": "fixture", "steps": [
        _step("boot", "api", 0.0, 0.5),
        _step("early", "director", 1.0, 1.5, chapter="Start", caption="Before the panel opened"),
        _step("quiet", "api", 2.0, 2.2),
        _step("program_blue", "director", 3.0, 3.5, caption="The program turned blue", focus=["program", "director"]),
        _step("panel_blue", "race_control", 5.0, 5.5, chapter="Later", caption="The panel <b>turned</b> blue",
              focus=["director"], status="failed"),
    ], "recordings": [
        {"view": "program", "kind": "program", "file": "program/run.mkv", "size": None, "start": -1.0},
        {"view": "director", "kind": "page", "file": "pages/director/page@1.webm", "size": None, "start": 2.0},
    ]}


def t_each_captioned_step_shows_the_program_and_its_focus_at_its_end():
    entries, jobs = cs.plan(timeline())
    assert [e["id"] for e in entries] == ["early", "program_blue", "panel_blue"], "captioned steps only"
    assert [e["chapter"] for e in entries] == ["Start", "Start", "Later"], "a step keeps the chapter it runs in"
    views = [[f["view"] for f in e["frames"]] for e in entries]
    assert views == [["program", "director"], ["program", "director"], ["program", "director"]], \
        f"the program first, then the focus or the step's own role: {views}"
    offsets = [[f.get("offset") for f in e["frames"]] for e in entries]
    assert offsets == [[2.5, None], [4.5, 1.5], [6.5, 3.5]], \
        f"engine time minus the recording's start, at the step's end; no page before it opened: {offsets}"
    assert len(jobs) == 5 and len(set(jobs.values())) == 5, jobs


def t_a_frame_is_taken_once_however_many_steps_show_it():
    tl = timeline()
    tl["steps"].append(_step("again", "director", 5.2, 5.5, caption="The same moment", focus=["director"]))
    entries, jobs = cs.plan(tl)
    images = [f["image"] for e in entries[-2:] for f in e["frames"]]
    assert images[:2] == images[2:] and len(jobs) == 5, f"one seek per distinct frame: {images}"


def t_a_page_closed_during_its_step_shows_its_last_frame_and_one_closed_before_none():
    recs = [{"view": "director", "file": "a.webm", "start": 2.0, "end": 10.0},
            {"view": "director", "file": "b.webm", "start": 20.0}]
    assert cs.recording_at(recs, "director", 11.0, since=9.0) == (recs[0], 7.5), "closed while the step ran"
    assert cs.recording_at(recs, "director", 11.0, since=10.5) is None, "closed before the step began"
    assert cs.recording_at(recs, "director", 21.0, since=20.5) == (recs[1], 1.0), "a reopened page's own recording"
    assert cs.recording_at(recs, "program", 5.0) is None, "a run without --obs real has no program"


def t_the_seek_comes_before_the_input_and_the_frame_is_scaled():
    argv = cs.extract_argv(["ffmpeg"], "in.mkv", 12.3456, "out.jpg")
    assert argv.index("-ss") < argv.index("-i") and argv[argv.index("-ss") + 1] == "12.346", argv
    assert "scale=640:-2" in argv and argv[argv.index("-frames:v") + 1] == "1", argv


def t_the_page_escapes_captions_and_marks_failed_steps_and_missing_frames():
    entries, _ = cs.plan(timeline())
    text = cs.page(entries, "fixture <x>", problems={"0001-program.jpg": "no frame at 2.5s"})
    assert "The panel &lt;b&gt;turned&lt;/b&gt; blue" in text and "<b>turned" not in text, "captions are text"
    assert "fixture &lt;x&gt;" in text and 'class="step failed"' in text, "the failed step stands out"
    assert "no frame at 2.5s" in text and "not recorded at this moment" in text, \
        "a missing frame says why instead of a broken image"
    assert text.count("<h2>") == 2, "one heading per chapter"


def t_the_film_build_points_to_the_contact_sheet_before_it_renders():
    with tempfile.TemporaryDirectory() as tmp:
        rec = os.path.join(tmp, "rec")
        os.makedirs(rec)
        with open(os.path.join(rec, "timeline.json"), "w", encoding="utf-8") as fh:
            json.dump(timeline(), fh)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            code = film.main([rec, "--plan-only", "--out", os.path.join(tmp, "out")])
    assert code == 0 and f"tools/film-contact-sheet.py {rec}" in said.getvalue(), said.getvalue()


def _missing(what):
    print(f"  ({what} unavailable; the contact sheet runs where ffmpeg is installed)")


def _make(path, codec):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    graph = ("color=c=red:s=160x90:r=10:d=3[a];color=c=blue:s=160x90:r=10:d=4[b];[a][b]concat=n=2:v=1:a=0")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-filter_complex", graph, *codec, path], check=True,
                   capture_output=True, text=True, errors="replace")


def _colour(path):
    done = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-"], check=True, capture_output=True)
    return tuple(done.stdout[:3])


def _near(got, want):
    return all(abs(a - b) <= 40 for a, b in zip(got, want, strict=True))


def t_the_contact_sheet_of_a_tiny_recording_shows_each_view_at_its_moment():
    if shutil.which("ffmpeg") is None:
        _missing("ffmpeg")
        return
    with tempfile.TemporaryDirectory() as tmp:
        rec, out = os.path.join(tmp, "rec"), os.path.join(tmp, "out")
        _make(os.path.join(rec, "program", "run.mkv"), ["-c:v", "mpeg4", "-g", "30"])
        _make(os.path.join(rec, "pages", "director", "page@1.webm"), ["-c:v", "libvpx", "-g", "30", "-b:v", "200k"])
        with open(os.path.join(rec, "timeline.json"), "w", encoding="utf-8") as fh:
            json.dump(timeline(), fh)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            code = cli.main([rec, "--out", out])
        assert code == 0, said.getvalue()
        entries, jobs = cs.plan(timeline())
        colours = {f["image"]: _colour(os.path.join(out, cs.FRAMES, f["image"]))
                   for e in entries for f in e["frames"] if f["image"]}
        want = [[RED], [BLUE, RED], [BLUE, BLUE]]
        got = [[colours[f["image"]] for f in e["frames"] if f["image"]] for e in entries]
        assert all(_near(g, w) for gs, ws in zip(got, want, strict=True) for g, w in zip(gs, ws, strict=True)), \
            f"each frame is its recording at the step's moment less the recording's start: {got}"
        with open(os.path.join(out, cs.PAGE), encoding="utf-8") as fh:
            text = fh.read()
        assert all(f'src="{cs.FRAMES}/{name}"' in text for name in jobs.values()), "the page shows every frame"
        assert "5 frames" in said.getvalue(), said.getvalue()



def t_a_moment_past_the_files_end_shows_its_last_frame():
    if shutil.which("ffmpeg") is None:
        _missing("ffmpeg")
        return
    tl = {"scenario": "fixture", "steps": [_step("late", "director", 9.0, 9.3, caption="The page closes")],
          "recordings": [{"view": "director", "kind": "page", "file": "pages/director/page@1.webm", "size": None,
                          "start": 2.0, "end": 9.4}]}
    with tempfile.TemporaryDirectory() as tmp:
        rec, out = os.path.join(tmp, "rec"), os.path.join(tmp, "out")
        _make(os.path.join(rec, "pages", "director", "page@1.webm"), ["-c:v", "libvpx", "-g", "30", "-b:v", "200k"])
        with open(os.path.join(rec, "timeline.json"), "w", encoding="utf-8") as fh:
            json.dump(tl, fh)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            code = cli.main([rec, "--out", out])
        assert code == 0, f"the timeline's end lies past the 7 s file, its last frame stands in: {said.getvalue()}"
        (_, name), = cs.plan(tl)[1].items()
        assert _near(_colour(os.path.join(out, cs.FRAMES, name)), BLUE), "the file's last frame"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
