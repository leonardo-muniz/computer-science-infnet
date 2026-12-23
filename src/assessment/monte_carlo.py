"""Serial and process-based Monte Carlo approximation of pi."""

from __future__ import annotations

import asyncio
import json
import multiprocessing as mp
import os
import random
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

_LOG_LOCK = threading.Lock()


@dataclass(frozen=True, slots=True)
class SimulationResult:
    mode: str
    samples: int
    hits: int
    estimate: float
    elapsed_seconds: float
    workers: int
    n_tasks: int
    chunk_size: int
    monitor_tasks: int


def _count_hits(args: tuple[int, int, int]) -> tuple[int, int]:
    samples, seed, _task_id = args
    rng = random.Random(seed)
    hits = 0
    for _ in range(samples):
        x = rng.uniform(-1.0, 1.0)
        y = rng.uniform(-1.0, 1.0)
        hits += x * x + y * y <= 1.0
    return samples, hits


def _write_log(path: Path, event: str, **fields: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOG_LOCK:
        record = {"timestamp": time.time(), "pid": os.getpid(), "event": event, **fields}
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")


async def _monitor_task(task_id: int, log_file: Path) -> int:
    await asyncio.sleep(0.01 + task_id * 0.001)
    _write_log(log_file, "async_monitor", task_id=task_id)
    return task_id


async def _run_monitors(count: int, log_file: Path) -> None:
    await asyncio.gather(*(_monitor_task(i, log_file) for i in range(count)))


def _monitor_thread(count: int, log_file: Path) -> None:
    asyncio.run(_run_monitors(count, log_file))


def _validate(
    samples: int, workers: int, n_tasks: int, chunk_size: int, monitor_tasks: int
) -> None:
    values = (("samples", samples), ("workers", workers), ("n_tasks", n_tasks),
              ("chunk_size", chunk_size), ("monitor_tasks", monitor_tasks))
    for name, value in values:
        if value <= 0:
            raise ValueError(f"{name} must be positive")
    if chunk_size * n_tasks < samples:
        raise ValueError("chunk_size * n_tasks must cover samples")


def run_serial(samples: int, *, seed: int = 42) -> SimulationResult:
    if samples <= 0:
        raise ValueError("samples must be positive")
    started = time.perf_counter()
    _, hits = _count_hits((samples, seed, 0))
    return SimulationResult(
        "serial", samples, hits, 4.0 * hits / samples,
        time.perf_counter() - started, 1, 1, samples, 0
    )


def run_parallel(
    samples: int,
    workers: int,
    n_tasks: int,
    chunk_size: int,
    log_file: Path,
    *,
    seed: int = 42,
    monitor_tasks: int = 20,
) -> SimulationResult:
    _validate(samples, workers, n_tasks, chunk_size, monitor_tasks)
    started = time.perf_counter()
    tasks: list[tuple[int, int, int]] = []
    remaining = samples
    for task_id in range(n_tasks):
        amount = min(chunk_size, remaining)
        if amount <= 0:
            break
        tasks.append((amount, seed + task_id, task_id))
        remaining -= amount
    _write_log(
        log_file, "simulation_started", samples=samples, workers=workers,
        n_tasks=len(tasks), chunk_size=chunk_size
    )
    monitor = threading.Thread(target=_monitor_thread, args=(monitor_tasks, log_file), daemon=True)
    monitor.start()
    completed_samples = 0
    hits = 0
    context = mp.get_context("spawn")
    with context.Pool(processes=workers) as pool:
        for chunk_samples, chunk_hits in pool.imap_unordered(_count_hits, tasks):
            completed_samples += chunk_samples
            hits += chunk_hits
            _write_log(
                log_file,
                "progress",
                completed_samples=completed_samples,
                total_samples=samples,
                hits=hits,
            )
    monitor.join()
    elapsed = time.perf_counter() - started
    estimate = 4.0 * hits / samples
    _write_log(log_file, "simulation_finished", elapsed_seconds=elapsed, estimate=estimate)
    return SimulationResult(
        "parallel", samples, hits, estimate, elapsed, workers, len(tasks), chunk_size, monitor_tasks
    )


def compare(
    *, samples: int, workers: int, n_tasks: int, chunk_size: int, log_file: Path
) -> tuple[SimulationResult, SimulationResult]:
    return run_serial(samples), run_parallel(samples, workers, n_tasks, chunk_size, log_file)


def format_result(result: SimulationResult) -> str:
    return json.dumps(asdict(result), sort_keys=True)
