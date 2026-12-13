#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -e .env ]; then echo "Existing .env preserved"; exit 1; fi
case "${1:-}" in ""|*[!a-zA-Z0-9.-]*) echo "Usage: sh init.sh YOUR_HOSTNAME"; exit 1;; esac
umask 077
set -C
cat > .env <<EOF
APP_DOMAIN=$1
DB_NAME=wa_platform
MONGO_USER=wa_db_admin
MONGO_PASSWORD=$(openssl rand -hex 32)
JWT_SECRET=$(openssl rand -hex 48)
WHATSAPP_GATEWAY_SECRET=$(openssl rand -hex 32)
EOF
echo "Created private deployment settings. Keep an encrypted copy outside the server."
