# AT — Linux Systems and Parallelism

[![CI](https://github.com/leonardo-muniz/computer-science-infnet/actions/workflows/ci.yml/badge.svg?branch=dr2-at)](https://github.com/leonardo-muniz/computer-science-infnet/actions/workflows/ci.yml)

## Overview

This repository contains the implementation and technical documentation for the activities proposed in the Linux Systems and Parallelism assessment.

The exercises cover Linux system inspection, process management, files and logs, pipelines, kernel abstractions, devices and `sysfs`, storage, `systemd`, package management, signals, containers, and parallel programming in Python.

The final exercises implement a Monte Carlo approximation of π in serial and parallel versions. The parallel implementation uses process-based parallelism with configurable chunking, continuous JSON logging, asynchronous monitoring tasks, and Docker containerization.

All runtime evidence, process identifiers, timings, CPU usage, memory usage, and numerical results must be generated in the local Ubuntu/WSL2 or Docker environment. No execution results are fabricated in this repository.

## Repository Structure

```text
.
├── README.md
├── Dockerfile
├── pyproject.toml
├── .dockerignore
├── .gitignore
├── .github/
│   └── workflows/
│       └── ci.yml
├── docs/
│   └── evidence-collection.md
├── notebooks/
│   └── assessment_linux_parallelism.ipynb
├── scripts/
│   └── collect_docker_evidence.sh
├── src/
│   └── assessment/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── evidence.py
│       └── monte_carlo.py
├── tests/
│   └── test_monte_carlo.py
└── logs/
    └── .gitkeep
```

The Docker evidence collector writes timestamped reports and raw results under
`evidence/docker-<UTC timestamp>/`.

## Exercises

### Exercise 1

Initial inspection of the Linux system, including date, uptime, memory, disk usage, available processors, and active processes.

### Exercise 2

Advanced navigation and inspection of Linux configuration files and system logs without modifying critical files.

### Exercise 3

Creation, background execution, monitoring, pausing, resuming, and termination of a Linux pipeline based on log filtering.

### Exercise 4

Explanation of the abstraction layers between user applications, the Linux kernel, and hardware, including process priorities and scheduling.

### Exercise 5

Inspection of Linux devices through `sysfs`, including block devices and input devices.

### Exercise 6

Inspection of storage devices, partitions, mounted filesystems, and processes involved in storage operations.

### Exercise 7

Inspection of the boot process and services managed by `systemd`, when available in the Ubuntu/WSL2 environment.

### Exercise 8

Identification of the distribution package manager and simulation of package operations using APT.

### Exercise 9

Explanation and practical inspection of Linux containers, namespaces, cgroups, container processes, and resource usage.

### Exercise 10

Manual process control using Linux signals such as `SIGSTOP`, `SIGCONT`, and `SIGTERM`.

### Exercise 11

Implementation of the Monte Carlo approximation of π in serial and parallel versions.

The parallel version uses `multiprocessing.Pool`, configurable work chunking, continuous JSON Lines logging, and at least 20 asynchronous monitoring tasks implemented with `asyncio`. The command-line execution reports wall-clock time and the estimated value of π for both versions.

### Exercise 12

Containerization of the same Monte Carlo implementation used in Exercise 11.

The Docker execution supports command-line parameters, CPU and memory limits, persistent log storage through a bind mount, and process and resource monitoring with `docker top`, `docker stats`, and `docker logs`.

## Technologies Used

- Python 3.14 target runtime (`>=3.14,<3.16`)
- Ubuntu Linux / WSL2
- Linux command line
- `multiprocessing.Pool`
- `asyncio`
- Docker Engine 29.x
- Jupyter Notebook 7.7+
- Pytest
- Ruff
- Mypy
- GitHub Actions

Python 3.14 is used as the compatibility target for Ubuntu 26.04 LTS and the Docker runtime. Python 3.15.3 is the latest stable Python release consulted on 19/12/2026, but the project does not require features exclusive to that version.

## Running the Code

### Local Ubuntu/WSL2 setup

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev,notebook]'
```

Run the quality checks:

```bash
python -m pytest
python -m ruff check .
python -m mypy src
```

Run the serial and parallel comparison:

```bash
# Run from the repository root so the log is written under ./logs.
python -m assessment \
  --mode compare \
  --samples 2000000 \
  --workers 4 \
  --n-tasks 16 \
  --chunk-size 125000 \
  --log-file logs/local.jsonl
```

For a shorter validation run, use `--samples 100000`. The output values and timings depend on the machine where the command is executed.

### Jupyter Notebook

```bash
jupyter notebook notebooks/assessment_linux_parallelism.ipynb
```

The notebook documents all 12 exercises and reuses the modular Python implementation for the computational exercises.

### Docker

Build the image:

```bash
docker build --tag assessment-parallel:local .
```

Run the parallel application and persist the log outside the container:

```bash
mkdir -p logs
docker run --rm --name assessment-parallel \
  --cpus=4 \
  --memory=1g \
  --mount type=bind,src="$(pwd)/logs",dst=/app/logs \
  assessment-parallel:local \
  --mode parallel \
  --samples 2000000 \
  --workers 4 \
  --n-tasks 16 \
  --chunk-size 125000 \
  --log-file /app/logs/docker.jsonl
```

Monitor the running container from another terminal:

```bash
docker stats assessment-parallel
docker top assessment-parallel -eo pid,ppid,stat,pcpu,pmem,comm,args
docker logs -f assessment-parallel
```

### Automated Docker evidence collection

To generate a timestamped report, JSONL observations, Monte Carlo comparison,
and Docker process/resource snapshots:

```bash
./scripts/collect_docker_evidence.sh
```

The output is written to `evidence/docker-<UTC timestamp>/`. See
[docs/evidence-collection.md](./docs/evidence-collection.md) for the generated
files, configuration options, and the important distinction between
container-scoped observations and host/WSL evidence.

## Author

Leonardo Muniz — Software Engineering / Computer Science
