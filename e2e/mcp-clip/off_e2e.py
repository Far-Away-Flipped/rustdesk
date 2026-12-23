"""An ordinary session on the build under test with the MCP server off (the default): no MCP
endpoint exists, and keyboard, mouse, clipboard and a reconnect work as usual.
Run from the controller container; the host restarts the peer's --server when CLIP/kick-now appears.
"""
import argparse
import glob
import json
import os
import secrets
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import driver as d  # noqa: E402
import clip_e2e as c  # noqa: E402


def write_config(ip, key, peer, pwhash):
    cfg = d.config_dir()
    os.makedirs(os.path.join(cfg, "peers"), exist_ok=True)
    with open(os.path.join(cfg, "RustDesk2.toml"), "w") as f:
        f.write("[options]\n"
                f"custom-rendezvous-server = '{ip}:31216'\n"
                f"relay-server = '{ip}:31217'\n"
                f"key = '{key}'\n"
                "enable-lan-discovery = 'N'\n")
    with open(os.path.join(cfg, "peers", f"{peer}.toml"), "w") as f:
        f.write("password = [" + ", ".join(str(b) for b in bytes.fromhex(pwhash)) + "]\n\n"
                "[info]\nusername = 'ubuntu'\nhostname = 'peer'\nplatform = 'Linux'\n")


def typed_has(text, timeout):
    def look():
        try:
            with open(c.TYPED) as f:
                tail = f.read()[-800:]
        except OSError:
            tail = ""
        return text in tail, tail[-100:]
    return d.poll(look, timeout, 1)


def sockets():
    return sorted(os.path.basename(p) for p in glob.glob("/tmp/RustDesk*/ipc*"))


def type_text(text):
    d.run(["xdotool", "mousemove", "640", "430", "click", "1"])
    time.sleep(1)
    d.run(["xdotool", "type", "--delay", "90", text])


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
    local = os.path.join(d.config_dir(), "RustDesk_local.toml")
    d.step("allow-mcp-server is not set", not os.path.exists(local), "no RustDesk_local.toml")
    gui = d.Gui(args.app)
    ok, detail = gui.start()
    d.step("start GUI", ok, detail)
    time.sleep(12)
    names = sockets()
    d.step("no MCP endpoint while the server is off", names and not any("mcp" in n for n in names),
           ",".join(names))
    mcp = d.Mcp(gui.exe)
    r = mcp.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "off", "version": "1"}}, 30)
    d.step("`--mcp` gets an error and no result", r is not None and "error" in r and "result" not in r,
           json.dumps(r)[:200])
    try:
        mcp.p.stdin.close()
        mcp.p.wait(15)
    except Exception:  # noqa: BLE001
        mcp.p.kill()

    subprocess.Popen([gui.exe, "--connect", peer], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(15)
    d.desktop_shot("o1-session")
    text = f"Off-Typed!-{secrets.token_hex(3)}"
    type_text(text)
    ok, tail = typed_has(text, 20)
    d.step("mouse click and typing with Shift reach the peer", ok, repr(tail))
    c.both_ways("server off", True, 12)

    open(os.path.join(c.CLIP, "kick-now"), "w").close()
    for _ in range(60):
        if os.path.exists(os.path.join(c.CLIP, "kicked")):
            break
        time.sleep(1)
    d.log("peer --server restarted; waiting for the reconnect")
    time.sleep(8)
    d.desktop_shot("o2-after-drop")
    ok = False
    for n in range(1, 7):
        time.sleep(10)
        text2 = f"after-reconnect-{secrets.token_hex(3)}"
        type_text(text2)
        ok, tail = typed_has(text2, 8)
        if ok:
            break
        d.log(f"attempt {n}: not typed yet")
        d.desktop_shot(f"o3-attempt-{n}")
    d.step("typing works again after the peer dropped the connection", ok, f"attempt {n}: {tail!r}")
    c.both_ways("after the reconnect", True, 12)
    names = sockets()
    d.step("still no MCP endpoint", names and not any("mcp" in n for n in names), ",".join(names))
    d.desktop_shot("o4-end")
    gui.stop()
    with open(os.path.join(d.OUT, "steps.json"), "w") as f:
        json.dump(d.STEPS, f, indent=1)
    d.log(f"{len(d.STEPS)} steps, failed: {[s['step'] for s in d.STEPS if not s['ok']]}")


if __name__ == "__main__":
    main()
