"""Administration from the command line (there are no administration endpoints):  python -m ebr_api.admin <command>

    create-admin --email E [--display-name N] [--adopt-legacy] [--password-stdin]   the first account (prompts twice for a password, or reads one line from stdin)
    invite --email E [--role member|admin] [--days 7]            prints a one-time link; the e-mail address is the invitation's
    reset-link --email E [--days 1]                              a one-time link that sets a new password (ends all sessions)
    list-users | list-invites | revoke-invite ID
    deactivate --email E | reactivate --email E                  deactivating ends the sessions and keeps the data
    unlock --email E | revoke-sessions --email E
    purge-user --email E --confirm E                             deletes the account and EVERYTHING in its workspace; recorded in the erasure log first (see docs/BACKUP-RECOVERY.md)
    reconcile                                                    finishes purges that were interrupted
    prune                                                        deletes expired query history and sessions in every workspace
    status | audit [--limit N]

It uses the configured database (the same ``EBR_DB_*`` / ``EBR_API_DB`` variables as the server); in the hosted deployment run it as the ``ebr_admin`` role. Links are
built from ``EBR_PUBLIC_URL`` (the site's address, scheme included); the token is in the URL FRAGMENT so it never reaches a server log or a Referer header.
Nothing here prints a password hash or a stored token, and tokens are shown once.
"""

from __future__ import annotations

import argparse
import datetime
import getpass
import os
import sys
from typing import Callable, Optional

from ebr_api import auth as AU
from ebr_api import erasure_log as EL
from ebr_api import store as ST

__all__ = ["main"]


def _stamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _link(env, kind: str, token: str) -> str:
    base = (env.get("EBR_PUBLIC_URL") or "<set EBR_PUBLIC_URL to the site address>").rstrip("/")
    return f"{base}/#{kind}={token}"


def _user(store, email: str) -> dict:
    user = store.user_by_email(email)
    if user is None:
        raise SystemExit(f"no account with that e-mail address")
    return user


def _read_password(args, stdin, ask) -> str:
    if args.password_stdin:
        return stdin.readline().rstrip("\r\n")
    first, second = ask("Password: "), ask("Password again: ")
    if first != second:
        raise SystemExit("the two passwords differ")
    return first


