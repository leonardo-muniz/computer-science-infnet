#!/usr/bin/env bash

set -Eeuo pipefail

repo_root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
run_id="$(date -u +%Y%m%dT%H%M%SZ)"
output_dir="${OUTPUT_DIR:-$repo_root/evidence/docker-$run_id}"
image="${IMAGE:-assessment-parallel:evidence}"
container="assessment-evidence-$run_id"
samples="${SAMPLES:-20000000}"
workers="${WORKERS:-4}"
n_tasks="${N_TASKS:-64}"
chunk_size="${CHUNK_SIZE:-312500}"

mkdir -p "$output_dir"
output_dir="$(cd "$output_dir" && pwd)"
printf 'run_id=%s\nimage=%s\nsamples=%s\nworkers=%s\nn_tasks=%s\nchunk_size=%s\n' \
  "$run_id" "$image" "$samples" "$workers" "$n_tasks" "$chunk_size" \
  > "$output_dir/parameters.txt"
{
  printf 'captured_at=%s\n' "$(date -Is)"
  printf 'host_uname='
  uname -a
  printf 'docker_version='
  docker version --format '{{.Client.Version}}'
  printf 'docker_info='
  docker info --format '{{.OperatingSystem}} / {{.Architecture}}'
} >> "$output_dir/runtime.txt"

docker build --tag "$image" "$repo_root"
docker run --detach \
  --name "$container" \
  --cpus=4 \
  --memory=1g \
  --mount "type=bind,source=$output_dir,destination=/evidence" \
  --user "$(id -u):$(id -g)" \
  --entrypoint python \
  "$image" \
  -m assessment.evidence \
  --output-dir /evidence \
  --samples "$samples" \
  --workers "$workers" \
  --n-tasks "$n_tasks" \
  --chunk-size "$chunk_size" \
  > "$output_dir/container-id.txt"

cleanup() {
  if docker inspect "$container" >/dev/null 2>&1; then
    docker logs "$container" > "$output_dir/docker-logs.txt" 2>&1 || true
    docker inspect "$container" > "$output_dir/docker-inspect.json" 2>&1 || true
    docker rm --force "$container" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

: > "$output_dir/docker-top.log"
: > "$output_dir/docker-stats.log"
sample_index=0
while [[ "$(docker inspect --format '{{.State.Running}}' "$container" 2>/dev/null || true)" == "true" ]]; do
  {
    printf '\n[%s]\n' "$(date -Is)"
    docker top "$container" -eo pid,ppid,stat,pcpu,pmem,comm,args 2>&1 || true
  } >> "$output_dir/docker-top.log"
  if (( sample_index % 4 == 0 )); then
    {
      printf '\n[%s]\n' "$(date -Is)"
      docker stats --no-stream \
        --format 'container={{.Name}} cpu={{.CPUPerc}} memory={{.MemUsage}} pids={{.PIDs}}' \
        "$container" 2>&1 || true
    } >> "$output_dir/docker-stats.log"
  fi
  sample_index=$((sample_index + 1))
  sleep 0.25
done

exit_code="$(docker wait "$container")"
printf '%s\n' "$exit_code" > "$output_dir/container-exit-code.txt"
docker logs "$container" > "$output_dir/docker-logs.txt" 2>&1 || true
docker inspect "$container" > "$output_dir/docker-inspect.json" 2>&1 || true
docker rm "$container" >/dev/null
trap - EXIT

printf 'Evidence directory: %s\nContainer exit code: %s\n' "$output_dir" "$exit_code"
if [[ "$exit_code" != "0" ]]; then
  exit "$exit_code"
fi
