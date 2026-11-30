#!/bin/sh
# Copies the database backups, their checksums and metadata, and the erasure log OFF this machine (an S3-compatible bucket through rclone, or rsync over SSH).
# Idempotent; safe to run hourly and after every purge-user. See docs/OCI-PROVISIONING.md, stage 11.
#
#   sh deploy/offbox_sync.sh                       # uses /etc/ebr/offbox.env when it exists (see below), else the variables in the environment
#   EBR_OFFBOX_DRY_RUN=1 sh deploy/offbox_sync.sh  # show what would be copied
#
# Configuration (environment, or the file named by EBR_OFFBOX_ENV_FILE, default /etc/ebr/offbox.env, mode 0600, never in the repository):
#   EBR_OFFBOX_REMOTE=ocibackup:ebr-backups        an rclone remote:bucket[/prefix]; its settings come from RCLONE_CONFIG_<NAME>_* variables in the same file, e.g. for Oracle's
#                                                  S3-compatible API:  RCLONE_CONFIG_OCIBACKUP_TYPE=s3  _PROVIDER=Other  _ENDPOINT=https://<namespace>.compat.objectstorage.<region>.oci.customer-oci.com
#                                                  _REGION=<region>  _ACCESS_KEY_ID=...  _SECRET_ACCESS_KEY=...  _NO_CHECK_BUCKET=true  _FORCE_PATH_STYLE=true
#   EBR_OFFBOX_SSH=backup@host:/srv/ebr-backups    alternative: rsync over SSH
#   EBR_BACKUP_DIR=/path                           default ./backups
#
# What lands off-box, and the names (every name is unique; nothing is ever overwritten or deleted by this script):
#   ebr-<stamp>.dump, .dump.sha256, .dump.meta.json     the backup (copied with --immutable after its checksum is verified)
#   erasures/ebr-<stamp>.erasures.log                   the erasure log AS IT WAS when this backup was first copied off-box: the log PAIRED with that backup, named by the
#                                                       backup's own stamp. The log is append-only, so it contains everything the backup's metadata recorded (a restore checks that).
#   erasures/erasures-<UTC time>-<lines>.log            a snapshot on every run, so the newest log is never more than one run old
# A restore pairs each dump with its erasure log by that name (deploy/offbox_restore.sh). Every copy is read back and compared before this script reports success; the exit
# status is 0 only if everything verified. Retention is the bucket's lifecycle rule, never a delete from this host.
set -eu
ENVFILE="${EBR_OFFBOX_ENV_FILE:-/etc/ebr/offbox.env}"
if [ -r "$ENVFILE" ]; then set -a; . "$ENVFILE"; set +a; fi
DIR="${EBR_BACKUP_DIR:-backups}"
[ -d "$DIR" ] || { echo "no backup directory: $DIR" >&2; exit 1; }
if [ -z "${EBR_OFFBOX_REMOTE:-}" ] && [ -z "${EBR_OFFBOX_SSH:-}" ]; then
  echo "set EBR_OFFBOX_REMOTE (rclone) or EBR_OFFBOX_SSH (rsync over SSH), in the environment or in $ENVFILE; nothing was copied" >&2
  exit 2