def main(argv=None, env=None, *, store=None, stdin=None, out=print, ask: Optional[Callable[[str], str]] = None, now: Callable[[], datetime.datetime] = None,
         password_log2_n: int = AU.SCRYPT_LOG2_N) -> int:
    env = os.environ if env is None else env
    stdin = stdin or sys.stdin
    ask = ask or getpass.getpass
    parser = argparse.ArgumentParser(prog="python -m ebr_api.admin", description="Administer accounts, invitations and erasures.")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, *flags, **kw):
        p = sub.add_parser(name, help=kw.pop("help", None))
        for flag in flags:
            p.add_argument(flag[0], **flag[1])
        return p

    email = ("--email", {"required": True})
    add("create-admin", email, ("--display-name", {"default": ""}), ("--adopt-legacy", {"action": "store_true"}), ("--password-stdin", {"action": "store_true"}))
    add("invite", email, ("--role", {"default": "member", "choices": ("member", "admin")}), ("--days", {"type": int, "default": AU.INVITE_DAYS}))
    add("reset-link", email, ("--days", {"type": int, "default": 1}))
    add("list-users"), add("list-invites"), add("revoke-invite", ("invite_id", {})), add("deactivate", email), add("reactivate", email), add("unlock", email)
    add("revoke-sessions", email)
    add("purge-user", email, ("--confirm", {"required": True}), ("--erasure-log", {"default": None}))
    add("reconcile", ("--erasure-log", {"default": None})), add("prune"), add("status", ("--erasure-log", {"default": None})), add("audit", ("--limit", {"type": int, "default": 20}))
    args = parser.parse_args(argv)
    store = store or ST.open_store(None, env)
    auth = AU.AuthService(store, password_log2_n=password_log2_n, **({"now": now} if now else {}))
    stamp = (lambda: (now() if now else datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds"))

    def audit(event, user=None, detail=""):
        store.audit(ts=stamp(), event=event, user_id=user["user_id"] if user else None, workspace_id=user["workspace_id"] if user else None, detail=("cli " + detail).strip())

    command = args.command
    try:
        if command == "create-admin":
            password = _read_password(args, stdin, ask)
            AU.check_password_policy(password, args.email)
            made = store.create_user_with_workspace(email=args.email, password_hash=AU.hash_password(password, log2_n=password_log2_n), created_at=stamp(), display_name=args.display_name.strip()[:100],
                                                    role="admin", adopt_legacy=args.adopt_legacy)
            audit("admin_created", store.user_by_id(made["user_id"]), "adopted legacy workspace" if args.adopt_legacy else "")
            out(f"created administrator {args.email.strip().lower()}" + (" (adopted the legacy workspace: everything that existed before accounts is now theirs)" if args.adopt_legacy else ""))
        elif command in ("invite", "reset-link"):
            token = auth.create_invite(email=args.email, role=getattr(args, "role", "member"), purpose="invite" if command == "invite" else "reset", days=args.days)
            out(f"one-time link, valid {args.days} day(s), shown only now:\n{_link(env, 'invite' if command == 'invite' else 'reset', token)}")
            audit("invite_created" if command == "invite" else "reset_link_created", store.user_by_email(args.email) if command == "reset-link" else None)
        elif command == "list-users":
            for u in store.list_users():
                out(f"{u['email']}  {u['role']}  {'active' if u['is_active'] else 'DEACTIVATED'}  last login {u['last_login_at'] or 'never'}  created {u['created_at']}"
                    + (f"  LOCKED until {u['locked_until']}" if u["locked_until"] and u["locked_until"] > stamp() else ""))
        elif command == "list-invites":
            for i in store.list_invites():
                state = f"used {i['used_at']}" if i["used_at"] else ("expired" if i["expires_at"] <= stamp() else "open")
                out(f"{i['invite_id']}  {i['purpose']}  {i['email']}  {i['role']}  expires {i['expires_at']}  {state}")
        elif command == "revoke-invite":
            out("revoked" if store.revoke_invite(args.invite_id) else "no such open invitation")
        elif command in ("deactivate", "reactivate"):
            user = _user(store, args.email)
            store.set_user_active(user["user_id"], command == "reactivate")
            audit("user_" + command + "d", user)
            out(f"{command}d {user['email']}" + ("; its sessions ended, its data is kept" if command == "deactivate" else ""))
        elif command == "unlock":
            user = _user(store, args.email)
            store.set_lock(user["user_id"], None, reset_failures=True)
            audit("user_unlocked", user)
            out(f"unlocked {user['email']}")
        elif command == "revoke-sessions":
            user = _user(store, args.email)
            out(f"ended {store.delete_user_sessions(user['user_id'])} session(s) of {user['email']}")
            audit("sessions_revoked", user)
        elif command == "purge-user":
            user = _user(store, args.email)
            if args.confirm.strip().lower() != user["email"]:
                raise SystemExit("--confirm must repeat the account's e-mail address exactly; nothing was changed")
            log = EL.ErasureLog(args.erasure_log or EL.default_path(env))
            result = EL.purge_user_with_log(store, log, user["user_id"])
            store.audit(ts=stamp(), event="user_purged", user_id=user["user_id"], workspace_id=user["workspace_id"], detail="cli")
            out(f"purged {user['email']}: account, workspace and everything in it deleted; recorded in the erasure log {log.path}\n"
                f"A running server drops the workspace's search index from memory within seconds of its next request.\n"
                f"Backups made earlier still contain the data for up to 30 days; a restore replays this purge (see docs/BACKUP-RECOVERY.md).")
            if not result["logged"]:
                raise SystemExit("the account disappeared while purging")
        elif command == "reconcile":
            log = EL.ErasureLog(args.erasure_log or EL.default_path(env))
            done = EL.reconcile(store, log)
            out(f"finished {len(done)} interrupted purge(s)" if done else "nothing to finish")
        elif command == "prune":
            moment = (now() if now else datetime.datetime.now(datetime.timezone.utc))
            queries = store.prune_all_queries()
            sessions = store.purge_expired_sessions(now=moment.isoformat(timespec="seconds"),
                                                    idle_cutoff=(moment - datetime.timedelta(seconds=AU.SESSION_IDLE_SECONDS)).isoformat(timespec="seconds"))
            out(f"deleted {queries} expired answer(s) and {sessions} expired session(s)")
        elif command == "status":
            log = EL.ErasureLog(args.erasure_log or EL.default_path(env))
            head = log.head() if log.exists() else {"count": 0, "hash": EL.GENESIS}
            out(f"{store.global_counts()}\nerasure log: {head['count']} entries, {len(log.pending()) if log.exists() else 0} unfinished")
        elif command == "audit":
            for row in store.list_audit(args.limit):
                out(f"{row['ts']}  {row['event']}  user={row['user_id'] or '-'}  ip={row['ip'] or '-'}  {row['detail']}")
    except (AU.AuthError, ST.DuplicateEmail, ValueError, EL.ErasureLogError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
