#!/usr/bin/env bash
# Post-reboot verification for OpsDeck (run as the host user after a real reboot).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"
fail=0
check() {
  local name="$1" cmd="$2"
  if bash -c "$cmd" >/dev/null 2>&1; then
    echo "  [PASS] $name"
  else
    echo "  [FAIL] $name"
    fail=1
  fi
}

echo "== OpsDeck post-reboot verification =="
check "compose config" "docker compose config -q"
check "dashboard health" "curl -fsS http://127.0.0.1:${DASHBOARD_PORT:-8088}/api/health"
for c in mi9-dashboard opsdeck-runner opsdeck-deployer mi9-docker-proxy; do
  check "container $c running" "test \"\$(docker inspect --format '{{.State.Running}}' $c)\" = true"
  check "restart policy $c" "test \"\$(docker inspect --format '{{.HostConfig.RestartPolicy.Name}}' $c)\" = unless-stopped"
done
check "runner health" "docker exec mi9-dashboard python3 -c \"import urllib.request; r=urllib.request.urlopen('http://opsdeck-runner:8092/health',timeout=3); assert r.status==200 and b'landlock_abi' in r.read()\""
check "deployer health" "docker exec mi9-dashboard python3 -c \"import urllib.request; r=urllib.request.urlopen('http://opsdeck-deployer:8093/health',timeout=3); assert r.status==200\""
check "monitoring proxy" "docker exec mi9-dashboard python3 -c \"import urllib.request; assert urllib.request.urlopen('http://172.28.0.2:2375/version',timeout=3).status==200\""
check "deploy proxy (deployer only)" "docker exec opsdeck-deployer python3 -c \"import urllib.request; assert urllib.request.urlopen('http://172.29.0.2:2375/version',timeout=3).status==200\""
check "dashboard cannot reach deploy proxy" "docker exec mi9-dashboard python3 -c \"import socket; s=socket.socket(); s.settimeout(1); assert s.connect_ex(('172.29.0.2',2375)) != 0\""
check "gocker user service active" "systemctl --user is-active --quiet gocker.service"
check "sqlite integrity" "docker exec mi9-dashboard python3 -c \"import sqlite3; c=sqlite3.connect('/app/data/mi9_control.db'); assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'\""
echo "== doctor =="
bash scripts/mi9_doctor.sh || fail=1
if [ "$fail" -eq 0 ]; then echo "POST_REBOOT_OK"; else echo "POST_REBOOT_FAILED"; fi
exit "$fail"
