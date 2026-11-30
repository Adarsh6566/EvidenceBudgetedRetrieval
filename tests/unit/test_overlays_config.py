"""The model-connectivity overlay, the model gate, the host firewall script and the administration container, checked statically (no Docker needed). That they work together
is shown by the isolated accounts-mode stack run (deploy/smoke_accounts.py)."""

import os
import re
import subprocess
import shutil

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def code(text):
    return "\n".join(line for line in text.splitlines() if line.strip() and not line.strip().startswith("#"))


def block(text, name):
    """One service of a Compose overlay: the text between ``  name:`` and the next two-space key."""
    body = ("\n" + text).split("\nservices:\n", 1)[1].split("\nnetworks:\n", 1)[0].split("\nsecrets:\n", 1)[0]
    parts = re.split(r"^  ([\w-]+):\n", body, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))[name]


MODEL, GATE = code(read("compose.model.yaml")), read("deploy", "model-gate.conf")


def test_the_gate_forwards_exactly_two_requests_and_answers_everything_else_403():
    conf = code(GATE)
    assert re.findall(r"location (?:= )?(\S+) \{", conf) == ["/gate-health", "/api/chat", "/api/tags", "/"]
    assert re.search(r"location = /api/chat \{\s+limit_except POST \{ deny all; \}", conf) and re.search(r"location = /api/tags \{\s+limit_except GET \{ deny all; \}", conf)
    assert conf.count("proxy_pass http://ebr_model;") == 2 and conf.count("proxy_pass") == 2  # one destination
    assert re.search(r"upstream ebr_model \{\s+server model-host:11434 max_fails=0;\s+\}", conf)  # a name Compose maps; a failed address never disables the upstream
    assert re.search(r"location / \{\s+return 403", conf) and "proxy_redirect off;" in conf
    assert "allow 172.30.250.0/28;" in conf and "deny all;" in conf and "client_max_body_size 1m;" in conf
    assert "listen 11434;" in conf and "ssl" not in conf


def test_the_overlay_puts_the_backend_on_internal_networks_only_and_the_gate_on_the_one_route_to_the_host():
    gate, backend = block(MODEL, "model-gate"), block(MODEL, "backend")
    assert "ipv4_address: 172.30.250.10" in gate and "ipv4_address: 172.30.251.2" in gate and "egress" in gate
    assert re.search(r"model:\n    internal: true\n    ipam:\n      config:\n        - subnet: 172\.30\.250\.0/28", MODEL)
    assert "internal" not in MODEL.rsplit("egress:", 1)[1]  # the egress network is the only non-internal one, and only the gate joins it
    assert "egress" not in backend and "edge" not in backend and "model: {}" in backend and "private" not in backend
    assert "EBR_MODEL_ADDRESS: 172.30.250.10" in backend and 'EBR_OLLAMA_ENABLE: "1"' in backend and "EBR_OLLAMA_MODEL: ${EBR_OLLAMA_MODEL:?" in backend
    assert "model-host:${EBR_MODEL_HOST_IP:-host-gateway}" in gate and "ports:" not in MODEL and "secrets" not in gate
    assert "condition: service_healthy" in backend


def test_the_gate_is_unprivileged_read_only_and_pinned_like_the_other_services():
    gate = block(MODEL, "model-gate")
    assert re.search(r"image: nginxinc/nginx-unprivileged:1\.27-alpine", gate) and "read_only: true" in gate and "- ALL" in gate and "no-new-privileges:true" in gate and "pids_limit:" in gate
    assert not re.search(r"(?<!un)privileged:", MODEL) and "network_mode" not in MODEL and "cap_add" not in MODEL


def test_the_model_server_stays_out_of_the_stack_and_the_base_file_has_no_model_settings():
    base = code(read("compose.yaml"))
    assert "EBR_OLLAMA" not in base and "EBR_MODEL_ADDRESS" not in base and "ollama" not in base.lower()  # the base file never mentions a model server (comments are stripped)
    assert "image: ollama" not in MODEL.lower() and "ollama/ollama" not in MODEL.lower()


