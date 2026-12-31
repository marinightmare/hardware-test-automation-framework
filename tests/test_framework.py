import json
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from hwtest import probe
from hwtest.cli import main
from hwtest.runner import Case, linux_adapter, load_suite, mock_adapter, run

SUITE = Path("examples/server-suite.json")
FIXTURE = Path("examples/server-fixture.json")
CPU = Case("TC-1", "CPU cores", "cpu_cores", "ge", 16, retries=1)


def test_demo_cli_reports_and_retry(tmp_path):
    args = ["--suite", str(SUITE), "--mock", str(FIXTURE)]
    out = tmp_path / "demo"
    assert main(args + ["--out", str(out)]) == 1
    report = json.loads((out / "report.json").read_text())
    assert report["summary"] == {
        "total": 21,
        "PASS": 19,
        "FAIL": 1,
        "SKIP": 0,
        "ERROR": 0,
        "UNKNOWN": 1,
        "pass_rate": "95.0%",
    }
    assert [a["status"] for a in report["rows"][13]["attempts"]] == ["FAIL", "FAIL"]
    xml = ET.parse(out / "junit.xml")
    assert xml.getroot().get("tests") == "21"
    assert len(xml.findall(".//failure")) == 1
    assert len(xml.findall(".//skipped")) == 1
    rerun = tmp_path / "rerun"
    assert (
        main(args + ["--out", str(rerun), "--retry-from", str(out / "report.json")])
        == 1
    )
    assert json.loads((rerun / "report.json").read_text())["rows"][0]["id"] == "TC-014"


def test_runner_retains_initial_fail():
    values = iter([8, 32])
    rows, interrupted = run([CPU], lambda metric, timeout: next(values))
    assert not interrupted
    assert [item["status"] for item in rows[0]["attempts"]] == ["FAIL", "PASS"]


def test_missing_prerequisite_does_not_execute_case():
    case = Case("TC-2", "Memory", "memory_gib", "ge", 32, prerequisites=("cpu_cores",))
    called = []

    def adapter(metric, timeout):
        called.append(metric)
        return None

    rows, _ = run([case], adapter)
    assert (rows[0]["status"], called) == ("SKIP", ["cpu_cores"])


def test_runner_interrupt_preserves_completed_tests():
    def adapter(metric, timeout):
        if metric == "disk_free_gib":
            raise KeyboardInterrupt
        return 32

    disk = Case("TC-2", "Disk", "disk_free_gib", "ge", 4)
    rows, interrupted = run([CPU, disk], adapter)
    assert interrupted
    assert [r["status"] for r in rows] == ["PASS", "SKIP"]


def test_timeout_and_wrong_type():
    def slow(metric, timeout):
        raise subprocess.TimeoutExpired("test", timeout)

    rows, _ = run([CPU], slow)
    assert len(rows[0]["attempts"]) == 2
    assert rows[0]["status"] == "ERROR"
    assert run([CPU], lambda *args: False)[0][0]["status"] == "ERROR"


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "bad id"},
        {"timeout_s": 0},
        {"expected": "wrong"},
        {"metric": "arbitrary-command"},
        {"prerequisites": [42]},
    ],
)
def test_invalid_case(tmp_path, changes):
    one = {
        "id": "TC-1",
        "name": "Count",
        "metric": "cpu_cores",
        "op": "ge",
        "expected": 1,
    } | changes
    path = tmp_path / "suite.json"
    path.write_text(json.dumps({"name": "test", "cases": [one]}))
    with pytest.raises(ValueError):
        load_suite(path)


def test_mock_validation():
    with pytest.raises(ValueError):
        mock_adapter({"cpu_cores": True})
    with pytest.raises(ValueError):
        mock_adapter({"invalid": 0})
    assert mock_adapter({"cpu_cores": 8})("cpu_cores", 1) == 8


def test_cli_unknown_selection_and_history(tmp_path):
    args = ["--suite", str(SUITE), "--mock", str(FIXTURE), "--out", str(tmp_path)]
    assert main(args + ["--case", "unknown"]) == 2
    assert main(args + ["--case", "TC-002", "--history"]) == 0
    assert len(list(tmp_path.glob("*/report.json"))) == 1


@pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="read-only Linux probe"
)
def test_linux_adapter_and_inventory():
    assert linux_adapter("cpu_cores", 5) >= 1
    assert probe.sample("memory_gib") > 0
    pcie_count = probe.sample("pcie_count")
    assert pcie_count is None or pcie_count >= 0
    assert probe.sample("kernel_release")
    assert probe.sample("disk_total_gib") > 0
    assert probe.sample("uptime_s") > 0
    with pytest.raises(NotImplementedError):
        linux_adapter("redfish_state", 1)
