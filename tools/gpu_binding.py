#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only PCI inventory and health checks derived from nvdriver/tools/gpu_binding.py."""
from pathlib import Path
import subprocess

DEVICES = Path("/sys/bus/pci/devices")


def display_functions():
    for device in sorted(DEVICES.iterdir()):
        try:
            vendor = (device / "vendor").read_text().strip()
            if int((device / "class").read_text(), 16) >> 16 != 3:
                continue
        except OSError:
            continue
        driver = device / "driver"
        yield device, vendor, driver.resolve().name if driver.exists() else None


def blocked_nvidia_task():
    result = subprocess.run(["ps", "-eLo", "stat,comm"], capture_output=True, text=True, timeout=15)
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit status {result.returncode}"
        raise SystemExit(f"failed to inspect process list via ps ({detail}); refusing to touch /dev/nvidia*")
    for line in result.stdout.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].startswith("D") and ("nv_open_q" in parts[1] or "nvidia" in parts[1]):
            return line.strip()
    return None


def check_no_d_state():
    task = blocked_nvidia_task()
    if task:
        raise SystemExit(f"D-state NVIDIA kernel task detected ({task}); refusing to touch /dev/nvidia*")
