# OCI provisioning instructions (Pay As You Go, Always Free resources only, Hyderabad, A1 2 OCPU / 12 GB, Ollama on the host)

**Status: instructions only. Nothing here has been executed on Oracle Cloud.** No account, resource, credential, quota, budget, bucket or IAM object exists because of this document, and no production database, volume, container or credential was touched. Each stage below is a separate approval: you perform it (or tell me to, where a command can be run from here), and the next stage starts only after you have seen the "Expect" result of the previous one.

Decisions this document implements: Pay As You Go account; only Always Free-eligible resources; home region Hyderabad (`ap-hyderabad-1`); one Ampere A1 instance, **2 OCPU, 12 GB, 50 GB boot volume**, Ubuntu 24.04 ARM64; Ollama on that host; DuckDNS name with Let's Encrypt HTTPS; OCI Object Storage for off-box backups and erasure-log snapshots; 5–10 invited users; target cost ₹0 per month. The disposable test volumes and temporary folders are kept.

How to read the marks: **✔** = confirmed in documentation fetched on 2026-11-18, or by running the script in this repository (the source is named). **⚠ CONSOLE** = a menu path, field label or behaviour I could not confirm from here: confirm it on the screen in front of you, and if it differs, stop and tell me. Oracle changes consoles and limits without notice.

Companion documents: [OCI-RUNBOOK.md](OCI-RUNBOOK.md) (the earlier plan, superseded where this document differs), [PRODUCTION-ROLLOUT.md](PRODUCTION-ROLLOUT.md) (the application side), [BACKUP-RECOVERY.md](BACKUP-RECOVERY.md).

---

## A. Prerequisites and account checklist

### A.1 What you need before Stage 1

