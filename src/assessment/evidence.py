"""Collect reproducible assessment evidence from a Linux container."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO, TypedDict

from .monte_carlo import SimulationResult, run_parallel, run_serial


class ProcessEntry(TypedDict):
    pid: int
    ppid: int
    state: str
    name: str
    cpu_ticks: int
    rss_kib: int
    cmdline: str


def _read_text(path: Path, limit: int = 20_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError as error:
        return f"<unavailable: {error}>"


def _record(handle: TextIO, exercise: str, **data: object) -> None:
    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "exercise": exercise,
        "pid": os.getpid(),
        **data,
    }
    handle.write(json.dumps(record, sort_keys=True) + "\n")
    handle.flush()


def _proc_entries() -> list[ProcessEntry]:
    entries: list[ProcessEntry] = []
    for process_dir in Path("/proc").iterdir():
        if not process_dir.name.isdigit():
            continue
        stat = _read_text(process_dir / "stat", limit=4096)
        if stat.startswith("<unavailable:"):
            continue
        try:
            fields = stat[stat.rfind(")") + 2 :].split()
            status = _read_text(process_dir / "status", limit=20_000)
            rss_line = next(
                (line for line in status.splitlines() if line.startswith("VmRSS:")),
                "",
            )
            entries.append(
                {
                    "pid": int(process_dir.name),
                    "ppid": int(fields[1]),
                    "state": fields[0],
                    "name": stat[stat.find("(") + 1 : stat.rfind(")")],
                    "cpu_ticks": int(fields[11]) + int(fields[12]),
                    "rss_kib": int(rss_line.split()[1]) if rss_line else 0,
                    "cmdline": _read_text(process_dir / "cmdline", limit=4096).replace(
                        "\x00", " "
                    ).strip(),
                }
            )
        except (IndexError, ValueError):
            continue
    return entries


def _process_samples(path: Path, stop: threading.Event) -> None:
    clock_ticks = os.sysconf("SC_CLK_TCK")
    previous: dict[int, ProcessEntry] = {row["pid"]: row for row in _proc_entries()}
    previous_time = time.monotonic()
    while not stop.wait(0.2):
        current_time = time.monotonic()
        current = _proc_entries()
        by_pid = {row["pid"]: row for row in current}
        elapsed = current_time - previous_time
        with path.open("a", encoding="utf-8") as handle:
            for row in current:
                pid = row["pid"]
                before = previous.get(pid)
                if before is None:
                    continue
                cpu_delta = row["cpu_ticks"] - before["cpu_ticks"]
                sample = {
                    "timestamp": datetime.now(UTC).isoformat(),
                    **row,
                    "cpu_percent_one_core": round(cpu_delta / clock_ticks / elapsed * 100, 2),
                }
                handle.write(json.dumps(sample, sort_keys=True) + "\n")
        previous = by_pid
        previous_time = current_time


def _read_os_release() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in _read_text(Path("/etc/os-release")).splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value.strip().strip('"')
    return values


def _filesystem_facts() -> dict[str, object]:
    etc_names = sorted(path.name for path in Path("/etc").iterdir())[:80]
    log_dir = Path("/var/log")
    log_names = sorted(path.name for path in log_dir.iterdir())[:80] if log_dir.exists() else []
    return {
        "cwd": str(Path.cwd()),
        "etc_entries": etc_names,
        "var_log_entries": log_names,
        "os_release": _read_os_release(),
        "note": "Only names and /etc/os-release are collected; other log contents are not copied.",
    }


def _sysfs_facts() -> dict[str, object]:
    classes: dict[str, list[dict[str, str]]] = {}
    for class_name in ("block", "input"):
        class_dir = Path("/sys/class") / class_name
        rows: list[dict[str, str]] = []
        if class_dir.exists():
            for entry in sorted(class_dir.iterdir())[:100]:
                try:
                    target = str(entry.resolve(strict=False))
                except OSError as error:
                    target = f"<unavailable: {error}>"
                rows.append({"name": entry.name, "target": target})
        classes[class_name] = rows
    return {"classes": classes}


def _storage_facts() -> dict[str, object]:
    return {
        "partitions": _read_text(Path("/proc/partitions")),
        "mountinfo": _read_text(Path("/proc/self/mountinfo"), limit=12_000),
        "diskstats": _read_text(Path("/proc/diskstats")),
    }


def _service_facts() -> dict[str, object]:
    pid1_comm = _read_text(Path("/proc/1/comm")).strip()
    pid1_cmdline = _read_text(Path("/proc/1/cmdline")).replace("\x00", " ").strip()
    result: dict[str, object] = {
        "pid1_comm": pid1_comm,
        "pid1_cmdline": pid1_cmdline,
        "systemctl_available": shutil.which("systemctl") is not None,
    }
    if pid1_comm == "systemd" and shutil.which("systemctl"):
        try:
            completed = subprocess.run(
                ["systemctl", "list-units", "--type=service", "--state=running", "--no-pager"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            result["systemctl_exit_code"] = completed.returncode
            result["services"] = completed.stdout[:8000]
            result["systemctl_error"] = completed.stderr[:2000]
        except subprocess.TimeoutExpired:
            result["systemctl_error"] = "systemctl timed out after 5 seconds"
    else:
        result["limitation"] = (
            "A standard application container does not run the host service manager."
        )
    return result


def _cgroup_facts() -> dict[str, str]:
    cgroup_dir = Path("/sys/fs/cgroup")
    return {
        "cpu_max": _read_text(cgroup_dir / "cpu.max").strip(),
        "cpu_stat": _read_text(cgroup_dir / "cpu.stat").strip(),
        "memory_max": _read_text(cgroup_dir / "memory.max").strip(),
        "memory_current": _read_text(cgroup_dir / "memory.current").strip(),
    }


def _package_facts() -> dict[str, object]:
    facts: dict[str, object] = {
        "os_release": _read_os_release(),
        "apt_get_available": shutil.which("apt-get") is not None,
        "dpkg_query_available": shutil.which("dpkg-query") is not None,
    }
    if shutil.which("dpkg-query"):
        try:
            packages = subprocess.run(
                ["dpkg-query", "-W", "-f=${binary:Package} ${Version}\n"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            facts["installed_packages_sample"] = packages.stdout.splitlines()[:40]
            facts["dpkg_query_exit_code"] = packages.returncode
        except subprocess.TimeoutExpired:
            facts["dpkg_query_error"] = "dpkg-query timed out after 5 seconds"
    if shutil.which("apt-get"):
        try:
            simulation = subprocess.run(
                ["apt-get", "-s", "install", "coreutils"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            facts["apt_simulation_exit_code"] = simulation.returncode
            facts["apt_simulation_output"] = (simulation.stdout + simulation.stderr)[:8000]
        except subprocess.TimeoutExpired:
            facts["apt_simulation_error"] = "apt simulation timed out after 10 seconds"
    return facts


def _pipeline_and_signal_facts() -> dict[str, object]:
    producer = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "print('info: ready'); print('warning: sample'); print('error: sample')",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert producer.stdout is not None
    consumer = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys; print(''.join(line for line in sys.stdin if 'error' in line), end='')",
        ],
        stdin=producer.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    producer.stdout.close()
    consumer_output, consumer_error = consumer.communicate(timeout=5)
    producer_code = producer.wait(timeout=5)

    sleeper = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    signal_results: list[dict[str, object]] = []
    try:
        time.sleep(0.1)
        os.kill(sleeper.pid, signal.SIGSTOP)
        time.sleep(0.05)
        stopped_status = _read_text(Path(f"/proc/{sleeper.pid}/status"))
        state_line = next(
            (line for line in stopped_status.splitlines() if line.startswith("State:")),
            "State: unavailable",
        )
        signal_results.append({"signal": "SIGSTOP", "pid": sleeper.pid, "observed": state_line})
        os.kill(sleeper.pid, signal.SIGCONT)
        time.sleep(0.05)
        signal_results.append({"signal": "SIGCONT", "pid": sleeper.pid, "observed": "sent"})
        os.kill(sleeper.pid, signal.SIGTERM)
        return_code = sleeper.wait(timeout=5)
        signal_results.append(
            {"signal": "SIGTERM", "pid": sleeper.pid, "return_code": return_code}
        )
    finally:
        if sleeper.poll() is None:
            sleeper.kill()
            sleeper.wait(timeout=5)

    return {
        "pipeline": {
            "producer_pid": producer.pid,
            "consumer_pid": consumer.pid,
            "producer_exit_code": producer_code,
            "consumer_exit_code": consumer.returncode,
            "filtered_output": consumer_output,
            "consumer_error": consumer_error,
        },
        "signals": signal_results,
        "note": (
            "The pipeline and signals operate only on child processes created by this collector."
        ),
    }


def _container_facts() -> dict[str, object]:
    try:
        disk = shutil.disk_usage("/")
        disk_usage: dict[str, object] = {
            "total_bytes": disk.total,
            "used_bytes": disk.used,
            "free_bytes": disk.free,
        }
    except OSError as error:
        disk_usage = {"error": str(error)}
    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "uname": platform.uname()._asdict(),
        "python": sys.version,
        "cpu_count": os.cpu_count(),
        "load_average": os.getloadavg() if hasattr(os, "getloadavg") else None,
        "uptime": _read_text(Path("/proc/uptime")).strip(),
        "memory": _read_text(Path("/proc/meminfo"), limit=4000),
        "disk_root": disk_usage,
        "cgroup": _cgroup_facts(),
        "processes": _proc_entries(),
        "scope": "These facts describe the collector container's namespaces and limits.",
    }


def _simulation_facts(
    output_dir: Path, samples: int, workers: int, n_tasks: int, chunk_size: int
) -> dict[str, object]:
    serial: SimulationResult = run_serial(samples)
    sampler_stop = threading.Event()
    sampler_path = output_dir / "process_samples.jsonl"
    sampler = threading.Thread(
        target=_process_samples,
        args=(sampler_path, sampler_stop),
        name="process-sampler",
        daemon=True,
    )
    sampler.start()
    try:
        parallel = run_parallel(
            samples,
            workers,
            n_tasks,
            chunk_size,
            output_dir / "monte_carlo.jsonl",
            monitor_tasks=20,
        )
    finally:
        sampler_stop.set()
        sampler.join(timeout=5)
    return {
        "serial": asdict(serial),
        "parallel": asdict(parallel),
        "speedup": serial.elapsed_seconds / parallel.elapsed_seconds,
        "settings": {
            "samples": samples,
            "workers": workers,
            "n_tasks": n_tasks,
            "chunk_size": chunk_size,
            "monitor_tasks": 20,
        },
    }


def _write_report(output_dir: Path, summary: dict[str, object]) -> None:
    container = summary["container"]
    simulation = summary["simulation"]
    assert isinstance(container, dict)
    assert isinstance(simulation, dict)
    cgroup = container["cgroup"]
    assert isinstance(cgroup, dict)
    serial = simulation["serial"]
    parallel = simulation["parallel"]
    assert isinstance(serial, dict) and isinstance(parallel, dict)
    lines = [
        "# Docker Assessment Evidence",
        "",
        f"- Collected: `{summary['collected_at']}`",
        f"- Runtime: `{container['platform']}`",
        f"- Python: `{container['python'].split()[0]}`",
        f"- Logical CPUs visible: `{container['cpu_count']}`; cgroup quota: "
        f"`{cgroup['cpu_max']}`",
        f"- Cgroup memory limit: `{cgroup['memory_max']}` bytes",
        "- Scope: application container only; not the WSL/Windows host.",
        "",
        "## Exercises 1–10",
        "",
        "Structured observations are in `assessment.jsonl`. The collector records container",
        "uptime, memory, filesystem capacity, process metadata, `/etc` and `/var/log` names,",
        "`/sys` block/input classes, mount and partition data, PID 1, and package state. It also",
        "safely demonstrates a pipeline and signals on its own child processes.",
        "",
        "Container limitations: PID 1 and services belong to this container; `/sys`, mounts,",
        "devices, package database, and process list are container-scoped. Host filesystems are",
        "not mounted; the host PID namespace is separate. These are not host/WSL results.",
        "The apt operation is simulated",
        "against the image's package metadata and does not change packages.",
        "",
        "## Exercise 11 — native comparison inside the container",
        "",
        f"- Samples: `{serial['samples']}`",
        f"- Serial: `{serial['elapsed_seconds']:.3f}s`, π̂ = `{serial['estimate']}`",
        f"- Parallel: `{parallel['elapsed_seconds']:.3f}s`, π̂ = `{parallel['estimate']}`",
        f"- Workers/tasks/chunk: "
        f"`{parallel['workers']}/{parallel['n_tasks']}/{parallel['chunk_size']}`",
        f"- Speedup: `{simulation['speedup']:.3f}x`",
        "- `monte_carlo.jsonl` contains timestamped progress and monitor events.",
        "- `process_samples.jsonl` samples PID, PPID, state, RSS, and CPU during the pool run.",
        "",
        "## Exercise 12 — Docker runtime",
        "",
        "See `docker-top.log`, `docker-stats.log`, `docker-inspect.json`, and `docker-logs.txt`",
        "for the outer Docker observations collected by the host wrapper. `docker-top.log` may",
        "contain multiple timestamped process snapshots; correlate them with the progress log.",
        "",
        "## Analysis to complete",
        "",
        "Compare the host/WSL run with this container run using matching sample/worker/task/chunk",
        "settings. Discuss CPU and memory limits, process visibility, bind-mount persistence,",
        "startup and measurement boundaries, and unavailable host-specific exercises. Attribute",
        "differences to Docker only when comparable runs and measurements support the conclusion.",
    ]
    (output_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def collect(
    output_dir: Path, samples: int, workers: int, n_tasks: int, chunk_size: int
) -> dict[str, object]:
    if samples <= 0 or workers <= 0 or n_tasks <= 0 or chunk_size <= 0:
        raise ValueError("samples, workers, n_tasks, and chunk_size must be positive")
    if samples > n_tasks * chunk_size:
        raise ValueError("n_tasks * chunk_size must cover samples")
    output_dir.mkdir(parents=True, exist_ok=True)
    assessment_path = output_dir / "assessment.jsonl"
    with assessment_path.open("w", encoding="utf-8") as handle:
        _record(handle, "1_system_processes", **_container_facts())
        _record(handle, "2_filesystem_logs", **_filesystem_facts())
        _record(handle, "3_pipeline_signals", **_pipeline_and_signal_facts())
        _record(
            handle,
            "4_kernel_scheduling",
            uname=platform.uname()._asdict(),
            nice=os.nice(0),
            process_sample=_proc_entries()[:40],
        )
        _record(handle, "5_sysfs", **_sysfs_facts())
        _record(handle, "6_storage", **_storage_facts())
        _record(handle, "7_services", **_service_facts())
        _record(handle, "8_packages", **_package_facts())
        _record(
            handle,
            "9_container",
            **_container_facts(),
            note="Docker engine/host resource observations are collected by the host wrapper.",
        )
        _record(
            handle,
            "10_signals",
            note="Safe signal demonstration is included in the exercise 3 pipeline record.",
        )
        simulation = _simulation_facts(output_dir, samples, workers, n_tasks, chunk_size)
        _record(handle, "11_monte_carlo", **simulation)
        _record(
            handle,
            "12_docker",
            cgroup=_cgroup_facts(),
            note="Host-side docker top/stats/inspect/logs are collected by the wrapper.",
        )
    summary: dict[str, object] = {
        "collected_at": datetime.now(UTC).isoformat(),
        "container": _container_facts(),
        "simulation": simulation,
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    _write_report(output_dir, summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return summary


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Collect Linux assessment evidence in Docker.")
    result.add_argument("--output-dir", type=Path, default=Path("/evidence"))
    result.add_argument("--samples", type=int, default=20_000_000)
    result.add_argument("--workers", type=int, default=4)
    result.add_argument("--n-tasks", type=int, default=64)
    result.add_argument("--chunk-size", type=int, default=312_500)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    collect(args.output_dir, args.samples, args.workers, args.n_tasks, args.chunk_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
