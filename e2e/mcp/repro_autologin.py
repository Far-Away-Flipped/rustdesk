"""Does Automatic OS login type the saved OS password into a session an agent controls?

The user opens an auto-login peer, approves an agent takeover, then the connection drops and
RustDesk reconnects. Run from the controller container; the host restarts the peer's --server when
OUT/kick-now appears and then creates OUT/kicked.
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import driver as d  # noqa: E402

MARK = "OSPW-MARKER-7391"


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
    d.write_config(ip, key, peer, pwhash)
    with open(os.path.join(d.config_dir(), "peers", f"{peer}.toml"), "w") as f:
        f.write("password = [" + ", ".join(str(b) for b in bytes.fromhex(pwhash)) + "]\n"
                "lock_after_session_end = true\n\n"
                f"[options]\nauto-login = 'Y'\nos-password = '{MARK}'\n\n"
                "[info]\nusername = 'ubuntu'\nhostname = 'peer'\nplatform = 'Linux'\n")
    gui = d.Gui(args.app)
    mcp = d.Mcp(gui.exe)
    ok, detail = gui.start()
    d.step("start GUI", ok, detail)
    ok, detail = d.poll(lambda: ((lambda r: (r is not None and "result" in r, str(r)[:100]))(
        mcp.call("ping", None, 15))), 180, 3)
    d.step("--mcp reaches the GUI", ok, detail)
    mcp.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                            "clientInfo": {"name": "repro", "version": "1"}}, 30)
    mcp.send("notifications/initialized", notify=True)

    ok, v, _ = mcp.tool("connect", {"peer_id": peer}, 30)
    d.step("agent connect to an auto-login peer is refused", not ok and "Automatic OS login" in str(v),
           str(v)[:200])

    # The user opens the peer.
    subprocess.Popen([gui.exe, "--connect", peer], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    sid = None

    def human_session():
        nonlocal sid
        ok, v, _ = mcp.tool("connect", {"peer_id": peer}, 30)
        if ok and v.get("session_id") and v.get("ready") is True:
            sid = v["session_id"]
            return True, json.dumps(v)[:300]
        return False, json.dumps(v)[:300]

    ok, detail = d.poll(human_session, 120, 3)
    d.step("connect returns the user's session", ok, detail)
    if not ok:
        return finish(mcp, gui)
    time.sleep(5)
    d.desktop_shot("h1-human")
    with open(os.path.join(d.OUT, "phase"), "w") as f:
        f.write("human-ready\n")
    if os.environ.get("HUMAN_ONLY"):
        time.sleep(15)
        d.desktop_shot("h1b-human-later")
        return finish(mcp, gui)

    base = d.desktop_shot("h2-before-request")
    rid = mcp.send("tools/call", {"name": "request_control", "arguments": {"session_id": sid}})
    found = None
    for _ in range(12):
        time.sleep(1.5)
        found = d.find_ok(d.desktop_shot("h3-request"), base)
        if found:
            break
    how = f"clicked OK at {found[:2]} ({d.click(*found)})" if found else "no OK button"
    r = mcp.wait(rid, 60)
    d.log(f"request_control: {how}: {json.dumps(r)[:300]}")
    res = (r or {}).get("result", {})
    if os.environ.get("EXPECT_REFUSAL"):
        text = json.dumps(res)
        d.step("request_control refuses an auto-login peer without asking",
               res.get("isError") is True and "Automatic OS login" in text and not found, text[:300])
        ok, v, _ = mcp.tool("get_session", {"session_id": sid}, 30)
        d.step("the session stays under human control", ok and v.get("mode") == "human",
               json.dumps(v)[:200])
        ok, v, _ = mcp.tool("type_text", {"session_id": sid, "text": "must not arrive"}, 30)
        d.step("agent input is refused", not ok, str(v)[:200])
        return finish(mcp, gui)
    ok, v, _ = mcp.tool("get_session", {"session_id": sid}, 30)
    d.step("takeover approved: agent mode", ok and v.get("mode") == "agent", json.dumps(v)[:300])
    if not (ok and v.get("mode") == "agent"):
        return finish(mcp, gui)

    # Focus a plain text field on the peer, as an agent working there would.
    ok, v, _ = mcp.tool("mouse", {"session_id": sid, "action": "click", "x": 500, "y": 300}, 30)
    d.step("agent click", ok, str(v)[:200])
    ok, v, _ = mcp.tool("type_text", {"session_id": sid, "text": "agent-before-drop "}, 60)
    d.step("agent types", ok, str(v)[:200])
    time.sleep(2)

    open(os.path.join(d.OUT, "kick-now"), "w").close()
    for _ in range(120):
        if os.path.exists(os.path.join(d.OUT, "kicked")):
            break
        time.sleep(1)
    d.log("peer restarted; waiting for the reconnect")
    seen = []

    def back():
        ok, v, _ = mcp.tool("get_session", {"session_id": sid}, 30)
        seen.append(json.dumps(v)[:200])
        return (ok and v.get("ready") is True and v.get("state") == "ready" and len(seen) > 2,
                json.dumps(v)[:300])

    ok, detail = d.poll(back, 180, 3)
    d.step("session ready again after the reconnect", ok, detail)
    d.log("states seen: " + " | ".join(dict.fromkeys(seen)))
    time.sleep(6)
    ok, v, _ = mcp.tool("get_session", {"session_id": sid}, 30)
    d.step("after the reconnect", True, f"mode={v.get('mode') if ok else v}")
    d.desktop_shot("h4-after-reconnect")
    ok, v, raw = mcp.tool("screenshot", {"session_id": sid}, 60)
    d.step("agent screenshot after the reconnect", ok, "" if ok else str(v)[:200])
    if ok:
        import base64
        for c in (raw or {}).get("result", {}).get("content", []):
            if c.get("type") == "image":
                with open(os.path.join(d.OUT, "peer-after-reconnect.png"), "wb") as f:
                    f.write(base64.b64decode(c["data"]))
    return finish(mcp, gui)


def finish(mcp, gui):
    try:
        mcp.p.stdin.close()
        mcp.p.wait(15)
    except Exception:  # noqa: BLE001
        mcp.p.kill()
    gui.stop()
    d.log(f"{len(d.STEPS)} steps, failed: {[s['step'] for s in d.STEPS if not s['ok']]}")


if __name__ == "__main__":
    main()
