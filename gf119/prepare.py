#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Specialize a private copy of Linux 6.12 Nouveau. Never edit the kernel tree."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from check_module import HEADER_FILES, build_release

HERE = Path(__file__).resolve().parent
BASE = Path("nvkm/engine/device/base.c")


def specialize(path):
    source = path.read_text()
    if sha256(source.encode()).hexdigest() != "266f842ac7633f25e253307a8bef73610a88e2cb64886fe458393c974a2d6a47":
        raise SystemExit("Unexpected NVKM device table; use the documented Linux 6.12.121 source.")
    # Keep the canonical GF119 constructor table and the standard teardown path.
    table = source.index("static const struct nvkm_device_chip\n")
    gf119 = source.index("static const struct nvkm_device_chip\nnvd9_chipset = {")
    end = source.index("\n};\n", gf119) + 4
    common = source.index("\nstruct nvkm_subdev *\nnvkm_device_subdev(", end)
    source = source[:table] + source[gf119:end] + source[common:]
    source = source.replace("\tunsigned chipset;\n", "")
    begin = source.index("\t/* chipset can be overridden")
    end = source.index('\tnvdev_info(device, "NVIDIA %s', begin)
    # Retain Linux's BOOT0 decoding, without the development override.
    path.write_text(source[:begin] + """\
	device->chipset = (boot0 & 0x1ff00000) >> 20;
	if (device->chipset != 0x0d9) {
		nvdev_error(device, "expected GF119 (%08x)\\n", boot0);
		ret = -ENODEV;
		goto done;
	}
	device->chiprev = boot0 & 0xff;
	device->card_type = NV_C0;
	device->chip = &nvd9_chipset;

""" + source[end:])


def prepare(src, dest, headers, expected):
    if not (src / BASE).is_file():
        raise SystemExit("Set NOUVEAU_SRC to drivers/gpu/drm/nouveau (see gf119/README.md).")
    if src == dest or src in dest.parents or dest in src.parents:
        raise SystemExit("Source and generated tree must be separate.")
    if dest != HERE.parent / "target/gf119/module" or dest.is_symlink():
        raise SystemExit("Unexpected build path.")
    build_release(headers, expected)
    dest.parent.mkdir(parents=True, exist_ok=True)
    extra = [HERE / "nv410m_scratch.h", HERE / "nvkm-gf119.mk"]
    patch = HERE / "drm.patch"
    digest = sha256()
    for path in [Path(__file__), *extra, patch, *(headers / name for name in HEADER_FILES),
                 *sorted(src.rglob("*"))]:
        if path.is_file():
            digest.update(str(path).encode() + b"\0" + sha256(path.read_bytes()).digest())
    stamp = dest / ".gf119-source"
    if stamp.is_file() and stamp.read_text() == digest.hexdigest():
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tree = Path(tmp) / "module"
        shutil.copytree(src, tree)
        specialize(tree / BASE)
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", patch], cwd=tree, check=True)
        for path in extra:
            shutil.copyfile(path, tree / path.name)
        (tree / stamp.name).write_text(digest.hexdigest())
        if dest.exists():
            if not stamp.is_file():
                raise SystemExit("Refusing to overwrite an unmanaged build tree.")
            shutil.rmtree(dest)
        tree.rename(dest)


if __name__ == "__main__":
    try:
        src, dest, headers, expected = sys.argv[1:]
        prepare(Path(src).resolve(), Path(dest).absolute(), Path(headers).resolve(), expected)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
