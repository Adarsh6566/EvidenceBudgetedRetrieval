#!/bin/sh
# Verifies the REAL host against what the deployment needs (and, from Oracle's own metadata service, that it is the Always Free shape in the intended region).
# Read-only. Run on the instance, as the login user (it uses sudo for sshd and iptables):   sh deploy/oci/verify_host.sh
# Every line is PASS, FAIL or INFO; the exit status is 1 if anything FAILed. Run it before the stack exists (then only SSH may listen publicly) and again after.
#   EBR_EXPECT_REGION=ap-hyderabad-1   EBR_MIN_MEM_MB=10000   EBR_MIN_DISK_GB=20
set -u
fail=0
ok()   { echo "PASS  $1"; }
bad()  { echo "FAIL  $1"; fail=1; }
info() { echo "INFO  $1"; }
check() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1"; fi; }
REGION="${EBR_EXPECT_REGION:-ap-hyderabad-1}"
MINMEM="${EBR_MIN_MEM_MB:-10000}"
MINDISK="${EBR_MIN_DISK_GB:-20}"

echo "== machine"
info "$(uname -srm); $( ( . /etc/os-release; echo "$PRETTY_NAME" ) 2>/dev/null); $(nproc) CPU(s); $(awk '/MemTotal/ {printf "%d MB RAM", $2/1024}' /proc/meminfo)"
check "architecture is aarch64 (the Always Free Ampere A1)" '[ "$(uname -m)" = aarch64 ]'
check "Ubuntu 24.04" '( . /etc/os-release; [ "$ID" = ubuntu ] && [ "$VERSION_ID" = 24.04 ] )'
check "at least 2 CPUs" '[ "$(nproc)" -ge 2 ]'
check "at least $MINMEM MB RAM" '[ "$(awk "/MemTotal/ {print int(\$2/1024)}" /proc/meminfo)" -ge "$MINMEM" ]'
check "at least $MINDISK GB free on /" '[ "$(df -BG --output=avail / | tail -1 | tr -dc 0-9)" -ge "$MINDISK" ]'
check "clock is synchronised" '[ "$(timedatectl show -p NTPSynchronized --value)" = yes ]'

echo "== Oracle's metadata service (what the cloud says this instance is)"
META="$(curl -s -m 4 -H 'Authorization: Bearer Oracle' http://169.254.169.254/opc/v2/instance/ 2>/dev/null)"
if [ -n "$META" ]; then
  field() { printf '%s' "$META" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1]))' "$1" 2>/dev/null; }
  info "shape=$(field 'd["shape"]') region=$(field 'd["canonicalRegionName"]') ad=$(field 'd["availabilityDomain"]') ocpus=$(field 'd["shapeConfig"]["ocpus"]') memoryGB=$(field 'd["shapeConfig"]["memoryInGBs"]')"
  check "shape is VM.Standard.A1.Flex" '[ "$(field "d[\"shape\"]")" = VM.Standard.A1.Flex ]'
  check "region is $REGION" '[ "$(field "d[\"canonicalRegionName\"]")" = "$REGION" ]'
  check "within the Always Free allowance (at most 2 OCPU and 12 GB; re-check Oracle's page, the allowance changes)" '[ "$(field "int(d[\"shapeConfig\"][\"ocpus\"])")" -le 2 ] && [ "$(field "int(d[\"shapeConfig\"][\"memoryInGBs\"])")" -le 12 ]'
else
  info "no answer from the metadata service (not an OCI instance, or blocked): the shape and region checks were skipped; confirm them in the console"
fi

echo "== software"
check "docker is installed and running" 'docker info'
check "Compose v2 is at least 2.24.4 (the overlays use !override)" 'docker compose version --short | python3 -c "import re,sys; v=tuple(int(x) for x in re.search(r\"(\\d+)\\.(\\d+)\\.(\\d+)\", sys.stdin.read()).groups()); sys.exit(0 if v >= (2,24,4) else 1)"'
info "$(docker compose version 2>/dev/null); $(docker version --format 'server {{.Server.Version}} on {{.Server.Os}}/{{.Server.Arch}}' 2>/dev/null)"
check "Docker's server architecture is arm64" '[ "$(docker version --format "{{.Server.Arch}}")" = arm64 ]'
check "login user is in the docker group" 'id -nG | tr " " "\n" | grep -qx docker'
check "python3 is installed" 'python3 --version'

echo "== firewall facts the rules depend on"
info "$(sudo iptables -V 2>&1)"
check "Docker created the DOCKER-USER chain (the place the model firewall hooks into)" 'sudo iptables -S DOCKER-USER'
check "IP forwarding is on" '[ "$(sysctl -n net.ipv4.ip_forward)" = 1 ]'
info "bridge-nf-call-iptables=$(sysctl -n net.bridge.bridge-nf-call-iptables 2>/dev/null || echo 'n/a (br_netfilter not loaded)')"
info "INPUT chain as the image ships it:"; sudo iptables -S INPUT 2>&1 | sed 's/^/        /'

echo "== SSH and updates"
SSHD="$(sudo sshd -T 2>/dev/null)"
check "SSH: password logins off" 'echo "$SSHD" | grep -qi "^passwordauthentication no"'
check "SSH: root login off" 'echo "$SSHD" | grep -qi "^permitrootlogin no"'
check "SSH: keys on" 'echo "$SSHD" | grep -qi "^pubkeyauthentication yes"'
check "SSH: only named users may log in" 'echo "$SSHD" | grep -qi "^allowusers "'
check "fail2ban is active" 'systemctl is-active --quiet fail2ban'
check "unattended security updates are enabled" 'systemctl is-enabled --quiet unattended-upgrades'

echo "== what listens on the network"
PUB="$(sudo ss -H -ltn 2>/dev/null | awk '{print $4}' | grep -vE '^(127\.|\[::1\]|::1)' | sed 's/.*://' | sort -un | tr '\n' ' ')"
info "listening on non-loopback addresses: ${PUB:-nothing}"
if docker ps --format '{{.Names}}' 2>/dev/null | grep -q frontend; then
  check "after the stack is up: only 22, 80, 443 (and 53 for the local resolver) listen publicly" 'for p in $PUB; do case $p in 22|80|443|53) ;; *) exit 1;; esac; done'
else
  check "before the stack: only 22 (and the local resolver on 53) listen publicly" 'for p in $PUB; do case $p in 22|53) ;; *) exit 1;; esac; done'
fi
[ "$fail" = 0 ] && echo "HOST VERIFICATION PASSED" || echo "HOST VERIFICATION FAILED"
exit $fail
