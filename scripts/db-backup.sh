#!/usr/bin/env bash

set -euo pipefail
IFS=$'\n\t'

function setupDotEnv() {
    if [ -f .env ]
    then
        set -o allexport; source .env; set +o allexport
    fi
}
setupDotEnv

# To get log messages, call this script with DEBUG=true
function log() {
  local message="${1}"
  local debug_set="${DEBUG:-false}"

  if [ "${debug_set}" = "false" ]; then
    return
  fi

  printf "%s: %s\n" "$(date --iso-8601=seconds)" "${message}" >&2
}

timestamp=$(date +%s)
DB_DUMP_S3_PREFIX=$(date -d "@$timestamp" +%Y-%m-%d)
DB_DUMP_FILENAME_WITH_TIMESTAMP="${DB_DUMP_FILENAME}-$timestamp.sql"
uri="s3://${S3_BUCKET_NAME}/${DB_DUMP_S3_PREFIX}/${DB_DUMP_FILENAME_WITH_TIMESTAMP}.gz"
connection=(-h"${DB_HOST}" -u"${DB_USER}" -p"${DB_PASS}")
non_innodb=$(mysql "${connection[@]}" --database="${DB_NAME}" --batch --skip-column-names --execute="
  SELECT COUNT(*) FROM information_schema.tables
  WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'
    AND COALESCE(engine, '') <> 'InnoDB'")

if [[ "$non_innodb" == 0 ]]; then
  options=(--single-transaction --quick --skip-lock-tables)
elif [[ "$non_innodb" =~ ^[1-9][0-9]*$ ]]; then
  echo "Backup found $non_innodb non-InnoDB tables. Using table locks, which may delay writes." >&2
  options=(--quick --lock-tables)
else
  echo "Unable to determine backup table engines." >&2
  exit 1
fi

# Finish the dump before publishing it so failed dumps never appear as backups.
archive=$(mktemp)
trap 'rm -f -- "$archive"' EXIT
mysqldump "${connection[@]}" "${options[@]}" -B "${DB_NAME}" | gzip -6 > "$archive"
log "Uploading ${DB_NAME} to $uri"
s3cmd --config .s3cfg put - "$uri" < "$archive" >&2
printf '%s\n' "$uri"
