#!/bin/sh
# The temporary HTTPS name (DuckDNS or any other), end to end, without the chicken-and-egg: Nginx needs a certificate file to start, and Let's Encrypt needs Nginx to answer
# on port 80. So: (1) a self-signed PLACEHOLDER lets the stack start; (2) certbot proves control of the name through the webroot Nginx already serves
# (/.well-known/acme-challenge/ from tls/acme), first against Let's Encrypt's STAGING service (no rate-limit cost), then for real; (3) certbot's deploy hook installs the
# real certificate and reloads Nginx, now and at every renewal (certbot's systemd timer renews roughly every 60 days).
#
#   EBR_DOMAIN=ebr-pilot.duckdns.org sh deploy/oci/tls.sh placeholder        # then start the stack
#   EBR_DOMAIN=...                   sudo -E sh deploy/oci/tls.sh dry-run    # staging CA: proves DNS, port 80, the webroot and the hook; installs nothing
#   EBR_DOMAIN=... EBR_ACME_EMAIL=you@example.org  sudo -E sh deploy/oci/tls.sh issue
#   EBR_DOMAIN=...                   sh deploy/oci/tls.sh status             # what the server actually presents, who issued it, days left, placeholder or not
# The DuckDNS token (if you use it) is never needed here: HTTP-01 does not use it. Nothing in this script contacts any cloud API.
set -eu
CMD="${1:-}"
DOMAIN="${EBR_DOMAIN:?set EBR_DOMAIN to the public name}"
HOME_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
TLS="${EBR_TLS_DIR:-$HOME_DIR/tls}"
case "$DOMAIN" in *[!a-z0-9.-]*|"") echo "EBR_DOMAIN must be a lower-case host name" >&2; exit 2;; esac

case "$CMD" in
  placeholder)
    mkdir -p "$TLS/acme"
    if [ -s "$TLS/fullchain.pem" ] && [ -s "$TLS/privkey.pem" ]; then echo "a certificate is already in $TLS; left alone"; exit 0; fi
    openssl req -x509 -newkey rsa:2048 -nodes -days 14 -subj "/CN=$DOMAIN" -keyout "$TLS/privkey.pem" -out "$TLS/fullchain.pem" || { echo "openssl could not create the placeholder certificate" >&2; rm -f "$TLS/privkey.pem" "$TLS/fullchain.pem"; exit 1; }
    chmod 644 "$TLS/fullchain.pem"; chmod 640 "$TLS/privkey.pem"
    if [ "$(id -u)" = 0 ]; then chown root:101 "$TLS/privkey.pem" "$TLS/fullchain.pem"; else echo "NOTE: run 'sudo chown root:101 $TLS/*.pem' so the Nginx container (uid/gid 101) can read the key"; fi
    echo "placeholder certificate written (self-signed, 14 days). Browsers will warn until 'issue' has run." ;;
  dry-run)
    [ "$(id -u)" = 0 ] || { echo "run with sudo -E" >&2; exit 1; }
    certbot certonly --webroot -w "$TLS/acme" -d "$DOMAIN" --staging --dry-run --register-unsafely-without-email --agree-tos ;;
  issue)
    [ "$(id -u)" = 0 ] || { echo "run with sudo -E" >&2; exit 1; }
    EMAIL="${EBR_ACME_EMAIL:?set EBR_ACME_EMAIL (Let's Encrypt sends expiry warnings there)}"
    certbot certonly --webroot -w "$TLS/acme" -d "$DOMAIN" -m "$EMAIL" --agree-tos --no-eff-email \
      --deploy-hook "EBR_HOME=$HOME_DIR EBR_TLS_DIR=$TLS sh $HOME_DIR/deploy/oci/certbot_deploy_hook.sh"
    echo "issued; renewals run from certbot's systemd timer (check: systemctl list-timers | grep certbot; test: sudo certbot renew --dry-run)" ;;
  status)
    PORT="${EBR_HTTPS_PORT:-443}"; CONNECT="${EBR_CONNECT_HOST:-$DOMAIN}"
    CERT="$(echo | openssl s_client -connect "$CONNECT:$PORT" -servername "$DOMAIN" 2>/dev/null | openssl x509 -noout -issuer -subject -serial -enddate 2>/dev/null)" || true
    [ -n "$CERT" ] || { echo "no TLS answer from $CONNECT:$PORT" >&2; exit 1; }
    echo "$CERT"
    if echo "$CERT" | grep -q "^issuer=.*CN *= *$DOMAIN\$"; then echo "STATE: self-signed PLACEHOLDER (not a trusted certificate)"; else
      if echo | openssl s_client -connect "$CONNECT:$PORT" -servername "$DOMAIN" -verify_return_error -verify_hostname "$DOMAIN" >/dev/null 2>&1; then echo "STATE: trusted certificate for $DOMAIN"; else echo "STATE: certificate does NOT verify for $DOMAIN"; exit 1; fi
    fi
    END="$(echo "$CERT" | sed -n 's/^notAfter=//p')"
    echo "expires: $END" ;;
  *) echo "usage: EBR_DOMAIN=<name> sh deploy/oci/tls.sh placeholder|dry-run|issue|status" >&2; exit 2 ;;
esac
