"""The OCI deployment package (docs/OCI-RUNBOOK.md and deploy/oci/*): what can be checked without a cloud account, a root shell or Docker. Scripts that act on the host are
only exercised for the refusals that protect it; their real behaviour is proven on the real host (the runbook says so)."""

import importlib.util
import os
import re
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SH = shutil.which("sh")
needs_sh = pytest.mark.skipif(not SH, reason="no POSIX sh on this machine")


def path(*parts):
    return os.path.join(ROOT, *parts)


def read(*parts):
    with open(path(*parts), encoding="utf-8") as handle:
        return handle.read()


def load(name, *parts):
    spec = importlib.util.spec_from_file_location(name, path(*parts))
    module = importlib.util.module_from_spec(spec)
    import sys
    sys.path.insert(0, os.path.dirname(path(*parts)))
    sys.path.insert(0, path("deploy"))
    spec.loader.exec_module(module)
    return module


SCRIPTS = ["deploy/oci/bootstrap_host.sh", "deploy/oci/verify_host.sh", "deploy/oci/firewall_selftest.sh", "deploy/oci/tls.sh", "deploy/oci/certbot_deploy_hook.sh",
           "deploy/oci/restore_drill.sh", "deploy/offbox_sync.sh", "deploy/offbox_restore.sh", "deploy/model_firewall.sh", "deploy/check_isolation.sh"]


@needs_sh
@pytest.mark.parametrize("script", SCRIPTS)
def test_every_shell_script_parses(script):
    assert subprocess.run([SH, "-n", path(*script.split("/"))], capture_output=True, text=True, timeout=30).returncode == 0


def run(script, *args, env=None, cwd=None):
    return subprocess.run([SH, path(*script.split("/")), *args], capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})}, cwd=cwd)


@needs_sh
def test_the_sync_refuses_without_a_destination_and_refuses_a_dump_whose_checksum_does_not_match(tmp_path):
    out = run("deploy/offbox_sync.sh", env={"EBR_BACKUP_DIR": str(tmp_path), "EBR_OFFBOX_ENV_FILE": str(tmp_path / "none"), "EBR_OFFBOX_REMOTE": "", "EBR_OFFBOX_SSH": ""})
    assert out.returncode == 2 and "nothing was copied" in out.stderr
    (tmp_path / "ebr-20261120T000000Z.dump").write_bytes(b"dump")
    (tmp_path / "ebr-20261120T000000Z.dump.sha256").write_text("0" * 64 + "  ebr-20261120T000000Z.dump\n")
    out = run("deploy/offbox_sync.sh", env={"EBR_BACKUP_DIR": str(tmp_path), "EBR_OFFBOX_ENV_FILE": str(tmp_path / "none"), "EBR_OFFBOX_SSH": "nobody@invalid:/x"})
    assert out.returncode == 1 and "does not match its checksum" in out.stderr  # checked BEFORE anything is copied: rsync is never reached
    (tmp_path / "ebr-20261120T000000Z.dump").unlink()
    out = run("deploy/offbox_sync.sh", env={"EBR_BACKUP_DIR": str(tmp_path), "EBR_OFFBOX_ENV_FILE": str(tmp_path / "none"), "EBR_OFFBOX_SSH": "nobody@invalid:/x"})
    assert out.returncode == 1 and "has no dump next to it" in out.stderr


@needs_sh
def test_the_restore_script_needs_a_destination_and_the_sync_script_never_deletes_or_overwrites_remotely():
    out = run("deploy/offbox_restore.sh", env={"EBR_OFFBOX_ENV_FILE": "/nonexistent", "EBR_OFFBOX_REMOTE": "", "EBR_OFFBOX_SSH": ""})
    assert out.returncode == 2
    for name in ("deploy/offbox_sync.sh", "deploy/offbox_restore.sh"):
        code = "\n".join(line for line in read(*name.split("/")).splitlines() if not line.lstrip().startswith("#"))
        assert not re.search(r"rclone (sync|delete|deletefile|purge|move)\b|rsync[^\n]*--delete|\brm\b", code), name  # copy semantics only
    sync = read("deploy", "offbox_sync.sh")
    assert "--immutable" in sync and "does not read back identical" in sync  # never overwritten, read back


