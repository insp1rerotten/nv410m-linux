#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Офлайн-предпроверка GeForce 410M: без root, графической сессии и загрузки модулей."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from check_module import DEVICE_IDS, build_release, kernel_release, modinfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gpu_binding

MODULE = ROOT / "target/gf119/nv410m.ko"
SYS = Path("/sys")


def display_cards():
    for dev, vendor, driver in gpu_binding.display_functions():
        try:
            device_id = (dev / "device").read_text().strip().removeprefix("0x")
        except OSError:
            device_id = None
        yield dev, vendor.removeprefix("0x"), device_id, driver


def is_410m(vendor, device_id):
    return vendor == "10de" and device_id in DEVICE_IDS


def bound_module(dev):
    module = dev / "driver/module"
    return module.resolve().name if module.exists() else "—"


def report_machine():
    for field, label in (("sys_vendor", "Производитель"), ("product_name", "Модель")):
        try:
            value = (SYS / "class/dmi/id" / field).read_text(errors="replace").strip()
        except OSError:
            value = ""
        print(f"{label}: {value or 'неизвестно'}")

    try:
        cards = list(display_cards())
    except OSError:
        print("PCI: список устройств в sysfs недоступен.")
        return 0
    print("PCI (графика):")
    for dev, vendor, device_id, driver in cards:
        print(f"  {dev.name} {vendor}:{device_id or '????'}  драйвер: {driver or 'не привязан'}"
              f"  модуль: {bound_module(dev)}")
    vendors = {vendor for _, vendor, _, _ in cards}
    if {"8086", "10de"} <= vendors:
        print("Intel + NVIDIA: возможен Optimus; вывод экрана и работу PRIME эта проверка не определяет.")
    supported = [driver for _, vendor, device_id, driver in cards if is_410m(vendor, device_id)]
    if not supported:
        print("Поддерживаемая 410M (10de:1054/1055) не обнаружена; сверьте конфигурацию ноутбука.")
    elif len(supported) != 1:
        print("Найдено несколько подходящих карт; игровой профиль ожидает одну.")
    elif supported[0] == "nouveau":
        print("С драйвером nouveau в графической сессии выполните: python3 gf119/games.py check")
    else:
        print("Для проверки игр нужна рабочая сессия со штатным nouveau; текущая привязка сохранена.")
    return len(supported)


def secure_boot_status():
    if not (SYS / "firmware/efi").is_dir():
        return "UEFI не виден в sysfs; состояние Secure Boot не подтверждено"
    try:
        state = subprocess.check_output(
            ["mokutil", "--sb-state"], env=dict(os.environ, LC_ALL="C"),
            text=True, stderr=subprocess.PIPE, timeout=5,
        ).splitlines()
    except (OSError, subprocess.SubprocessError):
        state = []
    if "SecureBoot enabled" in state:
        return "включён; ядро может требовать доверенную подпись"
    if "SecureBoot disabled" in state:
        return "выключен по данным mokutil"
    return "неизвестно: mokutil не подтвердил состояние"


def report_module(module, release, machine):
    try:
        magic = modinfo("vermagic", module)
        if not magic:
            raise ValueError("пустой vermagic")
        signer = modinfo("signer", module)
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Метаданные модуля недоступны; проверьте файл и наличие modinfo (kmod).")
        return
    print(f"vermagic: {magic}")
    print(f"Подпись модуля: {signer or 'не обнаружена'}")
    if kernel_release(magic) != release:
        print("Релиз vermagic отличается. Для ядра 6.12 нужна пересборка под точный релиз (см. README).")
        return
    if machine != "x86_64":
        print("Релиз совпадает, но этот проект проверен только на x86_64.")
        return
    try:
        reference = modinfo("vermagic", "nouveau", "-k", release)
    except (OSError, subprocess.SubprocessError):
        reference = ""
    if not reference:
        print("Релиз совпадает; сравнение всех флагов с системным nouveau недоступно.")
    elif magic.split() != reference.split():
        print(f"Флаги vermagic отличаются от системного nouveau: {reference}. Нужна пересборка.")
    else:
        print("vermagic совпадает с системным nouveau. Это не гарантия совпадения ABI или доверия к подписи.")


def report_build(headers, release):
    try:
        build_release(headers, release)
    except (OSError, ValueError) as error:
        print(f"Заголовки: сборка не готова ({error}). Нужны локальные headers для {release}.")
        return False
    print(f"Заголовки: {headers} (релиз совпадает, CONFIG_DRM_NOUVEAU=m)")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", type=Path, default=MODULE, help="путь к проверяемому .ko")
    parser.add_argument("--require-410m", action="store_true", help="требовать одну поддерживаемую 410M")
    parser.add_argument("--require-build", action="store_true", help="требовать x86-64 и headers текущего ядра 6.12")
    args = parser.parse_args()
    host = os.uname()
    cards = report_machine()
    print(f"Запущенное ядро: {host.release} ({host.machine})")
    module = args.module.absolute()
    print(f"Модуль: {module}")
    if module.is_file():
        report_module(module, host.release, host.machine)
    else:
        print("Файла модуля нет; для игровых профилей на Nouveau он не нужен.")
    headers_ready = report_build(Path("/lib/modules") / host.release / "build", host.release)
    print(f"Secure Boot: {secure_boot_status()}.")
    print("При обязательной проверке подписей используйте штатный Nouveau либо модуль с доверенной подписью.")
    if args.require_410m and cards != 1:
        return 1
    if args.require_build and (not headers_ready or host.machine != "x86_64"):
        print("Сборка требует x86-64 и подготовленных заголовков запущенного ядра 6.12.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
