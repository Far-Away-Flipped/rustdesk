"""A session the user opens while the MCP server is off, then the server is turned on in Settings:
the agent can ask for control of that session, the banner shows, the user's typing is held back,
the agent's typing arrives, and Take over gives control back.
Run from the controller container (Xvfb 1280x800, openbox).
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
import clip_e2e as c  # noqa: E402
import off_e2e as o  # noqa: E402


def purple(path):
    """Pixels of the agent-control banner (Colors.deepPurple) and the white of its button."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    px = im.load()
    pts = [(x, y) for y in range(0, h, 2) for x in range(0, w, 2)
           if abs(px[x, y][0] - 103) < 14 and abs(px[x, y][1] - 58) < 14 and abs(px[x, y][2] - 183) < 14]
    if len(pts) < 150:
        return len(pts), None
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    white = [(x, y) for y in range(y0, y1, 2) for x in range((x0 + x1) // 2, x1, 2) if min(px[x, y]) > 240]
    if not white:
        return len(pts), None
    return len(pts), (sum(p[0] for p in white) // len(white), sum(p[1] for p in white) // len(white), w)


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
    o.write_config(ip, key, peer, pwhash)
    gui = d.Gui(args.app)
    ok, detail = gui.start()
    d.step("start GUI with the server off", ok, detail)
    time.sleep(12)
    mcp = None
    try:
        mcp = scenario(gui, peer)
    except Exception:  # noqa: BLE001
        import traceback
        d.step("driver", False, traceback.format_exc()[-800:])
    if mcp:
        try:
            mcp.p.stdin.close()
            mcp.p.wait(15)
        except Exception:  # noqa: BLE001
            mcp.p.kill()
    gui.stop()
    with open(os.path.join(d.OUT, "steps.json"), "w") as f:
        json.dump(d.STEPS, f, indent=1)
    d.log(f"{len(d.STEPS)} steps, failed: {[s['step'] for s in d.STEPS if not s['ok']]}")


def scenario(gui, peer):
    names = o.sockets()
    d.step("no MCP endpoint yet", names and not any("mcp" in n for n in names), ",".join(names))
    subprocess.Popen([gui.exe, "--connect", peer], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(15)
    d.desktop_shot("l1-session")
    text = f"Before-On!-{secrets.token_hex(3)}"
    o.type_text(text)
    ok, tail = o.typed_has(text, 20)
    d.step("the user's session, opened with the server off, takes typing", ok, repr(tail))
    shot = d.desktop_shot("l1b")
    d.step("no banner in the session window", purple(shot)[0] < 150, f"{purple(shot)[0]} banner pixels")

    # Settings > General > Enable MCP server, in the main window.
    main_win = [w for w in d.run(["xdotool", "search", "--onlyvisible", "--name", "^RustDesk$"])[1].split()]
    d.log(f"main window ids {main_win}")
    for w in main_win:
        d.run(["xdotool", "windowactivate", "--sync", w])
    time.sleep(1)
    d.run(["xdotool", "mousemove", "415", "240", "click", "1"])
    time.sleep(3)
    d.run(["xdotool", "mousemove", "740", "450"])
    for _ in range(60):
        d.run(["xdotool", "click", "5"])
    time.sleep(2)
    d.desktop_shot("l2-settings")
    d.run(["xdotool", "mousemove", "487", "540", "click", "1"])
    time.sleep(3)
    d.desktop_shot("l3-enabled")
    mcp = d.Mcp(gui.exe)
    ok, detail = d.poll(lambda: ((lambda r: (r is not None and "result" in r, str(r)[:100]))(
        mcp.call("ping", None, 15))), 90, 3)
    d.step("--mcp reaches the GUI after the server is turned on in Settings", ok, detail)
    if not ok:
        return mcp
    mcp.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                            "clientInfo": {"name": "late", "version": "1"}}, 30)
    mcp.send("notifications/initialized", notify=True)

    # The agent learns of the user's session by asking to connect to the same peer.
    ok, v, _ = mcp.tool("connect", {"peer_id": peer}, 30)
    s = v if ok and isinstance(v, dict) else {}
    d.step("connect returns the session opened before: human and ready",
           bool(s.get("session_id")) and s.get("mode") == "human" and s.get("ready") is True,
           json.dumps({k: s.get(k) for k in ("mode", "ready", "state")}) if s else str(v)[:300])
    if not s.get("session_id"):
        return mcp
    sid = s["session_id"]
    ok, v, _ = mcp.tool("type_text", {"session_id": sid, "text": "must not arrive"}, 30)
    d.step("the agent cannot type before it is given control", not ok, str(v)[:160])

    session_win = [w for w in d.run(["xdotool", "search", "--onlyvisible", "--name", "Remote Desktop"])[1].split()]
    d.log(f"session window ids {session_win}")
    base = d.desktop_shot("l4-before-request")
    rid = mcp.send("tools/call", {"name": "request_control", "arguments": {"session_id": sid}})
    found = None
    for _ in range(14):
        time.sleep(1.5)
        found = d.find_ok(d.desktop_shot("l4-request"), base)
        if found:
            break
    how = f"clicked OK at {found[:2]} ({d.click(*found)})" if found else "no OK button"
    r = mcp.wait(rid, 90)
    d.log(f"request_control: {how}: {json.dumps(r)[:300]}")
    res = (r or {}).get("result", {})
    d.step("request_control is granted after the user's OK", bool(res) and not res.get("isError"), how)

    def mode(want):
        ok, v, _ = mcp.tool("get_session", {"session_id": sid}, 30)
        return (ok and v.get("mode") == want,
                f"mode={v.get('mode')} ready={v.get('ready')} state={v.get('state')}" if ok else str(v)[:200])

    ok, detail = d.poll(lambda: mode("agent"), 30, 2)
    d.step("the session is under agent control", ok, detail)
    time.sleep(2)
    shot = d.desktop_shot("l5-agent")
    n, button = purple(shot)
    d.step("the banner shows in the window that was open before", n >= 150 and button is not None,
           f"{n} banner pixels, Take over at {button[:2] if button else None}")

    held = f"human-held-{secrets.token_hex(3)}"
    o.type_text(held)
    got, tail = o.typed_has(held, 8)
    d.step("the user's typing does not reach the peer under agent control", not got, repr(tail[-60:]))
    ok, v, _ = mcp.tool("mouse", {"session_id": sid, "action": "click", "x": 500, "y": 300}, 30)
    text = f"agent-typed-{secrets.token_hex(3)}"
    ok, v, _ = mcp.tool("type_text", {"session_id": sid, "text": text}, 60)
    got, tail = o.typed_has(text, 15)
    d.step("the agent's typing reaches the peer", ok and got, f"tool ok={ok}; {tail[-80:]!r}")
    ok, v, _ = mcp.tool("screenshot", {"session_id": sid}, 60)
    d.step("the agent gets a screenshot", ok, str(v)[:120])

    if button:
        d.click(*button)
    ok, detail = d.poll(lambda: mode("human"), 30, 2)
    d.step("Take over in the banner gives control back", ok, detail)
    time.sleep(2)
    shot = d.desktop_shot("l6-human")
    d.step("the banner is gone", purple(shot)[0] < 150, f"{purple(shot)[0]} banner pixels")
    back = f"Human-Again!-{secrets.token_hex(3)}"
    o.type_text(back)
    got, tail = o.typed_has(back, 20)
    d.step("the user types again after taking over", got, repr(tail[-80:]))
    ok, v, _ = mcp.tool("type_text", {"session_id": sid, "text": "must not arrive"}, 30)
    d.step("the agent's input is refused after the take-over", not ok, str(v)[:160])
    return mcp


if __name__ == "__main__":
    main()
