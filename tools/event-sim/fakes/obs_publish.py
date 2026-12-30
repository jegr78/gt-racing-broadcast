"""The simulated OBS's stream output: ffmpeg publishes a test picture and tone over RTMP
to the server OBS was set to, between StartStream and StopStream. Loopback only.

It is no picture of the program. The output comes back by itself when the server drops
it, as OBS reconnects."""
import ipaddress
import subprocess
import threading
from urllib.parse import urlsplit

RETRY_S = 1.0
STOP_S = 5.0


def target(settings):
    """The RTMP URL of OBS's stream service `settings`; ValueError off loopback."""
    server = str((settings or {}).get("server") or "")
    parts = urlsplit(server)
    try:
        loopback = ipaddress.ip_address(parts.hostname or "").is_loopback
    except ValueError:
        loopback = False
    if parts.scheme != "rtmp" or not loopback or "@" in parts.netloc:
        raise ValueError("the simulated OBS streams only to an rtmp:// server on 127.0.0.1")
    return f"{server.rstrip('/')}/{settings.get('key') or ''}"


def argv(ffmpeg, url):
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error",
            "-re", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30",
            "-re", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1", "-pix_fmt", "yuv420p", "-g", "60",
            "-c:a", "aac", "-ac", "2", "-f", "flv", url]


class RtmpPublisher:
    def __init__(self, ffmpeg="ffmpeg", popen=subprocess.Popen, retry_s=RETRY_S):
        self.ffmpeg, self._popen, self.retry_s = ffmpeg, popen, retry_s
        self._stop = None          # the running output's stop event
        self._thread = None
        self.starts = 0            # ffmpeg processes started: 1 is an output that never dropped

    def start(self, settings):
        url = target(settings)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(url, self._stop), daemon=True)
        self._thread.start()

    def stop(self, wait=False):
        """End the output; with `wait`, return once its ffmpeg is gone."""
        if self._stop is not None:
            self._stop.set()
        if wait and self._thread is not None:
            self._thread.join(STOP_S + 2)

    def _run(self, url, stop):
        while not stop.is_set():
            self.starts += 1
            proc = self._popen(argv(self.ffmpeg, url), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            while proc.poll() is None and not stop.wait(0.1):
                pass
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(STOP_S)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            stop.wait(self.retry_s)