fi
LOG="$DIR/erasures.log"
log_sha() { sha256sum "$LOG" | cut -d' ' -f1; }
# how many erasure-log entries a backup's metadata says it covers (0 when it recorded none; -1 when the metadata is absent or unreadable)
meta_count() { python3 -c 'import json,sys
try: print(int((json.load(open(sys.argv[1])).get("erasure_log") or {}).get("count", 0)))
except Exception: print(-1)' "$1" 2>/dev/null || echo -1; }

n=0
for sidecar in "$DIR"/*.dump.sha256; do
  [ -e "$sidecar" ] || continue
  dump="${sidecar%.sha256}"
  [ -e "$dump" ] || { echo "REFUSING: $sidecar has no dump next to it; nothing was copied" >&2; exit 1; }
  expected="$(cut -d' ' -f1 "$sidecar")"
  actual="$(sha256sum "$dump" | cut -d' ' -f1)"
  [ "$expected" = "$actual" ] || { echo "REFUSING: $dump does not match its checksum; nothing was copied" >&2; exit 1; }
  # a backup that recorded erasures can only be restored with its log: the log must exist here before anything is copied
  if [ ! -f "$LOG" ]; then
    c="$(meta_count "$dump.meta.json")"
    [ "$c" = 0 ] || { echo "REFUSING: $(basename "$dump") records erasure-log entries (or has no readable metadata) but $LOG does not exist; nothing was copied" >&2; exit 1; }
  fi
  n=$((n+1))
done
DRY=""; [ "${EBR_OFFBOX_DRY_RUN:-}" = 1 ] && DRY="--dry-run"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
if [ -f "$LOG" ]; then LINES="$(printf %07d "$(wc -l < "$LOG" | tr -d ' ')")"; else LINES=0000000; fi
SNAP="erasures-$STAMP-$LINES.log"

if [ -n "${EBR_OFFBOX_REMOTE:-}" ]; then
  command -v rclone >/dev/null 2>&1 || { echo "rclone is not installed" >&2; exit 1; }
  rclone copy $DRY --immutable --include "*.dump" --include "*.dump.sha256" --include "*.dump.meta.json" --include "*.meta.json" "$DIR" "$EBR_OFFBOX_REMOTE"
  if [ -z "$DRY" ]; then
    rclone check --one-way --include "*.dump" --include "*.dump.sha256" --include "*.dump.meta.json" --include "*.meta.json" "$DIR" "$EBR_OFFBOX_REMOTE"
  fi
  if [ -f "$LOG" ]; then
    # 1. the PAIRED log of every backup that has none off-box yet (created once, never replaced). One listing per run, not one request per backup.
    EXISTING="$(rclone lsf "$EBR_OFFBOX_REMOTE/erasures/" 2>/dev/null || true)"
    for dump in "$DIR"/*.dump; do
      [ -e "$dump" ] || continue
      name="$(basename "$dump" .dump).erasures.log"
      pair="erasures/$name"
      if ! printf '%s\n' "$EXISTING" | grep -qxF "$name"; then
        rclone copyto $DRY --immutable "$LOG" "$EBR_OFFBOX_REMOTE/$pair"
        if [ -z "$DRY" ]; then
          [ "$(rclone cat "$EBR_OFFBOX_REMOTE/$pair" | sha256sum | cut -d' ' -f1)" = "$(log_sha)" ] || { echo "the paired erasure log $pair does not read back identical" >&2; exit 1; }
        fi
      fi
    done
    # 2. this run's snapshot
    rclone copyto $DRY "$LOG" "$EBR_OFFBOX_REMOTE/erasures/$SNAP"
    if [ -z "$DRY" ]; then
      [ "$(rclone cat "$EBR_OFFBOX_REMOTE/erasures/$SNAP" | sha256sum | cut -d' ' -f1)" = "$(log_sha)" ] || { echo "the off-box erasure log snapshot does not read back identical" >&2; exit 1; }
    fi
  fi
else
  command -v rsync >/dev/null 2>&1 || { echo "rsync is not installed" >&2; exit 1; }
  rsync -a $DRY --ignore-existing --include "*.dump" --include "*.sha256" --include "*.meta.json" --exclude "*" "$DIR"/ "$EBR_OFFBOX_SSH"/
  if [ -f "$LOG" ]; then
    for dump in "$DIR"/*.dump; do
      [ -e "$dump" ] || continue
      rsync -a $DRY --mkpath --ignore-existing "$LOG" "$EBR_OFFBOX_SSH"/erasures/"$(basename "$dump" .dump)".erasures.log
    done
    rsync -a $DRY --mkpath --checksum "$LOG" "$EBR_OFFBOX_SSH"/erasures/"$SNAP"
  fi
fi
echo "off-box copy done and verified: $n backup(s), each with its paired erasure log, and the erasure log snapshot"
