"""Network-isolation probes, run INSIDE a container of a disposable Compose project (standard library only; works with any Python 3 image):

    docker exec -i ebrsmoke-backend-1 python - tcp:172.30.250.10:11434=open tcp:8.8.8.8:53=closed http:POST:172.30.250.10:11434:/api/pull=403 < deploy/isolation_check.py

Each argument is one probe and its expected outcome:
    tcp:HOST:PORT=open|closed          can a TCP connection be made within 4 seconds?
    http:METHOD:HOST:PORT:PATH=STATUS  the HTTP status the server answers (an empty body is sent with POST/PUT/DELETE)
Prints PASS/FAIL for each and exits 1 if any failed. It sends nothing but these probes and reads at most 2 KB of any answer.
"""

import http.client
import socket
import sys


def tcp(host, port):
    try:
        socket.create_connection((host, int(port)), timeout=4).close()
        return "open"
    except OSError:
        return "closed"


def http_status(method, host, port, path):
    try:
        conn = http.client.HTTPConnection(host, int(port), timeout=6)
        conn.request(method, path, body=b"{}" if method in ("POST", "PUT", "DELETE") else None, headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read(2048)
        status = str(response.status)
        conn.close()
        return status
    except OSError:
        return "unreachable"


failed = 0
for probe in sys.argv[1:]:
    spec, expected = probe.rsplit("=", 1)
    kind, rest = spec.split(":", 1)
    if kind == "tcp":
        host, port = rest.rsplit(":", 1)
        got = tcp(host, port)
    else:
        method, host, port, path = rest.split(":", 3)
        got = http_status(method, host, port, path)
    ok = got == expected
    failed += 0 if ok else 1
    print(("PASS  " if ok else "FAIL  ") + f"{spec} -> {got}" + ("" if ok else f" (expected {expected})"))
sys.exit(1 if failed else 0)
