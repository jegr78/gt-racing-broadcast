#!/usr/bin/env python3
"""A terminal page for the walkthrough films: a command runs in a pty, a small emulator keeps
its screen, and a loopback page draws that screen as a terminal window.

`Screen` understands what the Telemetry Sender's `--tui` writes: printable UTF-8, CR, LF,
BS, TAB, cursor moves, erase, 256-colour SGR, the alternate screen, cursor visibility and
autowrap. Anything else is ignored.

    GET /         the terminal window, polling /screen every 100 ms
    GET /screen   {cols, rows, lines: [[[text, fg, bg, bold], ...], ...]}

    python3 tools/event-sim/terminal.py --title Terminal --cols 40 --rows 22 [--chrome phone] -- CMD [ARG ...]

POSIX only. Maintainer tool, not shipped."""
import argparse
import codecs
import html
import json
import os
import select
import signal
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fakes"))
import loopback_http  # noqa: E402

TAB = 8
KILL_AFTER_S = 3.0
READ_POLL_S = 0.1
# Makes the pty the command's controlling terminal, so a sent Ctrl+C reaches it; a SIGINT the
# host ignores (a backgrounded run) is reset, because a fresh terminal never hands that down.
_CTTY = ("import fcntl, os, signal, sys, termios\n"
         "if hasattr(termios, 'TIOCSCTTY'):\n"
         "    fcntl.ioctl(0, termios.TIOCSCTTY, 0)\n"
         "signal.signal(signal.SIGINT, signal.SIG_DFL)\n"
         "os.execvp(sys.argv[1], sys.argv[1:])\n")


