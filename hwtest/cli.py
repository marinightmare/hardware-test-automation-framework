"""Run hardware validation suites and export reproducible evidence."""

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree as ET

from .reporting import write_reports
from .runner import STATUSES, linux_adapter, load_suite, mock_adapter, run


def junit(path: Path, payload: dict) -> None:
    rows = payload["rows"]
    counts = payload["summary"]
    suite = ET.Element(
        "testsuite",
        name=payload["suite"],
        tests=str(len(rows)),
        failures=str(counts["FAIL"]),
        errors=str(counts["ERROR"]),
        skipped=str(counts["SKIP"] + counts["UNKNOWN"]),
    )
    for row in rows:
        case = ET.SubElement(
            suite,
            "testcase",
            name=row["id"],
            classname=row["metric"],
            time=str(sum(a["duration_ms"] for a in row["attempts"]) / 1000),
        )
        if row["status"] != "PASS":
            tag = {
                "FAIL": "failure",
                "ERROR": "error",
                "SKIP": "skipped",
                "UNKNOWN": "skipped",
            }
            ET.SubElement(
                case, tag[row["status"]], message=row["evidence"], type=row["status"]
            )
        ET.SubElement(case, "system-out").text = json.dumps(row["attempts"])
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run declarative hardware validation cases"
    )
    parser.add_argument("--suite", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mock", type=Path)
    mode.add_argument("--linux", action="store_true")
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument(
        "--retry-from", type=Path, help="Keep FAIL and ERROR case IDs from report.json"
    )
    parser.add_argument("--priority", choices=["P0", "P1", "P2"])
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument(
        "--history", action="store_true", help="Write each run to a unique archive"
    )
    args = parser.parse_args(argv)
    try:
        suite, cases = load_suite(args.suite)
        backend = "mock" if args.mock else "linux-read-only"
        adapter = (
            mock_adapter(json.loads(args.mock.read_text()))
            if args.mock
            else linux_adapter
        )
        requested = set(args.case)
        if requested - {case.id for case in cases}:
            raise ValueError("Unknown case ID")
        if args.retry_from:
            old = json.loads(args.retry_from.read_text())
            if old["suite"] != suite or old["mode"] != backend:
                raise ValueError("Retry report must match the suite and adapter mode")
            failures = {
                row["id"] for row in old["rows"] if row["status"] in {"FAIL", "ERROR"}
            }
            cases = [case for case in cases if case.id in failures]
        cases = [
            case
            for case in cases
            if (not requested or case.id in requested)
            and (not args.priority or case.priority == args.priority)
        ]
        if not cases:
            raise ValueError("No test cases matched")
        started = datetime.now(UTC)
        run_id = started.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:10]
        rows, interrupted = run(cases, adapter)
        status = Counter(row["status"] for row in rows)
        evaluated = status["PASS"] + status["FAIL"]
        rate = (
            f"{100 * status['PASS'] / evaluated:.1f}%" if evaluated else "Unavailable"
        )
        out = args.out / run_id if args.history else args.out
        payload = {
            "suite": suite,
            "run_id": run_id,
            "time_utc": started.isoformat(),
            "mode": backend,
            "duration_s": round((datetime.now(UTC) - started).total_seconds(), 3),
            "note": f"Execution mode: {backend}. Pass rate = PASS / (PASS + FAIL). "
            "ERROR, SKIP and UNKNOWN remain visible. The mock adapter supplies simulated observations.",
            "summary": {
                "total": len(rows),
                **{key: status[key] for key in STATUSES},
                "pass_rate": rate,
            },
            "rows": rows,
            "interrupted": interrupted,
        }
        write_reports(
            out,
            "Hardware Test Automation Framework",
            payload,
            [
                "id",
                "name",
                "metric",
                "operator",
                "expected",
                "actual",
                "status",
                "evidence",
                "attempts",
            ],
            rows,
        )
        junit(out / "junit.xml", payload)
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print(f"Suite failed: {exc}", file=sys.stderr)
        return 2
    print(f"{suite}: {payload['summary']}. Dashboard: {out / 'index.html'}")
    if interrupted:
        return 130
    return int(bool(status["FAIL"] or status["ERROR"]))


if __name__ == "__main__":
    raise SystemExit(main())
