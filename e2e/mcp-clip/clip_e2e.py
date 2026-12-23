"""Does clipboard sync run on a session an agent controls?

Under agent control, and again after the user takes control back: the controller copies text (does
the peer's clipboard get it?) and the peer copies text (does the controller's clipboard get it?).
EXPECT=paused: no sync under agent control. EXPECT=synced: the behaviour before the change.
Run from the controller container; clipd.py in the peer container serves /work/run/clip.
"""
import argparse
import json
import os
import secrets
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import driver as d  # noqa: E402

CLIP = "/work/run/clip"
TYPED = "/work/logs/typed.log"
EXPECT = os.environ.get("EXPECT", "paused")


def write_config(ip, key, peer, pwhash):
    c = d.config_dir()
    os.makedirs(os.path.join(c, "peers"), exist_ok=True)
    with open(os.path.join(c, "RustDesk2.toml"), "w") as f:
        f.write("[options]\n"
                f"custom-rendezvous-server = '{ip}:31216'\n"
                f"relay-server = '{ip}:31217'\n"
                f"key = '{key}'\n"
                "enable-lan-discovery = 'N'\n")
    with open(os.path.join(c, "RustDesk_local.toml"), "w") as f:
        f.write("[options]\nallow-mcp-server = 'Y'\n")
    with open(os.path.join(c, "peers", f"{peer}.toml"), "w") as f:
        f.write("password = [" + ", ".join(str(b) for b in bytes.fromhex(pwhash)) + "]\n\n"
                "[info]\nusername = 'ubuntu'\nhostname = 'peer'\nplatform = 'Linux'\n")


def ctl_set(text):
    subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode(),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)


def ctl_get():
    try:
        return subprocess.run(["xclip", "-selection", "clipboard", "-o"], capture_output=True,
                              timeout=5).stdout.decode(errors="replace")
    except subprocess.TimeoutExpired:
        return "<timeout>"


def peer_set(text):
    tmp = os.path.join(CLIP, "peer-set.tmp")
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, os.path.join(CLIP, "peer-set"))
    for _ in range(40):
        if not os.path.exists(os.path.join(CLIP, "peer-set")):
            return True
        time.sleep(0.25)
    return False


def peer_get():
    try:
        with open(os.path.join(CLIP, "peer-now"), "rb") as f:
            return f.read().decode(errors="replace")
    except OSError:
        return "<none>"


def arrives(get, text, timeout):
    end = time.time() + timeout
    now = get()
    while time.time() < end and now != text:
        time.sleep(0.5)
        now = get()
    return now == text, now


def both_ways(tag, expect_sync, wait):
    """Copy on each side in turn; returns what was observed. Where sync is expected, a copy that does
    not arrive is repeated with new text, as a user would copy again, and the attempts are recorded."""
    tries = 3
    for n in range(1, tries + 1):
        c = f"copied-on-controller-{tag}-{secrets.token_hex(3)}"
        ctl_set(c)
        got, now = arrives(peer_get, c, wait)
        if got:
            break
        d.log(f"{tag}: controller copy {n} did not reach the peer in {wait}s")
    d.step(f"{tag}: text copied on the controller {'reaches' if expect_sync else 'does not reach'} "
           "the peer's clipboard", got == expect_sync,
           f"copy {n} of {tries}; peer clipboard after {wait}s: {now!r}")
    for n in range(1, tries + 1):
        p = f"copied-on-peer-{tag}-{secrets.token_hex(3)}"
        took = peer_set(p)
        ok, now = arrives(peer_get, p, 5)
        if not (took and ok):
            d.step(f"{tag}: the peer's own copy is on its clipboard", False, repr(now))
        before = ctl_get()
        got2, now = arrives(ctl_get, p, wait)
        if got2:
            break
        d.log(f"{tag}: peer copy {n} did not reach the controller in {wait}s")
    d.step(f"{tag}: text copied on the peer {'reaches' if expect_sync else 'does not reach'} "
           "the controller's clipboard", got2 == expect_sync,
           f"copy {n} of {tries}; controller clipboard before {before!r}, after {wait}s: {now!r}")
    return got, got2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--secret", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    d.OUT = args.out
    os.makedirs(d.OUT, exist_ok=True)
    with open(args.secret) as f:
        ip, key, peer, pwhash = [line.strip() for line in f.read().splitlines()[:4]]
    write_config(ip, key, peer, pwhash)
    gui = d.Gui(args.app)
    mcp = d.Mcp(gui.exe)
    ok, detail = gui.start()
    d.step("start GUI", ok, detail)
    ok, detail = d.poll(lambda: ((lambda r: (r is not None and "result" in r, str(r)[:100]))(
        mcp.call("ping", None, 15))), 180, 3)
    d.step("--mcp reaches the GUI", ok, detail)
    if not ok:
        return finish(mcp, gui)
    mcp.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                            "clientInfo": {"name": "clip", "version": "1"}}, 30)
    mcp.send("notifications/initialized", notify=True)

    session = d.approve_connect(mcp, gui, peer, "1")
    if not session:
        return finish(mcp, gui)
    sid = session["session_id"]

    def mode(want):
        ok, v, _ = mcp.tool("get_session", {"session_id": sid}, 30)
        return (ok and v.get("ready") is True and v.get("mode") == want,
                f"mode={v.get('mode')} ready={v.get('ready')} state={v.get('state')}" if ok else str(v)[:200])

    ok, detail = d.poll(lambda: mode("agent"), 120, 3)
    d.step("session ready under agent control", ok, detail)
    if not ok:
        return finish(mcp, gui)
    time.sleep(5)
    d.desktop_shot("c1-agent")

    agent = both_ways("agent control", EXPECT == "synced", 10)

    ok, v, _ = mcp.tool("mouse", {"session_id": sid, "action": "click", "x": 500, "y": 300}, 30)
    text = f"agent-paste-{secrets.token_hex(3)}"
    ok, v, _ = mcp.tool("paste_text", {"session_id": sid, "text": text}, 60)

    def typed():
        try:
            with open(TYPED) as f:
                tail = f.read()[-600:]
        except OSError:
            tail = ""
        return text in tail, tail[-120:]

    got, tail = d.poll(typed, 15, 1)
    d.step("agent control: paste_text still pastes on the peer", ok and got, f"tool ok={ok}; {tail!r}")
    d.log(f"controller clipboard after paste_text: {ctl_get()!r}")

    ok, v, _ = mcp.tool("release_control", {"session_id": sid}, 30)
    ok2, detail = d.poll(lambda: mode("human"), 30, 2)
    d.step("the user has control back", ok and ok2, detail)
    time.sleep(2)
    d.desktop_shot("c2-human")
    human = both_ways("human control", True, 15)
    d.log(f"observed sync (controller->peer, peer->controller): agent control {agent}, "
          f"human control {human}; expected under agent control: {EXPECT}")
    return finish(mcp, gui)


def finish(mcp, gui):
    try:
        mcp.p.stdin.close()
        mcp.p.wait(15)
    except Exception:  # noqa: BLE001
        mcp.p.kill()
    gui.stop()
    with open(os.path.join(d.OUT, "steps.json"), "w") as f:
        json.dump(d.STEPS, f, indent=1)
    d.log(f"{len(d.STEPS)} steps, failed: {[s['step'] for s in d.STEPS if not s['ok']]}")


if __name__ == "__main__":
    main()
