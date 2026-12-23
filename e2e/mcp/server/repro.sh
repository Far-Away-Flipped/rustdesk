#!/bin/bash
# repro.sh <script.py>: like ctl.sh, but restarts the peer's --server when the script asks.
set -uo pipefail
D=$HOME/rd-mcp-e2e; cd $D
podman rm -f -t 0 rdmcp-ctl > /dev/null 2>&1 || true
rm -rf run/ctl/home run/ctl/out; mkdir -p run/ctl/home run/ctl/out
bash env.sh secret > run/ctl/secret
podman run -d --name rdmcp-ctl --userns=keep-id --shm-size=512m -e HOME=/work/run/ctl/home -e DISPLAY=:98 \
  -v $D:/work localhost/rdmcp-ctl sleep infinity > /dev/null
podman exec rdmcp-ctl sh -c "(Xvfb :98 -screen 0 1280x800x24 -nolisten tcp > /dev/null 2>&1 &); sleep 1; (openbox > /dev/null 2>&1 &); sleep 1"
before=$(wc -c < logs/typed.log)
podman exec rdmcp-ctl sh -c "LIBGL_ALWAYS_SOFTWARE=1 dbus-run-session -- python3 /work/$1 --app /work/run/ctl/bundle/rustdesk --secret /work/run/ctl/secret --out /work/run/ctl/out" > run/ctl/driver.log 2>&1 &
drv=$!
for i in $(seq 600); do
  if [ -e run/ctl/out/kick-now ]; then
    echo "typed before the drop:"; tail -c +$((before + 1)) logs/typed.log | tail -2 | cut -c1-300
    before=$(wc -c < logs/typed.log)
    podman exec rdmcp-peer pkill -f 'rustdesk --server'; sleep 2
    podman exec -d rdmcp-peer sh -c 'rustdesk --server > /work/logs/peer.server2.out 2>&1'
    touch run/ctl/out/kicked; echo "peer --server restarted"; break
  fi
  kill -0 $drv 2>/dev/null || break; sleep 1
done
wait $drv
echo "typed after the drop:"; tail -c +$((before + 1)) logs/typed.log | cut -c1-400
grep -E "PASS|FAIL|steps|states seen|request_control" run/ctl/driver.log | cut -c1-260
