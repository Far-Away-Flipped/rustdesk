#!/bin/bash
set -u
sw_vers; mkdir -p /tmp/probe out
swiftc -O -o /tmp/probe/sink e2e/Sink.swift || exit 1
for v in base pr; do
  rm -f /tmp/probe/sink.log
  /tmp/probe/sink & s=$!
  sleep 4
  ./probe-$v || echo "probe $v failed"
  sleep 1; kill $s; wait $s 2>/dev/null
  cp /tmp/probe/sink.log out/$v.log; wc -l out/$v.log
done
python3 -I e2e/report.py