| Item | Why |
|---|---|
| A mobile phone number and a credit/debit card that works for international online payments | Oracle: "most users need a mobile phone number and a credit card to create an account. Your credit card will not be charged unless you upgrade your account." ✔ ([Free Tier overview](https://docs.oracle.com/iaas/Content/FreeTier/freetier.htm)). Upgrading to Pay As You Go involves the card (Stage 1) |
| An e-mail address you read daily | account notices, Oracle's idle-reclamation warnings, budget alerts, Let's Encrypt expiry warnings |
| A password manager | Oracle admin password and MFA recovery codes, the SSH key passphrase, the secrets bundle (Stage 11), the Object Storage secret key, the DuckDNS token |
| Windows OpenSSH client (`ssh`, `scp`, `ssh-keygen`) and Git Bash | transfer and administration. `ssh -V` must work |
| The exact source to deploy | **Nothing is committed** (your rule). Stage 6 transfers the working tree as a tarball whose SHA-256 you compare on both ends; or you commit and push yourself and use `git clone` |
| Your administrators' public IPv4 address(es) | SSH and the first-test access are restricted to them |
| Decisions: DuckDNS name (e.g. `ebr-pilot`), model candidates, the list of invitees (5–10 e-mail addresses) | Stages 8, 12, 15 |

### A.2 Values you must write down at the end of each stage

Tenancy name and OCID · home region · compartment OCID (`ebr`) · VCN, subnet and NSG names · instance public IP · Object Storage **namespace** · bucket name · DuckDNS name · the exact commit or tarball SHA-256 you deployed · the model tag you chose · every date and time a stage was approved.

### A.3 Never paste anywhere (this chat, tickets, screenshots, the repository)

The SSH **private** key and its passphrase · Oracle passwords and MFA codes · the Object Storage **secret key** (shown once) · the DuckDNS token · anything in `secrets/` · `/etc/ebr/offbox.env` · invitation links · the encrypted secrets bundle's passphrase.

### A.4 Your 15 requested items and where they are

| # | Item | Stage |
|---|---|---|
| 1 | Account and Pay As You Go activation | 1 |
| 2 | Hyderabad home region and A1 capacity verification | 2 (region, limits) and 5 (capacity: the only real test is pressing Create) |
| 3 | Always Free eligibility and zero-cost verification of every resource | section D (the table) and the "Check cost" line of every stage |
| 4 | Budget alert and restrictive quotas | 3 |
| 5 | Compartment, VCN, subnet, NSG, A1 instance | 4 and 5 |
| 6 | Ubuntu 24.04 ARM64 hardening | 6 |
| 7 | Docker ARM64 build and test | 7 |
| 8 | Ollama on the host, model choice, private binding, benchmark | 8 |
| 9 | Model firewall validation on Oracle's kernel, with rollback | 9 (self-test, rules, persistence) and 12 (isolation matrix with the stack up) |
| 10 | DuckDNS and Let's Encrypt | 13 (the schedules that keep it and the backups running: 14) |
| 11 | Object Storage bucket, IAM, lifecycle | 10 |
| 12 | Off-box synchronization and restore | 10 (probe), 11 (sync, drill) |
| 13 | Production backup, restore, preflight, migration, verification | 11 |
| 14 | External smoke test and onboarding | 15 |
| 15 | Rollback and recovery | the "Roll back" line of every stage and section E |

Execution order: 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10 → 11 → 12 → 13 → 14 → 15. The database (11) comes before the stack is started (12) because the migration must run on a database nobody is using.

---

## D. Cost and security model (read this before Stage 1; every stage points back here)

**Pay As You Go is not "free"**: Oracle says it "doesn't charge for Always Free resources after you upgrade, and will only charge you for resource usage above the Always Free limits" ✔ ([Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm)). Everything not on that list, and everything above its limit, is billed. **A budget alert does not prevent charges**: Oracle's budget pages describe budgets as soft limits that send e-mail alerts and describe no automatic action that stops resources ✔ ([Creating a budget](https://docs.oracle.com/en-us/iaas/Content/Billing/Tasks/create-budget.htm)). Prevention is only (a) not creating the resource, (b) quotas, which refuse creation, and (c) you noticing and deleting. Quotas cover only services that have quota names (the lists are in Stage 3); they are a guard rail, not a guarantee.

### D.1 Every resource this plan creates, and every way it could cost money

| Resource | Free basis | What could make it billable | Control |
|---|---|---|---|
| Compartment `ebr` | no resource | none | – |
| VCN, subnet, internet gateway, route table, security list, NSG | Oracle's Always Free page lists VCN allowances (2 VCNs); I found no charge for these ✔ | more than the free VCN count; **NAT gateway** (the VCN wizard creates one: we do not use the wizard); service gateway, DRG, VPN | quota `vcn-count` = 1; manual creation (Stage 4) |
| A1 instance | first 1,500 OCPU-hours and 9,000 GB-hours a month = **2 OCPU and 12 GB** ✔ | any A1 above 2 OCPU/12 GB in total (billed, or on a non-upgraded tenancy disabled and deleted after 30 days ✔); a second instance; another shape | quotas `standard-a1-core-count` 2, `standard-a1-memory-count` 12; every other compute family zeroed |
| Boot volume 50 GB | 200 GB total block+boot free ✔ | more than 200 GB in total; **a boot volume left behind after terminating the instance** (Oracle's docs: the boot volume is *preserved* on termination unless you choose to delete it ✔) ; a non-default performance setting (VPU) ⚠ CONSOLE; volume backups beyond the free count | quota `total-storage-gb` 100, `volume-count` 2, `backup-count` 0; **tick "permanently delete the boot volume" on terminate**; leave performance at the default |
| Ephemeral public IPv4 | attached to the instance's private IP | **I could not confirm Oracle's price for public IPv4 addresses** ⚠: the price list was not retrievable. A *reserved* public IP is a separate resource | quota `reserved-public-ip-count` zero; check Cost Analysis on day 1 and 7 |
| Outbound traffic | 10 TB a month free ✔ | above 10 TB (unreachable here) | – |
| Object Storage bucket | **a Pay As You Go account gets 10 GB Standard (plus 10 GB each Infrequent/Archive) and 50,000 API requests a month free** ✔; the 20 GB figure applies only to accounts that never upgraded | above 10 GB, above 50,000 requests (the hourly sync does about 8 requests per run, roughly 6,000 a month ⚠ measure it in week 1), Infrequent/Archive tiers, replication | quota `storage-bytes` 9,000,000,000; Standard tier only; one 31-day lifecycle rule |
| IAM user, group, policy, customer secret key | I found no charge for IAM objects ⚠ (not stated on the pages read) | none known | – |
| Quota policy, budget, alert rule | I found no charge for these ⚠ | none known | – |
| Cost analysis / usage pages | no charge | none | – |
| Items that look harmless and are NOT free or not in this plan | – | **load balancer** (only one 10 Mbps flexible LB is free), NAT gateway, Vault/KMS beyond free, Block volume backups, custom images, Cloud Guard/Logging/Monitoring above free quotas, Bastion sessions, DB services, any Compute shape other than A1/E2.1.Micro, a second region | do not create; quotas zero the compute/LB ones |
| DuckDNS, Let's Encrypt, rclone, certbot, Ollama, the model files | free software/services (DuckDNS has no stated SLA ✔ [spec](https://www.duckdns.org/spec.jsp)) | none on OCI; the Ollama model files use boot-volume space (1–5 GB) | – |

### D.2 Security model in one paragraph

SSH only from your addresses with keys; the instance's firewall is the NSG, and the empty security list adds nothing. 80 and 443 are opened in two steps, only after the host firewall has been proven on this kernel. The model server (Ollama) listens on the Docker bridge address only and only the model gate may reach it; the backend has no route to anything but its database and the gate; the host firewall removes the internet, host and LAN routes of the two Docker networks that have any. The host can add backups to Object Storage but cannot overwrite or delete them.

### D.3 Daily/weekly cost watch (put these in your calendar now)

Day 0 after every stage: Billing → Cost Analysis shows 0 · Day 1, 3, 7, 14, 30: Cost Analysis grouped by service and resource; Limits, Quotas and Usage shows A1 2/2 cores, 12/12 GB; Object Storage usage; Boot Volumes list shows exactly one 50 GB volume. **Any non-zero line: stop, find the resource, delete it, tell me.**

---

## Stage 1 — OCI account and Pay As You Go activation (item 1)

**Gate 1 — your approval to open an account and to upgrade.** I never enter a card, password or code.

**Do**
1. Sign up at Oracle Cloud Free Tier (oracle.com/cloud/free). Use your own e-mail; enter the mobile number and card as asked. Read the card-verification text and amount on the page before confirming ⚠ CONSOLE (the amount and release rule were not retrievable).
2. **Home region: choose `India South (Hyderabad)`** (identifier `ap-hyderabad-1`) in the sign-up form. Oracle: "choose the home region carefully. You can provision Always Free … compute instances only in the home region" ✔; it cannot be changed afterwards. If the dropdown does not offer it, stop here.
3. Set up MFA for the administrator login (Profile menu → My profile/Security ⚠ CONSOLE) and store the recovery codes in your password manager.
4. **Upgrade to Pay As You Go before creating anything**: "You can upgrade to a paid account at any time through the … Console … click the **Upgrade** link in the banner at the top" ✔. Read each page, including what happens to the trial credits (the trial gives "$300 of cloud credits valid for up to 30 days" and "Paid resources that were provisioned with your credits … are reclaimed … unless you upgrade" ✔; whether credits remain after the upgrade is not stated in what I read ⚠ CONSOLE). Enter the card.
5. Create no resource.

**Expect**: you can sign in; the banner is gone; the tenancy page (Profile → Tenancy ⚠ CONSOLE) shows home region **India South (Hyderabad)**; Billing & Cost Management shows a Pay As You Go account; Cost Analysis shows 0.

**Check cost/security**: no resource exists; MFA on; the card authorization amount you saw is one you accept.

**Stop if**: the home region is not Hyderabad (decide before going on; the free resources cannot move); the sign-up wants more than identity verification; MFA cannot be enabled; anything unexpected is charged.

**Roll back**: before upgrading, nothing is billed; Oracle documents "Deleting a Free Tier Tenancy and Cloud Account" ✔ (title only, steps not read). After upgrading, I could not verify a way back to a non-paid account: treat the upgrade as permanent.

---

## Stage 2 — Hyderabad home region, shape limits and capacity (item 2)

**Gate 2 — read-only; your confirmation that the numbers below match what you see.**

**Do** (⚠ CONSOLE for every menu name)
1. Governance & Administration → **Limits, Quotas and Usage**: service *Compute*, scope = the Hyderabad availability domain. Find "Cores for Standard.A1 based VM and BM Instances" and "Memory for Standard.A1 …". Write down the **limit** and **used** values. (Under Pay As You Go the *limit* may be larger than the free 2 OCPU/12 GB: the free part is only 2/12, which is why Stage 3 caps it.)
2. Same page → *Block Volume*: total storage and volume count limits; *Object Storage*; *Virtual Cloud Network*.
3. Confirm the availability-domain count: Hyderabad is documented as one availability domain ✔ (region notice), so there is no other domain to try.
4. **Capacity cannot be checked in advance.** The only real test is pressing **Create** in Stage 5: "Out of host capacity" means a temporary shortage in the home region; Oracle's docs say to wait and retry or upgrade ✔. It creates nothing and costs nothing.

**Expect**: A1 limit ≥ 2 OCPU/12 GB available; one availability domain; zero A1 used.

**Stop if**: the A1 limit is 0 (an Oracle limit request is then needed) or the region is not Hyderabad.

**Roll back**: nothing was created.

---

## Stage 3 — Budget alert and restrictive quotas (item 4)

**Gate 3 — your approval to create one quota policy and one budget.** Do this **before any resource exists**: Oracle's quota page does not say what happens to resources that already exceed a new quota ✔ (it is silent), so we never test that.

### 3.1 Quota policy (syntax ✔ from Oracle's [Quota Policy Syntax](https://docs.oracle.com/iaas/Content/Quotas/Concepts/quota_policy_syntax.htm), [Sample Quotas](https://docs.oracle.com/en-us/iaas/Content/Quotas/Concepts/sample_quotas.htm) and the per-service quota pages; each quota name below was read on those pages)

Statements are evaluated in order and a later one replaces an earlier one for the same resource ✔; `zero … quotas` followed by `set …` is Oracle's own "allowlist" pattern ✔.

```
zero compute-core quotas in tenancy
set compute-core quota standard-a1-core-count to 2 in tenancy
zero compute-memory quotas in tenancy
set compute-memory quota standard-a1-memory-count to 12 in tenancy
zero load-balancer quotas in tenancy
set vcn quota vcn-count to 1 in tenancy
zero vcn quota reserved-public-ip-count in tenancy
set block-storage quota total-storage-gb to 100 in tenancy
set block-storage quota volume-count to 2 in tenancy
zero block-storage quota backup-count in tenancy
set object-storage quota storage-bytes to 9000000000 in tenancy
```

What each line does and where its name was confirmed: `standard-a1-core-count` / `standard-a1-memory-count` (families `compute-core` / `compute-memory`; shared with Container Instances) ✔ · `load-balancer` family names `lb-10mbps-micro-count`, `lb-10mbps-count`, … ✔ · `vcn-count`, `reserved-public-ip-count` (family `vcn`) ✔ · `block-storage`: `total-storage-gb` and `volume-count` (availability-domain scope) and `backup-count` (regional): the names were confirmed from a search result and a mirror of Oracle's page, not the English page itself ⚠ CONSOLE · `object-storage` `storage-bytes` (regional) ✔. `100` GB is deliberately half of the free 200 GB: it leaves room for a replacement instance's boot volume next to the old one during a rebuild but cannot reach a billable amount. `9,000,000,000` bytes stays under the 10 GB free Standard allowance; reaching it makes uploads fail (the sync script then fails loudly), which is the intended behaviour.

**Limits of this guard**: only families with quota names are covered (database, file storage, Kubernetes, functions … are not zeroed here: do not create them). Quotas "can take up to 10 minutes to take effect" ✔. Oracle's page for creating a quota does not say whether statements are validated when you save them ✔ (silent) ⚠: after creating, confirm each statement appears and the effective values show on the Limits, Quotas and Usage page. **Never test a quota by trying to exceed it**: if it did not work, that test would create a billable resource.

**Do**: Governance & Administration → **Quota Policies** → Create quota policy ⚠ CONSOLE: name `ebr-guard`, compartment = the **root (tenancy)** compartment, paste the statements, Create ✔ (steps from [Creating a quota](https://docs.oracle.com/en-us/iaas/Content/Quotas/Tasks/create-quota.htm)). To change or remove later: edit the policy; an `unset … quota … in tenancy` statement "removes the quota … Any limits on this resource will now be enforced by the service limits" ✔.

### 3.2 Budget and alerts (✔ [Creating a budget](https://docs.oracle.com/en-us/iaas/Content/Billing/Tasks/create-budget.htm), [alert rule](https://docs.oracle.com/en-us/iaas/Content/Billing/Tasks/create-alert-rule.htm))

**Do**: Billing & Cost Management → **Budgets** → Create budget ⚠ CONSOLE: scope *Compartment*, target = the root compartment (so it covers everything; "a compartment can have only one budget"), monthly, start day 1, **amount 1** (the minimum is 1 in the account's currency ✔), then three alert rules on it: (1) *Actual Spend*, *Percentage of Budget* **1**%; (2) *Actual Spend*, *Percentage of Budget* **100**%; (3) *Forecast Spend*, *Percentage* **100**% (needs at least three days of data ✔). Recipients: your e-mail and one more address (comma-separated ✔).

**Expect**: the policy and budget are listed; the Limits page shows the quota values (A1 cores quota 2, memory 12, …) within about 10 minutes.

**Check cost/security**: the three rules exist; you received nothing yet; remember again: **alerts report, they do not stop** ✔.

**Stop if**: the console rejects a statement (copy the exact error to me; do not "fix" the name by guessing); a quota value does not appear on the Limits page after 30 minutes.

**Roll back**: delete or edit the quota policy and the budget; both are free and instantaneous.

---

## Stage 4 — Compartment, VCN, subnet, security list, NSG (item 5)

**Gate 4 — your approval to create these (all free: see D.1).** The VCN wizard is **not** used: it creates a NAT gateway and a second subnet we do not want. All names are suggestions; the shape of the configuration is the point.

**Do** (⚠ CONSOLE for menu paths)
1. Identity & Security → Compartments → Create: name `ebr`, parent = root.
2. Networking → Virtual cloud networks → **Create VCN** (not "Start VCN Wizard"): name `ebr-vcn`, compartment `ebr`, IPv4 CIDR `10.20.0.0/24`, no IPv6.
3. In `ebr-vcn`: **Internet gateways** → create `ebr-igw`.
4. **Route tables** → create `ebr-public-rt` with one rule: destination CIDR `0.0.0.0/0`, target type *Internet Gateway*, `ebr-igw`.
5. **Security lists** → create `ebr-empty-sl` with **no ingress and no egress rules**. Then open the VCN's *Default Security List* and **delete its ingress rule `0.0.0.0/0 TCP 22`** (the default list is "SSH from anywhere"; rules from security lists and NSGs are additive, so it must not be attached or must be emptied) and leave it unattached.
6. **Subnets** → create `ebr-public-subnet`: regional, **public**, CIDR `10.20.0.0/28`, route table `ebr-public-rt`, security list **`ebr-empty-sl` only** (deselect the default list), default DHCP options.
7. **Network security groups** → create `ebr-nsg` in `ebr-vcn`, then add rules (all *stateful*):
   - ingress, source CIDR `<your admin IPv4>/32`, TCP, destination port **22**;
   - ingress, source CIDR `<your admin IPv4>/32`, TCP, destination ports **80** and **443** (two rules or one range rule: your own address only, for testing);
   - ingress, source `0.0.0.0/0`, ICMP type **3** code **4** (path-MTU discovery);
   - egress, destination `0.0.0.0/0`, protocol *All*.
   Find your address with an external "what is my IP" site; if it changes, edit the rule.

**Expect**: one VCN, one internet gateway, one route table with one rule, two security lists (default: emptied of SSH, unattached; `ebr-empty-sl`), one subnet attached to `ebr-empty-sl` only, one NSG with four rules.

**Check cost/security**: Cost Analysis still 0; no NAT or service gateway exists; **no rule anywhere allows SSH from `0.0.0.0/0`**; the subnet's security list shows no rules.

**Stop if**: any NAT gateway, DRG, load balancer or second VCN exists; the quota `vcn-count` refuses the first VCN (re-read Stage 3, do not raise it blindly).

**Roll back**: delete in reverse order: NSG, subnet, security lists, route table, internet gateway, VCN, compartment. All free; a resource in use cannot be deleted, which protects you from order mistakes.

---

## Stage 5 — The A1 instance (items 2 and 5)

**Gate 5 — your approval to create the one compute instance.** This is the first resource that could cost money; read the review page twice.

**Do** (Compute → Instances → Create instance; ⚠ CONSOLE for labels)
1. Name `ebr-pilot`; compartment `ebr`; availability domain: the only one; fault domain: no preference.
2. **Image and shape → Edit.** Shape: *Ampere* → **`VM.Standard.A1.Flex`**; set **number of OCPUs = 2** and **amount of memory = 12 GB** (type the numbers, do not trust the slider default). The shape tile must carry the **"Always Free-eligible"** label. Image: *Canonical Ubuntu* **24.04** (the Ampere shape selection offers the aarch64 build; open its details and confirm "aarch64"/ARM; do **not** pick "Minimal").
3. Networking: existing VCN `ebr-vcn`, subnet `ebr-public-subnet`; **Public IPv4 address: Assign**; *Use network security groups to control traffic* → `ebr-nsg`; no IPv6.
4. Add SSH keys: **paste the public key** (`ssh-keygen -t ed25519 -C ebr-oci -f $HOME\.ssh\ebr_oci` on Windows first; give it a passphrase; paste the contents of `ebr_oci.pub`).
5. Boot volume: *Specify a custom boot volume size* = **50** GB; leave performance (VPU) at its default; no backup policy.
6. **Review page**: it must show shape `VM.Standard.A1.Flex` 2 OCPU/12 GB, the Always Free-eligible label, **no estimated cost**, one 50 GB boot volume, the NSG, a public IP. Compare with Oracle's cost estimator for the same configuration if you are unsure ⚠ CONSOLE. Then **Create**.

**Capacity outcome**: either the instance goes to *Provisioning → Running* (note the public IP), or you get "Out of host capacity …". The second case creates nothing: wait and retry later (hours to days; there is only one availability domain). Do **not** use scripts that retry automatically: they would create billable-capable resources unattended.

**Expect**: Instance details: shape config **2 OCPU, 12 GB**, state Running, public IPv4 shown, boot volume 50 GB (Block Storage → Boot Volumes lists exactly one); Limits page: A1 cores used 2 of 2 (the quota), memory 12 of 12.

**Check cost/security**: Cost Analysis next day shows 0; the instance's Attached VNIC shows the NSG `ebr-nsg` and **no reserved public IP**; Networking → Public IPs lists none reserved.

**Stop if**: the review page shows any cost, a different shape, a different boot size, or you are not sure the image is ARM; "Out of host capacity" (wait, do not work around).

**Roll back**: Instance → More actions → **Terminate** and **tick "Permanently delete the attached boot volume"** (otherwise the volume is preserved ✔). Then check Block Storage → Boot Volumes is empty and Cost Analysis stays 0. The ephemeral public IP goes with the instance.

---

## Stage 6 — Ubuntu 24.04 ARM64 host hardening (item 6)

**Gate 6 — your approval to install and harden the host.**

**Do**

6.1 **Transfer the source** (nothing is committed; the tarball is exactly the working tree minus everything git ignores, so `secrets/`, `backups/`, `data/`, `.venv/`, `tls/` and `deploy/rendered/` are *not* included). On Windows, Git Bash, in the repository:
```bash
git ls-files -co --exclude-standard | grep -v '^frontend/node_modules' | tar -cf ../ebr-src.tar -T -
sha256sum ../ebr-src.tar                                  # write this down
scp -i ~/.ssh/ebr_oci ../ebr-src.tar ubuntu@<public-ip>:~
```
(first connection: check the host-key fingerprint in the Instance's console/serial output if you want to be strict.) If you committed and pushed yourself: `git clone <url> ebr && cd ebr && git checkout <commit>` instead.

6.2 On the instance:
```bash
ssh -i ~/.ssh/ebr_oci ubuntu@<public-ip>
sha256sum ~/ebr-src.tar                                   # must equal the Windows value
mkdir ebr && tar -xf ebr-src.tar -C ebr && cd ebr
sudo apt-get update && sudo apt-get -y install git
sudo sh deploy/oci/bootstrap_host.sh ubuntu               # ✔ script behaviour below
```
`bootstrap_host.sh` ✔ (read and exercised to the end in an Ubuntu 24.04 container; the SSH and Docker steps themselves only run on the real host): requires root and Ubuntu; **refuses to disable password logins unless the user already has an authorized key**; installs unattended security updates, fail2ban (sshd jail: 4 tries, 1 h ban), writes `/etc/ssh/sshd_config.d/99-ebr.conf` (no root login, no passwords, keys only, `AllowUsers ubuntu`, 3 tries), validates it with `sshd -t` (reverting on failure) before reloading, checks **Docker's repository signing-key fingerprint** against the pinned value (aborts on mismatch; override `DOCKER_GPG_FINGERPRINT` only after comparing with docs.docker.com), installs Docker Engine and the Compose plugin from Docker's repository, adds `ubuntu` to the `docker` group.

6.3 **Before closing this session**, open a **second** terminal and log in with the key. Then log out and in once so the `docker` group applies, and:
```bash
cd ~/ebr && sh deploy/oci/verify_host.sh
```
`verify_host.sh` ✔ prints PASS/FAIL for: aarch64, Ubuntu 24.04, ≥2 CPUs, ≥10,000 MB RAM, ≥20 GB free, clock synchronised; **Oracle's metadata service says shape `VM.Standard.A1.Flex`, region `ap-hyderabad-1`, ≤2 OCPU and ≤12 GB**; Docker server architecture arm64, Compose ≥ 2.24.4 (the overlays need `!override`), the `DOCKER-USER` chain exists, IP forwarding on; sshd settings from `sshd -T`; fail2ban active; unattended upgrades enabled; and that only SSH (and the local resolver) listen publicly.

**Break-glass access** ⚠ CONSOLE: the instance's *Console connection* (serial console) is the way back in if SSH is ever lost; create one only when needed and delete it afterwards. No rule in this plan touches SSH on the host: the model firewall's chains match only the Docker subnets and the model port (read `deploy/model_firewall.sh`).

**Expect**: `HOST VERIFICATION PASSED`; `sudo sshd -T | grep -Ei 'passwordauthentication|permitrootlogin|allowusers'` shows no / no / ubuntu; `sudo fail2ban-client status sshd` works; `ss -ltn` shows only 22 (plus 127.0.0.53/54 local).

**Check cost/security**: no new OCI resources; Cost Analysis 0; `ssh` with a wrong key or from another address fails.

**Stop if**: any FAIL, especially shape/region/architecture (you are on the wrong instance); the Docker fingerprint check aborts.

**Roll back**: nothing else changed. Rebuild the instance (Stage 5 roll back, then again) if the host is in doubt.

---

## Stage 7 — Docker ARM64 images: build and test on the real host (item 7)

**Gate 7 — your approval to build (several minutes of CPU).**

**Do**
```bash
cd ~/ebr
export EBR_DOMAIN=ebr-pilot.duckdns.org EBR_OLLAMA_MODEL=qwen3:1.7b          # placeholders for the build; Stage 8 and 13 set the real ones
F="-f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml"
docker compose $F config >/dev/null && echo compose-config-ok
docker compose $F build
for i in ebr-backend:local ebr-frontend:local; do docker image inspect "$i" --format '{{index .RepoTags 0}} {{.Os}}/{{.Architecture}}'; done
docker run --rm -v "$PWD":/src:ro python:3.11-slim-bookworm@sha256:a83ba18aef0f865b1a4a611c2cf460fe446f2795673bbb9fe43be570439e3b39 sh -c \
  'cp -r /src /w && cd /w && pip install -q -r requirements-api.lock -r requirements-dev.txt && PYTHONPATH=code:tests/unit python -m pytest tests -q -p no:cacheprovider -W ignore 2>&1 | tail -4'
```
Facts ✔: all four pinned base images publish `linux/arm64` (checked with `docker buildx imagetools inspect`); every locked Python dependency installed as a binary wheel and imported under arm64 emulation here. **Nothing has run natively on arm64**: this stage is that test.

**Expect**: `compose-config-ok`; both images `linux/arm64`; the test run ends with `passed` and **no `failed`**. The expected counts are those of the same tarball on x86 (the final numbers are in the report that accompanies this document; the PostgreSQL-only tests skip on this container).

**Check cost/security**: Docker pulls come from public registries (egress is allowed by the NSG); nothing is published yet; no container is running (`docker ps` empty).

**Stop if**: any test fails that passes on x86 (that is an arm64 defect: send me the output); a build step fails on a wheel or base image.

**Roll back**: `docker image rm ebr-backend:local ebr-frontend:local` (and `docker builder prune`); nothing else changed.

---

## Stage 8 — Ollama on the host: install, private binding, model choice, benchmark (item 8)

**Gate 8 — your approval to install a service that downloads executable code and model files.** (Standing project rule: no model downloads happen from my side; you run these on the instance.)

### 8.1 Install (Ollama's own manual ARM64 procedure ✔ [docs.ollama.com/linux](https://docs.ollama.com/linux); I deliberately do not use `curl … | sh`)

```bash
sudo apt-get -y install zstd
cd /tmp && curl -fLO https://ollama.com/download/ollama-linux-arm64.tar.zst
sha256sum ollama-linux-arm64.tar.zst
```
**Compare that hash with the SHA-256 published for the same version on Ollama's GitHub release page** ⚠ (I did not verify that the release lists checksums for this file; if none is published, record the hash you got and accept that the integrity rests on TLS to ollama.com). Then:
```bash
sudo tar --zstd -xf ollama-linux-arm64.tar.zst -C /usr
sudo useradd -r -s /bin/false -U -m -d /usr/share/ollama ollama || true
```

### 8.2 Private binding (systemd) — Ollama binds to `127.0.0.1:11434` by default and `OLLAMA_HOST` changes it ✔ ([FAQ](https://docs.ollama.com/faq)); it has **no authentication** ✔ (not stated by Ollama; assumed: treat it as open to anything that can reach the port), so we bind to the Docker bridge address only and firewall it.

First confirm the address the containers will use: `ip -4 addr show docker0` must show `172.17.0.1/16`, and
```bash
docker run --rm --add-host m:host-gateway alpine:3.20 getent hosts m      # must print 172.17.0.1
```
(this is what `host-gateway` in `compose.model.yaml` resolves to; if it prints anything else, **stop**: put that address in `OLLAMA_HOST` below and give it to me, because `deploy/oci/model_bench.py` and `deploy/check_isolation.sh` defaults assume 172.17.0.1).

```bash
sudo tee /etc/systemd/system/ollama.service >/dev/null <<'UNIT'
[Unit]
Description=Ollama (private: Docker bridge address only)
After=network-online.target docker.service
Requires=docker.service

[Service]
ExecStart=/usr/bin/ollama serve
User=ollama
Group=ollama
Restart=always
RestartSec=3
Environment="OLLAMA_HOST=172.17.0.1:11434"
Environment="OLLAMA_KEEP_ALIVE=30m"
Environment="OLLAMA_NUM_PARALLEL=1"
Environment="OLLAMA_MAX_LOADED_MODELS=1"
Environment="OLLAMA_CONTEXT_LENGTH=4096"
Environment="OLLAMA_MAX_QUEUE=8"
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload && sudo systemctl enable --now ollama
export OLLAMA_HOST=172.17.0.1:11434            # for the `ollama` CLI in this shell (its default is 127.0.0.1)
ollama --version && curl -s http://172.17.0.1:11434/api/tags
sudo ss -ltnp | grep 11434                      # must show 172.17.0.1:11434 and NOT 0.0.0.0 or :::
```
The unit follows Ollama's documented one (dedicated user, `ollama serve`, restart after 3 s) ✔ with three additions of mine: it starts after and requires Docker (so the bridge address exists at boot; restarting Docker restarts Ollama), the variables above (`OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_MAX_QUEUE`, `OLLAMA_CONTEXT_LENGTH=4096` and `KEEP_ALIVE` are documented settings ✔; the application itself already sends a 4096 context and queues questions one at a time), and two sandboxing lines ⚠ not tested on this host.

### 8.2b Memory and idle reclamation

Oracle's idle rule needs CPU, network **and** memory (A1) below 20% over 7 days ✔. A resident model raises memory use; do not rely on that, and do not run artificial load: the plan is Pay As You Go, where community reports (not Oracle documentation) say reclamation does not apply, and the backups protect you either way.

### 8.3 Candidate models (do not take this list as a recommendation; nothing here has been run)

Tags and sizes ✔ from [ollama.com/library/qwen3/tags](https://ollama.com/library/qwen3/tags): `qwen3:1.7b` 1.4 GB (q4_K_M by hash), `qwen3:4b` 2.5 GB (quantization not stated), `qwen3:8b` 5.2 GB (q4_K_M). The same page lists `qwen3:4b-instruct-2507` variants in q4_K_M, q8_0, fp16 (a non-"thinking" build): the exact tag `qwen3:4b-instruct-2507-q4_K_M` ⚠ must be confirmed with `ollama pull`. The application sends `think: false`; whether a non-thinking model accepts that flag is exactly what the benchmark will show. Other families (for example Llama 3.2 3B, Gemma 3 4B, Phi-4-mini) are plausible additions but I did not verify their tags: add them only after reading their library pages. `qwen3:8b` is included only to learn the upper bound on 2 OCPUs; expect it to be too slow.

### 8.4 Benchmark (a measurement, not a claim; `deploy/oci/model_bench.py`, tested here with an oracle and a useless model and over a real socket to a stub)

```bash
ollama pull qwen3:1.7b && ollama pull qwen3:4b && ollama list
cd ~/ebr && python3 deploy/oci/model_bench.py --model qwen3:1.7b --model qwen3:4b --reads 12 --analyses 12 --out ~/bench-1.json
# in a second terminal while it runs:   OLLAMA_HOST=172.17.0.1:11434 ollama ps ;  free -m ;  top -bn1 | head -15
```
It uses the application's own path ✔ (the allow-listed transport, `OllamaProvider` with context 4096 and thinking off, JSON mode, the prompts `analyse.v1` and `read.v1`, the 17-attribute vocabulary, `LLMReader`/`LLMAnalyzer` and the engine's grounding checks) on a fixed generated corpus: 12 passages (two facts about the subject, a fact about a *different* entity as a distractor, and a sentence stating no fact) and 12 questions across six attributes. It reports the load-time first call, p50/p95/max per call, reader precision and recall, analyser accuracy, the share of calls the engine accepted cleanly, and an estimate of one whole question (one analysis plus three reads) against the limits (90 s per call, 240 s per question). **The pass thresholds are my proposal** (read recall ≥ 0.90, precision ≥ 0.95, analyser accuracy ≥ 0.90, ≥ 95 % clean calls, estimated question p95 ≤ 120 s) and are command-line options; passing them on this synthetic set would show only that a model is *not obviously unusable*. **Suitability is not claimed**: it needs your judgement on real documents, run with the pilot's own questions, before users are invited.

**Expect**: for each model a summary line; `ollama ps` shows `100% CPU` (no GPU on this shape) and the resident size.

**Check cost/security**: Ollama listens only on 172.17.0.1 (`ss`), `curl http://127.0.0.1:11434` **fails**; the OCI NSG does not contain port 11434 (it never will); disk use (`df -h /`) after the pulls is a few GB of the 50.

**Stop if**: Ollama listens on `0.0.0.0`/`::`; no candidate meets your bar (then the pilot runs without a model, questions answer `503`, or you choose another host: tell me); a call exceeds the 90 s per-call limit routinely.

**Roll back**: `sudo systemctl disable --now ollama; sudo rm /etc/systemd/system/ollama.service; sudo rm -r /usr/share/ollama; sudo rm $(which ollama)` and remove `/usr/lib/ollama` ✔ (Oracle-independent; from Ollama's uninstall steps).

---

## Stage 9 — Model firewall on Oracle's own kernel, with rollback (item 9)

**Gate 9 — your approval to add and later persist firewall rules.** **Docker Desktop results prove nothing about this host**: the earlier tests used a different kernel, the `nf_tables` variant of `iptables` and a remote-model layout. Everything here is run for the first time on this machine. The rules cannot lock you out of SSH: they only match the Docker subnets, port 11434, and established/loopback traffic (read `deploy/model_firewall.sh`); the safety net below removes them automatically anyway.

**Do**

9.1 Safety net: `sudo apt-get -y install at && sudo systemctl enable --now atd` then arm an automatic removal for the whole stage:
```bash
echo "sh /home/ubuntu/ebr/deploy/model_firewall.sh --remove" | sudo at now + 45 minutes      # note the job number; cancel with: sudo atrm <n>  when you are finished
```
9.2 The self-test with throw-away networks, **before** the real rules (it listens on port 11499, not 11434, so it does not disturb Ollama; it refuses to run if the real chains already exist, and always cleans up):
```bash
cd ~/ebr && sh deploy/oci/firewall_selftest.sh
```
It proves, on this kernel, with a control first: without rules the test containers *can* reach the model port and the internet; with the rules, **only** the gate's pinned address reaches the model port, a neighbour does not, neither Docker network reaches the internet, the host's SSH on its public address, or each other; traffic inside one network and a published port keep working; the host's own users still reach the port on loopback; after removal the control routes return. **Must end `FIREWALL SELF-TEST PASSED`.**

9.3 Apply the real rules (defaults are right for this layout: gate `172.30.251.2`, edge `172.30.253.0/28`, model port 11434, model on this host):
```bash
sh deploy/model_firewall.sh | less                 # read what will be added
sudo sh deploy/model_firewall.sh --apply
sudo iptables -S EBR-MODEL-IN ; sudo iptables -S EBR-MODEL-FWD ; sudo iptables -S DOCKER-USER | head
ssh -i ~/.ssh/ebr_oci ubuntu@<public-ip> true      # from your PC, a NEW connection: must still work
```
9.4 Persist across reboots without saving Docker's own chains (`iptables-persistent` would snapshot Docker's dynamic rules; do **not** use it here). A unit that re-applies our two chains after Docker starts:
```bash
sudo tee /etc/systemd/system/ebr-firewall.service >/dev/null <<'UNIT'
[Unit]
Description=EBR container firewall (model gate and edge network)
After=docker.service
Requires=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh /home/ubuntu/ebr/deploy/model_firewall.sh --apply
ExecStop=/bin/sh /home/ubuntu/ebr/deploy/model_firewall.sh --remove

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload && sudo systemctl enable --now ebr-firewall.service && systemctl status ebr-firewall.service --no-pager | head -5
```
9.5 Reboot test: `sudo reboot`; after it returns, `sudo iptables -S EBR-MODEL-IN | head -3` must show the chain, `sh deploy/oci/verify_host.sh` must still pass. Then cancel the safety net (`sudo atq`, `sudo atrm <n>`) **only after** 9.5 passed.

(The stack-level matrix, `check_isolation.sh`, is Stage 12: it needs the containers.)

**Expect**: self-test passed; SSH still works after applying; the two chains exist after a reboot.

**Check cost/security**: no cloud resource changed; `sudo iptables -S INPUT | head` shows the jump to `EBR-MODEL-IN` first and Oracle's own rules after it, unchanged.

**Stop if**: the self-test fails on any line (send me the output; do not apply); SSH to the host breaks (the `at` job removes the rules within the window; or use the console connection); the control section says the internet was *not* reachable before the rules (the Docker option is already blocking it: tell me, the other lines still count).

**Roll back**: `sudo systemctl disable --now ebr-firewall.service` and `sudo sh deploy/model_firewall.sh --remove` (it now exits with an error if `iptables` is missing instead of claiming success ✔); delete the unit file; `sudo atrm` any pending job.

---

## Stage 10 — Object Storage bucket, IAM and lifecycle (item 11), and the off-box probe (item 12, first half)

**Gate 10 — your approval to create one bucket, one IAM user/group/policy, one secret key and one lifecycle rule.**

**Design ✔ (this is what the scripts do, tested against an S3 server with the real backup files)**: the bucket is private, Standard tier, **no versioning and no retention rule** (Oracle: retention rules and versioning cannot be combined, and a retention rule would also forbid the overwrites we do not need ✔ [retention rules](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingretentionrules.htm)). The host may only **create** objects: Oracle's PutObject needs `OBJECT_CREATE` for a new name and `OBJECT_OVERWRITE` for an existing one, `DeleteObject` needs `OBJECT_DELETE` ✔ ([policy reference](https://docs.oracle.com/en-us/iaas/Content/Identity/Reference/objectstoragepolicyreference.htm)), and we grant neither. Names never repeat:
- `ebr-<stamp>.dump`, `.dump.sha256`, `.dump.meta.json` — the backup, written once;
- `erasures/ebr-<stamp>.erasures.log` — **the erasure log paired with that backup**, named by the backup's own stamp, written once at the same sync that first copies the backup;
- `erasures/erasures-<UTC time>-<lines>.log` — a snapshot on every run (hourly), so the newest log is never more than an hour old.
A restore pairs a dump with its log by that name, refuses if the paired log is missing, and refuses unless the **newest** snapshot begins with the paired one (the log is append-only) ✔.

**Do** (⚠ CONSOLE for every menu path)
1. Storage → Object Storage → **Buckets** → Create bucket in compartment `ebr`: name `ebr-backups`, **Standard**, default encryption, **versioning off**, no emit events, no public access. Write down the **namespace** shown on the page.
2. Bucket → **Lifecycle policy rules** → create rule: action **Delete**, target **Objects**, **31** days, no name filter ✔ (granularity whole days; the service runs rules about once a day ✔ [lifecycle](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usinglifecyclepolicies.htm)). 31 days = the documented 30-day deletion delay plus one; a backup and its paired log are created in the same run, so they expire together. Oracle requires, once per region, a policy for the service principal (create it in the root compartment): `Allow service objectstorage-ap-hyderabad-1 to manage object-family in compartment ebr` ✔ (the page also gives a more restrictive per-permission form).
3. Identity → create **group** `ebr-backup-writers` and **user** `ebr-backup` (no console password needed; add the user to the group), then the **policy** (✔ the variables `target.bucket.name` and `request.permission` and the permission names are Oracle's; the exact combination is ⚠ validate it in the console's policy builder, which rejects malformed statements):
```
Allow group ebr-backup-writers to read buckets in compartment ebr where target.bucket.name = 'ebr-backups'
Allow group ebr-backup-writers to manage objects in compartment ebr where all {target.bucket.name = 'ebr-backups', any {request.permission = 'OBJECT_CREATE', request.permission = 'OBJECT_READ', request.permission = 'OBJECT_INSPECT'}}
```
4. User `ebr-backup` → **Customer secret keys** → Generate: **copy the secret key once** (it cannot be shown again ✔) straight into the file below; the access key can be copied again later.
5. On the instance, install a **current rclone** (Ubuntu 24.04's packaged version is old; the scripts were tested with rclone 1.75–1.76): download it from rclone.org, verify the checksum file it publishes, install; `rclone version`. Then:
```bash
sudo install -d -m 700 /etc/ebr
sudo sh -c 'umask 077; cat > /etc/ebr/offbox.env' <<'EOF'
EBR_OFFBOX_REMOTE=ocibackup:ebr-backups
RCLONE_CONFIG_OCIBACKUP_TYPE=s3
RCLONE_CONFIG_OCIBACKUP_PROVIDER=Other
RCLONE_CONFIG_OCIBACKUP_ENDPOINT=https://<namespace>.compat.objectstorage.ap-hyderabad-1.oci.customer-oci.com
RCLONE_CONFIG_OCIBACKUP_REGION=ap-hyderabad-1
RCLONE_CONFIG_OCIBACKUP_ACCESS_KEY_ID=<access key>
RCLONE_CONFIG_OCIBACKUP_SECRET_ACCESS_KEY=<secret key, pasted once>
RCLONE_CONFIG_OCIBACKUP_FORCE_PATH_STYLE=true
RCLONE_CONFIG_OCIBACKUP_NO_CHECK_BUCKET=true
EOF
sudo ls -l /etc/ebr/offbox.env                      # -rw------- root root
```
The endpoint form `https://<namespace>.compat.objectstorage.<region>.oci.customer-oci.com` is the path-style form on Oracle's S3-compatibility page ✔ ([S3 compatibility](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/s3compatibleapi.htm)); copy it exactly as the console shows it for your tenancy. SigV2 is not supported ✔ (rclone uses V4).
6. **Probe the permissions you actually granted** (a positive and two negative tests; the probe object stays until the lifecycle rule removes it, ~31 days, a few bytes):
```bash
sudo sh -c 'set -a; . /etc/ebr/offbox.env; set +a
  N=_probe/probe-$(date -u +%Y%m%dT%H%M%SZ).txt
  echo probe | rclone rcat ocibackup:ebr-backups/$N && echo "create: OK (expected)"
  rclone cat ocibackup:ebr-backups/$N && echo "read: OK (expected)"
  rclone lsf ocibackup:ebr-backups/_probe/ && echo "list: OK (expected)"
  echo again | rclone rcat ocibackup:ebr-backups/$N 2>&1 | tail -2 ; echo "overwrite: must FAIL above (403)"
  rclone deletefile ocibackup:ebr-backups/$N 2>&1 | tail -2 ; echo "delete: must FAIL above (403)"'
```

**Expect**: create, read and list succeed; **overwrite and delete are refused with a permission error**. If either negative test *succeeds*, the policy is too broad: **stop, fix the policy, repeat**.

**Check cost/security**: bucket shows Standard, private, versioning disabled; usage 0; the quota `storage-bytes` is in force; the secret key exists only in `/etc/ebr/offbox.env` (mode 600) and your password manager is *not* where it lives (it was pasted once; if you lose the file, generate a new key and revoke the old).

**Stop if**: the policy builder rejects a statement; a negative probe succeeds; the endpoint answers `SignatureDoesNotMatch`/`InvalidArgument` or rclone fails on upload (tell me the exact message: an older rclone or a header issue ⚠ is the likely cause); anything in Cost Analysis.

**Roll back**: Customer secret keys → delete the key; delete the policy, user, group; empty the bucket (the lifecycle rule or a manual delete as admin) and delete it. All free.

---

## Stage 11 — Secrets, backup, restore, preflight, migration, verification, first off-box sync and the restore drill (items 12 and 13)

**Gate 11 — your approval to create the new database on OCI from a backup of the Windows production database.** The Windows stack is **only read**: it is never stopped, changed or migrated, and stays the fallback. Run nothing here on Windows except the read-only backup.

**Do**

11.1 On Windows (the only touch of production: it dumps and checksums; the superuser or `ebr_backup` role per your current setup):
```powershell
cd C:\Users\DELL\Projects\EvidenceBudgetedRetrieval
python deploy/db.py backup
dir backups\ebr-*.dump*          # a .dump, .dump.sha256 and (new format) .dump.meta.json
scp -i $HOME\.ssh\ebr_oci backups\ebr-<stamp>.dump backups\ebr-<stamp>.dump.sha256 backups\ebr-<stamp>.dump.meta.json ubuntu@<public-ip>:~/ebr/backups/
```
Optionally, read-only, record what production holds so you can compare: `docker exec ebr-postgres-1 psql -U ebr -d ebr -At -c "select (select count(*) from documents),(select count(*) from chunks),(select count(*) from queries)"`. (Backups from before the metadata format have no `.meta.json`; the restore says so and proceeds.) If you would rather start empty, skip the copy and the `restore` line.

11.2 On the instance (this exact sequence was rehearsed end to end on a disposable cluster from a real pre-accounts backup, including adoption and login; it found and fixed one defect, the gate table's owner ✔):
```bash
cd ~/ebr && mkdir -p backups tls/acme && sudo chown 10001:10001 backups       # the admin container writes erasures.log here
export EBR_DOMAIN=<name>.duckdns.org EBR_OLLAMA_MODEL=<the model you chose in Stage 8>
F="-f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml"

python3 deploy/db.py secret && python3 deploy/db.py secret --roles          # five files in secrets/: db, migrator, runtime, admin, backup; random; never printed
tar -cf - secrets | gpg --symmetric --cipher-algo AES256 -o ~/ebr-secrets.tar.gpg      # passphrase into your password manager
#   then, from your PC:  scp -i ~/.ssh/ebr_oci ubuntu@<ip>:~/ebr-secrets.tar.gpg .  and keep it OFF the instance and OUT of the bucket

docker compose -f compose.yaml up -d postgres                                # the database alone (compose.yaml needs none of the exported variables)
python3 deploy/db.py provision-roles --production                            # creates ebr_owner/migrator/runtime/admin/backup, privileges
python3 deploy/db.py restore backups/ebr-<stamp>.dump --target ebr --confirm-overwrite ebr     # checksum, staging database, privileges; prints the counts
python3 deploy/db.py preflight --production                                  # fingerprint, backup, TEST RESTORE, 15-minute single-use gate; stops at the first failure
docker compose $F build && docker compose $F up -d migrate                   # applies 0003-0005; the runner refuses without a valid gate for exactly this data
docker compose $F logs migrate | tail -5                                     # "applied 0003 ... 0005" and "privileges applied"
python3 deploy/db.py verify-migration                                        # every line PASS before anything else starts
```
The gate is enforced inside the migration runner (no valid gate, no migration) ✔. The `--production` flag is the helper's name for "the project called `ebr`": on this fresh host that *is* the real database.

11.3 First off-box copy and the **restore drill** (needs Stage 10):
```bash
python3 deploy/db.py backup                                  # a new backup on the OCI side (as ebr_backup)
sudo sh deploy/offbox_sync.sh                                # sudo: it reads /etc/ebr/offbox.env
sudo sh -c 'set -a; . /etc/ebr/offbox.env; set +a; rclone lsf -R ocibackup:ebr-backups'                  # what is in the bucket now
sudo sh deploy/oci/restore_drill.sh                          # pulls from the bucket, restores the newest dump into scratch DB ebr_drill, replays the log, drops it
```
**Expect**: the sync prints "off-box copy done and verified: N backup(s), each with its paired erasure log, and the erasure log snapshot"; the bucket listing shows the backup's three files, `erasures/ebr-<stamp>.erasures.log` and `erasures/erasures-<time>-<lines>.log`; the drill ends `RESTORE DRILL PASSED` (including "the restore replayed the erasure log" and "none of the N erased accounts exists in the restored copy" when the log has entries). Until the log has entries there is nothing to replay: that is correct; then prove the replay once on a throw-away account in Stage 15.

**Expect (migration)**: restore line `restored as database 'ebr': … migrations applied: 1,2`; preflight "gate written for migrations [4, 5]"; migrate logs; `verify-migration` all PASS; counts equal what Windows reported.

**Check cost/security**: `docker ps` shows only postgres/migrate; `python3 deploy/db.py status` lists migrations 1–5; `secrets/` is mode 700 and not in git; the encrypted bundle exists off the instance; Object Storage usage is a few KB.

**Stop if**: `restore`, `preflight` or `verify-migration` fails (nothing after it runs; see section E); the drill fails; counts differ from production; the sync says REFUSING (a checksum or pairing problem: do not bypass).

**Roll back**: before `up -d migrate`: `docker compose -f compose.yaml down` and start again from `provision-roles` after restoring (the Windows data is unchanged). After a bad migration: `docker compose $F down`; `python3 deploy/db.py restore <the backup verify-migration names> --target ebr --confirm-overwrite ebr`; fix; again from `preflight`.

---

## Stage 12 — Start the stack on the placeholder certificate and run the isolation matrix (item 9, second half)

**Gate 12 — your approval to start the application containers.** The NSG still lets only your own address reach 80/443.

**Do** (a new SSH session: re-export `EBR_DOMAIN`, `EBR_OLLAMA_MODEL` and `F` from Stage 11.2, or put the two variables in `~/ebr/.env`)
```bash
cd ~/ebr && sh deploy/oci/tls.sh placeholder && sudo chown root:101 tls/*.pem        # a self-signed stand-in so Nginx can start (14 days)
python3 deploy/hosted.py render --domain "$EBR_DOMAIN" && python3 deploy/hosted.py check --domain "$EBR_DOMAIN"
docker compose $F up -d --wait
docker compose $F ps
COMPOSE_PROJECT_NAME=ebr EBR_MODEL_HOST=172.17.0.1 EBR_MODEL_PORT=11434 sh deploy/check_isolation.sh
sh deploy/oci/verify_host.sh
```
**Expect**: all services healthy (`postgres`, `backend`, `frontend`, `model-gate`); `check_isolation.sh` ends **`ALL ISOLATION CHECKS PASSED`** (the frontend reaches only the backend; the gate reaches only the model host and port; the backend reaches the database, the frontend and the gate; the gate refuses `pull`, `delete`, `create`, `copy`, `version`, `generate` and wrong-method calls with 403; nothing reaches the internet, the host's other ports, or each other); `verify_host.sh` passes with the stack up (only 22, 80, 443 listen publicly).

Then the **reboot test of the whole stack**: `sudo reboot`; after it returns, `docker compose $F ps` shows everything healthy without your help (restart policy `unless-stopped`; fixed addresses on `web` ✔ tested by starting containers in the worst order), `sudo iptables -S EBR-MODEL-IN | head -2` shows the rules, `check_isolation.sh` passes again, and `curl -s http://172.17.0.1:11434/api/tags` still answers.

**Check cost/security**: `curl -sk https://<ip>/` from your PC gets no answer (unknown names are dropped ✔); `curl -s -H 'Host: <name>' …` works only with the right name.

**Stop if**: any isolation row fails (a row that fails on Oracle's kernel but passed here is the whole point of this stage: send me the output, do not open the site); a container does not come back after the reboot.

**Roll back**: `docker compose $F down` (never `-v`); the database volume stays.

---

## Stage 13 — DuckDNS name and the first public opening (port 80 only), then Let's Encrypt (item 10)

**Gate 13 — your approval (a) to create a DuckDNS name and (b) to open port 80 to the internet.**

**Do**
1. duckdns.org (⚠ CONSOLE: the site's own screens): sign in with an identity provider you choose; create `<name>.duckdns.org`; set its **current IP to the instance's public IPv4 in the web page's field** (this avoids putting the token in a command; the update API is `https://www.duckdns.org/update?domains=<name>&token=<TOKEN>&ip=<ip>` ✔ and answers `OK`/`KO`; **the token is a secret** and appears in that URL, so never run it in a shared terminal or paste it anywhere). The service documents no SLA or quota ✔.
2. `dig +short <name>.duckdns.org` (from your PC and from the instance) must print the instance IP.
3. NSG `ebr-nsg`: add ingress **TCP 80 from `0.0.0.0/0`** (443 stays restricted to your address for now). Let's Encrypt validates over HTTP-01 from many addresses.
4. On the instance:
```bash
export EBR_DOMAIN=<name>.duckdns.org
sudo -E sh deploy/oci/tls.sh dry-run                       # Let's Encrypt STAGING: proves DNS, port 80, the webroot, the hook; installs nothing
EBR_ACME_EMAIL=you@example.org sudo -E sh deploy/oci/tls.sh issue
sh deploy/oci/tls.sh status                                # STATE: trusted certificate for <name>; expiry
sudo certbot renew --dry-run                               # the renewal path including the deploy hook
systemctl list-timers | grep certbot
```
Facts ✔: Let's Encrypt allows 50 certificates per registered domain and 5 duplicate certificates (same names) per 7 days, and 5 failed validations per identifier per hour ([rate limits](https://letsencrypt.org/docs/rate-limits/), as quoted in search results; I could not load the page itself); the staging dry run does not consume them. Whether DuckDNS sub-domains are counted separately depends on the Public Suffix List ⚠ unverified: issue once, do not loop. The deploy hook (`deploy/oci/certbot_deploy_hook.sh`) installs the new pair and reloads Nginx **only if `nginx -t` passes**; a corrupt certificate is refused and the old one keeps serving ✔ (tested here on a disposable stack: valid swap served; corrupt refused). **Issuance against Let's Encrypt's real service has not been run.**

5. After `STATE: trusted certificate`: NSG add ingress **TCP 443 from `0.0.0.0/0`**.
6. From your PC (outside): `curl -sI https://<name>.duckdns.org/` → `200`, `strict-transport-security`, the CSP, **no certificate warning**; `curl -sI http://<name>.duckdns.org/` → `301` to https; `curl -sk https://<instance-ip>/` → no answer.

**Expect**: a trusted certificate (≈90 days), renewals scheduled and `renew --dry-run` successful, the site reachable only by name.

**Check cost/security**: the public attack surface is 80/443 only (`verify_host.sh`); SSH still restricted; Cost Analysis 0.

**Stop if**: `dry-run` fails (DNS wrong, port 80 not open, the webroot not mounted: read the message; do not retry more than twice); `issue` fails (rate limits: wait); `status` says the certificate does not verify.

**Roll back**: remove the NSG ingress rules for 80/443 from `0.0.0.0/0` (instantly private again); `certbot delete --cert-name <name>`; delete the DuckDNS name.

---

## Stage 14 — Scheduled backups, monitoring and the dead-man's switch (before anyone is invited)

**Gate 14 — your approval to install the cron jobs.**

**Do**
- Cron (as root: `sudo crontab -e`), the schedule from the runbook, with the paths of this host:
```
0 3 * * *   cd /home/ubuntu/ebr && python3 deploy/db.py backup && python3 deploy/db.py backups --prune && sh deploy/offbox_sync.sh >> /var/log/ebr-offbox.log 2>&1
15 * * * *  cd /home/ubuntu/ebr && sh deploy/offbox_sync.sh >> /var/log/ebr-offbox.log 2>&1
30 3 * * *  cd /home/ubuntu/ebr && docker compose -f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml run --rm -T admin prune >> /var/log/ebr-prune.log 2>&1
```
(`EBR_DOMAIN`/`EBR_OLLAMA_MODEL` must be in root's cron environment or written into a `.env` file next to `compose.yaml`: put them in `~/ebr/.env`, which Compose reads and git ignores ✔ `.gitignore`.)
- A dead-man's switch for backups: a free check that expects a ping within 25 hours (for example healthchecks.io) pinged only after a *successful* `offbox_sync.sh` — **a silent backup failure must reach your e-mail within a day**.
- Disk watch: `df -h /` weekly.

**Expect**: after the next 03:00 and the next hour, a new backup and snapshot appear in the bucket (`rclone lsf -R`), the log files have no errors.

**Stop if**: the cron job errors (root's environment lacks `EBR_DOMAIN`; the admin container cannot write `backups/`), or the bucket stops growing.

**Roll back**: `sudo crontab -e` and remove the lines.

---

## Stage 15 — External authenticated smoke test, benchmark and invite-only onboarding (item 14)

**Gate 15 — your approval to create (and purge) prefixed test accounts on the live system, and then to invite real people.** Run the smoke test outside working hours.

**Do**

15.1 First administrator (adopts the restored pre-accounts data, if you restored any; omit `--adopt-legacy` for an empty start):
```bash
cd ~/ebr && docker compose $F run --rm admin create-admin --email you@example.org --display-name "You" --adopt-legacy
docker compose $F run --rm -T admin status
```
(it prompts twice for the password; the password never goes on a command line.)

15.2 **External smoke test** from Windows, against the real certificate, creating `smoke-<date>-alice/bob/carol@example.org` and purging them (the purges are recorded in the erasure log: identifiers only). `--model real` accepts any honest answer from the real model; use `--model none` if you decided to run without one:
```powershell
cd C:\Users\DELL\Projects\EvidenceBudgetedRetrieval
python deploy\smoke_accounts.py run --base https://<name>.duckdns.org --verify-tls --allow-remote --prefix smoke-20261120- --model real `
  --admin-cmd "ssh -i ~/.ssh/ebr_oci ubuntu@<public-ip> 'cd ~/ebr && docker compose -f compose.yaml -f compose.roles.yaml -f compose.hosted.yaml -f compose.model.yaml run --rm -T admin'"
```
It checks from outside ✔ (disposable runs: 46/46 with the stand-in model, 38/38 without a model): the real certificate and name, HSTS and the security headers, invitation → accept → login → upload → query → citations → history read/delete → logout, two-user isolation, concurrency (one user twice → one `429 query_in_progress`), invalid/tampered/ended sessions, reused invitations, CSRF, the API docs being absent, purge, and last **Nginx's 429** (which blocks sign-in from your address for about a minute). The expired-invitation check needs superuser SQL and is **skipped** here (do not pass `--sql-cmd` against the live database). It refuses a non-loopback target without `--allow-remote` ✔.

15.3 **Prove the erasure replay once** (this is what the drill could not show with an empty log): the smoke test just purged accounts, so the log now has entries. Run `sudo sh deploy/offbox_sync.sh`, then `sudo sh deploy/oci/restore_drill.sh`: it must now print "erasure log replayed: N erased account(s) purged again and verified absent" and "none of the N erased accounts exists in the restored copy".

15.4 **Capacity benchmark with the real model** (this creates N throw-away accounts and purges them; not while users are active):
```powershell
python deploy\oci\bench_queue.py --base https://<name>.duckdns.org --verify-tls --allow-remote --users 5 --rounds 3 --prefix bench-20261120- --admin-cmd "<the same ssh command>"
python deploy\oci\bench_queue.py ... --users 10 --rounds 3 ...
```
Write the numbers down next to the model name. **Do not promise 30-user inference capacity**: one question runs at a time (10 waiting, 90 s wait, 240 s per question); N simultaneous askers wait about N × a single question, and the queue refuses beyond that. The pilot size (5–10) is acceptable only if those measured numbers are acceptable to the pilot users.

15.5 **Onboarding**: invite the first 2–3 users, one at a time:
```bash
docker compose $F run --rm admin invite --email colleague@example.org        # prints ONE link, once; the token is in the URL fragment (never reaches a log)
docker compose $F run --rm admin list-invites
docker compose $F run --rm admin audit --limit 20
```
You send each link over a channel you trust; links last 7 days (`--days`) and work once. Watch `admin audit` and `docker compose $F logs --tail 100` for a day, then invite the rest (5–10 in total). A forgotten password: `admin reset-link --email …`. Tell users: best-effort service, answers can be refused when the queue is full, history is kept 30 days, and the host can be reclaimed or the free capacity changed by Oracle.

**Expect**: the smoke test ends `N of N checks passed`; the drill shows replay; the benchmark prints counts and latencies; each invitee can sign in, upload, ask, see citations, delete history and sign out.

**Check cost/security**: Cost Analysis 0 on day 1, 3, 7, 14, 30 (D.3); `docker compose $F ps` healthy; `admin audit` shows only the events you caused; the erasure log and the bucket keep growing.

**Stop if**: any smoke check fails (do not invite anyone; send me the output); the benchmark shows refusals or failures at 5 users that you consider unacceptable; any charge appears.

**Roll back**: `docker compose $F run --rm admin deactivate --email …` (keeps data) or `purge-user` (irreversible); to take the site down: remove the NSG 80/443 rules or `docker compose $F stop frontend`.

---

## E. Rollback and recovery (item 15)

| Situation | Action |
|---|---|
| Any cost appears | Stop. Identify the resource in Cost Analysis; delete it (instance: terminate **with** boot-volume deletion); tell me before recreating anything. Quotas and a budget will not have prevented it: they only warn or refuse creation |
| Certificate problem | `sh deploy/oci/tls.sh status`; re-run `sudo -E sh deploy/oci/tls.sh issue` or `sudo certbot renew`; the hook refuses a bad pair and keeps the old one; worst case the site is down until a valid certificate exists, data unaffected |
| Firewall rules misbehave or SSH is in doubt | `sudo sh deploy/model_firewall.sh --remove` (the 45-minute `at` job does this during Stage 9); console connection as break-glass |
| `restore`/`preflight`/`verify-migration` fails | no application start; `docker compose $F down`; restore the backup `verify-migration` names; fix; again from `preflight`. The Windows stack is the system of record meanwhile |
| Bad release after go-live | prefer a forward fix. To go back: redeploy the previous tarball/commit, `docker compose $F build`, restore the pre-release backup (`restore … --confirm-overwrite ebr`), `up -d`. Users lose what they wrote since that backup: say so |
| Ollama or model trouble | `systemctl status ollama`; `curl http://172.17.0.1:11434/api/tags`; if unrecoverable: remove `compose.model.yaml` from `$F` and `docker compose $F up -d` (questions answer 503; everything else works) |
| Instance stopped or reclaimed | check the console first (a stopped instance can often be started). If gone: Stages 5–9 again when capacity exists, then `sudo sh deploy/offbox_restore.sh` (needs `/etc/ebr/offbox.env`: recreate it from your password manager and a **new** secret key if the old one is lost), restore the newest dump **with its paired log**, `restore_drill.sh`, Stage 11 onward. Until then the Windows stack is the service |
| Host compromised or suspected | NSG: remove 80/443 and restrict 22 further; `docker compose $F stop frontend`; `admin revoke-sessions` per user; `python3 deploy/db.py provision-roles --reset-passwords --production`; revoke the Object Storage secret key and issue a new one; review `admin audit`; restore from a backup older than the incident if data may be altered; **rebuild the instance rather than clean it** |
| Backups silently failing | the dead-man's switch (Stage 14) → fix → `offbox_sync.sh` → `restore_drill.sh` |
| Disk full | `docker system df`; `docker image prune`; `python3 deploy/db.py backups --prune`; never `docker volume rm` or `down -v` |
| Account erased by mistake | final: `purge-user` is irreversible and a restore replays it; invite the person again |

---

## F. Actions requiring your explicit approval (in order; nothing starts without a yes to that line)

| # | Action | Who | Reversible by |
|---|---|---|---|
| 1 | Open the Oracle account; choose Hyderabad as home region; enable MFA | you | account closure (steps not verified) |
| 2 | **Upgrade to Pay As You Go** (card authorization) | you | not verified: treat as permanent |
| 3 | Read-only limits/capacity inspection (Stage 2) | you | n/a |
| 4 | Create the quota policy `ebr-guard` and the budget with three alert rules | you | delete/edit |
| 5 | Create compartment, VCN, internet gateway, route table, security lists, subnet, NSG (SSH + your own address only) | you | delete in reverse order |
| 6 | **Create the A1 instance** (2 OCPU, 12 GB, 50 GB boot, public IPv4) | you | terminate **with** boot-volume deletion |
| 7 | Transfer the working-tree tarball to the instance | you | delete the file |
| 8 | Run `bootstrap_host.sh` (SSH hardening, Docker install) and `verify_host.sh` | you | rebuild the instance |
| 9 | Build the ARM64 images and run the test suite on the host | you | remove images |
| 10 | Install Ollama (download of code), bind it to `172.17.0.1`, **pull model files**, run the benchmark | you | uninstall steps in Stage 8 |
| 11 | Run the firewall self-test, apply the rules, install and enable `ebr-firewall.service`, reboot | you | `--remove`, disable unit, `atrm` |
| 12 | Create the bucket, group, user, policy, lifecycle rule and **secret key**; write `/etc/ebr/offbox.env`; run the permission probes | you | delete key, user, group, policy, bucket |
| 13 | Copy the Windows backup (user data) to the instance | you | delete the files |
| 14 | Create the new database: roles, restore, **preflight, migration**, verification (on OCI only; the Windows stack is untouched) | you | restore the pre-migration dump |
| 15 | First off-box sync and the restore drill | you | none needed (scratch database) |
| 16 | Start the stack on the placeholder certificate; isolation matrix; reboot test | you | `docker compose down` |
| 17 | Create the DuckDNS name; **open port 80** to the internet; Let's Encrypt registration and issuance; **open port 443** | you | remove the NSG rules; `certbot delete` |
| 18 | Install the cron jobs and the dead-man's switch | you | remove them |
| 19 | Create the first administrator | you | `purge-user` |
| 20 | External smoke test and capacity benchmark (create and purge prefixed accounts on the live system) | you | the scripts purge; `purge-user` |
| 21 | Invite the pilot users (you choose each person and send each link) | you | `deactivate` / `purge-user` |
| 22 | **The go-live statement** | you | `docker compose $F stop frontend`, remove NSG rules |

**What I need from you before each stage**: the value of every item in A.2 that the stage uses, the exact output of any step that did not print the "Expect" line, and your explicit "go" for the next gate. **What I will not do**: create any Oracle resource or credential, run a production migration, touch the Windows stack, commit or push, or delete the disposable test volumes and folders.