class Screen:
    """The visible cells of a cols x rows terminal fed with the bytes a program writes."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self._lock = threading.Lock()
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._main = self._blank_grid()
        self._alt = None
        self._grid = self._main
        self.x = self.y = 0
        self._wrap_pending = False
        self.autowrap = True
        self.cursor_visible = True
        self._fg = self._bg = None
        self._bold = False
        self._saved = (0, 0)
        self._state, self._buf = "text", ""

    def _blank(self, bg=None):
        return (" ", None, bg, False)

    def _blank_grid(self):
        return [[self._blank()] * self.cols for _ in range(self.rows)]

    def feed(self, data):
        text = self._decoder.decode(data)
        with self._lock:
            for ch in text:
                self._step(ch)

    def grid(self):
        """Rows of (char, fg 0-255 or None, bg, bold) for the visible screen."""
        with self._lock:
            return [list(row) for row in self._grid]

    def text(self):
        return ["".join(cell[0] for cell in row) for row in self.grid()]

    def _step(self, ch):
        state = self._state
        if state == "text":
            if ch == "\x1b":
                self._state = "esc"
            elif ch == "\r":
                self.x, self._wrap_pending = 0, False
            elif ch == "\n":
                self._linefeed()
            elif ch == "\b":
                self.x, self._wrap_pending = max(0, self.x - 1), False
            elif ch == "\t":
                self.x, self._wrap_pending = min(self.cols - 1, (self.x // TAB + 1) * TAB), False
            elif ord(ch) >= 32 and ch != "\x7f":
                self._put(ch)
        elif state == "esc":
            self._state, self._buf = {"[": "csi", "]": "osc"}.get(ch, "charset" if ch in "()*+" else "text"), ""
        elif state == "csi":
            if "\x40" <= ch <= "\x7e":
                self._state = "text"
                self._csi(self._buf, ch)
            elif "\x20" <= ch <= "\x3f":
                self._buf += ch
        elif state == "osc":
            if ch == "\x07":
                self._state = "text"
            elif ch == "\x1b":
                self._state = "esc_end"
        else:
            self._state = "text"   # the charset designator or the ST's backslash

    def _put(self, ch):
        if self._wrap_pending:
            self.x, self._wrap_pending = 0, False
            self._linefeed()
        self._grid[self.y][self.x] = (ch, self._fg, self._bg, self._bold)
        if self.x < self.cols - 1:
            self.x += 1
        elif self.autowrap:
            self._wrap_pending = True

    def _linefeed(self):
        self._wrap_pending = False
        if self.y < self.rows - 1:
            self.y += 1
            return
        del self._grid[0]
        self._grid.append([self._blank()] * self.cols)

    def _erase(self, row, start, end):
        self._grid[row][start:end] = [self._blank(self._bg)] * (end - start)

    def _csi(self, buf, final):
        private = buf.startswith("?")
        try:
            params = [int(p) if p else None for p in buf.lstrip("?").split(";")]
        except ValueError:
            return
        first = params[0]
        if private:
            if final in "hl":
                for p in params:
                    self._mode(p, final == "h")
            return
        n = max(1, first or 1)
        if final in "Hf":
            col = params[1] if len(params) > 1 and params[1] else 1
            self.y = min(self.rows, max(1, first or 1)) - 1
            self.x = min(self.cols, max(1, col)) - 1
        elif final == "A":
            self.y = max(0, self.y - n)
        elif final == "B":
            self.y = min(self.rows - 1, self.y + n)
        elif final == "C":
            self.x = min(self.cols - 1, self.x + n)
        elif final == "D":
            self.x = max(0, self.x - n)
        elif final == "J":
            if first in (None, 0):
                self._erase(self.y, self.x, self.cols)
                for row in range(self.y + 1, self.rows):
                    self._erase(row, 0, self.cols)
            elif first == 2:
                for row in range(self.rows):
                    self._erase(row, 0, self.cols)
            return
        elif final == "K":
            if first in (None, 0):
                self._erase(self.y, self.x, self.cols)
            elif first == 2:
                self._erase(self.y, 0, self.cols)
            return
        elif final == "m":
            self._sgr([p or 0 for p in params])
            return
        else:
            return
        self._wrap_pending = False

    def _mode(self, p, on):
        if p == 1049:
            if on and self._alt is None:
                self._saved = (self.x, self.y)
                self._alt = self._grid = self._blank_grid()
            elif not on and self._alt is not None:
                self._alt, self._grid = None, self._main
                self.x, self.y = self._saved
            self._wrap_pending = False
        elif p == 25:
            self.cursor_visible = on
        elif p == 7:
            self.autowrap = on

    def _sgr(self, ps):
        i = 0
        while i < len(ps):
            p = ps[i]
            if p == 0:
                self._fg = self._bg = None
                self._bold = False
            elif p == 1:
                self._bold = True
            elif p == 22:
                self._bold = False
            elif p == 39:
                self._fg = None
            elif p == 49:
                self._bg = None
            elif 30 <= p <= 37:
                self._fg = p - 30
            elif 90 <= p <= 97:
                self._fg = p - 90 + 8
            elif 40 <= p <= 47:
                self._bg = p - 40
            elif 100 <= p <= 107:
                self._bg = p - 100 + 8
            elif p in (38, 48) and i + 1 < len(ps):
                if ps[i + 1] == 5 and i + 2 < len(ps):
                    if 0 <= ps[i + 2] <= 255:
                        if p == 38:
                            self._fg = ps[i + 2]
                        else:
                            self._bg = ps[i + 2]
                    i += 2
                elif ps[i + 1] == 2:
                    i += 4
            i += 1


def runs(row):
    """The row's cells as [text, fg, bg, bold] runs of equal style."""
    out = []
    for ch, fg, bg, bold in row:
        if out and out[-1][1:] == [fg, bg, bold]:
            out[-1][0] += ch
        else:
            out.append([ch, fg, bg, bold])
    return out


PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,">
<title>__TITLE__</title>
<style>
:root { --bar: #2b2b2e; --bar-text: #c8c8cc; --bg: #161618; }
html, body { margin: 0; height: 100%; background: var(--bg); overflow: hidden; }
#win { position: fixed; inset: 0; display: flex; flex-direction: column; background: var(--bg); }
#bar { flex: none; height: 30px; display: flex; align-items: center; justify-content: center;
       position: relative; background: var(--bar); border-bottom: 1px solid #0c0c0d;
       font: 600 13px -apple-system, "Segoe UI", system-ui, sans-serif; color: var(--bar-text); }
#dots { position: absolute; left: 12px; top: 0; bottom: 0; display: flex; align-items: center; gap: 8px; }
@media (max-width: 600px) { #dots { display: none; } }
#dots i { width: 12px; height: 12px; border-radius: 50%; display: block; }
#term { flex: 1; min-height: 0; padding: 10px; display: flex; justify-content: center;
        align-items: flex-start; }
