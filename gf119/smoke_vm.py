#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline module load/unload smoke test under QEMU TCG, no host devices."""
import lzma
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from check_module import kernel_release, modinfo

MODULE = Path(__file__).resolve().parents[1] / "target/gf119/nv410m.ko"


def initramfs(root):
    release = kernel_release(modinfo("vermagic", MODULE))
    deps = subprocess.check_output(["modprobe", "-S", release, "--show-depends", "nouveau"], text=True)
    shutil.copyfile(shutil.which("busybox"), root / "busybox")
    (root / "busybox").chmod(0o755)
    (root / "sys").mkdir()
    (root / "dev").mkdir()
    script = ["#!/busybox sh", "set -e", "/busybox mount -t sysfs sysfs /sys",
              "/busybox mount -t devtmpfs devtmpfs /dev"]
    for line in deps.splitlines():
        if not line.startswith("insmod "):
            continue
        path = Path(line.split()[1])
        name = path.name.removesuffix(".xz")
        if name == "nouveau.ko":
            continue
        if not name.endswith(".ko"):
            raise SystemExit(f"Unsupported module compression: {name}")
        data = path.read_bytes()
        (root / name).write_bytes(lzma.decompress(data) if path.suffix == ".xz" else data)
        script.append(f"/busybox insmod /{name}")
    shutil.copyfile(MODULE, root / MODULE.name)
    for arg, value in [("", "Y"), ("submit_cache=0", "N")]:
        script.extend([f"/busybox insmod /nv410m.ko {arg}",
                       "test -d /sys/bus/pci/drivers/nouveau",
                       f"/busybox grep -qx {value} /sys/module/nv410m/parameters/submit_cache",
                       "/busybox rmmod nv410m",
                       "test ! -d /sys/bus/pci/drivers/nouveau"])
    script.extend(["echo NV410M-VM-PASS", "exec /busybox tail -f /dev/null"])
    (root / "init").write_text("\n".join(script) + "\n")
    (root / "init").chmod(0o755)
    files = "\n".join(p.name for p in root.iterdir()) + "\n"
    archive = root / "initrd"
    with archive.open("wb") as out:
        subprocess.run(["cpio", "--quiet", "-o", "-H", "newc"], input=files.encode(),
                       cwd=root, stdout=out, check=True)
    return [f"/boot/vmlinuz-{release}", "-initrd", str(archive)]


def smoke(root):
    command = ["timeout", "60", "qemu-system-x86_64", "-accel", "tcg", "-m", "512",
               "-nodefaults", "-nic", "none", "-display", "none", "-serial", "stdio",
               "-no-reboot", "-kernel", *initramfs(root), "-append",
               "console=ttyS0 quiet oops=panic panic=1", *sys.argv[1:]]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True, errors="replace") as vm:
        try:
            for line in vm.stdout:
                print(line, end="")
                if line.strip() == "NV410M-VM-PASS":
                    return
                if "Kernel panic" in line or "WARNING: CPU:" in line:
                    break
        finally:
            vm.terminate()
    raise SystemExit("VM test failed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        smoke(Path(tmp))
