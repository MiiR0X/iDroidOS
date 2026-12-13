#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

# Run on the Docker host. An optional image argument selects a local build.
image=${1:-idroid-checkpoint}
[[ $(uname -sm) == 'Linux aarch64' ]] || { echo 'Native ARM64 Linux required' >&2; exit 1; }
case $(docker info --format '{{.Architecture}}') in
  arm64|aarch64) ;;
  *) echo 'ARM64 Docker daemon required' >&2; exit 1 ;;
esac
[[ $(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image") == linux/arm64 ]]

# The image declares /data as an anonymous volume. Each test gets a fresh boot.
cid=$(docker create --security-opt seccomp=unconfined -e IDROID_WEB_PORT=0 \
  "$image" --panel-port 0 --log trap --only launchd /sbin/launchd)
trap 'docker rm -fv "$cid" >/dev/null' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
uname -srm
docker image inspect --format 'image={{.Id}}' "$image"
docker start "$cid" >/dev/null

# proc.cpp emits this in the parent after the guest spawn has a Linux PID.
# Stream this container's logs, including early output preceding attachment.
if ! evidence=$(grep -m1 -E '^  posix_spawn /[^ ]+ -> pid [1-9][0-9]* \(host [1-9][0-9]*, task [0-9]+\)$' \
  < <(timeout 45m docker logs --follow "$cid" 2>&1)); then
  docker logs --tail 20 "$cid" >&2
  echo 'No launchd child observed before exit or timeout' >&2
  exit 1
fi
printf 'launchd child observed: %s\n' "$evidence"