canvas { display: block; }
</style></head>
<body><div id="win">
<div id="bar">__DOTS____TITLE__</div>
<div id="term"><canvas id="screen"></canvas></div>
</div>
<script>
const FONT = 'Menlo, "SF Mono", "DejaVu Sans Mono", "Liberation Mono", Consolas, monospace';
const LINE = 1.2, FG = "#d4d4d4", BG = "#161618";
const base = ["#000000", "#cd0000", "#00cd00", "#cdcd00", "#0000ee", "#cd00cd", "#00cdcd", "#e5e5e5",
              "#7f7f7f", "#ff0000", "#00ff00", "#ffff00", "#5c5cff", "#ff00ff", "#00ffff", "#ffffff"];
const palette = base.slice();
const hex = v => v.toString(16).padStart(2, "0");
const cube = [0, 95, 135, 175, 215, 255];
for (let i = 0; i < 216; i++) {
  palette.push("#" + hex(cube[Math.floor(i / 36)]) + hex(cube[Math.floor(i / 6) % 6]) + hex(cube[i % 6]));
}
for (let i = 0; i < 24; i++) { const g = hex(8 + 10 * i); palette.push("#" + g + g + g); }
// Box-drawing cells as the arms they draw from the centre: up, right, down, left.
const BOX = {"─": "0101", "│": "1010", "┌": "0110", "┐": "0011", "└": "1100",
             "┘": "1001", "├": "1110", "┤": "1011", "┬": "0111", "┴": "1101",
             "┼": "1111"};
const canvas = document.getElementById("screen"), term = document.getElementById("term");
const ctx = canvas.getContext("2d");
let data = null, last = "", busy = false, cell = null;

function fit() {
  if (!data) return;
  ctx.font = "100px " + FONT;
  const ratio = ctx.measureText("M".repeat(100)).width / 10000;
  const w = term.clientWidth - 20, h = term.clientHeight - 20;
  const cw = Math.max(3, Math.floor(Math.min(w / data.cols, h / data.rows * ratio / LINE)));
  const px = cw / ratio, ch = Math.floor(px * LINE);
  const dpr = window.devicePixelRatio || 1;
  canvas.style.width = cw * data.cols + "px";
  canvas.style.height = ch * data.rows + "px";
  canvas.width = Math.round(cw * data.cols * dpr);
  canvas.height = Math.round(ch * data.rows * dpr);
  cell = {cw, ch, px, dpr, key: data.cols + "x" + data.rows};
}

function box(arms, x, y, c) {
  const t = Math.max(1, Math.round(c.px / 12));
  const cx = Math.round(x + c.cw / 2 - t / 2), cy = Math.round(y + c.ch / 2 - t / 2);
  if (arms[0] === "1") ctx.fillRect(cx, y, t, cy - y + t);
  if (arms[2] === "1") ctx.fillRect(cx, cy, t, y + c.ch - cy);
  if (arms[3] === "1") ctx.fillRect(x, cy, cx - x + t, t);
  if (arms[1] === "1") ctx.fillRect(cx, cy, x + c.cw - cx, t);
}

function draw() {
  if (!cell || cell.key !== data.cols + "x" + data.rows) fit();
  const c = cell;
  ctx.setTransform(c.dpr, 0, 0, c.dpr, 0, 0);
  ctx.fillStyle = BG;
  ctx.fillRect(0, 0, c.cw * data.cols, c.ch * data.rows);
  ctx.textBaseline = "middle";
  data.lines.forEach((line, r) => {
    let col = 0;
    const y = r * c.ch;
    for (const [text, fg, bg, bold] of line) {
      const ink = fg === null ? FG : palette[fg];
      ctx.font = (bold ? "bold " : "") + c.px + "px " + FONT;
      for (const chr of text) {
        const x = col * c.cw;
        if (bg !== null) { ctx.fillStyle = palette[bg]; ctx.fillRect(x, y, c.cw, c.ch); }
        ctx.fillStyle = ink;
        if (chr === "█") ctx.fillRect(x, y, c.cw, c.ch);
        else if (BOX[chr]) box(BOX[chr], x, y, c);
        else if (chr !== " ") ctx.fillText(chr, x, y + c.ch / 2 + 1);
        col++;
      }
    }
  });
}

