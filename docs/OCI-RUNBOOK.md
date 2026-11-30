# OCI deployment runbook (Always Free, Hyderabad, DuckDNS + HTTPS, off-box backups)

> **Superseded where it differs by [OCI-PROVISIONING.md](OCI-PROVISIONING.md)** (decision B taken: Pay As You Go; Object Storage free allowance is 10 GB on a paid account, not 20 GB; the quota statements there were checked against Oracle's quota reference; every backup now has a *paired* erasure-log object; the edge network subnet is pinned so the firewall needs no discovery step). Read that document for execution; this one remains the longer rationale.

**Status: a prepared package. Nothing in it has been executed on Oracle Cloud.** No account was opened, no resource created, no charge incurred, no production database, volume or credential touched, nothing committed. Everything below was exercised only on Docker Desktop (Windows) and on disposable Compose projects; **that is not evidence that the deployment is production-ready**. Section 12 lists exactly what is proven here and what only the real host can prove; the deployment is **not** to be called production-ready until section 11's checks pass on the real instance.

Companion documents: [PRODUCTION-ROLLOUT.md](PRODUCTION-ROLLOUT.md) (the application side: overlays, topology, rollback), [BACKUP-RECOVERY.md](BACKUP-RECOVERY.md), [FINAL-REPORT-PHASE3.md](FINAL-REPORT-PHASE3.md). Oracle facts were read from Oracle's documentation on 2026-11-18; **Oracle changes limits without notice. Re-read the pages named below on the day you sign up.**

## 0. Decisions already taken, and what they rule out

| Decision | Consequence in this package |
|---|---|
| OCI Always Free, subject to capacity and cost verification | one `VM.Standard.A1.Flex` instance, 2 OCPU / 12 GB; nothing else is created |
| DuckDNS temporary name, HTTPS mandatory | `deploy/oci/tls.sh`; nothing is served over plain HTTP except the ACME path and the redirect |
| Off-box backups incl. `erasures.log` | `deploy/offbox_sync.sh` / `offbox_restore.sh`, Object Storage bucket, drill in section 9 |
| `compose.roles.yaml` stays a separate overlay | every command keeps `-f compose.yaml -f compose.roles.yaml …`; no merge |
| Pilot of 5–10 invited users; no 30-user promise | the model queue is one question at a time (10 waiting, 90 s wait, 240 s per question); `deploy/oci/bench_queue.py` measures it; **no capacity number is promised until it has been run on the real instance with the real model** |

## 1. Decision table: A (Always Free) against B (Pay As You Go with the free resources)

Both start identically: a card is needed at sign-up for identity verification (Oracle documents a card authorization; **I could not retrieve the amount or the release rule: read it on the sign-up page before entering the card**). Oracle's documentation says upgrading to Pay As You Go can be done at any time from the console, that you keep access to everything, and that Oracle "doesn't charge for Always Free resources after you upgrade" and bills only usage above the free limits. So A can be upgraded to B later without rebuilding anything.

| | **A. Always Free, no upgrade** | **B. Pay As You Go, only the free resources used** |
|---|---|---|
| Bill if you stay inside the limits | ₹0, by construction (the account cannot buy anything; Oracle's documentation says A1 instances above the Always Free allowance are disabled and deleted after 30 days unless you upgrade) | ₹0 **by discipline**: anything created above the limits is billed |
| Idle reclamation | **Applies.** Oracle may reclaim an instance whose 7-day 95th-percentile CPU, network *and* (A1) memory are all below 20 %. A 5–10 user pilot with a mostly idle model looks like that. Whether "reclaimed" means stopped or deleted is not documented in what I read | Community reports (not Oracle documentation) say reclamation does not apply to upgraded accounts. **Unverified** |
| A1 capacity in Hyderabad | One availability domain only (no "try another AD"). A 2023 community post reported no A1 capacity in this region; the current state is unknown. "Out of host capacity" can last days | Oracle: upgrading "gives access to more Compute types"; community reports better A1 availability. **Unverified**; the limits of the free allowance are the same |
| Rebuilding after loss | Needs A1 capacity *at that moment*: a reclaimed or deleted instance may not be re-creatable for days. Fallback: the unchanged Windows stack | Same rebuild, but capacity is less likely to be the blocker (unverified) |
| Billing risks | none | see list below |
| Quotas and budgets | not needed to stop spending, still useful as a guard | **mandatory** (section 3) |
| Support | none (Always-Free-only customers are not eligible for Oracle Support) | paid support is a separate purchase; the free resources do not include it |
| Reversibility | upgrade at any time | downgrading is not something I could verify: treat the upgrade as one-way |
| Who I would pick | **Start here** for the first two weeks, with section 8's backups and the drill running, if A1 capacity exists | Upgrade **if** A1 capacity is unavailable on A, **or** the pilot becomes something people depend on, **or** Oracle warns of reclamation |

Billing risks under B (each is stopped or alarmed by section 3):

1. **A1 above the allowance** (more than 2 OCPU / 12 GB in total, or a second instance): billed hourly. Oracle's docs also state that for tenancies that are not upgraded, A1 instances above the allowance are disabled and deleted after 30 days.
2. **Storage**: more than 200 GB of boot plus block volumes in total, any volume in a non-home region, volume backups beyond the free count, and a boot volume kept after terminating an instance (the console offers "preserve boot volume": **leave it unticked**).
3. **Object Storage** above 10 GB (Pay As You Go; 20 GB applies only to accounts that never upgraded) or 50,000 requests a month (the hourly sync is about 1,000–7,000 requests a month, well inside; check the first week).
4. **Egress** above 10 TB a month (not reachable by this application).
5. **Public IP**: a *reserved* public IP that is not attached may be billed; use the ephemeral IP the instance gets, unless the console states that a reserved one is free for you.
6. **Other services** created by accident or by a wizard: load balancer beyond the free one, NAT gateway, Vault, Compute in another shape, databases, logging above free quotas, Site-to-Site VPN.
7. **Currency and tax**: the account currency and any GST are fixed at sign-up; a "₹0" budget alert threshold still fires on small tax lines.
8. **A mistake in a quota or budget policy** that does not do what you think. Check each with the console's own test (section 3).

## 2. Eligibility checklist (before signing up; each box is yours to tick)

- [ ] You accept that identity verification uses a card and read the stated authorization amount and its release rule on the sign-up page.
- [ ] You choose **India South (Hyderabad), `ap-hyderabad-1`, as the home region when signing up**: it cannot be changed afterwards, and Always Free compute and block volumes exist only in the home region. If Hyderabad has no A1 capacity you cannot move the free resources to another region; the only ways out are waiting, upgrading (B), or a different provider. Decide this *before* you sign up, knowing that.
- [ ] Oracle's [Always Free page](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm) still says: Ampere A1 = "first 1,500 OCPU hours and 9,000 GB hours per month … equivalent to 2 OCPUs and 12 GB of memory" for Always Free tenancies (it said 3,000/18,000 = 4 OCPU/24 GB in older versions and some guides), 200 GB total block+boot storage, 20 GB Object Storage, 10 TB egress, and the idle rule above. If any number differs, stop and re-plan.
- [ ] You can receive e-mail at the address used for the account, for Let's Encrypt expiry notices and Oracle's reclamation warnings.
- [ ] Your administrators' public IPv4 addresses are known (SSH will be restricted to them).

## 3. Resources, capacity and cost verification before anything is created

### 3.1 Exactly what will be created (and nothing else)

| Resource | Setting |
|---|---|
| Region | `ap-hyderabad-1` (the home region) |
| Compartment | a new one, `ebr` (so quotas and cost reports are scoped) |
| VCN + public subnet + internet gateway + route table | created by the console wizard "Create VCN with internet connectivity"; no NAT gateway, no service gateway, no DRG |
| Network Security Group `ebr-nsg` | rules in section 5 |
| Compute instance `ebr-pilot` | `VM.Standard.A1.Flex`, **2 OCPU, 12 GB**, image Canonical Ubuntu 24.04 (aarch64), **50 GB boot volume**, ephemeral public IPv4, your SSH public key, "preserve boot volume on terminate" **off** |
| Object Storage bucket `ebr-backups` | Standard tier, private, **versioning off**, one lifecycle rule (section 8) |
| IAM user `ebr-backup` + group + policy + one customer secret key | write/read of that one bucket only (section 8) |
| Quotas and one budget | section 3.3 |

Resource needs of the application (measured on the disposable stack, Docker Desktop): all containers together about 100 MB of RAM idle, images about 0.9 GB, a backup about 30 KB. The sizing is therefore dominated by the model, not by the application: **a CPU-only model on 2 OCPUs is slow (a few tokens a second for a model of 4 billion parameters or less) and this was not measured.** Without a model, uploads, history and accounts work and questions answer `503`.

### 3.2 Capacity (read-only checks you can do before creating anything)

1. Console > Compute > Instances > Create instance: pick Ampere. If the page shows "Out of host capacity" or the shape is greyed out for Hyderabad, **stop**: this is the capacity blocker. There is one availability domain, so retrying means waiting (hours to days). Do not use scripts that retry creation automatically without asking: they create billable-capable resources unattended.
2. The shape card must show "Always Free-eligible". If it shows an estimated monthly cost above zero, **stop**.
3. The boot volume field must say it counts toward the Always Free 200 GB. Set 50 GB.

### 3.3 Cost verification: all of these before the first resource is created

1. **Cost estimator**: open Oracle's cost estimator, configure exactly the table in 3.1. The total must be 0 (Always Free) or the page must list nothing billable. Save a screenshot.
2. **Create-instance review page**: before pressing Create, the right-hand summary must again show Always Free-eligible and no cost.
3. **Quota policies** (Governance > Quotas, root compartment) so that spending *cannot* exceed the plan even by mistake. The verified statements are in OCI-PROVISIONING.md, Stage 3; the block below is the earlier, partly unverified draft and must not be used:
   ```
   set compute-core quota standard-a1-core-count to 2 in tenancy
   set compute-memory quota standard-a1-memory-count to 12 in tenancy
   set block-storage quota total-storage-gb to 100 in tenancy
   zero compute-core quota in tenancy        # then re-allow only the A1 family above; repeat the idea for every other shape family you see listed
   zero load-balancer quota in tenancy
   ```
4. **Budget and alert** (Billing > Budgets): the smallest amount the console accepts, alert at its first threshold, to your e-mail. It alarms, it does not stop; the quotas stop.
5. **After creation**: Billing > Cost Analysis, group by service and by resource, the next day and again after a week. Anything non-zero is investigated the same day.
6. **Weekly for the first month**: Governance > Limits and quotas usage page for compute, block storage and object storage versus the plan.

Stop conditions (any one means do not continue and ask): a non-zero estimate, a quota statement the validator rejects and you cannot fix, a card authorization larger than you are willing to leave pending, capacity not available.

## 4. Create the account and the instance (manual, after your approval of each gate in section 13)

SSH key on your Windows machine (the private key never leaves it):

```powershell
ssh-keygen -t ed25519 -C "ebr-oci" -f $HOME\.ssh\ebr_oci       # a passphrase is strongly advised
Get-Content $HOME\.ssh\ebr_oci.pub                                # paste THIS (the public half) into the console
```

Console, in order: create compartment `ebr` → VCN wizard (public subnet) → create NSG `ebr-nsg` in that VCN → **Create instance**: name `ebr-pilot`, compartment `ebr`, image *Canonical Ubuntu 24.04* (Platform image, **aarch64**), shape *Ampere VM.Standard.A1.Flex* 2 OCPU / 12 GB, VCN/subnet from the wizard with the NSG attached and "Assign a public IPv4 address" on, boot volume 50 GB, paste the public key, review (3.3 item 2), Create. Note the public IP.

Initial NSG rules (**closed by default; the site is not public yet**):

| Direction | Source | Protocol / port | Why |
|---|---|---|---|
| Ingress | your administrators' `/32` addresses | TCP 22 | SSH |
| Ingress | your own `/32` | TCP 80, 443 | you alone can test before the public opening (section 6, step 6) |
| Egress | `0.0.0.0/0` | all | packages, Docker pulls, Let's Encrypt, DuckDNS, Object Storage |

Remove any "SSH from anywhere" rule the wizard added.

## 5. The host: hardening, Docker, arm64 build and verification on the real machine

```bash
ssh -i ~/.ssh/ebr_oci ubuntu@<public-ip>
sudo apt-get update && sudo apt-get -y install git
git clone <your repository URL> ebr && cd ebr && git checkout <the reviewed commit>      # a commit that you made; none was made here
sudo sh deploy/oci/bootstrap_host.sh ubuntu        # updates, unattended upgrades, fail2ban, SSH keys-only/no root, Docker + Compose from Docker's repository
```

`bootstrap_host.sh` refuses to disable password logins unless the user already has an authorized key, validates `sshd` before reloading, and checks Docker's signing-key fingerprint against the published one (override with `DOCKER_GPG_FINGERPRINT` only after comparing with docs.docker.com). **Keep this SSH session open, open a second one with the key, and only then log out of the first.** Log out and in once so the `docker` group applies.

```bash
sh deploy/oci/verify_host.sh                       # must end with HOST VERIFICATION PASSED
```

It checks, from the machine itself: aarch64, Ubuntu 24.04, CPUs, RAM, disk, clock sync; **Oracle's metadata service** (shape `VM.Standard.A1.Flex`, region `ap-hyderabad-1`, at most 2 OCPU / 12 GB); Docker server architecture arm64 and Compose ≥ 2.24.4; the `DOCKER-USER` chain; SSH effective settings (`sshd -T`); fail2ban; unattended upgrades; and that nothing but SSH listens publicly. It must pass **before** the stack exists.

Build and prove the images on arm64 (native, on the instance):

```bash
export EBR_DOMAIN=<your-name>.duckdns.org EBR_OLLAMA_MODEL=<model, only if a model server exists>
F="-f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml"       # drop compose.model.yaml without a model
docker compose $F build
for i in ebr-backend:local ebr-frontend:local; do docker image inspect $i --format '{{.RepoTags}} {{.Os}}/{{.Architecture}}'; done      # both linux/arm64
docker run --rm -v "$PWD":/src:ro python:3.11-slim-bookworm@sha256:a83ba18aef0f865b1a4a611c2cf460fe446f2795673bbb9fe43be570439e3b39 sh -c \
  'cp -r /src /w && cd /w && pip install -q -r requirements-api.lock -r requirements-dev.txt && PYTHONPATH=code:tests/unit python -m pytest tests -q -p no:cacheprovider -W ignore 2>&1 | tail -3'
```

The last command runs the whole Python suite on arm64 (the PostgreSQL-only tests skip; on Windows/x86 the same suite gives 1760 passed, 157 skipped). Any failure there that does not exist on x86 is an arm64 defect: stop and report it.

## 6. Firewall, Docker networks and the model firewall on Oracle's real kernel, **before any public access**

Order matters: the public NSG opening is the **last** step.

1. **Self-test of the firewall rules on this kernel**, with throw-away networks, before the stack exists:
   ```bash
   sh deploy/oci/firewall_selftest.sh              # model server on this host (the planned layout; it starts its own listener)
   ```
   It first proves the control (without rules the test containers *can* reach the model port and the internet), applies the rules, and checks: the gate address alone reaches the model port; a neighbour on the same network does not; neither the gate's nor the edge network reaches the internet, the host's SSH, or each other; traffic inside one network and a published port keep working; the host's own users still reach the port on loopback; after `--remove` the control routes are back. It refuses to run if the real chains already exist, and always cleans up. **Must end with FIREWALL SELF-TEST PASSED.** If it does not, stop: the rules do not behave on Oracle's kernel (its `iptables` is `nf_tables`; the Docker Desktop test used a different kernel).
2. Placeholder certificate and start of the stack (reachable only from your own addresses by the NSG):
   ```bash
   sh deploy/oci/tls.sh placeholder && sudo chown root:101 tls/*.pem
   python3 deploy/hosted.py render --domain "$EBR_DOMAIN" && python3 deploy/hosted.py check --domain "$EBR_DOMAIN"
   python3 deploy/db.py secret && python3 deploy/db.py secret --roles
   # the database comes first: do section 10 up to and including `verify-migration` (the NSG still keeps everyone out), then start the stack:
   docker compose $F up -d --wait
   ```
3. Apply the real firewall rules (the edge network's subnet is not fixed, so it is read from Docker):
   ```bash
   sudo sh deploy/model_firewall.sh --apply        # the edge subnet 172.30.253.0/28 is pinned in compose.yaml and is the script's default
   sudo apt-get -y install iptables-persistent && sudo netfilter-persistent save      # survive reboots
   ```
4. The full reachability matrix on the real host:
   ```bash
   COMPOSE_PROJECT_NAME=ebr EBR_MODEL_HOST=<docker0 gateway, normally 172.17.0.1> EBR_MODEL_PORT=11434 sh deploy/check_isolation.sh      # every row PASS
   sh deploy/oci/verify_host.sh                                                                                                       # now expects only 22, 80, 443
   ```
5. Reboot the instance (`sudo reboot`), then repeat `verify_host.sh` and `check_isolation.sh`: the rules and the pinned container addresses must survive a restart in any order.
6. **Only now** ask for approval to widen the NSG: ingress TCP 80 and 443 from `0.0.0.0/0` (Let's Encrypt validates from many addresses; 22 stays restricted).

Model server on the host (only if you run one): Ollama listens on the Docker bridge gateway, not on a public address (`OLLAMA_HOST=172.17.0.1:11434`), `EBR_MODEL_HOST_IP` unset (it maps to the host). The gate is the only container that may reach it; the NSG never exposes 11434.

## 7. DuckDNS and Let's Encrypt (temporary public URL, HTTPS mandatory)

1. DuckDNS (a free third-party service; sign-in is through an identity provider you choose): create `<name>.duckdns.org` pointing at the instance's public IP. The DuckDNS **token is a secret**: it stays out of the repository, this chat and shell history. The ephemeral IP survives reboots but not instance replacement, in which case you update the record.
2. `dig +short <name>.duckdns.org` must print the instance IP (from your own machine and from the instance).
3. With the stack up on the placeholder and port 80 open:
   ```bash
   sudo -E sh deploy/oci/tls.sh dry-run            # Let's Encrypt STAGING: proves DNS, port 80, the webroot and the hook, installs nothing
   EBR_ACME_EMAIL=you@example.org sudo -E sh deploy/oci/tls.sh issue
   sh deploy/oci/tls.sh status                     # STATE: trusted certificate for <name>, expiry date
   sudo certbot renew --dry-run                    # renewal path incl. the deploy hook
   systemctl list-timers | grep certbot            # the renewal timer
   ```
   The **deploy hook** (`deploy/oci/certbot_deploy_hook.sh`) copies the new pair into `tls/`, sets `root:101` / `640` on the key, and reloads Nginx **only if `nginx -t` passes**; otherwise it puts the previous pair back and fails loudly. Verified here on a disposable stack: a valid new certificate was served after the hook ran; a corrupt one was refused and the old one kept serving. **Not verified here: issuance against Let's Encrypt's real service** (no domain exists yet).
4. From a machine outside (your PC): `curl -sI https://<name>.duckdns.org/` must show `HTTP/2 200`, HSTS and the security headers with **no certificate warning**; `curl -sI http://<name>.duckdns.org/` must answer `301` to the https address.
5. Let's Encrypt rate limits (per registered domain, per week) are why the dry run comes first. Whether `duckdns.org` counts each sub-domain separately depends on the Public Suffix List: I did not verify it; the staging dry run costs nothing, issue the real certificate once.
6. Temporary means temporary: DuckDNS is a free service without a service-level agreement. When you get a domain, change `EBR_DOMAIN`, render again, issue again; nothing else changes. Session cookies are tied to the host name, so users sign in again.

## 8. Off-box storage: Object Storage bucket, credentials, copy and retention

Design (what changed from the earlier draft, and why: Oracle's retention rules **cannot be combined with versioning**, and a retention rule would also block overwriting `erasures.log`):

- **One private bucket, `ebr-backups`, no versioning, no retention rule.**
- **The host can only add objects**: its credentials allow create and read, not overwrite and not delete. So a compromised host cannot destroy or alter earlier backups. Names never repeat: dumps are `ebr-<stamp>.dump` (+ `.sha256`, `.meta.json`), and the erasure log is uploaded as a **new snapshot every sync**, `erasures/erasures-<UTC stamp>-<lines>.log` (the log is append-only and hash-chained, so each snapshot is a valid prefix of the next; the restore uses the newest).
- **Retention = a lifecycle rule that deletes every object 31 days after it was created.** That is the documented 30-day deletion promise plus a day. Because a new log snapshot is written every hour, the newest one is never older than an hour, so the rule can never delete the only copy.
- **A second copy** outside this Oracle account: once a month, copy the bucket to your own machine (`rclone copy`) and **keep it no longer than 30 days**, or the deletion promise is broken.
- Dumps are not encrypted by the tool. Object Storage encrypts at rest (always on). If you also want end-to-end encryption, put an `rclone crypt` remote over the bucket; **then the key becomes the thing whose loss makes every backup unreadable: store it in your password manager**.

Setup (console; each item needs your approval, section 13):

1. Object Storage > Create bucket `ebr-backups` in compartment `ebr`: Standard, private, no versioning. Note the **namespace** shown on the bucket page.
2. Lifecycle rule (bucket > Lifecycle policy rules): action *Delete*, target *Objects*, 31 days, no name filter. Oracle's documentation says the service needs, once per region in the root compartment: `Allow service objectstorage-ap-hyderabad-1 to manage object-family in compartment ebr` (the restrictive variant is in Oracle's lifecycle page). Rules run about once a day.
3. IAM: group `ebr-backup-writers`, user `ebr-backup` in it, and a policy. Illustrative, **verify with the console's policy validator**:
   ```
   Allow group ebr-backup-writers to read buckets in compartment ebr where target.bucket.name = 'ebr-backups'
   Allow group ebr-backup-writers to manage objects in compartment ebr where all {target.bucket.name = 'ebr-backups', any {request.permission = 'OBJECT_CREATE', request.permission = 'OBJECT_READ', request.permission = 'OBJECT_INSPECT'}}
   ```
   No `OBJECT_OVERWRITE`, no `OBJECT_DELETE`, no `OBJECT_VERSION_DELETE`.
4. User `ebr-backup` > Customer secret keys > Generate: **copy the secret once** (it cannot be shown again) straight into the file below on the instance, never into a chat or the repository.
5. On the instance:
   ```bash
   sudo apt-get -y install rclone          # or Oracle's/rclone's own installer; any rclone with S3 support
   sudo install -d -m 700 /etc/ebr && sudo tee /etc/ebr/offbox.env >/dev/null <<'EOF'
   EBR_OFFBOX_REMOTE=ocibackup:ebr-backups
   RCLONE_CONFIG_OCIBACKUP_TYPE=s3
   RCLONE_CONFIG_OCIBACKUP_PROVIDER=Other
   RCLONE_CONFIG_OCIBACKUP_ENDPOINT=https://<namespace>.compat.objectstorage.ap-hyderabad-1.oci.customer-oci.com
   RCLONE_CONFIG_OCIBACKUP_REGION=ap-hyderabad-1
   RCLONE_CONFIG_OCIBACKUP_ACCESS_KEY_ID=<access key from the console>
   RCLONE_CONFIG_OCIBACKUP_SECRET_ACCESS_KEY=<the secret, pasted once>
   RCLONE_CONFIG_OCIBACKUP_FORCE_PATH_STYLE=true
   RCLONE_CONFIG_OCIBACKUP_NO_CHECK_BUCKET=true
   EOF
   sudo chmod 600 /etc/ebr/offbox.env
   ```
   Copy the endpoint exactly as the console shows it (Oracle's S3-compatibility page documents `…compat.objectstorage.<region>.oci.customer-oci.com`; `oraclecloud.com` forms exist in older material). **Not verified here against a real Oracle bucket**: the scripts were exercised against an S3 server (rclone's own) with the real backup files, tampered files and a missing log; Oracle-specific behaviour (endpoint form, the permission set above being sufficient for `rclone copy`/`check`/`cat`/`lsf`) is proven only by the first real sync and the drill in section 9.
6. First sync and schedule (`sudo` because `/etc/ebr/offbox.env` is root-only; run from the repository):
   ```bash
   python3 deploy/db.py backup && sudo sh deploy/offbox_sync.sh        # must print "off-box copy done and verified"
   ```
   ```cron
   # sudo crontab -e
   0 3 * * *   cd /home/ubuntu/ebr && python3 deploy/db.py backup && python3 deploy/db.py backups --prune && sh deploy/offbox_sync.sh
   15 * * * *  cd /home/ubuntu/ebr && sh deploy/offbox_sync.sh
   ```
   Alert on failure (a cron mail, or a free dead-man's-switch check such as healthchecks.io pinged only when the sync succeeded: **a missed backup must be noticed within a day**).

## 9. Restore and account-erasure replay drill (on the real host, against the real bucket)

```bash
sudo sh deploy/oci/restore_drill.sh         # (sudo: it reads /etc/ebr/offbox.env) pulls from the bucket, verifies every checksum, restores the newest dump into a SCRATCH database, replays the erasure log,
                                            # checks that no erased account exists in the copy, drops the scratch database
```

It must end `RESTORE DRILL PASSED`. Run it: once after the first real backup (blocking: do not onboard users before this passes); after any change to the backup procedure; monthly. To prove the replay itself, do it once on a *test* account: create it, take a backup, purge it with `admin purge-user`, wait for the next sync, run the drill, and read "none of the N erased accounts exists in the restored copy". Verified here on a disposable stack with the real scripts; **the bucket side is verified only after the first real run.**

Full recovery onto a *new* instance is section 14's "instance lost" row.

## 10. Migration: from the Windows stack to OCI, with the enforced preflight gate

The Windows stack `ebr` (accounts off, migrations 1–2) is **not modified or stopped by any of this** and stays the fallback. Data travels only by a backup.

On the Windows machine (it only reads; `backup` dumps and checksums):

```powershell
python deploy/db.py backup                                   # backups\ebr-<stamp>.dump + .sha256 + .meta.json
scp -i ~/.ssh/ebr_oci backups\ebr-<stamp>.dump* ubuntu@<public-ip>:~/ebr/backups/
```

(If you want a clean start with no old data, skip the copy and the restore, and begin at `provision-roles`.) On the instance, the sequence below was **rehearsed end to end on a disposable cluster** (a real pre-accounts backup restored, roles, preflight, migrations, verification, adoption as first administrator, login; it found and fixed one defect, the gate table's owner):

```bash
cd ~/ebr && mkdir -p backups tls/acme && sudo chown 10001:10001 backups      # the admin container writes the erasure log here
python3 deploy/db.py secret && python3 deploy/db.py secret --roles          # new, random, never printed
docker compose -f compose.yaml up -d postgres
python3 deploy/db.py provision-roles --production
python3 deploy/db.py restore backups/ebr-<stamp>.dump --target ebr --confirm-overwrite ebr     # checksum, staging database, privileges
python3 deploy/db.py preflight --production      # counts, backup, TEST RESTORE, 15-minute single-use gate; stops at the first failed check
docker compose $F build && docker compose $F up -d migrate          # applies 0003-0005; the runner REFUSES without a valid gate for exactly this data
python3 deploy/db.py verify-migration            # every line PASS before the backend is started
docker compose $F up -d --wait
```

The gate is enforced in the migration runner, not in a document: no valid gate, no migration. `--production` is the helper's name for "the project called `ebr`"; on the fresh instance that is the real database, and it exists to stop development commands from touching real data. If `preflight` or `verify-migration` fails, nothing else runs; section 14 says what to do.

## 11. First administrator, invite-only onboarding, external smoke test, benchmark

```bash
docker compose $F run --rm admin create-admin --email you@example.org --display-name "You" --adopt-legacy     # prompts twice for the password; --adopt-legacy only if you restored old data
docker compose $F run --rm admin invite --email colleague@example.org        # prints ONE link, once, in the URL fragment; you send it over a private channel
docker compose $F run --rm admin list-invites
```

Nothing in this package sends e-mail or messages: invitation links are shown to you, and you deliver them. Links last 7 days (`--days`), are single-use, and the token never reaches a server log. Onboard the first 2–3 users, watch `admin audit` and `docker compose $F logs --tail 100`, then the rest (5–10 in total). A user who forgets a password gets `admin reset-link`.

**External authenticated smoke test**, from your Windows machine, against the live site, with real certificate verification. It creates three prefixed test accounts and a throw-away probe, uses them, and purges them (the purges are recorded in the erasure log: identifiers only):

```powershell
python deploy\smoke_accounts.py run --base https://<name>.duckdns.org --verify-tls --allow-remote --prefix smoke-20261120- --model real `
  --admin-cmd "ssh -i ~/.ssh/ebr_oci ubuntu@<public-ip> 'cd ~/ebr && docker compose -f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml run --rm -T admin'"
```

Use `--model none` when no model is configured (every question must then answer 503), `--model real` with one (any honest outcome passes; answers are not asserted). It checks, from the outside: the real certificate and name, HSTS and the security headers, invitation → accept → login → upload → query → citations → history read/delete → logout, two-user isolation, concurrency, invalid/tampered/ended sessions, reused invitations, CSRF, the generated API docs being absent, purge, and last Nginx's 429 (which blocks sign-in from the tester's address for about a minute). **The expired-invitation check needs superuser SQL and is not run against the live database** (omit `--sql-cmd`; it is covered by the unit tests and the disposable run). `--allow-remote` is required precisely because it writes to the target. Run it outside working hours.

**Capacity benchmark (measure before promising anything):**

```powershell
python deploy\oci\bench_queue.py --base https://<name>.duckdns.org --verify-tls --allow-remote --users 5 --rounds 3 --prefix bench-20261120- --admin-cmd "<same ssh command>"
python deploy\oci\bench_queue.py ... --users 10 --rounds 3 ...
```

It reports answered / refused-by-design / failed counts and p50/p95/max latency for simultaneous users. The model slot serves one question at a time, so N simultaneous askers wait about N times the single-question time, and the queue refuses (`503 model_busy`) beyond 10 waiting or 90 s of waiting. Record the numbers next to the model name and the instance shape. **The 5–10 user pilot is justified only if these numbers are acceptable to the pilot users; "30 users" is not claimed and cannot be without a different model host or a faster model.**

## 12. What is proven where

| Item | Docker Desktop / disposable stack (done) | Real OCI host (**still to do**) |
|---|---|---|
| Application, accounts, isolation, concurrency, CSRF, sessions, 429 | smoke 46/46 over HTTPS; 38/38 without a model | `smoke_accounts.py` from outside, section 11 |
| Network topology and reachability | 35 allowed/forbidden probes pass | `check_isolation.sh` on the real host |
| Model firewall rules | verified on Docker Desktop's Linux VM, remote-model variant; self-test script written and run there | `firewall_selftest.sh` and the local-model (`INPUT`) path on Oracle's kernel: never run |
| Docker images on arm64 | base images publish arm64; locked dependencies install as wheels and import (emulated) | native build and the full test suite on the instance, section 5 |
| TLS configuration, renewal hook | rendered config, protocols, HSTS, redirect, unknown-host refusal, new-cert swap, corrupt-cert refusal | real Let's Encrypt issuance and renewal for a DuckDNS name |
| Real client address | verified behind a second Nginx acting as an edge proxy | none planned: Nginx faces clients directly on OCI; verify the audit log shows the tester's real address |
| Off-box copy, tamper checks, restore, log replay | against an S3 server with the real backup files; restore drill on the disposable stack | against the real bucket and IAM permissions |
| Migration sequence | rehearsed on a disposable cluster from a real pre-accounts backup | the same commands on the instance |
| Host hardening | scripts run to the end in an Ubuntu 24.04 container (checks fail as expected there) | `bootstrap_host.sh` and `verify_host.sh` for real |
| Cost, capacity, idle reclamation | not testable | sections 3 and 1 |
| Model speed | stub model only | `bench_queue.py` with the real model |

## 13. Gates: exactly what needs your approval, in order

Nothing below has been done or will be done without your explicit yes to that line. "Reverse" is how to undo it.

| # | Step | What I (or you) would do | Reverse |
|---|---|---|---|
| 1 | Decide A or B (section 1) | your decision | upgrade later is possible; the reverse is not verified |
| 2 | Open the Oracle account | you do it: card, identity, **home region Hyderabad**; I never enter a card or password | close the account |
| 3 | Quotas and budget (3.3) | you create them in the console (I give the statements; the validator decides) | delete the quota policies / budget |
| 4 | Create compartment, VCN, NSG, instance (section 4) | you create; I review each page with you; NSG initially SSH + your own address only | terminate the instance, **untick "preserve boot volume"**, delete the VCN |
| 5 | Install and harden the host (section 5) | `bootstrap_host.sh`, `verify_host.sh`, arm64 build and test run, on the instance | rebuild the instance |
| 6 | Firewall self-test and rules (section 6) | `firewall_selftest.sh`, then `model_firewall.sh --apply` | `model_firewall.sh --remove` |
| 7 | Start the stack on the placeholder certificate | `docker compose $F up -d` on the instance | `docker compose $F down` (never `-v`) |
| 8 | Widen the NSG to 80/443 from the internet | you edit the NSG, only after steps 5–7 and `check_isolation.sh` pass | remove the two rules |
| 9 | DuckDNS name and token | you create the name and keep the token; I need only the host name | delete the DuckDNS entry |
| 10 | Let's Encrypt registration | `tls.sh issue` registers `EBR_ACME_EMAIL` and accepts Let's Encrypt's terms | `certbot unregister`; the certificate expires in 90 days |
| 11 | Object Storage bucket, IAM user, secret key, lifecycle (section 8) | you create; the secret is pasted only into `/etc/ebr/offbox.env` | delete the key, user, policy, bucket |
| 12 | Copy the Windows backup to OCI | `scp` of a dump that contains user data, to a machine you control | delete the files and the bucket objects |
| 13 | Restore, preflight, migrate, verify on OCI (section 10) | the commands in section 10, on the **new** database | `down`, restore the pre-migration dump, or rebuild; the Windows stack is untouched |
| 14 | Restore drill (section 9) | `restore_drill.sh` against the real bucket; blocking for onboarding | none needed (scratch database) |
| 15 | First administrator and invitations | `create-admin`, `invite`: you choose every person and send every link | `deactivate`, `purge-user` |
| 16 | External smoke test and benchmark (section 11) | creates and purges prefixed test accounts on the live site, outside working hours | `purge-user` (the scripts do it) |
| 17 | Go-live statement | **your decision**, after section 12's right-hand column is complete | stop the frontend: `docker compose $F stop frontend` |

Never in scope: stopping, changing, or deleting the Windows stack, its volume, its credentials; merging `compose.roles.yaml`; committing or pushing.

## 14. Rollback and recovery

| Situation | Action |
|---|---|
| Certificate trouble | `sudo -E sh deploy/oci/tls.sh status`; re-run `issue` or `certbot renew`; the hook refuses a bad file and keeps the old one. Worst case `sh deploy/oci/tls.sh placeholder` is not enough for public use: the site is down until a valid certificate exists, data unaffected |
| Firewall rules misbehave | `sudo sh deploy/model_firewall.sh --remove` (then the NSG is the only guard; do not open the model port) |
| `preflight`/`verify-migration` fails | no application start; `docker compose $F down`; `python3 deploy/db.py restore <the backup it names> --target ebr --confirm-overwrite ebr`; fix; start again at `preflight`. The Windows stack is the system of record meanwhile |
| Bad release after go-live | prefer a forward fix. To go back: `git checkout <previous commit>`, `docker compose $F build`, restore the pre-release backup (`restore … --confirm-overwrite ebr`), `up -d`. Users lose what they wrote since that backup, say so |
| Instance stopped or reclaimed (A) | check the console first (a stopped instance can often be started). If it is gone: new instance (sections 4–6) when capacity exists, `sh deploy/offbox_restore.sh` (needs the `/etc/ebr/offbox.env` that you also keep in your password manager), then section 10 with the pulled dump **and its erasure log**; `restore_drill.sh` after. Until then the Windows stack is the service |
| Host compromised or suspected | NSG: remove 80/443; `docker compose $F stop frontend`; `admin revoke-sessions` per user; `python3 deploy/db.py provision-roles --reset-passwords --production`; revoke the Object Storage customer secret key and make a new one; review `admin audit`; restore from a backup older than the incident if data may be altered; rebuild the instance rather than clean it |
| Backup job silently failing | the alert in section 8 step 6; fix; run `sync` and the drill |
| Disk full | `docker system df`; `docker image prune`; `python3 deploy/db.py backups --prune`; never `docker volume rm` or `down -v` |
| Account erased by mistake | final: `purge-user` is irreversible by design, and a restore replays the purge; invite the person again |

## 15. Pilot operating rules

- 5–10 users, invited by you, by name. No self-service sign-up exists.
- The service is **best effort**: the host can be reclaimed or the free capacity changed by Oracle; say so to the pilot users, and tell them their data lives 30 days in history and backups.
- Look at `docker compose $F ps`, `sh deploy/oci/verify_host.sh`, `admin audit` and the cost page every day for the first week, then weekly; keep a note of the benchmark numbers and of every change.
- No promise about response time or capacity beyond what `bench_queue.py` measured.
