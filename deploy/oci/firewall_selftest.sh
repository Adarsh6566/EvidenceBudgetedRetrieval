#!/bin/sh
# Proves, on THIS host's real kernel, that deploy/model_firewall.sh does what the stack relies on, using throw-away networks and containers (nothing of the application,
# no real subnet, no real data). Run it BEFORE the stack is started and before public access is opened; it adds its rules, tests, and removes them again.
#
#   sh deploy/oci/firewall_selftest.sh                    # model server on this host (the Oracle layout)
#   EBR_MODEL_HOST_IP=10.0.0.5 sh deploy/oci/firewall_selftest.sh     # model server on another machine (needs a listener there on $PORT)
#
# Needs: docker, sudo, python3, internet access from the host (to prove a control: with no rules, the test containers CAN reach the internet). It refuses to run when the real
# rule chains (EBR-MODEL-IN / EBR-MODEL-FWD) already exist, because it would flush them. Exit status 1 if any probe is not as expected, and the cleanup always runs.
# Test hooks for unusual machines: EBR_FW_SUDO (default "sudo"), EBR_PORT (default 11499).
set -u
SUDO="${EBR_FW_SUDO:-sudo}"
PORT="${EBR_PORT:-11499}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
REMOTE="${EBR_MODEL_HOST_IP:-}"
PFX=ebrfwtest
NET_MODEL=172.30.240.0/28 NET_EGRESS=172.30.241.0/29 NET_EDGE=172.30.242.0/28 GATE_IP=172.30.241.2 OTHER_IP=172.30.241.3 FRONT_IP=172.30.242.2 FRONT2_IP=172.30.242.3
IMG="${EBR_PROBE_IMAGE:-alpine:3.20}"
fail=0
ok()  { echo "PASS  $1"; }
bad() { echo "FAIL  $1"; fail=1; }
probe() { # container expected target description
  if docker exec "$1" nc -z -w 3 "${3%:*}" "${3#*:}" >/dev/null 2>&1; then got=open; else got=closed; fi
  if [ "$got" = "$2" ]; then ok "$4 ($3 is $got)"; else bad "$4 ($3 is $got, expected $2)"; fi
}
fw() { env EBR_GATE_IP=$GATE_IP EBR_MODEL_NET=$NET_MODEL EBR_EGRESS_NET=$NET_EGRESS EBR_EDGE_NET=$NET_EDGE EBR_MODEL_PORT=$PORT ${REMOTE:+EBR_MODEL_HOST_IP=$REMOTE} $SUDO -E sh "$HERE/model_firewall.sh" "$@"; }

if $SUDO iptables -S EBR-MODEL-IN >/dev/null 2>&1 || $SUDO iptables -S EBR-MODEL-FWD >/dev/null 2>&1; then
  echo "REFUSING: the real model-firewall chains already exist; this test would flush them. Run it before applying the real rules, or remove them first (sh deploy/model_firewall.sh --remove)." >&2
  exit 2
fi
LISTENER=""
cleanup() {
  fw --remove >/dev/null 2>&1
  docker rm -f $PFX-gate $PFX-other $PFX-front $PFX-front2 $PFX-pub >/dev/null 2>&1
  docker network rm $PFX-egress $PFX-edge >/dev/null 2>&1
  [ -n "$LISTENER" ] && kill "$LISTENER" >/dev/null 2>&1
  rm -rf "${TMPD:-/nonexistent}" 2>/dev/null
}
trap cleanup EXIT INT TERM

TMPD="$(mktemp -d)"
if [ -z "$REMOTE" ]; then
  python3 -m http.server "$PORT" --bind 0.0.0.0 --directory "$TMPD" >/dev/null 2>&1 &
  LISTENER=$!
  sleep 1
