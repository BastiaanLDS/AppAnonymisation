#!/bin/sh
set -eu

mkdir -p /backup

keep="${BACKUP_KEEP:-14}"
interval="${BACKUP_INTERVAL:-86400}"

while true; do
  stamp="$(date +%Y%m%d-%H%M%S)"
  pg_dump -Fc \
    -h "${POSTGRES_HOST}" \
    -U "${POSTGRES_USER}" \
    -d "${POSTGRES_DB}" \
    -f "/backup/appanonym-${stamp}.dump"
  ls -1t /backup/appanonym-*.dump 2>/dev/null | awk -v keep="$keep" 'NR > keep' | xargs -r rm -f
  sleep "$interval"
done
