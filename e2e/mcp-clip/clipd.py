#!/usr/bin/env python3
"""The peer's clipboard for the test: sets it from /work/run/clip/peer-set, and keeps its current
text in /work/run/clip/peer-now."""
import os, subprocess, time

D = "/work/run/clip"
log = open("/work/logs/peer-clip.log", "a", buffering=1)
last = None
while True:
    os.makedirs(D, exist_ok=True)
    req = os.path.join(D, "peer-set")
    if os.path.exists(req):
        with open(req, "rb") as f:
            text = f.read()
        subprocess.run(["xclip", "-selection", "clipboard"], input=text, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=10)
        os.remove(req)
        log.write(f"{time.strftime('%H:%M:%S', time.gmtime())} set {text!r}\n")
    try:
        now = subprocess.run(["xclip", "-selection", "clipboard", "-o"], capture_output=True,
                             timeout=5).stdout
    except subprocess.TimeoutExpired:
        now = b"<timeout>"
    if now != last:
        log.write(f"{time.strftime('%H:%M:%S', time.gmtime())} now {now!r}\n")
        last = now
    tmp = os.path.join(D, "peer-now.tmp")
    with open(tmp, "wb") as f:
        f.write(now)
    os.replace(tmp, os.path.join(D, "peer-now"))
    time.sleep(0.4)
