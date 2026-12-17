#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""GeForce 410M / Mesa game profiles. Run as the desktop user."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from preflight import bound_module, display_cards, gpu_binding, is_410m

APP = "org.vinegarhq.Sober"
CONFIG = Path.home() / ".var/app" / APP / "config/sober/config.json"
PROFILE = {"use_opengl": True, "graphics_optimization_mode": "performance", "enable_hidpi": False}


def detect():
    cards = [(dev, driver, pci_id) for dev, vendor, pci_id, driver in display_cards()
             if is_410m(vendor, pci_id)]
    if len(cards) != 1:
        raise SystemExit(f"Ожидалась одна GeForce 410M (10de:1054/1055), найдено: {len(cards)}.")
    dev, driver, pci_id = cards[0]
    print(f"{dev.name} 10de:{pci_id}  PCI: {driver}  модуль: {bound_module(dev)}")
    if driver != "nouveau":
        raise SystemExit("Нужен драйвер Nouveau или сборка nv410m с PCI-драйвером nouveau.")
    if not any(os.access(Path("/dev/dri") / p.name, os.R_OK | os.W_OK)
               for p in (dev / "drm").glob("renderD*")):
        raise SystemExit("Нет доступного DRM render-узла 410M.")
    return "pci-" + dev.name.replace(":", "_").replace(".", "_"), pci_id


def check_renderer(output, pci_id):
    device = re.search(r"Device:\s*([^\n]+)", output)
    if not (device and re.search(rf"\(0x0*{pci_id}\)", device[1], re.I)
            and "Accelerated: yes" in output and "direct rendering: Yes" in output):
        raise SystemExit("GLX не подтвердил аппаратный рендеринг на 410M:\n" + output)
    print("Mesa GLX:", device[1])
    return bool(re.search(r"OpenGL ES profile version string: OpenGL ES [3-9]\.", output))


def parse_config(raw):
    # Sober 1.8 writes a // warning block followed by a JSON object.
    text = raw.decode("utf-8")
    start = text.index("{")
    prefix = text[:start]
    if any(line.strip() and not line.lstrip().startswith("//") for line in prefix.splitlines()):
        raise ValueError("Неизвестный формат заголовка config.json")
    config = json.loads(text[start:])
    if not isinstance(config, dict):
        raise ValueError("В config.json ожидается объект")
    return prefix, config


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def configure(path, restore=False):
    backup = path.with_suffix(".json.pre-410m")
    if not path.is_file() or path.is_symlink() or backup.is_symlink():
        raise SystemExit("Нужен обычный config.json. Сначала открой настройки Sober и закрой приложение.")
    raw = path.read_bytes()
    prefix, current = parse_config(raw)
    if restore:
        original = backup.read_bytes()
        _, before = parse_config(original)
        if current != before | PROFILE:
            raise SystemExit(f"После настройки файл изменился. Для ручного восстановления: {backup}")
        atomic_write(path, original)
        backup.unlink()
        print("Исходный config.json восстановлен.")
    elif current != current | PROFILE:
        if backup.exists():
            raise SystemExit(f"Уже есть резервная копия: {backup}. Проверь её перед повторной настройкой.")
        data = (prefix + json.dumps(current | PROFILE, ensure_ascii=False, indent=4) + "\n").encode()
        with os.fdopen(os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
            f.write(raw)
        atomic_write(path, data)
        print("Sober: OpenGL, performance, HiDPI выключен. Копия:", backup)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "sober", "osu", "restore"))
    args = parser.parse_args()
    if args.action == "restore":
        check_sober_closed()
        configure(CONFIG, restore=True)
        return
    prime, pci_id = detect()
    if int(Path("/proc/sys/kernel/tainted").read_text()) & (1 << 7):
        raise SystemExit("Ядро зарегистрировало oops; проверка остановлена.")
    gpu_binding.check_no_d_state()
    env = dict(os.environ, DRI_PRIME=prime, LC_ALL="C")
    output = subprocess.check_output(["glxinfo", "-B"], env=env, text=True, timeout=10)
    es3 = check_renderer(output, pci_id)
    if args.action == "check":
        print(f"DRI_PRIME={prime}, OpenGL ES 3+: {es3}")
        print("osu-wine:", shutil.which("osu-wine") or "не найден")
        print("Sober config:", CONFIG.is_file())
    elif args.action == "osu":
        os.environ.update(DRI_PRIME=prime, vblank_mode="0", mesa_glthread="false")
        os.execlp("osu-wine", "osu-wine")
    else:
        if not es3 or "sse4_1" not in Path("/proc/cpuinfo").read_text():
            raise SystemExit("Для Sober нужны OpenGL ES 3.0 и SSE4.1.")
        check_sober_closed()
        configure(CONFIG)
        os.execlp("flatpak", "flatpak", "run", f"--env=DRI_PRIME={prime}", APP)


def check_sober_closed():
    running = subprocess.check_output(["flatpak", "ps", "--columns=application"], text=True)
    if APP in running.splitlines():
        raise SystemExit("Сначала закрой Sober.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
