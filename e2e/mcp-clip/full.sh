#!/bin/bash
# full.sh <build dir under run/>: the whole MCP stdio scenario (driver.py) against this host's peer.
set -uo pipefail
D=$HOME/rd-mcp-clip; cd $D
B=$1
sed -e 's/:31116/:31216/' -e 's/:31117/:31217/' driver.py > driver_full.py
podman rm -f -t 0 rdclip-ctl > /dev/null 2>&1 || true
rm -rf run/ctl-home run/full-$B; mkdir -p run/ctl-home run/full-$B run/clip
bash env.sh secret > run/secret
podman run -d --name rdclip-ctl --userns=keep-id --shm-size=512m -e HOME=/work/run/ctl-home -e DISPLAY=:98 \
  -v $D:/work localhost/rdclip-ctl sleep infinity > /dev/null
podman exec rdclip-ctl sh -c "(Xvfb :98 -screen 0 1280x800x24 -nolisten tcp > /dev/null 2>&1 &); sleep 1; (openbox > /dev/null 2>&1 &); sleep 1"
podman exec rdclip-ctl sh -c "LIBGL_ALWAYS_SOFTWARE=1 dbus-run-session -- python3 /work/driver_full.py --app /work/run/$B/bundle/rustdesk --secret /work/run/secret --out /work/run/full-$B" > run/full-$B/driver.log 2>&1
grep -E "PASS|FAIL|steps" run/full-$B/driver.log | sed -E 's/[0-9]{3} ?[0-9]{3} ?[0-9]{3}/<id>/g' | cut -c1-200
podman rm -f -t 0 rdclip-ctl > /dev/null 2>&1 || true
