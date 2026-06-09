#!/bin/bash
# TagCast — PostgreSQL backup script
# Usage: ./scripts/backup-db.sh
# Schedule via cron: 0 2 * * * /path/to/data-platform/scripts/backup-db.sh

set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
KEEP_DAYS="${KEEP_DAYS:-7}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="${BACKUP_DIR}/tagcast_${TIMESTAMP}.sql.gz"

# Create backup directory if needed
mkdir -p "${BACKUP_DIR}"

echo "[$(date)] Starting database backup..."

# Dump from the Docker container
docker compose exec -T postgres pg_dump \
  -U postgres \
  -d tagcast \
  --no-owner \
  --no-privileges \
  | gzip > "${BACKUP_FILE}"

FILESIZE=$(du -h "${BACKUP_FILE}" | cut -f1)
echo "[$(date)] Backup complete: ${BACKUP_FILE} (${FILESIZE})"

# Remove backups older than KEEP_DAYS
DELETED=$(find "${BACKUP_DIR}" -name "tagcast_*.sql.gz" -mtime +${KEEP_DAYS} -delete -print | wc -l)
if [ "${DELETED}" -gt 0 ]; then
  echo "[$(date)] Cleaned up ${DELETED} old backup(s) (older than ${KEEP_DAYS} days)"
fi

echo "[$(date)] Done. Current backups:"
ls -lh "${BACKUP_DIR}"/tagcast_*.sql.gz 2>/dev/null || echo "  (none)"
