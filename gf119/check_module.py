#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline checks for the dedicated DRM build (no module loading)."""
from pathlib import Path
import re
import shutil
import subprocess
import sys

DEVICE_IDS = ("1054", "1055")
HEADER_FILES = ("Makefile", "include/config/kernel.release", "include/config/auto.conf", "Module.symvers")


def modinfo(field, module, *options):
    return subprocess.check_output(
        [shutil.which("modinfo") or "/sbin/modinfo", *options, "-F", field, module],
        text=True, stderr=subprocess.PIPE, timeout=10,
    ).strip()


def kernel_release(vermagic):
    return vermagic.split(maxsplit=1)[0] if vermagic else ""


def build_release(headers, expected=""):
    for name in HEADER_FILES:
        if not (headers / name).is_file():
            raise ValueError(f"{headers}: нет {name}")
    release = (headers / "include/config/kernel.release").read_text().strip()
    if not release.startswith("6.12."):
        raise ValueError(f"Нужны заголовки ядра ветки 6.12; получено: {release or 'пустой kernel.release'}")
    if expected and release != expected:
        raise ValueError(f"Заголовки для {release}, ожидались для {expected}")
    if "CONFIG_DRM_NOUVEAU=m" not in (headers / "include/config/auto.conf").read_text().splitlines():
        raise ValueError("В заголовках требуется CONFIG_DRM_NOUVEAU=m")
    return release


def verify(module, headers):
    release = build_release(headers)
    if modinfo("name", module) != "nv410m" or kernel_release(modinfo("vermagic", module)) != release:
        raise SystemExit("Incorrect module name or kernel release")
    expected = {f"pci:v000010DEd0000{d}sv*sd*bc03sc*i*" for d in DEVICE_IDS}
    aliases = set(modinfo("alias", module).splitlines())
    if aliases != expected:
        raise SystemExit(f"Unexpected aliases: {aliases}")
    symbols = {line.split()[-1] for line in subprocess.check_output(
        ["nm", "--defined-only", module], text=True
    ).splitlines() if line.strip()}
    tables = {name for name in symbols if re.fullmatch(r"nv[0-9a-f]+_chipset", name)}
    if tables != {"nvd9_chipset"}:
        raise SystemExit(f"Unexpected chipset tables: {tables}")
    required = {"gf119_gr_new", "gf119_disp_new", "gf100_fifo_new", "gf100_mmu_new",
                "nouveau_gem_ioctl_pushbuf", "__param_submit_cache"}
    if required - symbols:
        raise SystemExit(f"Missing symbols: {required - symbols}")
    print(f"nv410m.ko: {release}, GF119, PCI {', '.join(DEVICE_IDS)}, DRM/submit_cache OK")


if __name__ == "__main__":
    try:
        verify(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
