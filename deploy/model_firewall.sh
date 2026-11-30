#!/bin/sh
# Host firewall for the model server (Linux, iptables). PREPARED, NOT APPLIED: with no argument it only prints the rules; "--apply" (as root) installs them.
#
#   sh deploy/model_firewall.sh            # print the rules
#   sudo sh deploy/model_firewall.sh --apply
#
# What it enforces on the Docker host:
#   1. Only the model gate (172.30.251.2 on the "egress" network of compose.model.yaml) may open a connection to the model server's port (default 11434) on this host;
#      the host's own users (loopback) are unaffected, everyone else who is not already connected is refused that port.
#   2. Nothing else coming from a container network may open a connection to the host at all on that port, and (optionally, EBR_FW_DOCKER_TO_HOST_DROP=1) to any host service
#      except answers to connections the host started.
#   2b. Containers may not START connections to the internet or the LAN: the gate (egress network) may only reach the model server (EBR_MODEL_HOST_IP when the model runs on
#      another machine; nothing is forwarded when it runs on this host, because that traffic goes to the host itself), and the frontend (edge network, found with
#      EBR_EDGE_NET, default 172.30.253.0/28 as pinned in compose.yaml) may start no connection at all; answers to published-port
#      requests are ESTABLISHED and unaffected. Docker's own NAT rules do not do this: without these lines both networks have a route to the internet.
#   3. The backend's networks ("private", "model") are internal: Docker already gives them no route out; this script does not depend on that and adds a DROP for them as
#      belt and braces (forwarding from 172.30.250.0/28 to anywhere except the gate is dropped).
# Ollama must listen on an address the gate can reach (OLLAMA_HOST=172.17.0.1:11434, the docker0 gateway, or 0.0.0.0 together with these rules); never publish it on a
# public interface. Rules live in their own chains (EBR-MODEL-IN, EBR-MODEL-FWD) so removing them is "--remove"; nothing else is touched. IPv6: the Docker networks here are IPv4-only.
set -eu
PORT="${EBR_MODEL_PORT:-11434}"
GATE="${EBR_GATE_IP:-172.30.251.2}"
MODEL_NET="${EBR_MODEL_NET:-172.30.250.0/28}"
EGRESS_NET="${EBR_EGRESS_NET:-172.30.251.0/29}"
MODEL_HOST_IP="${EBR_MODEL_HOST_IP:-}"   # set when the model server is another machine
EDGE_NET="${EBR_EDGE_NET-172.30.253.0/28}"   # the frontend's network: pinned in compose.yaml (EBR_EDGE_SUBNET); set EBR_EDGE_NET to the same value if you changed that, or to "" to print no rule for it

rules() {
cat <<RULES
iptables -N EBR-MODEL-IN 2>/dev/null || iptables -F EBR-MODEL-IN
iptables -A EBR-MODEL-IN -i lo -j ACCEPT
iptables -A EBR-MODEL-IN -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A EBR-MODEL-IN -s $GATE -p tcp --dport $PORT -j ACCEPT
iptables -A EBR-MODEL-IN -s $EGRESS_NET -j DROP
$(if [ -n "$EDGE_NET" ]; then echo "iptables -A EBR-MODEL-IN -s $EDGE_NET -j DROP"; fi)
iptables -A EBR-MODEL-IN -p tcp --dport $PORT -j DROP
iptables -A EBR-MODEL-IN -j RETURN
iptables -C INPUT -j EBR-MODEL-IN 2>/dev/null || iptables -I INPUT 1 -j EBR-MODEL-IN
iptables -N EBR-MODEL-FWD 2>/dev/null || iptables -F EBR-MODEL-FWD
iptables -A EBR-MODEL-FWD -s $MODEL_NET ! -d $MODEL_NET -j DROP
$(if [ -n "$MODEL_HOST_IP" ]; then echo "iptables -A EBR-MODEL-FWD -s $GATE -d $MODEL_HOST_IP -p tcp --dport $PORT -j RETURN"; fi)
iptables -A EBR-MODEL-FWD -s $EGRESS_NET ! -d $EGRESS_NET -m conntrack --ctstate NEW -j DROP
$(if [ -n "$EDGE_NET" ]; then echo "iptables -A EBR-MODEL-FWD -s $EDGE_NET ! -d $EDGE_NET -m conntrack --ctstate NEW -j DROP"; fi)
iptables -A EBR-MODEL-FWD -j RETURN
iptables -C DOCKER-USER -j EBR-MODEL-FWD 2>/dev/null || iptables -I DOCKER-USER 1 -j EBR-MODEL-FWD
RULES
}

need_root_and_iptables() {
  [ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
  command -v iptables >/dev/null 2>&1 || { echo "iptables not found; nothing was changed" >&2; exit 1; }
}

case "${1:-}" in
  "") rules ;;
  --apply) need_root_and_iptables; rules | sh -e; echo "applied (remove with --remove)";;
  --remove) need_root_and_iptables
    iptables -D INPUT -j EBR-MODEL-IN 2>/dev/null || true
    iptables -D DOCKER-USER -j EBR-MODEL-FWD 2>/dev/null || true
    for c in EBR-MODEL-IN EBR-MODEL-FWD; do iptables -F $c 2>/dev/null && iptables -X $c 2>/dev/null || true; done; echo removed ;;
  *) echo "usage: model_firewall.sh [--apply|--remove]" >&2; exit 2 ;;
esac
