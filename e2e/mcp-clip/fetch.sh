#!/bin/bash
# Wait for the Linux job of each build, then put its bundle on the test host.
T=/Users/hzhou/.claude/jobs/f3f05f58/tmp/clip-e2e
rm -f $T/done-base $T/done-fix
one() {
  n=$1; r=$2
  [ -e $T/done-$n ] && return
  c=$(gh api "repos/rustdesk/rustdesk/actions/runs/$r/jobs?per_page=50" --jq '.jobs[] | select(.name=="linux") | .conclusion // ""' 2>/dev/null)
  s=$(gh api "repos/rustdesk/rustdesk/actions/runs/$r" --jq '.status + " " + (.conclusion // "")' 2>/dev/null)
  if [ "$c" = success ]; then
    rm -rf $T/dl-$n; mkdir -p $T/dl-$n
    if gh run download $r -R rustdesk/rustdesk -n rustdesk-linux-x86_64 -D $T/dl-$n 2>/dev/null; then
      ssh -o ConnectTimeout=20 ovh-da1 "rm -rf ~/rd-mcp-clip/run/$n && mkdir -p ~/rd-mcp-clip/run/$n" \
        && scp -q $T/dl-$n/rustdesk-linux-bundle.tgz ovh-da1:rd-mcp-clip/run/$n/ \
        && ssh -o ConnectTimeout=20 ovh-da1 "cd ~/rd-mcp-clip/run/$n && tar xzf rustdesk-linux-bundle.tgz && rm rustdesk-linux-bundle.tgz && sha256sum bundle/lib/librustdesk.so | cut -c1-16" \
        && echo "$n bundle ready $(date -u +%H:%M)" && touch $T/done-$n
    fi
  elif [ -n "$c" ] || [ "${s%% *}" = completed ]; then
    echo "$n linux job: '$c' run: $s"; touch $T/done-$n
  fi
}
for i in $(seq 240); do
  one base 51248644662
  one fix 51248645407
  [ -e $T/done-base ] && [ -e $T/done-fix ] && break
  sleep 30
done
echo "finished $(date -u +%H:%M)"
