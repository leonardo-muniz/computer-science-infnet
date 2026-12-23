# Docker Assessment Evidence

- Collected: `2026-12-23T03:45:40.820894+00:00`
- Runtime: `Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.36`
- Python: `3.14.11`
- Logical CPUs visible: `14`; cgroup quota: `400000 100000`
- Cgroup memory limit: `1073741824` bytes
- Scope: application container only; not the WSL/Windows host.

## Exercises 1–10

Structured observations are in `assessment.jsonl`. The collector records container
uptime, memory, filesystem capacity, process metadata, `/etc` and `/var/log` names,
`/sys` block/input classes, mount and partition data, PID 1, and package state. It also
safely demonstrates a pipeline and signals on its own child processes.

Container limitations: PID 1 and services belong to this container; `/sys`, mounts,
devices, package database, and process list are container-scoped. Host filesystems are
not mounted; the host PID namespace is separate. These are not host/WSL results.
The apt operation is simulated
against the image's package metadata and does not change packages.

## Exercise 11 — native comparison inside the container

- Samples: `20000000`
- Serial: `6.927s`, π̂ = `3.1418472`
- Parallel: `3.814s`, π̂ = `3.1417382`
- Workers/tasks/chunk: `4/64/312500`
- Speedup: `1.816x`
- `monte_carlo.jsonl` contains timestamped progress and monitor events.
- `process_samples.jsonl` samples PID, PPID, state, RSS, and CPU during the pool run.

## Exercise 12 — Docker runtime

See `docker-top.log`, `docker-stats.log`, `docker-inspect.json`, and `docker-logs.txt`
for the outer Docker observations collected by the host wrapper. `docker-top.log` may
contain multiple timestamped process snapshots; correlate them with the progress log.

## Analysis to complete

Compare the host/WSL run with this container run using matching sample/worker/task/chunk
settings. Discuss CPU and memory limits, process visibility, bind-mount persistence,
startup and measurement boundaries, and unavailable host-specific exercises. Attribute
differences to Docker only when comparable runs and measurements support the conclusion.