def test_every_backup_has_a_paired_erasure_log_with_a_unique_name_and_a_restore_refuses_without_it():
    sync, restore = read("deploy", "offbox_sync.sh"), read("deploy", "offbox_restore.sh")
    assert 'name="$(basename "$dump" .dump).erasures.log"' in sync and 'pair="erasures/$name"' in sync and 'grep -qxF "$name"' in sync and 'copyto $DRY --immutable "$LOG" "$EBR_OFFBOX_REMOTE/$pair"' in sync  # named by the backup's own stamp, created once, never replaced
    assert 'SNAP="erasures-$STAMP-$LINES.log"' in sync and 'copyto $DRY "$LOG" "$EBR_OFFBOX_REMOTE/erasures/$SNAP"' in sync  # a fresh snapshot name every run
    assert "does not read back identical" in sync and "records erasure-log entries" in sync  # read back; no log with a backup that needs one
    assert "PAIRED log" in restore and "head -n \"$pl\" \"$newest\" | cmp -s - \"$paired\"" in restore  # the newest log must begin with the paired one (append-only)
    assert "is shorter than the one paired" in restore and "no readable metadata" in restore and "does not match its checksum" in restore


@pytest.mark.skipif(not (SH and shutil.which("rclone") and shutil.which("python3") and shutil.which("sha256sum")), reason="needs rclone, python3 and sha256sum")
def test_pairing_end_to_end_against_a_local_rclone_remote(tmp_path):
    import hashlib
    import json
    host, remote = tmp_path / "host", tmp_path / "remote"
    host.mkdir()
    remote.mkdir()
    log = '{"seq":1,"event":"intent"}\n{"seq":2,"event":"done"}\n'
    (host / "erasures.log").write_text(log)
    for stamp in ("20261120T010000Z", "20261121T010000Z"):
        dump = host / f"ebr-{stamp}.dump"
        dump.write_bytes(b"dump " + stamp.encode())
        (host / f"ebr-{stamp}.dump.sha256").write_text(hashlib.sha256(dump.read_bytes()).hexdigest() + f"  {dump.name}\n")
        (host / f"ebr-{stamp}.dump.meta.json").write_text(json.dumps({"erasure_log": {"count": 2, "head": "x"}}))
    env = {"EBR_BACKUP_DIR": str(host), "EBR_OFFBOX_REMOTE": str(remote), "EBR_OFFBOX_ENV_FILE": str(tmp_path / "none")}
    assert run("deploy/offbox_sync.sh", env=env).returncode == 0
    names = sorted(p.name for p in (remote / "erasures").iterdir())
    assert "ebr-20261120T010000Z.erasures.log" in names and "ebr-20261121T010000Z.erasures.log" in names and sum(n.startswith("erasures-") for n in names) == 1
    (host / "erasures.log").write_text(log + '{"seq":3,"event":"intent"}\n')
    assert run("deploy/offbox_sync.sh", env=env).returncode == 0
    assert (remote / "erasures" / "ebr-20261120T010000Z.erasures.log").read_text() == log  # the pair is never replaced
    out = run("deploy/offbox_restore.sh", str(tmp_path / "back"), env=env)
    assert out.returncode == 0 and (tmp_path / "back" / "erasures.log").read_text().count("\n") == 3
    (remote / "erasures" / "ebr-20261121T010000Z.erasures.log").write_text("tampered\n")
    assert run("deploy/offbox_restore.sh", str(tmp_path / "back2"), env=env).returncode == 1
    (remote / "erasures" / "ebr-20261121T010000Z.erasures.log").unlink()
    refused = run("deploy/offbox_restore.sh", str(tmp_path / "back3"), env=env)
    assert refused.returncode == 1 and "PAIRED log" in refused.stderr


@needs_sh
def test_the_tls_helper_rejects_a_name_that_is_not_a_plain_lower_case_host_name_and_unknown_commands(tmp_path):
    assert run("deploy/oci/tls.sh", "status", env={"EBR_DOMAIN": "Bad Name;rm"}).returncode == 2
    assert run("deploy/oci/tls.sh", "bogus", env={"EBR_DOMAIN": "ebr-pilot.duckdns.org", "EBR_TLS_DIR": str(tmp_path)}).returncode == 2


