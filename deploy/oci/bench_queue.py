"""Measures what the model queue really delivers for N simultaneous users (standard library only). It exists so that no capacity number is ever promised unmeasured.

    python deploy/oci/bench_queue.py --base https://ebr-pilot.duckdns.org --verify-tls --allow-remote --users 5 --rounds 3 --prefix bench-20261120- \
        --admin-cmd "ssh ubuntu@HOST 'cd ~/ebr && docker compose -f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml run --rm -T admin'"

What it does: creates N throw-away accounts through the administration container (prefix-named, e-mail addresses that cannot receive mail), gives each one document, then for
each round has ALL users ask a different question at the same instant, and records for every question the HTTP status and the seconds it took. At the end it purges the
accounts. It prints the status counts and the latency distribution per round and overall, and what the queue limits (10 waiting, one running or waiting question per user,
90 s wait, 240 s per question) imply: a refusal (503 model_busy, 429) is the system working as designed, not an error, and is counted separately from failures.

Run it with the real model, when nobody else is using the site (it competes with them for the one model slot). It is NOT a smoke test and asserts nothing about answers.
Results are meaningful only for the model, hardware and settings they were taken with: write them down next to the model name.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import smoke_accounts as S  # noqa: E402  (the client, the admin helper and the sample documents)

QUESTIONS = [
    "What is the deployment region of Orion Gateway?",
    "What is the service tier of Orion Gateway?",
    "What is the deployment region of Quartz Ledger?",
]


def percentile(values, p):
    if not values:
        return float("nan")
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="deploy/oci/bench_queue.py")
    parser.add_argument("--base", required=True)
    parser.add_argument("--host", default=None)
    parser.add_argument("--verify-tls", action="store_true")
    parser.add_argument("--allow-remote", action="store_true")
    parser.add_argument("--admin-cmd", required=True)
    parser.add_argument("--users", type=int, default=5)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--prefix", required=True, help="e-mail prefix of the throw-away accounts, e.g. bench-20261120-")
    parser.add_argument("--email-domain", default="example.org")
    args = parser.parse_args(argv)
    if not 1 <= args.users <= 30 or not 1 <= args.rounds <= 20:
        parser.error("--users 1..30 and --rounds 1..20")
    host = urllib.parse.urlsplit(args.base).hostname
    if host not in ("127.0.0.1", "localhost", "::1") and not args.allow_remote:
        print("REFUSING: this creates and purges accounts on the server; pass --allow-remote to confirm", file=sys.stderr)
        return 2
    mail = lambda i: f"{args.prefix}u{i}@{args.email_domain}"
    clients = []
    try:
        print(f"creating {args.users} throw-away accounts ({mail(1)} ...)", flush=True)
        for i in range(1, args.users + 1):
            link = S.admin(args.admin_cmd, "invite", "--email", mail(i))
            c = S.Client(args.base, args.host, args.verify_tls)
            status, _, _, cookies = c.call("POST", "/api/auth/accept-invite", {"token": S.token_of(link), "password": S.PASSWORD, "display_name": f"bench {i}"}, cookie=None)
            if status != 201:
                raise RuntimeError(f"could not create account {i}: HTTP {status}")
            c.adopt(cookies)
            c.call("POST", "/api/documents", {"title": "Orion Gateway", "text": S.ORION})
            c.call("POST", "/api/documents", {"title": "Quartz Ledger", "text": S.QUARTZ})
            clients.append(c)
        overall = []
        for rnd in range(1, args.rounds + 1):
            results = [None] * len(clients)

            def ask(i):
                started = time.monotonic()
                status, _, body, _ = clients[i].call("POST", "/api/query", {"question": f"{QUESTIONS[(i + rnd) % len(QUESTIONS)]} (benchmark round {rnd}, user {i + 1})"})
                code = ((body or {}).get("detail") or {}).get("code") if isinstance((body or {}).get("detail"), dict) else None
                results[i] = (status, code, time.monotonic() - started)

            threads = [threading.Thread(target=ask, args=(i,)) for i in range(len(clients))]
            wall = time.monotonic()
            for t in threads:
                t.start()
            for t in threads:
                t.join(600)
            wall = time.monotonic() - wall
            overall += results
            answered = [r[2] for r in results if r and r[0] == 200]
            refused = [(r[0], r[1]) for r in results if r and r[0] in (429, 503)]
            failed = [(r[0], r[1]) for r in results if r and r[0] not in (200, 429, 503)]
            print(f"round {rnd}: {len(answered)} answered, {len(refused)} refused by design {sorted(set(refused))}, {len(failed)} failed {failed}; wall {wall:.1f}s; "
                  f"answered latency p50 {percentile(answered, 50):.1f}s p95 {percentile(answered, 95):.1f}s max {max(answered, default=float('nan')):.1f}s", flush=True)
        ok = [r[2] for r in overall if r and r[0] == 200]
        print(f"\nOVERALL ({args.users} simultaneous users x {args.rounds} rounds = {len(overall)} questions): "
              f"{len(ok)} answered ({100 * len(ok) / len(overall):.0f}%), "
              f"{sum(1 for r in overall if r and r[0] in (429, 503))} refused by design, {sum(1 for r in overall if r and r[0] not in (200, 429, 503))} failed")
        if ok:
            print(f"answered latency: p50 {statistics.median(ok):.1f}s  p95 {percentile(ok, 95):.1f}s  max {max(ok):.1f}s; the model slot serves one question at a time, so the Nth "
                  f"simultaneous user waits about N x the single-question time (limits: wait 90 s, question 240 s)")
        return 0
    finally:
        print("purging the throw-away accounts", flush=True)
        for i in range(1, len(clients) + 1):
            try:
                S.admin(args.admin_cmd, "purge-user", "--email", mail(i), "--confirm", mail(i))
            except Exception as exc:  # noqa: BLE001
                print(f"  could not purge {mail(i)}: {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
