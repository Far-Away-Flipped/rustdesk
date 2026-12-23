"""How often text typed right behind a click lands, in part, at the caret position from before it."""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import driver as d  # noqa: E402

TYPED = "/work/logs/typed.log"


def tail():
    with open(TYPED) as f:
        return f.read()[-6000:]


def main():
    ap = argparse.ArgumentParser()
    for a in ("--app", "--secret", "--out"):
        ap.add_argument(a, required=True)
    args = ap.parse_args()
    d.OUT = args.out
    ip, key, peer, pwhash = open(args.secret).read().split("\n")[:4]
    d.write_config(ip, key, peer, pwhash)
    gui = d.Gui(args.app)
    gui.start()
    mcp = d.Mcp(gui.exe)
    d.poll(lambda: ((mcp.call("ping", None, 15) or {}).get("result") is not None, ""), 120, 3)
    mcp.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "r", "version": "1"}}, 30)
    s = d.approve_connect(mcp, gui, peer, "race")
    sid = s["session_id"]
    d.poll(lambda: (mcp.tool("get_session", {"session_id": sid}, 30)[1].get("ready") is True, ""), 60, 2)
    time.sleep(3)
    n = 0
    for pause in (0, 0.05, 0.2):
        split = 0
        for i in range(24):
            n += 1
            at = (170, 200) if i % 2 else (600, 600)
            tok = f"<{int(pause * 1000)}q{n:03d}wertyuiop>"
            mcp.tool("mouse", {"session_id": sid, "action": "click", "x": at[0], "y": at[1]})
            time.sleep(pause)
            mcp.tool("type_text", {"session_id": sid, "text": tok})
            time.sleep(1.2)
            if tok not in tail():
                split += 1
        d.log(f"RACE pause {pause * 1000:.0f} ms: {split} of 24 tokens split")
    mcp.tool("release_control", {"session_id": sid})
    gui.stop()


main()