def test_the_certbot_hook_installs_only_a_certificate_that_nginx_accepts_and_puts_the_old_one_back_otherwise():
    hook = read("deploy", "oci", "certbot_deploy_hook.sh")
    assert hook.index("nginx -t") < hook.index("nginx -s reload") and "putting the previous pair back" in hook and "exit 1" in hook
    assert "chown root:101" in hook and "chmod 640" in hook  # the key is readable by the Nginx group only


def test_the_host_scripts_refuse_the_dangerous_cases_by_construction():
    boot = read("deploy", "oci", "bootstrap_host.sh")
    assert boot.index("authorized_keys") < boot.index("PasswordAuthentication no")  # no lock-out: a key is required before passwords are switched off
    assert "sshd -t" in boot and "DOCKER_FPR" in boot and "does not match" not in boot and "not the expected" in boot  # validates sshd, pins Docker's key fingerprint
    assert "PermitRootLogin no" in boot and "AllowUsers" in boot and "fail2ban" in boot and "unattended-upgrades" in boot
    selftest = read("deploy", "oci", "firewall_selftest.sh")
    assert "REFUSING: the real model-firewall chains already exist" in selftest and "trap cleanup EXIT" in selftest and "172.30.24" in selftest  # scratch subnets, always cleaned up
    verify = read("deploy", "oci", "verify_host.sh")
    for needle in ("VM.Standard.A1.Flex", "169.254.169.254", "aarch64", "sshd -T", "DOCKER-USER"):
        assert needle in verify
    drill = read("deploy", "oci", "restore_drill.sh")
    assert 'case "$DB" in ebr|postgres' in drill and "DROP DATABASE" in drill and "exists in the restored copy" in drill  # never the live database, always dropped


def test_the_smoke_and_benchmark_tools_refuse_a_remote_target_unless_told_it_is_intended(capsys):
    smoke = load("smoke_accounts", "deploy", "smoke_accounts.py")
    assert smoke.main(["run", "--base", "https://ebr.example.org", "--admin-cmd", "true"]) == 2
    assert "REFUSING" in capsys.readouterr().err
    bench = load("bench_queue", "deploy", "oci", "bench_queue.py")
    assert bench.main(["--base", "https://ebr.example.org", "--admin-cmd", "true", "--prefix", "x-"]) == 2
    with pytest.raises(SystemExit):
        bench.main(["--base", "http://127.0.0.1:1", "--admin-cmd", "true", "--prefix", "x-", "--users", "99"])


def test_the_runbook_names_only_files_that_exist_and_every_gate_has_a_reverse():
    runbook = read("docs", "OCI-RUNBOOK.md")
    named = set(re.findall(r"`((?:deploy|docs|compose)[\w./-]*\.(?:sh|py|md|yaml|conf))`", runbook)) | set(re.findall(r"\b(deploy/(?:oci/)?[\w.-]+\.(?:sh|py))\b", runbook))
    missing = sorted(n for n in named if not os.path.exists(path(*n.split("/"))))
    assert not missing, missing
    gates = runbook.split("## 13. Gates", 1)[1].split("## 14.", 1)[0]
    rows = [line for line in gates.splitlines() if re.match(r"\| \d+ \|", line)]
    assert len(rows) == 17 and all(line.count("|") >= 5 and line.split("|")[-2].strip() for line in rows)  # every row has a "reverse" cell
    assert "Never in scope: stopping, changing, or deleting the Windows stack" in gates
    assert "30-user promise" in runbook or "no 30-user promise" in runbook
    assert "**not** to be called production-ready" in runbook


def test_the_decision_table_compares_both_options_on_reclamation_capacity_and_billing():
    runbook = read("docs", "OCI-RUNBOOK.md")
    table = runbook.split("## 1. Decision table", 1)[1].split("## 2.", 1)[0]
    for row in ("Idle reclamation", "A1 capacity in Hyderabad", "Billing risks", "Quotas and budgets", "Who I would pick"):
        assert row in table
    assert "**A. Always Free, no upgrade**" in table and "**B. Pay As You Go, only the free resources used**" in table


