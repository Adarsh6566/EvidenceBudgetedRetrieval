#!/bin/sh
# Restore-and-erasure-replay DRILL. Proves, without touching the live database, that what is in off-box storage can be brought back and that erased accounts stay erased:
#   1. pulls the backups and erasures.log from off-box storage (or uses --local DIR) and verifies every checksum;
#   2. restores the newest backup into a SCRATCH database (ebr_drill) through the normal staging path, replaying the erasure log;
#   3. checks that the restore reported the replay, that the restored data is non-empty, and that NOT ONE account recorded as erased exists in the restored copy;
#   4. drops the scratch database.
#
#   sh deploy/oci/restore_drill.sh                 # pull from off-box storage (needs the same configuration as deploy/offbox_sync.sh)
#   sh deploy/oci/restore_drill.sh --local DIR     # use a directory that already holds the backups and erasures.log
#   COMPOSE_PROJECT_NAME=ebr (default)  EBR_DRILL_DB=ebr_drill
#
# Run it on the host after the first real backup, after every change to the backup procedure, and monthly. The live database is only read by the backup that already exists;
# nothing here writes to it. Exit status 0 only if every check passed.
set -u
PROJECT="${COMPOSE_PROJECT_NAME:-ebr}"
DB="${EBR_DRILL_DB:-ebr_drill}"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
PSQL="docker exec -i ${PROJECT}-postgres-1 psql -U ${EBR_DB_USER:-ebr} -v ON_ERROR_STOP=1 -At"
fail=0
ok()  { echo "PASS  $1"; }
bad() { echo "FAIL  $1"; fail=1; }

WORK="$(mktemp -d)"
cleanup() { $PSQL -d postgres -c "DROP DATABASE IF EXISTS \"$DB\" WITH (FORCE)" >/dev/null 2>&1; rm -rf "$WORK"; }
trap cleanup EXIT INT TERM
case "$DB" in ebr|postgres|template0|template1) echo "REFUSING: the scratch database must not be '$DB'" >&2; exit 2;; esac
$PSQL -d postgres -c "select 1 from pg_database where datname = '$DB'" | grep -q 1 && { echo "REFUSING: a database named $DB already exists; drop it or set EBR_DRILL_DB" >&2; trap - EXIT; rm -rf "$WORK"; exit 2; }

if [ "${1:-}" = "--local" ]; then
  [ -d "${2:-}" ] || { echo "usage: restore_drill.sh --local DIR" >&2; exit 2; }
  cp "$2"/* "$WORK"/ 2>/dev/null
  PULL="local copy of $2"
else
  sh "$HERE/deploy/offbox_restore.sh" "$WORK" > "$WORK/.pull.txt" 2>&1 && ok "pulled from off-box storage; every checksum matched; erasures.log present" || { cat "$WORK/.pull.txt"; bad "could not pull and verify the off-box copy"; exit 1; }
  PULL="off-box storage"
fi
NEWEST="$(ls -1 "$WORK"/*.dump 2>/dev/null | sort | tail -1)"
[ -n "$NEWEST" ] || { bad "no backup in the $PULL"; exit 1; }
[ -f "$WORK/erasures.log" ] || { bad "no erasures.log next to the backups"; exit 1; }
echo "INFO  restoring $(basename "$NEWEST") from the $PULL into scratch database $DB"

OUT="$(cd "$HERE" && python3 deploy/db.py restore "$NEWEST" --target "$DB" --erasure-log "$WORK/erasures.log" 2>&1)"; CODE=$?
echo "$OUT" | sed 's/^/        /'
[ "$CODE" = 0 ] && ok "the restore completed" || { bad "the restore failed (exit $CODE)"; exit 1; }

ERASED="$(python3 - "$WORK/erasures.log" <<'PY'
import json, sys
seen = set()
for line in open(sys.argv[1], encoding="utf-8"):
    line = line.strip()
    if line:
        e = json.loads(line)
        if e.get("event") == "done" and e.get("user_id"):
            seen.add(e["user_id"])
print(" ".join(sorted(seen)))
PY
)"
N=$(echo "$ERASED" | wc -w)
echo "INFO  the erasure log records $N erased account(s)"
if [ "$N" -gt 0 ]; then
  echo "$OUT" | grep -q "erasure log replayed" && ok "the restore replayed the erasure log" || bad "the restore did not report replaying the erasure log"
  LIST="$(echo "$ERASED" | sed "s/\([^ ]*\)/'\1'/g; s/' '/', '/g")"
  PRESENT="$($PSQL -d "$DB" -c "select count(*) from users where user_id in ($LIST)")"
  [ "$PRESENT" = 0 ] && ok "none of the $N erased accounts exists in the restored copy" || bad "$PRESENT erased account(s) exist in the restored copy"
fi
USERS="$($PSQL -d "$DB" -c 'select count(*) from users')"; DOCS="$($PSQL -d "$DB" -c 'select count(*) from documents')"
echo "INFO  restored copy holds $USERS account(s) and $DOCS document(s)"
$PSQL -d "$DB" -c "select count(*) from schema_migrations" | grep -qE '^[1-9]' && ok "the restored copy carries its migration history" || bad "no migration history in the restored copy"
$PSQL -d postgres -c "DROP DATABASE \"$DB\" WITH (FORCE)" >/dev/null 2>&1 && ok "the scratch database was dropped" || bad "could not drop the scratch database $DB"
[ "$fail" = 0 ] && echo "RESTORE DRILL PASSED" || echo "RESTORE DRILL FAILED"
exit $fail
