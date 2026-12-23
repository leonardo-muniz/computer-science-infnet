# Automated assessment evidence

Run the collector from the repository root in Ubuntu/WSL2 with Docker available:

```bash
./scripts/collect_docker_evidence.sh
```

The script builds the existing image, runs the standard-library collector in a
container limited to four CPUs and 1 GiB of memory, and saves the output under
`evidence/docker-<UTC timestamp>/`. It samples `docker top` and `docker stats`
while the container is running, then saves the Docker logs and inspect metadata.
The container is removed after its output has been captured.

The default run compares serial and process-pool Monte Carlo with 20 million
samples, four workers, 64 tasks, and chunks of 312,500 samples. These values
leave time to sample processes during the parallel phase. Override them with
environment variables if needed:

```bash
SAMPLES=50000000 WORKERS=4 N_TASKS=100 CHUNK_SIZE=500000 \
  ./scripts/collect_docker_evidence.sh
```

`N_TASKS * CHUNK_SIZE` must cover `SAMPLES`. `OUTPUT_DIR` and `IMAGE` can also
be set to select an output directory or image tag.

## Generated files

- `report.md`: readable summary and interpretation prompts.
- `summary.json`: structured environment and Monte Carlo results.
- `assessment.jsonl`: timestamped observations for Exercises 1–10 and 12.
- `monte_carlo.jsonl`: application start, asynchronous monitor, incremental
  progress, and finish events for Exercise 11.
- `process_samples.jsonl`: PID, PPID, state, RSS, and sampled CPU usage during
  the container's parallel computation.
- `docker-top.log`, `docker-stats.log`: host-side Docker process and resource
  observations.
- `docker-logs.txt`, `docker-inspect.json`, `runtime.txt`: application output,
  container configuration/status, and Docker runtime details.
- `parameters.txt`, `container-exit-code.txt`: execution configuration and
  result status.

## Scope and limitations

The collector runs without host PID, `/sys`, `/proc`, or root-filesystem mounts
and does not request privileged mode. Its process, filesystem, device, package,
and service observations describe the container, not WSL2 or Windows. PID 1
inside this application container is not the host's `systemd`; an unavailable
service manager is recorded as a limitation. The package operation is only
`apt-get -s`, a simulation against the image's package metadata.

The Docker wrapper records Docker's view of the container from the machine
running the Docker daemon. With Docker Desktop, that Linux daemon may run in a
managed VM, so its observations are not equivalent to Windows host process
metrics. The collector safely demonstrates a pipeline and signals only with
child processes it creates; it never changes host services, packages, devices,
or processes.

Therefore, this automation provides reproducible container evidence for the
parallelism/container exercises and explanatory samples for the Linux topics.
It cannot honestly replace host-side evidence requested for the WSL/Linux
system, host devices, host services, or host processes. Collect those remaining
observations separately in WSL and label the environment and any unavailable
features in the final assessment. Review `report.md`, correlate the samples,
and write conclusions based on the captured values before submitting.
