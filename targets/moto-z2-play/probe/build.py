#!/usr/bin/env python3
"""Build and pack the albus probe v2 AArch64 payload into an Android boot v0 image.

Usage:
    python3 targets/moto-z2-play/probe/build.py \
        --dt ~/moto-z2-play-backup/dt.img \
        [--ramdisk ~/moto-z2-play-backup/twrp-ramdisk.img] \
        [--out build/albus-probe]

Produces <out>/Image, <out>/Image.gz and <out>/probe_v2.img ready for
`fastboot boot`. The DT image (--dt) must be a working QCDT blob: either the
stock dt.img (LZ4-compressed QCDT) or the dt extracted from a known-good
TWRP 3.2.2 image.
"""
import argparse
import gzip
import pathlib
import shutil
import struct
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent

DEFAULT_CMDLINE = (
    "console=ttyHSL0,115200,n8 androidboot.console=ttyHSL0 "
    "androidboot.hardware=qcom user_debug=30 msm_rtb.filter=0x237 "
    "ehci-hcd.park=3 androidboot.bootdevice=7824900.sdhci "
    "lpm_levels.sleep_disabled=1 vmalloc=350M buildvariant=user"
)


def run(cmd):
    print("+", " ".join(str(c) for c in cmd))
    subprocess.check_call(cmd)


def pack_boot_v0(kernel, ramdisk, dt, out_path, cmdline,
                 base=0x80000000, kernel_offset=0x8000,
                 ramdisk_offset=0x01000000, tags_offset=0x100,
                 page_size=2048, os_version=0):
    """Pack an Android boot image header version 0 with an appended DT image."""
    kernel_addr = base + kernel_offset
    ramdisk_addr = base + ramdisk_offset
    tags_addr = base + tags_offset
    second_addr = base + 0x00f00000

    hdr = bytearray(page_size)
    hdr[0:8] = b"ANDROID!"
    struct.pack_into("<I", hdr, 8, len(kernel))
    struct.pack_into("<I", hdr, 12, kernel_addr)
    struct.pack_into("<I", hdr, 16, len(ramdisk))
    struct.pack_into("<I", hdr, 20, ramdisk_addr)
    struct.pack_into("<I", hdr, 24, 0)            # second_size
    struct.pack_into("<I", hdr, 28, second_addr)  # second_addr
    struct.pack_into("<I", hdr, 32, tags_addr)
    struct.pack_into("<I", hdr, 36, page_size)
    struct.pack_into("<I", hdr, 40, 0)            # header_version = 0
    struct.pack_into("<I", hdr, 44, os_version)
    name = b"probe_v2"
    hdr[48:48 + len(name)] = name
    cmd = cmdline.encode()[:511]
    hdr[64:64 + len(cmd)] = cmd
    # id[8] at 576 and extra_cmdline[1024] at 608 stay zero.

    def pad(b):
        return b + bytes((-len(b)) % page_size)

    payload = bytes(hdr) + pad(kernel) + pad(ramdisk) + pad(dt)
    out_path.write_bytes(payload)
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="build/albus-probe")
    ap.add_argument("--dt", required=True, help="QCDT/dt image (stock dt.img or TWRP dt)")
    ap.add_argument("--ramdisk", default=None, help="ramdisk image (e.g. from TWRP); optional")
    ap.add_argument("--cmdline", default=DEFAULT_CMDLINE)
    ap.add_argument("--cc", default="clang")
    ap.add_argument("--objcopy", default="llvm-objcopy")
    ap.add_argument("--target", default="aarch64-none-elf")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    cc = shutil.which(args.cc) or args.cc
    objcopy = shutil.which(args.objcopy) or args.objcopy

    common = [cc, f"--target={args.target}", "-ffreestanding", "-nostdlib",
              "-O2", "-Wall", "-Wextra", "-Wno-unused-parameter"]

    run(common + ["-c", str(HERE / "probe.S"), "-o", str(out / "probe.S.o")])
    run(common + ["-c", str(HERE / "probe.c"), "-o", str(out / "probe.c.o")])
    run([cc, f"--target={args.target}", "-nostdlib", "-T", str(HERE / "link.ld"),
         "-o", str(out / "probe.elf"), str(out / "probe.S.o"), str(out / "probe.c.o")])
    run([objcopy, "-O", "binary", str(out / "probe.elf"), str(out / "Image")])

    image = (out / "Image").read_bytes()
    with open(out / "Image.gz", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, compresslevel=9, mtime=0) as g:
            g.write(image)

    kernel = (out / "Image.gz").read_bytes()
    ramdisk = pathlib.Path(args.ramdisk).read_bytes() if args.ramdisk else b""
    dt = pathlib.Path(args.dt).read_bytes()

    boot_img = pack_boot_v0(kernel, ramdisk, dt, out / "probe_v2.img", args.cmdline)
    print(f"probe v2: wrote {boot_img} ({boot_img.stat().st_size:,} bytes)")
    print("Run with: fastboot boot", boot_img)


if __name__ == "__main__":
    sys.exit(main())
