import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from assessment.evidence import _pipeline_and_signal_facts, _proc_entries
from assessment.monte_carlo import run_parallel, run_serial


def test_module_entrypoint_runs() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "assessment", "--mode", "serial", "--samples", "100"],
        capture_output=True,
        check=True,
        text=True,
    )
    assert '"mode": "serial"' in result.stdout


def test_evidence_collector_observes_processes_and_safe_signals() -> None:
    processes = _proc_entries()
    assert any(process["pid"] == os.getpid() for process in processes)

    evidence = _pipeline_and_signal_facts()
    pipeline = evidence["pipeline"]
    assert isinstance(pipeline, dict)
    assert pipeline["filtered_output"] == "error: sample\n"
    signals = evidence["signals"]
    assert isinstance(signals, list)
    assert "T" in signals[0]["observed"]
    assert [item["signal"] for item in signals] == ["SIGSTOP", "SIGCONT", "SIGTERM"]


def test_serial_is_deterministic() -> None:
    first = run_serial(10_000)
    second = run_serial(10_000)
    assert first.hits == second.hits
    assert first.estimate == second.estimate


def test_parallel_writes_log_and_counts_samples(tmp_path: Path) -> None:
    log = tmp_path / "run.jsonl"
    result = run_parallel(2_000, 2, 4, 500, log, monitor_tasks=20)
    assert result.samples == 2_000
    assert 0.0 < result.estimate < 4.0
    assert log.exists()
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    progress = [record for record in records if record["event"] == "progress"]
    assert len(progress) == 4
    assert progress[-1]["completed_samples"] == 2_000
    assert any(record["event"] == "simulation_finished" for record in records)


def test_invalid_configuration() -> None:
    with pytest.raises(ValueError):
        run_serial(0)
    with pytest.raises(ValueError):
        run_parallel(100, 0, 1, 100, Path("unused.jsonl"))