def test_the_firewall_script_prints_by_default_names_only_the_gate_and_removes_only_its_own_chains():
    script = read("deploy", "model_firewall.sh")
    if shutil.which("sh"):
        out = subprocess.run(["sh", os.path.join(ROOT, "deploy", "model_firewall.sh")], capture_output=True, text=True, timeout=30)
        assert out.returncode == 0 and "iptables -A EBR-MODEL-IN -s 172.30.251.2 -p tcp --dport 11434 -j ACCEPT" in out.stdout
        assert out.stdout.index("-j ACCEPT") < out.stdout.index("-j DROP")  # the allowance precedes the catch-all drop
        lines = out.stdout.splitlines()
        first = lambda needle: next(i for i, l in enumerate(lines) if needle in l)
        assert first("-i lo -j ACCEPT") < first("ESTABLISHED,RELATED") < first("-s 172.30.251.2 -p tcp --dport 11434 -j ACCEPT") < first("-s 172.30.251.0/29 -j DROP")  # local users and answers first
        assert any("-s 172.30.251.0/29 ! -d 172.30.251.0/29 -m conntrack --ctstate NEW -j DROP" in l for l in lines)  # new outbound connections only; same-network traffic is not touched
        remote = subprocess.run(["sh", os.path.join(ROOT, "deploy", "model_firewall.sh")], capture_output=True, text=True, timeout=30, env={**os.environ, "EBR_MODEL_HOST_IP": "10.1.2.3", "EBR_EDGE_NET": "172.19.0.0/16"}).stdout.splitlines()
        rule = next(i for i, l in enumerate(remote) if "-d 10.1.2.3 -p tcp --dport 11434 -j RETURN" in l)
        assert rule < next(i for i, l in enumerate(remote) if "172.30.251.0/29 ! -d" in l) and any("-s 172.19.0.0/16 ! -d 172.19.0.0/16 -m conntrack --ctstate NEW -j DROP" in l for l in remote)
        assert subprocess.run(["sh", os.path.join(ROOT, "deploy", "model_firewall.sh"), "--bogus"], capture_output=True, text=True, timeout=30).returncode == 2
    assert 'case "${1:-}" in\n  "") rules ;;' in script and "--apply)" in script and '"$(id -u)" = 0' in script
    assert re.findall(r"iptables -F (\S+)", script)[:1] == ["EBR-MODEL-IN"] and "iptables -F INPUT" not in script and "-F FORWARD" not in script and "--flush" not in script


def test_the_admin_container_holds_only_the_admin_secret_publishes_nothing_and_never_starts_with_up():
    roles = read("compose.roles.yaml")
    admin = block(code(roles), "admin")
    assert 'profiles: ["admin"]' in admin and "ports:" not in admin and "- ebr_admin_password" in admin
    assert admin.count("- ebr_") == 1 and "ebr_runtime" not in admin and "ebr_migrator" not in admin and "ebr_db_password" not in admin and "ebr_backup" not in admin
    assert "EBR_DB_USER: ebr_admin" in admin and "- private" in admin and "edge" not in admin and "model" not in admin
    assert "read_only: true" in admin and "- ALL" in admin and "no-new-privileges:true" in admin and 'user: "${EBR_ADMIN_UID:-10001}:${EBR_ADMIN_GID:-10001}"' in admin
    assert "${EBR_BACKUP_DIR:-./backups}:/backups" in admin and "EBR_BACKUP_DIR: /backups" in admin and 'entrypoint: ["python", "-m", "ebr_api.admin"]' in admin
    for other in ("migrate", "backend"):
        assert "ebr_admin_password" not in block(code(roles), other)  # no long-running service holds the administrator's secret
    assert "ebr_admin_password:\n    file: ./secrets/ebr_admin_password.txt" in roles


def test_the_hosted_overlay_gives_the_admin_container_the_public_address():
    hosted = code(read("compose.hosted.yaml"))
    assert "EBR_PUBLIC_URL: https://${EBR_DOMAIN}" in block(hosted, "admin")
