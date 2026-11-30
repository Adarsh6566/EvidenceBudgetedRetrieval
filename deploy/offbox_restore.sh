#!/bin/sh
# Pulls backups and erasure logs back from off-box storage into a directory, PAIRS them, and verifies. It restores NOTHING into any database: the restore itself is
# `python3 deploy/db.py restore <file> --target <name>` (docs/OCI-PROVISIONING.md, stage 12; the drill is deploy/oci/restore_drill.sh).
#
#   sh deploy/offbox_restore.sh [DEST_DIR] [--stamp ebr-<stamp>]      # default DEST ./backups; default backup: the newest
#
# Same configuration as offbox_sync.sh. What it checks, and refuses on:
#   * every dump's SHA-256 against its sidecar;
#   * the backup's metadata says how many erasure-log entries it covers (erasure_log.count). If that is more than 0 the PAIRED log erasures/<stamp>.erasures.log must exist,
#     and the NEWEST log snapshot must be a superset of it (the log is append-only: the paired log must be a byte-for-byte prefix of the newest). The newest snapshot is then
#     installed as DEST/erasures.log. (db.py restore verifies the hash chain and that the log contains the exact entry the backup recorded.)
#   * if the backup recorded no entries, no log is required; the newest snapshot is installed if there is one.
# The paired and snapshot files are kept in DEST/erasures-snapshots/ for inspection.
set -eu
ENVFILE="${EBR_OFFBOX_ENV_FILE:-/etc/ebr/offbox.env}"
if [ -r "$ENVFILE" ]; then set -a; . "$ENVFILE"; set +a; fi
DEST=""; WANT=""
while [ $# -gt 0 ]; do
  case "$1" in --stamp) WANT="${2:?--stamp needs a value}"; shift 2;; *) DEST="$1"; shift;; esac
done
DEST="${DEST:-${EBR_BACKUP_DIR:-backups}}"
if [ -z "${EBR_OFFBOX_REMOTE:-}" ] && [ -z "${EBR_OFFBOX_SSH:-}" ]; then
  echo "set EBR_OFFBOX_REMOTE or EBR_OFFBOX_SSH (see deploy/offbox_sync.sh)" >&2; exit 2
fi
mkdir -p "$DEST/erasures-snapshots"
if [ -n "${EBR_OFFBOX_REMOTE:-}" ]; then
  command -v rclone >/dev/null 2>&1 || { echo "rclone is not installed" >&2; exit 1; }
  rclone copy --include "*.dump" --include "*.dump.sha256" --include "*.dump.meta.json" --include "*.meta.json" "$EBR_OFFBOX_REMOTE" "$DEST"
  rclone copy "$EBR_OFFBOX_REMOTE/erasures" "$DEST/erasures-snapshots" 2>/dev/null || true
else
  command -v rsync >/dev/null 2>&1 || { echo "rsync is not installed" >&2; exit 1; }
  rsync -a --include "*.dump" --include "*.sha256" --include "*.meta.json" --exclude "*" "$EBR_OFFBOX_SSH"/ "$DEST"/
  rsync -a "$EBR_OFFBOX_SSH"/erasures/ "$DEST/erasures-snapshots"/ 2>/dev/null || true
fi

n=0; chosen=""
for sidecar in "$DEST"/*.dump.sha256; do
  [ -e "$sidecar" ] || continue
  dump="${sidecar%.sha256}"
  [ -e "$dump" ] || { echo "REFUSING: $sidecar has no dump" >&2; exit 1; }
  [ "$(cut -d' ' -f1 "$sidecar")" = "$(sha256sum "$dump" | cut -d' ' -f1)" ] || { echo "REFUSING: $dump does not match its checksum" >&2; exit 1; }
  n=$((n+1))
  if [ -n "$WANT" ]; then [ "$(basename "$dump" .dump)" = "$WANT" ] && chosen="$dump"; else chosen="$dump"; fi   # the glob sorts by name, i.e. by time: the last one is the newest
done
[ "$n" -gt 0 ] || { echo "REFUSING: no verified backup came back" >&2; exit 1; }
[ -n "$chosen" ] || { echo "REFUSING: no backup named $WANT came back" >&2; exit 1; }
stamp="$(basename "$chosen" .dump)"

# the newest log snapshot = the one with the most lines (append-only), ties broken by name
newest=""; most=-1
for f in "$DEST"/erasures-snapshots/*.log; do
  [ -e "$f" ] || continue
  l="$(wc -l < "$f" | tr -d ' ')"
  if [ "$l" -ge "$most" ]; then most="$l"; newest="$f"; fi
done
count="$(python3 -c 'import json,sys
try: print(int((json.load(open(sys.argv[1])).get("erasure_log") or {}).get("count", 0)))
except Exception: print(-1)' "$chosen.meta.json" 2>/dev/null || echo -1)"
paired="$DEST/erasures-snapshots/$stamp.erasures.log"
if [ "$count" != 0 ]; then
  [ "$count" != -1 ] || { echo "REFUSING: $stamp has no readable metadata, so it is unknown which erasures it needs" >&2; exit 1; }
  [ -f "$paired" ] || { echo "REFUSING: $stamp records $count erasure-log entries but its PAIRED log (erasures/$stamp.erasures.log) is not off-box" >&2; exit 1; }
  [ -n "$newest" ] || { echo "REFUSING: no erasure log snapshot came back" >&2; exit 1; }
  pl="$(wc -l < "$paired" | tr -d ' ')"
  [ "$most" -ge "$pl" ] || { echo "REFUSING: the newest erasure log ($most lines) is shorter than the one paired with $stamp ($pl lines)" >&2; exit 1; }
  head -n "$pl" "$newest" | cmp -s - "$paired" || { echo "REFUSING: the newest erasure log does not begin with the log paired with $stamp (altered, or from another installation)" >&2; exit 1; }
fi
if [ -n "$newest" ]; then cp "$newest" "$DEST/erasures.log"; echo "erasure log: $(basename "$newest") ($most lines) installed as $DEST/erasures.log"
else echo "no erasure log off-box; the backup recorded none, so none is needed"; fi
echo "pulled and verified $n backup(s) into $DEST"
echo "newest backup: $chosen"
