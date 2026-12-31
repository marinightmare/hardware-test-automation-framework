"""Read local Linux observations for the framework's live adapter."""

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from .runner import LIVE_METRICS


def read(path: str | Path) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip() or None
    except OSError:
        return None


def cpu_model() -> str | None:
    for line in (read("/proc/cpuinfo") or "").splitlines():
        if line.startswith(("model name", "Hardware")) and ":" in line:
            return line.split(":", 1)[1].strip()
    return None


def memory(key: str) -> float | None:
    for line in (read("/proc/meminfo") or "").splitlines():
        if line.startswith(key + ":"):
            return round(int(line.split()[1]) / (1024**2), 3)
    return None


def sensors(pattern: str, reduce) -> float | None:
    readings = [
        float(value)
        for path in Path("/sys/class/hwmon").glob(pattern)
        if (value := read(path))
    ]
    return reduce(readings) if readings else None


def system_errors() -> int | None:
    if not shutil.which("journalctl"):
        return None
    result = subprocess.run(
        [
            "journalctl",
            "--dmesg",
            "--boot=0",
            "--priority=err",
            "--lines=100",
            "--no-pager",
            "--output=cat",
        ],
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
        timeout=2,
    )
    output = result.stdout.strip()
    return (
        len(output.splitlines())
        if result.returncode == 0 and output not in {"", "-- No entries --"}
        else None
    )


def sample(metric: str) -> object:
    if platform.system() != "Linux" or metric not in LIVE_METRICS:
        return None
    base = Path("/sys/class/net")
    probes = {
        "cpu_model": cpu_model,
        "cpu_cores": os.cpu_count,
        "memory_gib": lambda: memory("MemTotal"),
        "memory_available_gib": lambda: memory("MemAvailable"),
        "ecc_uncorrected": lambda: _ecc_count(),
        "pcie_count": lambda: len(list(Path("/sys/bus/pci/devices").iterdir())),
        "disk_total_gib": lambda: round(shutil.disk_usage("/").total / 1024**3, 3),
        "disk_free_gib": lambda: round(shutil.disk_usage("/").free / 1024**3, 3),
        "network_count": lambda: len(
            [entry for entry in base.iterdir() if entry.name != "lo"]
        ),
        "network_carrier": lambda: _carrier(base),
        "bios_version": lambda: read("/sys/class/dmi/id/bios_version"),
        "firmware_vendor": lambda: read("/sys/class/dmi/id/bios_vendor"),
        "temperature_c": lambda: _temperature(),
        "fan_rpm": lambda: sensors("hwmon*/fan*_input", min),
        "uptime_s": lambda: float((read("/proc/uptime") or "").split()[0]),
        "kernel_release": platform.release,
        "kernel_errors": system_errors,
        "architecture": platform.machine,
    }
    try:
        return probes[metric]()
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def _temperature() -> float | None:
    values = [
        float(value) / 1000
        for path in Path("/sys/class/hwmon").glob("hwmon*/temp*_input")
        if read(path.parent / "name")
        in {"coretemp", "k10temp", "zenpower", "cpu_thermal"}
        and (value := read(path))
    ]
    return max(values) if values else None


def _ecc_count() -> int | None:
    counts = [
        int(value)
        for path in Path("/sys/devices/system/edac/mc").glob("mc[0-9]*/ue_count")
        if (value := read(path)) is not None
    ]
    return sum(counts) if counts else None


def _carrier(base: Path) -> bool | None:
    states = [
        read(interface / "carrier")
        for interface in base.iterdir()
        if interface.name != "lo"
    ]
    return "1" in states if any(state in {"0", "1"} for state in states) else None


if __name__ == "__main__":
    print(json.dumps(sample(sys.argv[1]), allow_nan=False))
