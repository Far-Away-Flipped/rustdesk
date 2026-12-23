#!/bin/bash
# off.sh <build dir under run/>: an ordinary session with the MCP server off.
set -uo pipefail
D=$HOME/rd-mcp-clip; cd $D
B=$1
podman rm -f -t 0 rdclip-ctl > /dev/null 2>&1 || true
rm -rf run/ctl-home run/off-$B run/clip/kick-now run/clip/kicked; mkdir -p run/ctl-home run/off-$B run/clip
bash env.sh secret > run/secret
podman run -d --name rdclip-ctl --userns=keep-id --shm-size=512m -e HOME=/work/run/ctl-home -e DISPLAY=:98 \
  -v $D:/work localhost/rdclip-ctl sleep infinity > /dev/null
podman exec rdclip-ctl sh -c "(Xvfb :98 -screen 0 1280x800x24 -nolisten tcp > /dev/null 2>&1 &); sleep 1; (openbox > /dev/null 2>&1 &); sleep 1"
podman exec rdclip-ctl sh -c "LIBGL_ALWAYS_SOFTWARE=1 dbus-run-session -- python3 /work/off_e2e.py --app /work/run/$B/bundle/rustdesk --secret /work/run/secret --out /work/run/off-$B" > run/off-$B/driver.log 2>&1 &
drv=$!
for i in $(seq 900); do
  if [ -e run/clip/kick-now ]; then
    rm -f run/clip/kick-now
    podman exec rdclip-peer pkill -f 'rustdesk --server'; sleep 2
    podman exec -d rdclip-peer sh -c 'rustdesk --server > /work/logs/peer.server2.out 2>&1'
    touch run/clip/kicked
  fi
  kill -0 $drv 2>/dev/null || break; sleep 1
done
wait $drv
grep -E "PASS|FAIL|steps|attempt|did not reach" run/off-$B/driver.log | cut -c1-230
podman rm -f -t 0 rdclip-ctl > /dev/null 2>&1 || true
