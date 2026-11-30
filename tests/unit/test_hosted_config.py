"""The hosted (TLS) Nginx rendering and its Compose overlay, checked statically: which names are accepted, which proxies may be trusted, what is shared with the plain file."""

import importlib.util
import os
import re

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
spec = importlib.util.spec_from_file_location("hosted", os.path.join(ROOT, "deploy", "hosted.py"))
H = importlib.util.module_from_spec(spec)
spec.loader.exec_module(H)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


@pytest.mark.parametrize("value", ["ebr.example.org", "EBR.Example.Org.", "a-b.c.example.co.uk"])
def test_public_host_names_are_accepted_and_normalised(value):
    assert H.check_domain(value) == value.lower().rstrip(".")


@pytest.mark.parametrize("value", ["", "localhost", "ebr", "1.2.3.4", "https://ebr.example.org", "ebr.example.org:443", "ebr.example.org/x", "*.example.org", "ebr_x.example.org",
                                   "-a.example.org", "a.example.org;", "a b.example.org", "x.local", "x.internal", "x.test", "x.example", "a..b.org", "x.localhost", None])
def test_anything_that_is_not_a_plain_public_name_is_refused(value):
    with pytest.raises(H.HostedError):
        H.check_domain(value)


@pytest.mark.parametrize("value", ["0.0.0.0/0", "::/0", "10.0.0.0/7", "2001::/15", "10.0.0.1/8", "nonsense", "", "10.0.0.0/33"])
def test_edge_ranges_that_would_trust_the_internet_or_are_malformed_are_refused(value):
    with pytest.raises(H.HostedError):
        H.check_edge_cidr(value)


def test_reasonable_edge_ranges_are_accepted():
    assert [H.check_edge_cidr(v) for v in ("10.0.0.0/8", "203.0.113.0/24", "2001:db8::/32", "192.0.2.7/32")] == ["10.0.0.0/8", "203.0.113.0/24", "2001:db8::/32", "192.0.2.7/32"]


def test_the_rendering_terminates_tls_redirects_http_and_accepts_only_the_public_name():
    text = H.render("ebr.example.org")
    assert text.count("server_name ebr.example.org;") == 2 and "return 301 https://ebr.example.org$request_uri;" in text
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in text and "ssl_session_tickets off;" in text
    assert text.count("listen 8080 default_server;") == 1 and text.count("listen 8443 ssl default_server;") == 1  # unknown names: no answer, over both protocols
    assert re.search(r"location / \{\s+return 444;", text)
    assert "/.well-known/acme-challenge/" in text and "root /var/www/acme;" in text
    assert "set_real_ip_from" not in text and "real_ip_header" not in text  # no edge proxy named: nothing is believed


def test_every_application_location_of_the_plain_file_is_carried_over_with_hsts_in_each_header_set():
    plain, hosted = read("deploy", "nginx.conf"), H.render("ebr.example.org")
    begin, end = H.BEGIN, H.END
    inner = plain.split(begin, 1)[1].split("\n", 1)[1].split(end, 1)[0]
    for needle in ("zone=ebr_auth burst=5 nodelay", "zone=ebr_api burst=40 nodelay", "proxy_set_header X-Forwarded-For $remote_addr;", "proxy_read_timeout 430s;", "location @rate_limited",
                   "return 404;", 'Cache-Control "no-store"'):
        assert needle in inner and needle in hosted
    assert hosted.count("include /etc/nginx/nginx-security-headers.conf;") == plain.count("include /etc/nginx/nginx-security-headers.conf;")
    assert hosted.count("Strict-Transport-Security") == hosted.count("include /etc/nginx/nginx-security-headers.conf;")
    assert "limit_req_zone $binary_remote_addr zone=ebr_auth" in hosted and "limit_req_status 429;" in hosted


def test_an_edge_proxy_is_trusted_only_by_the_exact_ranges_given():
    text = H.render("ebr.example.org", ["203.0.113.0/24", "10.9.0.5/32"])
    assert re.findall(r"set_real_ip_from (\S+);", text) == ["203.0.113.0/24", "10.9.0.5/32"] and "real_ip_header X-Forwarded-For;" in text
    with pytest.raises(H.HostedError):
        H.render("ebr.example.org", ["0.0.0.0/0"])


def test_render_writes_one_file_and_check_reports_what_is_missing(tmp_path):
    out = str(tmp_path / "r" / "nginx.hosted.conf")
    assert H.main(["render", "--domain", "ebr.example.org", "--out", out]) == 0 and os.path.isfile(out)
    tls = tmp_path / "tls"
    assert len(H.check("ebr.example.org", str(tls), out)) == 2  # no certificate, no key
    tls.mkdir()
    (tls / "fullchain.pem").write_text("x")
    (tls / "privkey.pem").write_text("x")
    assert H.check("ebr.example.org", str(tls), out) == []
    assert any("another domain" in p for p in H.check("other.example.org", str(tls), out))
    assert H.main(["render", "--domain", "localhost", "--out", out]) == 1


def test_the_overlay_publishes_80_and_443_pins_host_and_origin_to_the_domain_and_adds_no_secret():
    text = "\n".join(line for line in read("compose.hosted.yaml").splitlines() if not line.strip().startswith("#"))
    assert '"80:8080"' in text and '"443:8443"' in text and "ports: !override" in text
    assert "EBR_API_ALLOWED_HOSTS: ${EBR_DOMAIN:?" in text and "EBR_API_ALLOWED_ORIGINS: https://${EBR_DOMAIN}" in text and "EBR_PUBLIC_URL: https://${EBR_DOMAIN}" in text
    assert "./deploy/rendered/nginx.hosted.conf:/etc/nginx/conf.d/default.conf:ro" in text and ":/etc/nginx/tls:ro" in text
    assert "secrets:" not in text and "PASSWORD" not in text.upper() and "network_mode" not in text and "privileged" not in text
    ignored = read(".gitignore")
    assert "deploy/rendered/" in ignored and "tls/" in ignored
