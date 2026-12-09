#!/usr/bin/env python3
"""The event simulation's terminal page: the screen emulator and the page that films a
command's pty. The pty tests skip on Windows.
Run: python3 tests/test_event_sim_terminal.py"""
import importlib.util
import io
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools", "event-sim"))
import terminal  # noqa: E402

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def _sender():
    spec = importlib.util.spec_from_file_location(
        "racecast_sender", os.path.join(ROOT, "src", "relay", "racecast-sender.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _snapshot():
    return {"speed_mps": 52.0, "gear": 4, "tyre_now": [84.0, 92.0, 66.0, 97.0],
            "tyre_band_now": ["optimal", "hot", "cold", "critical"],
            "fuel": {"level": 42.3, "capacity": 100.0, "per_lap": 3.1, "laps_left": 13.6,
                     "time_left_s": 1265.0},
            "delta_s": -0.42, "ref_s": 92.415, "last_s": 93.102, "best_s": 92.415, "avg_s": 93.01,
            "position": 3, "car_count": 16, "lap": 5, "total_laps": 12}


def _fetch(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read()


def t_plain_lines_print_and_scroll_at_the_bottom():
    s = terminal.Screen(10, 3)
    s.feed(b"one\r\ntwo\r\nthree\r\nfour")
    assert [line.rstrip() for line in s.text()] == ["two", "three", "four"], s.text()
    s = terminal.Screen(4, 2)
    s.feed(b"abcdef")
    assert s.text() == ["abcd", "ef  "], f"autowrap carries the fifth character on: {s.text()}"
    s.feed(b"\x08\x08X\tY")
    assert s.text()[1] == "Xf Y", f"BS steps back, TAB stops at the last column: {s.text()}"


def t_cursor_position_and_erase():
    s = terminal.Screen(6, 3)
    s.feed(b"aaaaaa\x1b[2;1Hbbbbbb\x1b[3;1Hcccccc")
    s.feed(b"\x1b[2;3H\x1b[K")
    assert s.text() == ["aaaaaa", "bb    ", "cccccc"], f"K erases to the line end: {s.text()}"
    s.feed(b"\x1b[1;5H\x1b[2K\x1b[3;2f\x1b[0J")
    assert s.text() == ["      ", "bb    ", "c     "], f"2K clears the line, 0J to the end: {s.text()}"
    s.feed(b"\x1b[3;3HZ\x1b[AY\x1b[3D\x1b[BW\x1b[2CV")
    assert s.text()[1:] == ["bb Y  ", "cWZ V "], f"A B C D move the cursor: {s.text()}"
    s.feed(b"\x1b[2J")
    assert s.text() == [" " * 6] * 3, f"2J clears the screen: {s.text()}"


def t_sgr_256_colours_and_reset():
    s = terminal.Screen(8, 1)
    s.feed(b"\x1b[38;5;208ma\x1b[48;5;17;1mb\x1b[22mc\x1b[39md\x1b[49me\x1b[31mf\x1b[95mg\x1b[0mh")
    cells = [(c, fg, bg, bold) for c, fg, bg, bold in s.grid()[0]]
    assert cells == [("a", 208, None, False), ("b", 208, 17, True), ("c", 208, 17, False),
                     ("d", None, 17, False), ("e", None, None, False), ("f", 1, None, False),
                     ("g", 13, None, False), ("h", None, None, False)], cells


def t_unknown_sequences_are_ignored():
    s = terminal.Screen(6, 1)
    s.feed(b"a\x1b[5nb\x1b]0;title\x07c\x1b(Bd")
    assert s.text() == ["abcd  "], s.text()


def t_alternate_screen_draws_and_gives_the_main_screen_back():
    s = terminal.Screen(8, 2)
    s.feed(b"$ run\r\n")
    s.feed(b"\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[1;1Hdashboard!!")
    assert s.text() == ["dashboa!", " " * 8], f"no autowrap on the alternate screen: {s.text()}"
    s.feed(b"\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
    assert [line.rstrip() for line in s.text()] == ["$ run", ""], s.text()
    s.feed(b"x")
    assert s.text()[1].rstrip() == "x", f"the cursor is back where it left the main screen: {s.text()}"


def t_utf8_split_across_feeds():
    s = terminal.Screen(4, 1)
    data = "─█".encode()
    s.feed(data[:2])
    s.feed(data[2:])
    assert s.text() == ["─█  "], s.text()


def t_the_senders_tui_comes_out_as_it_rendered():
    snd = _sender()
    out = io.StringIO()
    tui = snd.Tui(out, size_fn=lambda: (40, 22), utf8=True)
    tui.start()
    tui.frame(_snapshot())
    s = terminal.Screen(40, 22)
    s.feed(out.getvalue().encode())
    want = [_ANSI.sub("", line) for line in tui.render(_snapshot(), 40, 22, [])]
    assert s.text() == want, "\n".join(s.text()) + "\n---\n" + "\n".join(want)
    colours = {fg for row in s.grid() for _, fg, _, _ in row}
    assert {snd.TUI_LINE, snd.TUI_GREEN, snd.TUI_LABEL} <= colours, f"256-colour cells: {colours}"
    tui.stop()
    s2 = terminal.Screen(40, 22)
    s2.feed(b"$ sender\r\n" + out.getvalue().encode())
    assert s2.text()[0].rstrip() == "$ sender", f"stop gives the main screen back: {s2.text()[:2]}"


def t_runs_merge_equal_styles():
    s = terminal.Screen(5, 1)
    s.feed(b"ab\x1b[38;5;2mcd\x1b[0m")
    assert terminal.runs(s.grid()[0]) == [["ab", None, None, False], ["cd", 2, None, False],
                                          [" ", None, None, False]], terminal.runs(s.grid()[0])


def t_the_page_serves_the_commands_screen_and_leaves_no_child():
    if os.name == "nt":
        print("skip: no pty on Windows")
        return
    page = terminal.TerminalPage(["printf", "hello\\n"], "Terminal", 20, 5)
    url = page.start()
    try:
        assert re.fullmatch(r"http://127\.0\.0\.1:\d+/", url), url
        assert page.wait(5) == 0, "printf exits"
        deadline = time.monotonic() + 5
        while True:
            screen = json.loads(_fetch(url + "screen"))
            line0 = "".join(run[0] for run in screen["lines"][0])
            if line0.rstrip() == "hello" or time.monotonic() > deadline:
                break
            time.sleep(0.05)
        assert (screen["cols"], screen["rows"]) == (20, 5) and line0.rstrip() == "hello", screen
        html = _fetch(url).decode()
        assert "<title>Terminal</title>" in html and "/screen" in html, html[:200]
        pid = page.proc.pid
    finally:
        page.close()
    try:
        os.waitpid(pid, os.WNOHANG)
        raise AssertionError("the child is still waitable after close()")
    except ChildProcessError:
        pass
    try:
        _fetch(url + "screen")
        raise AssertionError("the server is still up after close()")
    except OSError:
        pass



def t_the_command_runs_in_a_utf8_locale_whatever_the_host_session_has():
    if os.name == "nt":
        print("skip: no pty on Windows")
        return
    old = {k: os.environ.get(k) for k in ("LANG", "LC_ALL", "LC_CTYPE")}
    os.environ.update({"LANG": "C", "LC_ALL": "C", "LC_CTYPE": "C"})
    try:
        page = terminal.TerminalPage(["sh", "-c", 'printf "%s|%s\\n" "$LANG" "${LC_ALL}${LC_CTYPE}"'], "T", 40, 3)
        url = page.start()
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    try:
        page.wait(5)
        deadline = time.monotonic() + 5
        while True:
            line0 = "".join(run[0] for run in json.loads(_fetch(url + "screen"))["lines"][0]).rstrip()
            if line0 or time.monotonic() > deadline:
                break
            time.sleep(0.05)
        assert line0 == "en_US.UTF-8|", f"the sender must draw its UTF-8 box lines: {line0!r}"
    finally:
        page.close()


def t_ctrl_c_ends_the_command_also_when_the_host_ignores_sigint():
    if os.name == "nt":
        print("skip: no pty on Windows")
        return
    import signal
    waits = "import time\nprint('ready', flush=True)\ntime.sleep(30)"
    old = signal.signal(signal.SIGINT, signal.SIG_IGN)   # what `cmd &` in a script hands down
    try:
        page = terminal.TerminalPage([sys.executable, "-c", waits], "T", 20, 3)
        page.start()
    finally:
        signal.signal(signal.SIGINT, old)
    try:
        deadline = time.monotonic() + 5
        while "ready" not in page.screen.text()[0] and time.monotonic() < deadline:
            time.sleep(0.05)
        assert "ready" in page.screen.text()[0], page.screen.text()
        page.send(b"\x03")
        assert page.wait(5) is not None, "Ctrl+C in the terminal ends the command like in a fresh terminal"
    finally:
        page.close()


def t_close_ends_a_command_that_ignores_sigterm():
    if os.name == "nt":
        print("skip: no pty on Windows")
        return
    stubborn = ("import signal, time, os, sys\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "size = os.get_terminal_size(0)\n"
                "print(os.environ['TERM'], size.columns, size.lines, flush=True)\n"
                "time.sleep(60)")
    page = terminal.TerminalPage([sys.executable, "-c", stubborn], "Termux", 33, 7)
    page.start()
    try:
        deadline = time.monotonic() + 5
        while page.screen.text()[0].strip() == "" and time.monotonic() < deadline:
            time.sleep(0.05)
        assert page.screen.text()[0].split() == ["xterm-256color", "33", "7"], page.screen.text()
        t0 = time.monotonic()
    finally:
        page.close()
    assert page.proc.returncode is not None and time.monotonic() - t0 < 6, "SIGKILL after 3 s"


def t_the_phone_chrome_draws_a_title_bar_without_window_buttons():
    mac = terminal.page_html("a-Shell", "mac")
    phone = terminal.page_html("a-Shell", "phone")
    assert "#ff5f57" in mac and 'id="dots"' in mac, "the desktop window keeps its three buttons"
    assert "#ff5f57" not in phone and 'id="dots"' not in phone, "a phone app has no window buttons"
    assert ">a-Shell</div>" in phone, "the phone bar still names the app"
    try:
        terminal.TerminalPage(["true"], "T", 20, 5, chrome="tablet")
        raise AssertionError("an unknown chrome is refused")
    except ValueError:
        pass


def t_the_page_floors_the_row_height_so_the_last_row_fits():
    fit = terminal.PAGE[terminal.PAGE.index("function fit()"):terminal.PAGE.index("function box(")]
    assert "ch = Math.floor(px * LINE)" in fit and "Math.round(px * LINE)" not in fit, \
        "a rounded-up row height makes the canvas taller than #term and cuts the last row"


def t_close_ends_a_child_left_in_the_session_before_it_closes_the_pty():
    if os.name == "nt":
        print("skip: no pty on Windows")
        return
    stays = "import signal, time; signal.signal(signal.SIGHUP, signal.SIG_IGN); print(flush=True); time.sleep(60)"
    spawn = ("import subprocess, sys\n"
             f"p = subprocess.Popen([sys.executable, '-c', {stays!r}], stdout=subprocess.PIPE)\n"
             "p.stdout.readline()\n"
             "print('child', p.pid, flush=True)")
    page = terminal.TerminalPage([sys.executable, "-c", spawn], "Terminal", 30, 4)
    page.start()
    child = None
    try:
        assert page.wait(10) == 0, "the command exits and leaves its child"
        deadline = time.monotonic() + 5
        while child is None and time.monotonic() < deadline:
            found = re.search(r"child (\d+)", page.screen.text()[0])
            child = int(found.group(1)) if found else None
            time.sleep(0.05)
        assert child, page.screen.text()
        page.close()
        assert not page._reader.is_alive(), "the reader ended before the pty closed"
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and _alive(child):
            time.sleep(0.05)
        assert not _alive(child), "close() kills what the command left in its session"
    finally:
        if child and _alive(child):
            os.kill(child, 9)


def t_close_returns_while_a_process_outside_the_session_holds_the_pty():
    if os.name == "nt":
        print("skip: no pty on Windows")
        return
    import threading
    away = "import os, sys, time; os.setsid(); print(flush=True); time.sleep(60)"
    spawn = ("import subprocess, sys\n"
             f"p = subprocess.Popen([sys.executable, '-c', {away!r}], stdout=subprocess.PIPE)\n"
             "p.stdout.readline()\n"
             "print('child', p.pid, flush=True)")
    page = terminal.TerminalPage([sys.executable, "-c", spawn], "Terminal", 30, 4)
    page.start()
    child = None
    try:
        assert page.wait(10) == 0
        deadline = time.monotonic() + 5
        while child is None and time.monotonic() < deadline:
            found = re.search(r"child (\d+)", page.screen.text()[0])
            child = int(found.group(1)) if found else None
            time.sleep(0.05)
        assert child and _alive(child), page.screen.text()
        closer = threading.Thread(target=page.close, daemon=True)
        closer.start()
        closer.join(10)
        assert not closer.is_alive(), "close() returns although another session still holds the pty"
        assert not page._reader.is_alive(), "the reader stopped before the pty closed"
    finally:
        if child and _alive(child):
            os.kill(child, 9)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