async function poll() {
  if (busy) return;
  busy = true;
  try {
    const r = await fetch("/screen", {cache: "no-store"});
    const text = await r.text();
    if (text !== last) { last = text; data = JSON.parse(text); draw(); }
  } catch (e) {
    /* the command ended and the page server is gone */
  } finally {
    busy = false;
  }
}
addEventListener("resize", () => { cell = null; if (data) draw(); });
setInterval(poll, 100);
poll();
</script></body></html>
"""


CHROMES = ("mac", "phone")
_DOTS = ('<span id="dots"><i style="background:#ff5f57"></i><i style="background:#febc2e"></i>'
         '<i style="background:#28c840"></i></span>')


def page_html(title, chrome="mac"):
    """The terminal page: `mac` draws a desktop window with its three buttons, `phone` a plain
    app title bar."""
    return PAGE.replace("__DOTS__", _DOTS if chrome == "mac" else "").replace("__TITLE__", html.escape(title))


class TerminalPage(loopback_http.LoopbackServer):
    """`argv` in a cols x rows pty, served as a terminal window titled `title`."""

    def __init__(self, argv, title, cols, rows, env=None, chrome="mac"):
        if chrome not in CHROMES:
            raise ValueError(f"chrome is one of {', '.join(CHROMES)}, not {chrome!r}")
        super().__init__()
        self.chrome = chrome
        self.argv, self.title, self.cols, self.rows = list(argv), title, cols, rows
        self.extra_env = dict(env or {})
        self.screen = Screen(cols, rows)
        self.proc = None
        self._master = None
        self._reader = None
        self._closing = threading.Event()

    def start(self):
        import fcntl
        import struct
        import termios
        master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", self.rows, self.cols, 0, 0))
        env = {k: v for k, v in os.environ.items() if k not in ("COLUMNS", "LINES")}
        env = {k: v for k, v in env.items() if k not in ("LANG", "LC_ALL", "LC_CTYPE")}
        env.update(self.extra_env)
        env["TERM"] = "xterm-256color"
        env.setdefault("LANG", "en_US.UTF-8")    # a phone terminal is UTF-8; a bare ssh session is not
        try:
            self.proc = subprocess.Popen([sys.executable, "-c", _CTTY] + self.argv,
                                         stdin=slave, stdout=slave, stderr=slave, env=env,
                                         start_new_session=True, close_fds=True)
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        self._master = master
        self._reader = threading.Thread(target=self._read, name="terminal-pty", daemon=True)
        self._reader.start()
        super().start()
        return self.http_url + "/"

    def _read(self):
        while not self._closing.is_set():
            try:
                if not select.select([self._master], [], [], READ_POLL_S)[0]:
                    continue
                data = os.read(self._master, 65536)
            except OSError:
                return   # EIO once the command and its children closed the pty
            if not data:
                return
            self.screen.feed(data)

    def send(self, data):
        os.write(self._master, data)

    def wait(self, timeout):
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self._signal(signal.SIGTERM)
                if self.wait(KILL_AFTER_S) is None:
                    self._signal(signal.SIGKILL)
                    self.proc.wait()
            self._signal(signal.SIGKILL)   # a child left behind in the session
        self.stop()
        self._closing.set()
        if self._reader is not None:
            self._reader.join()        # it polls the flag, so the fd is free before it closes
        if self._master is not None:
            os.close(self._master)
            self._master = None

    def _signal(self, sig):
        try:
            os.killpg(self.proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass   # the session has already ended

    def route(self, method, path, query, headers, body):
        if method == "GET" and path == "/":
            return 200, "text/html; charset=utf-8", page_html(self.title, self.chrome).encode(), {"Cache-Control": "no-store"}
        if method == "GET" and path == "/screen":
            body = {"cols": self.cols, "rows": self.rows,
                    "lines": [runs(row) for row in self.screen.grid()]}
            return 200, "application/json", json.dumps(body).encode(), {"Cache-Control": "no-store"}
        return loopback_http.json_reply({"error": "not found"}, 404)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run a command in a pty and serve its screen as a terminal page.")
    ap.add_argument("--title", default="Terminal", help="the window title")
    ap.add_argument("--cols", type=int, default=80, help="terminal columns")
    ap.add_argument("--rows", type=int, default=24, help="terminal rows")
    ap.add_argument("--chrome", choices=CHROMES, default="mac",
                    help="mac: a desktop window with its buttons, phone: a plain app title bar")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="-- CMD [ARG ...]")
    args = ap.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        ap.error("no command given")
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with TerminalPage(command, args.title, args.cols, args.rows, chrome=args.chrome) as page:
        print(page.start(), flush=True)
        try:
            page.proc.wait()
            input("command ended, Enter closes the page ")
        except (KeyboardInterrupt, EOFError):
            pass   # Ctrl+C, SIGTERM or no stdin: close the page


if __name__ == "__main__":
    main()
