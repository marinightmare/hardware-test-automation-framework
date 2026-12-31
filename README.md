# Hardware Test Automation Framework

A declarative Python runner for platform bring-up and regression evidence. It validates JSON suites, runs hardware assertions through an adapter, preserves every retry and exports a browser dashboard, CSV, JSON and JUnit XML. Part of David Chu's hardware validation portfolio. AI-assisted development.

- [English hiring brief](docs/Hardware_Test_Automation_Framework_Portfolio.pdf)
- [Engineering guide and traceability](docs/engineering.md) · [Test evidence](docs/test-results.md)
- [繁體中文操作與面試指南](README.zh-TW.md) · [LinkedIn copy](docs/linkedin.md)
- [Simulated execution dashboard](reports/demo/index.html) · [JUnit evidence](reports/demo/junit.xml)

## Reproduce the demo

Python 3.11+. Run from the repository root.

```bash
python -m pip install .
hwtest --suite examples/server-suite.json --mock examples/server-fixture.json --out out/demo
```

This suite deliberately produces a thermal FAIL and an UNKNOWN fan check. Exit 1 is expected. Open `out/demo/index.html` to filter evidence. Re-run the failed case with `--retry-from out/demo/report.json`, or select case IDs with repeated `--case TC-014` arguments. Use `--priority P0` to narrow a suite and `--history` to preserve snapshots under unique run IDs.

The live Linux adapter is read-only. To try locally visible inventory:

```bash
hwtest --suite examples/linux-smoke.json --linux --out out/linux
```

Case predicates use an allowlist of typed metrics. The runner enforces live timeouts in a separate process. Retries retain their original records. Interruptions write partial evidence and exit 130. Exit 2 indicates a malformed invocation, suite or report. A completed run with no FAIL or ERROR exits 0. Review UNKNOWN and SKIP before making a qualification decision.

The demo includes 21 case definitions. The mock supplies synthetic BMC, Redfish and drive health values. The live adapter covers supported Linux inventory/sensors and marks those three integrations SKIP. There is no stress testing or device modification.

```bash
python -m pip install '.[dev]'
python -m ruff check .
python -m pytest --cov=hwtest
```
