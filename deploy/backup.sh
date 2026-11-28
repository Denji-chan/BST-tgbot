#!/usr/bin/env bash
# SQLite bazasining zaxira nusxasi (serverda cron orqali, masalan har kuni 03:30):
#   30 3 * * * /opt/bestshop_bot/deploy/backup.sh
# Oxirgi 14 kunlik nusxa saqlanadi.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups
sqlite3 bestshop.db ".backup 'backups/bestshop_$(date +%F).db'"
find backups -name 'bestshop_*.db' -mtime +14 -delete
