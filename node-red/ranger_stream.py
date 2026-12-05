#!/usr/bin/env python3
"""Emit one base64 JPEG line per second from a named RTSP environment variable."""
import base64
import os
import signal
import subprocess
import sys
import time


def stop(_signal, _frame):
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
url = os.environ.get(sys.argv[1])
if not url:
    sys.exit("Ranger stream URL is missing")

while True:
    command = [
        "/usr/bin/ffmpeg", "-nostdin", "-loglevel", "error",
        "-rtsp_transport", "tcp", "-timeout", "5000000", "-i", url,
        "-an", "-vf", "fps=1", "-threads", "1", "-c:v", "mjpeg",
        "-f", "mpjpeg", "pipe:1",
    ]
    child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        stream = child.stdout
        last_frame = 0.0
        for line in stream:
            if not line.lower().startswith(b"content-length:"):
                continue
            length = int(line.split(b":", 1)[1])
            if not 0 < length <= 2_000_000 or stream.readline() != b"\r\n":
                break
            jpeg = stream.read(length)
            if len(jpeg) != length:
                break
            now = time.monotonic()
            if now - last_frame >= 0.8:
                sys.stdout.buffer.write(base64.b64encode(jpeg) + b"\n")
                sys.stdout.buffer.flush()
                last_frame = now
    finally:
        stream.close()
        if child.poll() is None:
            child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    print("Ranger stream interrupted; reconnecting.", file=sys.stderr, flush=True)
    time.sleep(3)
