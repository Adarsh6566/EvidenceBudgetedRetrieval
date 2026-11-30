#!/bin/sh
# One-off baseline for a FRESH Ubuntu 24.04 (arm64 or amd64) host: updates, automatic security updates, fail2ban, SSH hardening, Docker Engine + Compose from Docker's own
# repository. Run as root:   sudo sh deploy/oci/bootstrap_host.sh <login-user>      (the user you SSH in as, normally "ubuntu")
# It creates nothing in any cloud account and touches nothing of the application. It REFUSES to harden SSH unless <login-user> already has an authorized key
# (so it cannot lock you out) and it validates the SSH configuration before reloading. Keep your current SSH session open and test a second login before closing it.
# Idempotent. Not a substitute for the cloud network rules (docs/OCI-RUNBOOK.md, step 6).
set -eu
USER_NAME="${1:-}"
[ "$(id -u)" = 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
[ -n "$USER_NAME" ] || { echo "usage: sudo sh deploy/oci/bootstrap_host.sh <login-user>" >&2; exit 2; }
id "$USER_NAME" >/dev/null 2>&1 || { echo "no such user: $USER_NAME" >&2; exit 1; }
. /etc/os-release
[ "$ID" = ubuntu ] || { echo "this script is for Ubuntu (found $ID); nothing was changed" >&2; exit 1; }
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
[ -s "$HOME_DIR/.ssh/authorized_keys" ] || { echo "$USER_NAME has no authorized SSH key in $HOME_DIR/.ssh/authorized_keys; refusing to disable password logins. Nothing was changed." >&2; exit 1; }
# Docker's repository signing key (fingerprint published at https://docs.docker.com/engine/install/ubuntu/; override if Docker rotates it)
DOCKER_FPR="${DOCKER_GPG_FINGERPRINT:-9DC858229FC7DD38854AE2D88D81803C0EBFCD88}"

export DEBIAN_FRONTEND=noninteractive
apt-get update -q && apt-get -y -q upgrade
apt-get -y -q install unattended-upgrades fail2ban ca-certificates curl gnupg git python3 openssl certbot iptables

# automatic security updates
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
systemctl enable --now unattended-upgrades >/dev/null 2>&1 || true

# SSH: keys only, no root, one named user
cat > /etc/ssh/sshd_config.d/99-ebr.conf <<CONF
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowUsers $USER_NAME
MaxAuthTries 3
LoginGraceTime 20
X11Forwarding no
AllowAgentForwarding no
CONF
sshd -t || { rm -f /etc/ssh/sshd_config.d/99-ebr.conf; echo "sshd rejected the configuration; reverted" >&2; exit 1; }
systemctl reload ssh 2>/dev/null || systemctl reload sshd

# fail2ban for SSH
cat > /etc/fail2ban/jail.d/ebr-sshd.local <<'CONF'
[sshd]
enabled = true
maxretry = 4
findtime = 10m
bantime = 1h
CONF
systemctl enable --now fail2ban >/dev/null 2>&1 || true
systemctl restart fail2ban || true

# Docker Engine + Compose plugin from Docker's repository
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
GOT="$(gpg --show-keys --with-colons /etc/apt/keyrings/docker.asc | awk -F: '/^fpr:/ {print $10; exit}')"
[ "$GOT" = "$DOCKER_FPR" ] || { echo "Docker's signing key fingerprint is $GOT, not the expected $DOCKER_FPR. Compare with docs.docker.com and re-run with DOCKER_GPG_FINGERPRINT=<fingerprint> if it was rotated. Docker was not installed." >&2; exit 1; }
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" > /etc/apt/sources.list.d/docker.list
apt-get update -q && apt-get -y -q install docker-ce docker-ce-cli containerd.io docker-compose-plugin docker-buildx-plugin
systemctl enable --now docker >/dev/null 2>&1
usermod -aG docker "$USER_NAME"
echo "done. Log out and in again so $USER_NAME gets the docker group; then run: sh deploy/oci/verify_host.sh"