fi
docker network create --subnet $NET_EGRESS --opt com.docker.network.bridge.enable_ip_masquerade=false $PFX-egress >/dev/null
docker network create --subnet $NET_EDGE --opt com.docker.network.bridge.enable_ip_masquerade=false $PFX-edge >/dev/null
HOSTARG="--add-host model-host:${REMOTE:-host-gateway}"
docker run -d --name $PFX-gate  --network $PFX-egress --ip $GATE_IP   $HOSTARG $IMG sleep 600 >/dev/null
docker run -d --name $PFX-other --network $PFX-egress --ip $OTHER_IP  $HOSTARG $IMG sleep 600 >/dev/null
docker run -d --name $PFX-front --network $PFX-edge   --ip $FRONT_IP  $HOSTARG $IMG sleep 600 >/dev/null
docker run -d --name $PFX-front2 --network $PFX-edge  --ip $FRONT2_IP $IMG sleep 600 >/dev/null

echo "== control (no rules yet): the test is only meaningful if the routes exist"
if docker exec $PFX-gate nc -z -w 3 1.1.1.1 443 >/dev/null 2>&1; then echo "INFO  control: without the rules the gate's network can reach the internet (so the rules below are what close it)"; else echo "INFO  control: the gate's network cannot reach the internet even without the rules (masquerading off on this host); the other probes still apply"; fi
probe $PFX-gate open "model-host:$PORT" "control: the gate reaches the model host before any rule"
probe $PFX-other open "model-host:$PORT" "control: so does its neighbour (this is what the rules must change)"

echo "== apply the rules"
fw --apply >/dev/null || { bad "model_firewall.sh --apply failed"; exit 1; }

echo "== egress network (the model gate and a neighbour)"
probe $PFX-gate  open   "model-host:$PORT" "the gate reaches the model server"
probe $PFX-other closed "model-host:$PORT" "another container on the gate's network does NOT"
probe $PFX-gate  closed 1.1.1.1:443        "the gate has no route to the internet"
probe $PFX-gate  closed 8.8.8.8:53         "the gate has no route to the internet (DNS)"
probe $PFX-gate  closed $FRONT_IP:80       "the gate cannot reach the edge network"
HOSTSSH="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')"
[ -n "$HOSTSSH" ] && probe $PFX-gate closed "$HOSTSSH:22" "the gate cannot reach the host's SSH on its public address"

echo "== edge network (the frontend)"
probe $PFX-front closed "model-host:$PORT" "the frontend cannot reach the model port"
probe $PFX-front closed 1.1.1.1:443        "the frontend has no route to the internet"
probe $PFX-front closed 8.8.8.8:53         "the frontend has no route to the internet (DNS)"
[ -n "$HOSTSSH" ] && probe $PFX-front closed "$HOSTSSH:22" "the frontend cannot reach the host's SSH"
docker exec $PFX-front2 sh -c 'nc -l -p 8080 >/dev/null 2>&1 &' >/dev/null 2>&1; sleep 1
probe $PFX-front open "$FRONT2_IP:8080" "traffic inside one network is untouched"

echo "== things that must keep working"
if curl -s -m 4 -o /dev/null "http://127.0.0.1:$PORT/" 2>/dev/null || [ -n "$REMOTE" ]; then ok "the host's own users still reach the model port on loopback"; else bad "the host's own users can no longer reach the model port on loopback"; fi
docker run -d --name $PFX-pub --network $PFX-edge -p 127.0.0.1:18999:80 --entrypoint sh $IMG -c 'while true; do printf "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok" | nc -l -p 80; done' >/dev/null 2>&1
sleep 2
if [ "$(curl -s -m 4 http://127.0.0.1:18999/ 2>/dev/null)" = ok ]; then ok "a published port on the edge network still answers (inbound traffic and its replies are not blocked)"; else bad "a published port on the edge network no longer answers"; fi

echo "== remove the rules: the control routes must be back (the rules were what closed them)"
fw --remove >/dev/null
probe $PFX-other open "model-host:$PORT" "after removal the neighbour reaches the model port again" 2>/dev/null
[ "$fail" = 0 ] && echo "FIREWALL SELF-TEST PASSED" || echo "FIREWALL SELF-TEST FAILED"
exit $fail
