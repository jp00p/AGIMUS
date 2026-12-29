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

# Consume the complete listing to avoid SIGPIPE under pipefail.
latest_directory=$(s3cmd --config .s3cfg ls "s3://${S3_BUCKET_NAME}/" |
  awk '$1 == "DIR" && $2 ~ /\/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]\/$/ && $2 > newest {newest=$2}
       END {if (!newest) exit 1; print newest}')
s3cmd --config .s3cfg ls "$latest_directory" |
  awk '$3 > 0 && $4 ~ /^s3:.*\.sql\.gz$/ {
    stamp=$1 " " $2
    if (stamp > latest || (stamp == latest && $4 > file)) {
      latest=stamp
      file=$4
    }
  }
  END {if (!file) exit 1; print file}'
