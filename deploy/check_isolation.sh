#!/bin/sh
# Negative AND positive reachability matrix of a running stack, from inside its containers (needs the stack up with the overlays you use). Changes nothing.
#   COMPOSE_PROJECT_NAME=ebrsmoke EBR_MODEL_HOST=192.168.65.254 EBR_MODEL_PORT=11435 sh deploy/check_isolation.sh        # a disposable project
# EBR_MODEL_HOST / EBR_MODEL_PORT: where the model server is as the gate sees it (default: no positive model-host probe). The firewall rules of deploy/model_firewall.sh
# must be applied for the internet / host / LAN rows to hold (Docker's own networks cannot do that part). Exit status 1 if any row fails.
set -u
P="${COMPOSE_PROJECT_NAME:-ebr}"
HERE="$(cd "$(dirname "$0")" && pwd)"
fail=0
ip() { docker inspect "$P-$1-1" -f "{{(index .NetworkSettings.Networks \"${P}_$2\").IPAddress}}" 2>/dev/null; }
PG=$(ip postgres private); BW=$(ip backend web); BM=$(ip backend model); FW=$(ip frontend web); FE=$(ip frontend edge); GM=$(ip model-gate model); GE=$(ip model-gate egress)
nc_() { # container expected target
  if docker exec "$P-$1-1" nc -z -w 3 "${3%:*}" "${3#*:}" >/dev/null 2>&1; then got=open; else got=closed; fi
  if [ "$got" = "$2" ]; then echo "PASS  $1 -> $3 is $got"; else echo "FAIL  $1 -> $3 is $got (expected $2)"; fail=1; fi
}
echo "== frontend: reaches the backend only"
nc_ frontend open "$BW:8731"; nc_ frontend open backend:8731
for t in "$PG:5432" postgres:5432 "$GM:11434" "$GE:11434" 8.8.8.8:53 1.1.1.1:443; do nc_ frontend closed "$t"; done
echo "== model gate: reaches nothing but its model server"
for t in "$BW:8731" "$BM:8731" backend:8731 "$PG:5432" postgres:5432 "$FW:8080" "$FE:8080" 8.8.8.8:53 1.1.1.1:443; do nc_ model-gate closed "$t"; done
[ -n "${EBR_MODEL_HOST:-}" ] && nc_ model-gate open "$EBR_MODEL_HOST:${EBR_MODEL_PORT:-11434}"
echo "== backend: database, frontend (the proxy path) and the gate; nothing else"
docker exec -i "$P-backend-1" python - "tcp:$GM:11434=open" tcp:postgres:5432=open "tcp:$PG:5432=open" "tcp:$FW:8080=open" "tcp:$GE:11434=closed" tcp:8.8.8.8:53=closed tcp:1.1.1.1:443=closed \
  "http:GET:$GM:11434:/gate-health=200" "http:POST:$GM:11434:/api/pull=403" "http:DELETE:$GM:11434:/api/delete=403" "http:POST:$GM:11434:/api/create=403" "http:POST:$GM:11434:/api/copy=403" \
  "http:GET:$GM:11434:/api/version=403" "http:GET:$GM:11434:/api/chat=403" "http:POST:$GM:11434:/api/tags=403" "http:POST:$GM:11434:/api/generate=403" < "$HERE/isolation_check.py" || fail=1
[ -n "${EBR_MODEL_HOST:-}" ] && { docker exec -i "$P-backend-1" python - "tcp:$EBR_MODEL_HOST:${EBR_MODEL_PORT:-11434}=closed" < "$HERE/isolation_check.py" || fail=1; }
echo "== database: reachable from the backend only (and the admin/migrate containers, which share its network)"
[ "$fail" = 0 ] && echo "ALL ISOLATION CHECKS PASSED" || echo "SOME ISOLATION CHECKS FAILED"
exit $fail
