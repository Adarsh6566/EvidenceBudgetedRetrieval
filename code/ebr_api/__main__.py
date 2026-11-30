"""Launch the API (ONE Uvicorn worker: the model queue, the per-workspace runtimes and the rate limiters are process-local):  python -m ebr_api

Binds to 127.0.0.1 unless ``EBR_API_HOST`` says otherwise (the container image sets the all-interfaces address INSIDE its private network; nothing is published from it).
``EBR_API_PORT`` (default 8731). /query needs EBR_OLLAMA_ENABLE=1 and EBR_OLLAMA_MODEL.

Accounts: ``EBR_AUTH_MODE`` is ``required`` (invite-only accounts; the default whenever the server listens beyond loopback) or ``off`` (single-user local mode; the default on
loopback). ``off`` beyond loopback is refused unless ``EBR_AUTH_OFF_ACKNOWLEDGED=private-network-only`` says the only way in is a private network behind a proxy that is itself
loopback-only (the current single-user container deployment). More than one worker is refused: a second process would have its own queue, caches and limiters.
"""

import ipaddress
import os

import uvicorn

from ebr_api.app import create_app

ACK = "private-network-only"


def is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return host == "localhost"


def enforce_single_worker(env) -> None:
    for name in ("WEB_CONCURRENCY", "UVICORN_WORKERS"):
        if (env.get(name) or "1").strip() != "1":
            raise SystemExit(f"{name}={env.get(name)}: this application must run with ONE worker (the model queue, runtimes and rate limiters live in the process)")


def resolve_auth_mode(env, host: str) -> str:
    mode = (env.get("EBR_AUTH_MODE") or ("off" if is_loopback(host) else "required")).strip()
    if mode not in ("required", "off"):
        raise SystemExit("EBR_AUTH_MODE must be 'required' or 'off'")
    if mode == "off" and not is_loopback(host) and env.get("EBR_AUTH_OFF_ACKNOWLEDGED") != ACK:
        raise SystemExit(f"EBR_AUTH_MODE=off while listening on {host} is refused: use EBR_AUTH_MODE=required, or set EBR_AUTH_OFF_ACKNOWLEDGED={ACK} if the only way in is a private network")
    return mode


def main(env=os.environ) -> None:
    host = env.get("EBR_API_HOST", "127.0.0.1")
    enforce_single_worker(env)
    mode = resolve_auth_mode(env, host)
    uvicorn.run(create_app(env=env, auth_mode=mode), host=host, port=int(env.get("EBR_API_PORT", "8731")), workers=1)


if __name__ == "__main__":
    main()
