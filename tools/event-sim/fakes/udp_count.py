#!/usr/bin/env python3
"""A stand-in for SimHub in the sender film: it counts the packets a sender forwards to
a UDP port and prints the count once a second.

    python3 tools/event-sim/fakes/udp_count.py --port 20777

Maintainer tool, not shipped."""
import argparse
import socket
import time


def main(argv=None):
    ap = argparse.ArgumentParser(description="Count the UDP packets that arrive on a port.")
    ap.add_argument("--port", type=int, required=True, help="UDP port to receive on")
    ap.add_argument("--bind", default="127.0.0.1", help="address to receive on")
    args = ap.parse_args(argv)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.bind, args.port))
    sock.settimeout(0.2)
    print(f"SimHub stand-in: listening on UDP {args.bind}:{args.port}", flush=True)
    total, last, mark = 0, 0, time.monotonic()
    try:
        while True:
            try:
                sock.recv(4096)
                total += 1
            except TimeoutError:
                pass  # no packet in this slice, the count still prints
            now = time.monotonic()
            if now - mark >= 1.0:
                rate = round((total - last) / (now - mark))
                print(f"received {total} packets, {rate} packets per second", flush=True)
                last, mark = total, now
    except KeyboardInterrupt:
        pass  # Ctrl+C ends the count
    finally:
        sock.close()


if __name__ == "__main__":
    main()
