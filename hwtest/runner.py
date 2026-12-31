"""Validate declarative suites and retain a complete execution history."""

import json
import math
import operator
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

STATUSES = ("PASS", "FAIL", "SKIP", "ERROR", "UNKNOWN")
OPERATORS = {
    "eq": operator.eq,
    "ge": operator.ge,
    "le": operator.le,
    "contains": operator.contains,
}
NUMERIC_METRICS = {
    "cpu_cores",
    "memory_gib",
    "memory_available_gib",
    "ecc_uncorrected",
    "pcie_count",
    "disk_total_gib",
    "disk_free_gib",
    "network_count",
    "temperature_c",
    "fan_rpm",
    "uptime_s",
    "kernel_errors",
}
TEXT_METRICS = {
    "cpu_model",
    "storage_health",
    "bios_version",
    "firmware_vendor",
    "kernel_release",
    "architecture",
    "redfish_state",
}
BOOL_METRICS = {"network_carrier", "bmc_reachable"}
METRICS = NUMERIC_METRICS | TEXT_METRICS | BOOL_METRICS
LIVE_METRICS = METRICS - {"storage_health", "bmc_reachable", "redfish_state"}


@dataclass(frozen=True)
class Case:
    id: str
    name: str
    metric: str
    op: str
    expected: str | int | float | bool
    timeout_s: float = 3.0
    retries: int = 0
    priority: str = "P1"
    description: str = ""
    prerequisites: tuple[str, ...] = ()


def kind(metric: str, value: object) -> bool:
    if metric in NUMERIC_METRICS:
        return type(value) in {int, float} and math.isfinite(value)
    if metric in BOOL_METRICS:
        return isinstance(value, bool)
    return isinstance(value, str)


def load_suite(path: Path) -> tuple[str, list[Case]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, dict)
        or not isinstance(raw.get("name"), str)
        or not raw["name"].strip()
    ):
        raise ValueError("Suite requires a name and cases array")
    if not isinstance(raw.get("cases"), list) or not 1 <= len(raw["cases"]) <= 500:
        raise ValueError("Suite requires 1–500 cases")
    cases = []
    ids = set()
    for item in raw["cases"]:
        if not isinstance(item, dict):
            raise ValueError("Each test case must be an object")
        case = Case(**item)
        if (
            not isinstance(case.id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", case.id)
            or case.id in ids
        ):
            raise ValueError(f"Invalid or duplicate case ID: {case.id}")
        if (
            not isinstance(case.name, str)
            or not case.name.strip()
            or not isinstance(case.description, str)
            or case.priority not in {"P0", "P1", "P2"}
        ):
            raise ValueError(f"Invalid case metadata for {case.id}")
        if (
            case.metric not in METRICS
            or case.op not in OPERATORS
            or not kind(case.metric, case.expected)
            or case.op in {"ge", "le"}
            and case.metric not in NUMERIC_METRICS
            or case.op == "contains"
            and case.metric not in TEXT_METRICS
        ):
            raise ValueError(f"Invalid predicate for {case.id}")
        if (
            type(case.timeout_s) not in {int, float}
            or not 0.1 <= case.timeout_s <= 30
            or type(case.retries) is not int
            or not 0 <= case.retries <= 3
        ):
            raise ValueError(f"Invalid retry/timeout for {case.id}")
        if not isinstance(case.prerequisites, (list, tuple)) or any(
            not isinstance(metric, str) or metric not in METRICS
            for metric in case.prerequisites
        ):
            raise ValueError(f"Invalid prerequisites for {case.id}")
        ids.add(case.id)
        cases.append(case)
    return raw["name"], cases


def mock_adapter(data: dict) -> Callable:
    if not isinstance(data, dict):
        raise ValueError("Fixture must map metrics to values")
    for metric, value in data.items():
        if metric not in METRICS or (value is not None and not kind(metric, value)):
            raise ValueError(f"Invalid mock value for {metric}")
    return lambda metric, timeout: data.get(metric)


def linux_adapter(metric: str, timeout: float) -> object:
    """Isolate each read-only probe and enforce a per-attempt timeout."""
    if metric not in LIVE_METRICS:
        raise NotImplementedError("Metric is mock-only")
    result = subprocess.run(
        [sys.executable, "-m", "hwtest.probe", metric],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
    )
    return json.loads(result.stdout)


def _run_case(case: Case, get: Callable) -> dict:
    attempts = []
    actual = None
    for _ in range(case.retries + 1):
        start = time.monotonic()
        try:
            actual = None
            for metric in case.prerequisites:
                if (
                    get(metric, max(0.001, case.timeout_s - (time.monotonic() - start)))
                    is None
                ):
                    raise NotImplementedError(
                        f"Prerequisite evidence unavailable: {metric}"
                    )
                if time.monotonic() - start >= case.timeout_s:
                    raise subprocess.TimeoutExpired("probe", case.timeout_s)
            actual = get(
                case.metric, max(0.001, case.timeout_s - (time.monotonic() - start))
            )
            if actual is None:
                status, evidence = "UNKNOWN", "Adapter returned no observation"
            elif not kind(case.metric, actual):
                status, evidence = "ERROR", "Adapter returned an incompatible type"
                actual = None
            else:
                fn = OPERATORS[case.op]
                matches = fn(actual, case.expected)
                status, evidence = (
                    ("PASS" if matches else "FAIL"),
                    "Predicate evaluated",
                )
        except NotImplementedError as exc:
            status, evidence = "SKIP", str(exc)
        except subprocess.TimeoutExpired:
            status, evidence = "ERROR", "Probe timed out"
        except (OSError, ValueError, subprocess.CalledProcessError):
            status, evidence = "ERROR", "Probe execution failed"
        attempts.append(
            {
                "attempt": len(attempts) + 1,
                "status": status,
                "actual": actual,
                "evidence": evidence,
                "duration_ms": round((time.monotonic() - start) * 1000, 2),
            }
        )
        if status not in {"FAIL", "ERROR"}:
            break
    return {
        "id": case.id,
        "name": case.name,
        "metric": case.metric,
        "priority": case.priority,
        "description": case.description,
        "operator": case.op,
        "expected": case.expected,
        "actual": actual,
        "status": status,
        "evidence": evidence,
        "attempts": attempts,
    }


def run(cases: list[Case], get: Callable) -> tuple[list[dict], bool]:
    """Run selected cases and retain completed evidence after a keyboard interrupt."""
    rows = []
    try:
        for case in cases:
            rows.append(_run_case(case, get))
    except KeyboardInterrupt:
        for index, case in enumerate(cases[len(rows) :]):
            rows.append(
                {
                    "id": case.id,
                    "name": case.name,
                    "metric": case.metric,
                    "priority": case.priority,
                    "description": case.description,
                    "operator": case.op,
                    "expected": case.expected,
                    "actual": None,
                    "status": "SKIP",
                    "attempts": [],
                    "evidence": "Interrupted during case"
                    if index == 0
                    else "Run interrupted before case",
                }
            )
        return rows, True
    return rows, False
