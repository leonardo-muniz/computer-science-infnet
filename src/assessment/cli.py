"""Command-line entry point."""

from __future__ import annotations

import argparse
import platform
import sys
from pathlib import Path

from . import __version__
from .monte_carlo import compare, format_result, run_parallel, run_serial


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Linux parallelism assessment runner")
    result.add_argument("--mode", choices=("serial", "parallel", "compare"), default="compare")
    result.add_argument("--samples", type=int, default=2_000_000)
    result.add_argument("--workers", type=int, default=4)
    result.add_argument("--n-tasks", type=int, default=16)
    result.add_argument("--chunk-size", type=int, default=125_000)
    result.add_argument("--monitor-tasks", type=int, default=20)
    result.add_argument("--log-file", type=Path, default=Path("logs/monte_carlo.jsonl"))
    result.add_argument(
        "--version", action="version",
        version=f"assessment {__version__} / Python {platform.python_version()}"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.mode == "serial":
        print(format_result(run_serial(args.samples)))
    elif args.mode == "parallel":
        result = run_parallel(
            args.samples, args.workers, args.n_tasks, args.chunk_size,
            args.log_file, monitor_tasks=args.monitor_tasks
        )
        print(format_result(result))
    else:
        serial, parallel = compare(
            samples=args.samples, workers=args.workers, n_tasks=args.n_tasks,
            chunk_size=args.chunk_size, log_file=args.log_file
        )
        print(format_result(serial))
        print(format_result(parallel))
        print(f"speedup={serial.elapsed_seconds / parallel.elapsed_seconds:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
