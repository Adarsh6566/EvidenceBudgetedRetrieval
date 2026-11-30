"""The Docker network topology of the stack as Compose RENDERS it (``docker compose config`` over every overlay together), not as fragments of text: which services share
a network, which networks are internal, which have no route out, and where the backend listens. Skipped when Docker Compose is not installed; the real reachability
checks (``deploy/isolation_check.py``, run against a disposable stack) are what prove the Docker side of it."""

import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FILES = ["compose.yaml", "compose.roles.yaml", "compose.hosted.yaml", "compose.model.yaml"]


def render(files):
    docker = shutil.which("docker")
    if not docker:
        pytest.skip("docker is not installed")
    args = [docker, "compose"] + [x for f in files for x in ("-f", f)] + ["--profile", "admin", "config", "--format", "json"]
    env = {**os.environ, "EBR_DOMAIN": "ebr.example.org", "EBR_OLLAMA_MODEL": "m"}
    for name in ("COMPOSE_PROJECT_NAME", "EBR_WEB_SUBNET", "EBR_WEB_BACKEND_IP"):
        env.pop(name, None)
    out = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        pytest.skip("docker compose is not usable here: " + out.stderr[:200])
    return json.loads(out.stdout)


@pytest.fixture(scope="module")
def stack():
    return render(FILES)


def nets(stack, name):
    return set(stack["services"][name].get("networks") or {})


def shared(stack, a, b):
    return nets(stack, a) & nets(stack, b)


def test_the_frontend_reaches_the_backend_and_nothing_else_inside_the_stack(stack):
    assert nets(stack, "frontend") == {"web", "edge"}
    assert shared(stack, "frontend", "backend") == {"web"}
    for other in ("postgres", "migrate", "admin", "model-gate"):
        assert not shared(stack, "frontend", other), other


def test_postgres_shares_a_network_only_with_the_services_that_may_use_it(stack):
    allowed = {"backend", "migrate", "admin"}
    for name in stack["services"]:
        if name != "postgres" and shared(stack, "postgres", name):
            assert name in allowed, name
    assert nets(stack, "postgres") == {"private"} and stack["networks"]["private"]["internal"] is True


def test_the_model_gate_shares_a_network_with_the_backend_only_through_the_model_network_and_the_backend_does_not_listen_there(stack):
    assert shared(stack, "model-gate", "backend") == {"model"}
    for other in ("postgres", "frontend", "migrate", "admin"):
        assert not shared(stack, "model-gate", other), other
    backend = stack["services"]["backend"]
    web_ip = backend["networks"]["web"]["ipv4_address"]
    assert backend["environment"]["EBR_API_HOST"] == web_ip and "0.0.0.0" not in backend["environment"].values()  # the API listens on the web address alone
    assert "model" in backend["networks"] and not backend["networks"]["model"]  # no address of its own is needed there, and nothing listens on it
    assert backend["environment"]["EBR_MODEL_ADDRESS"] == stack["services"]["model-gate"]["networks"]["model"]["ipv4_address"]


def test_only_the_front_door_and_the_gate_have_a_network_that_leaves_the_host_and_neither_can_masquerade(stack):
    internal = {n for n, c in stack["networks"].items() if c.get("internal")}
    external = set(stack["networks"]) - internal
    assert external == {"edge", "egress"} and internal == {"private", "web", "model"}
    for name in external:
        assert stack["networks"][name]["driver_opts"]["com.docker.network.bridge.enable_ip_masquerade"] == "false"
    for name, service in stack["services"].items():
        outside = nets(stack, name) & external
        assert outside == {"frontend": {"edge"}, "model-gate": {"egress"}}.get(name, set()), name


def test_only_the_frontend_publishes_ports_and_only_at_the_public_ones(stack):
    published = {name: [p["published"] for p in service.get("ports") or []] for name, service in stack["services"].items() if service.get("ports")}
    assert published == {"frontend": ["80", "443"]}


def test_the_admin_container_is_database_side_only_with_one_secret_and_a_host_folder(stack):
    admin = stack["services"]["admin"]
    assert set(admin["networks"]) == {"private"} and list(admin["secrets"][0].values())[0] == "ebr_admin_password" and len(admin["secrets"]) == 1
    assert [v["target"] for v in admin["volumes"]] == ["/backups"] and admin["volumes"][0]["type"] == "bind" and admin["read_only"] is True


def test_without_the_overlays_the_base_stack_has_the_same_separation():
    base = render(["compose.yaml"])
    assert set(base["services"]["frontend"]["networks"]) == {"web", "edge"} and "private" not in base["services"]["frontend"]["networks"]
    assert set(base["services"]["backend"]["networks"]) == {"private", "web"} and set(base["services"]["postgres"]["networks"]) == {"private"}
    published = {n: [p["host_ip"] for p in s.get("ports") or []] for n, s in base["services"].items() if s.get("ports")}
    assert published == {"frontend": ["127.0.0.1"]}


def test_every_address_on_the_web_network_is_pinned_so_restart_order_cannot_swap_them(stack):
    """Found by restarting the whole stack: the frontend came up first, was handed the lowest free address, which was the backend's pinned one, and the backend could not start."""
    import ipaddress
    subnet = ipaddress.ip_network(stack["networks"]["web"]["ipam"]["config"][0]["subnet"])
    pinned = {n: s["networks"]["web"].get("ipv4_address") for n, s in stack["services"].items() if "web" in (s.get("networks") or {})}
    assert set(pinned) == {"frontend", "backend"} and all(pinned.values()) and len(set(pinned.values())) == 2
    assert all(ipaddress.ip_address(a) in subnet for a in pinned.values())


def test_the_edge_network_has_a_pinned_subnet_so_the_host_firewall_keeps_matching_after_it_is_recreated(stack):
    import ipaddress
    edge = stack["networks"]["edge"]
    subnet = ipaddress.ip_network(edge["ipam"]["config"][0]["subnet"])
    assert str(subnet) == "172.30.253.0/28"
    others = [ipaddress.ip_network(stack["networks"][n]["ipam"]["config"][0]["subnet"]) for n in ("web", "model", "egress")]
    assert not any(subnet.overlaps(o) for o in others)  # nothing else in the stack shares its range
    firewall = open(os.path.join(ROOT, "deploy", "model_firewall.sh"), encoding="utf-8").read()
    assert 'EDGE_NET="${EBR_EDGE_NET-172.30.253.0/28}"' in firewall  # the script's default is that very subnet