def test_the_provisioning_document_names_only_files_and_variables_that_exist():
    doc = read("docs", "OCI-PROVISIONING.md")
    named = set(re.findall(r"\b((?:deploy|docs|tests)/[\w./-]+\.(?:sh|py|md|yaml|conf))\b", doc)) | set(re.findall(r"`(compose[\w.-]*\.yaml)`", doc))
    missing = sorted(n for n in named if not os.path.exists(path(*n.split("/"))))
    assert not missing, missing
    # every variable the document tells you to export or set is one the repository actually reads
    code = "".join(read(*p.split("/")) for p in ("compose.yaml", "compose.hosted.yaml", "compose.model.yaml", "compose.roles.yaml", "deploy/model_firewall.sh", "deploy/oci/tls.sh",
                                                "deploy/offbox_sync.sh", "deploy/oci/firewall_selftest.sh", "deploy/oci/verify_host.sh", "deploy/check_isolation.sh"))
    for variable in sorted(set(re.findall(r"\b(EBR_[A-Z_]+)=", doc)) - {"EBR_ACME_EMAIL", "EBR_OFFBOX_REMOTE"}):
        assert variable in code, variable
    for variable in ("EBR_ACME_EMAIL", "EBR_OFFBOX_REMOTE"):
        assert variable in read("deploy", "oci", "tls.sh") + read("deploy", "offbox_sync.sh")


def test_the_quota_statements_use_only_documented_verbs_families_and_names_and_set_the_a1_allowance_exactly():
    doc = read("docs", "OCI-PROVISIONING.md")
    block = doc.split("### 3.1 Quota policy", 1)[1].split("```", 2)[1]
    statements = [line.strip() for line in block.splitlines() if line.strip()]
    verbs = {s.split()[0] for s in statements}
    assert verbs == {"zero", "set"}
    known = {"compute-core": {"standard-a1-core-count"}, "compute-memory": {"standard-a1-memory-count"}, "load-balancer": set(), "vcn": {"vcn-count", "reserved-public-ip-count"},
             "block-storage": {"total-storage-gb", "volume-count", "backup-count"}, "object-storage": {"storage-bytes"}}
    for statement in statements:
        words = statement.split()
        family = words[1]
        assert family in known, statement
        if "quota" in words and words[words.index("quota") + 1] != "in":
            assert words[words.index("quota") + 1] in known[family], statement
        assert statement.endswith("in tenancy"), statement
    assert "set compute-core quota standard-a1-core-count to 2 in tenancy" in statements and "set compute-memory quota standard-a1-memory-count to 12 in tenancy" in statements
    # the allowlist order: the zero statement of a family comes before the set that re-allows the A1 series
    assert statements.index("zero compute-core quotas in tenancy") < statements.index("set compute-core quota standard-a1-core-count to 2 in tenancy")
    assert statements.index("zero compute-memory quotas in tenancy") < statements.index("set compute-memory quota standard-a1-memory-count to 12 in tenancy")
    assert int(re.search(r"storage-bytes to (\d+)", block).group(1)) < 10 * 10 ** 9  # under the 10 GB a paid account gets free


def test_every_stage_states_what_to_expect_what_to_stop_on_and_how_to_roll_back_and_all_22_approvals_are_listed():
    doc = read("docs", "OCI-PROVISIONING.md")
    stages = re.split(r"^## Stage (\d+) — ", doc, flags=re.M)
    numbers = stages[1::2]
    assert numbers == [str(i) for i in range(1, 16)]
    for number, body in zip(numbers, stages[2::2]):
        for needed in ("**Expect", "**Stop if", "**Roll back", f"**Gate {number} "):
            assert needed in body, (number, needed)
    approvals = doc.split("## F. Actions requiring your explicit approval", 1)[1]
    assert len(re.findall(r"^\| \d+ \|", approvals, flags=re.M)) == 22
    assert "a budget alert does not prevent charges" in doc.lower() and "do not promise 30-user" in doc.lower()
    assert "Docker Desktop results prove nothing about this host" in doc
    for secret_like in ("BEGIN PRIVATE KEY", "BEGIN OPENSSH PRIVATE KEY", "token=", "SECRET_ACCESS_KEY=AK"):
        assert secret_like not in doc.replace("token=<TOKEN>", "")


def test_the_stub_model_and_the_scripts_never_contain_a_credential_or_a_real_address_of_yours():
    for name in SCRIPTS + ["deploy/oci/bench_queue.py", "deploy/oci/model_bench.py", "deploy/smoke_accounts.py"]:
        text = read(*name.split("/"))
        assert not re.search(r"(?i)(password|secret|token)\s*=\s*['\"][^'\"<$\s]{6,}", text.replace("EBR_ACME_EMAIL", "")), name
