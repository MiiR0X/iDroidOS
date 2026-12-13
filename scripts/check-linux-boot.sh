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

# Separate cold-boot directories keep repeated observations independent.
seconds=${IDROID_RUN_SECONDS:-1800}
[[ $seconds =~ ^[1-9][0-9]{0,4}$ ]] || { echo 'Invalid IDROID_RUN_SECONDS' >&2; exit 2; }
umask 077
mkdir -p "${IDROID_DIAG_DIR:-build/diagnostics}"
out=$(mktemp -d "${IDROID_DIAG_DIR:-build/diagnostics}/boot.XXXXXXXX")
echo "Diagnostics: $out"
uname -srm > "$out/host.txt"
docker image inspect --format '{{.Id}}' "$image" >> "$out/host.txt"
cid=$(docker create --security-opt seccomp=unconfined --log-driver=json-file \
  -e IDROID_WEB_PORT=0 -e IDROID_BOOT_DIAGNOSTICS=1 "$image" \
  --panel-port 0 --log boot,missing,load /sbin/launchd)
echo "$cid" > "$out/container.id"
reason=collector_error
finish() {
  result=$?
  trap - EXIT INT TERM
  set +e
  printf '%s\n' "$reason" > "$out/stop-reason"
  running=$(docker inspect -f '{{.State.Running}}' "$cid") || exit 1
  if [[ $running == true ]]; then
    docker stop -t 10 "$cid" >/dev/null || exit 1
  fi
  docker inspect -f '{{json .State}}' "$cid" > "$out/state.json" || exit 1
  docker logs --timestamps "$cid" > "$out/stdout.log" 2> "$out/stderr.log" || exit 1
  python3 "$(dirname "$0")/summarize-linux-boot.py" "$out"
  summary_rc=$?
  # Keep the stopped container available for recovery if analysis/capture failed.
  if (( summary_rc != 0 )); then exit "$summary_rc"; fi
  docker rm -v "$cid" >/dev/null || exit 1
  if [[ $reason == container_exit ]]; then
    result=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["ExitCode"])' "$out/state.json") || exit 1
  fi
  exit "$result"
}
trap finish EXIT
trap 'reason=interrupt; exit 130' INT
trap 'reason=terminate; exit 143' TERM
docker start "$cid" >/dev/null
init_pid=$(docker inspect -f '{{.State.Pid}}' "$cid")
host_pidns=$(readlink "/proc/$init_pid/ns/pid" || :)
container_pidns=$(docker exec "$cid" readlink /proc/1/ns/pid || :)
deadline=$((SECONDS + seconds))
while [[ $(docker inspect -f '{{.State.Running}}' "$cid") == true ]]; do
  if (( SECONDS >= deadline )); then reason=time_limit; break; fi
  date -u +%FT%TZ >> "$out/processes.log"
  if rows=$(docker top "$cid" -eo pid,ppid,comm); then
    printf '%s\n' "$rows" >> "$out/processes.log"
    while read -r pid rest; do
      [[ -n $host_pidns && $host_pidns == "$container_pidns" && $pid =~ ^[0-9]+$ && -r /proc/$pid/status ]] || continue
      awk -v p="$pid" '/^NSpid:/ {print p, $0}' "/proc/$pid/status" >> "$out/processes.log" || :
    done <<< "$rows"
  fi
  sleep 5
done
if [[ $reason == collector_error ]]; then
  running=$(docker inspect -f '{{.State.Running}}' "$cid")
  [[ $running == false ]] || exit 1
  reason=container_exit
fi
