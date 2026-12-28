"""Build the pinned seL4 AArch64 kernel for the Moto Z2 Play (albus, MSM8953-Pro).

    python3 targets/moto-z2-play/build.py [--out DIR] [--target {qemu,albus}]

`--target qemu` (default) is the QEMU bring-up kernel: `qemu-system-aarch64 -M
virt`'s GICv2 and its 62.5 MHz TCG counter, one core. `--target albus` builds
the handset kernel: the factory-derived device tree (board.dts +
albus-memory.dts, inputs of a later task) at the MSM8953's 19.2 MHz. Returns
the kernel CMake build directory (kernel.elf and the generated libsel4
headers); targets/qemu64/build.py's build_kernel() loads this module through
the board JSON and calls build(out). Unlike kernel/sel4/aarch64, the albus
platform has no delta manifest and no build CAS yet: nothing here is
delta-reviewed, so the pinned upstream tree is trusted after linux-svc.patch
plus aarch64-8bit-asid.patch.

Default output: build/sel4/albus-qemu-kernel (kernel/kernel.elf).
"""
import argparse
import fcntl
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
import violet_toolchain as tc

PATCHES = [REPO / "kernel/sel4/aarch64/linux-svc.patch",
           REPO / "kernel/sel4/aarch64/aarch64-8bit-asid.patch"]
# Each variant's board device trees, matching config.cmake's KernelDTSList:
# copied into src/plat/albus/ only when the built variant needs them.
PLAT_FILES = {
    "qemu": ("albus-qemu.dts",),
    "albus": ("board.dts", "albus-memory.dts"),
}


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def kernel_source(parent, out):
    """The pinned upstream tree with linux-svc.patch, cached under `out`.

    Keyed by the archive pin and the ordered patch contents, so a changed
    patch re-extracts instead of re-patching a stale tree; published only when
    fully patched, so an interrupted build can retry. Patching itself is
    idempotent (git apply --reverse --check first), as kernel/sel4/aarch64
    does.
    """
    key = hashlib.sha256(parent.KERNEL[2].encode("ascii"))
    for patch in PATCHES:
        key.update(hashlib.sha256(patch.read_bytes()).digest())
    want = key.hexdigest()
    src = out / "upstream"
    stamp = out / "source.sha256"
    with (out / "source.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not src.is_dir() or not stamp.is_file() or stamp.read_text().strip() != want:
            with tempfile.TemporaryDirectory(dir=out) as staging:
                fresh = Path(staging) / "upstream"
                parent.source(parent.KERNEL, fresh)
                git_env = {**os.environ, "GIT_CEILING_DIRECTORIES": staging}
                for patch in PATCHES:
                    if subprocess.run(["git", "apply", "--reverse", "--check", str(patch)], cwd=fresh,
                                      stderr=subprocess.DEVNULL, env=git_env).returncode:
                        subprocess.run(["git", "apply", str(patch)], cwd=fresh, env=git_env, check=True)
                shutil.rmtree(src, ignore_errors=True)
                fresh.rename(src)
            stamp.write_text(want + "\n")
    return src


def build(out, target="qemu"):
    """Build seL4 AArch64 for albus; returns the kernel CMake build directory."""
    if target not in PLAT_FILES:
        sys.exit(f"targets/moto-z2-play: unknown target {target!r} (qemu or albus)")
    parent = module("violet_kernel_build", REPO / "kernel/sel4/build.py")
    clang_bin = tc.find_llvm_bin("clang", repo=REPO)
    if clang_bin is None:
        sys.exit("Install the hermetic toolchain or set ANDROID_NDK_HOME to the Android NDK directory.")
    py = parent._kernel_python()
    env = os.environ.copy()
    cmake_bin = tc.find_cmake(repo=REPO, env=env)
    ninja_bin = tc.find_ninja(repo=REPO, env=env)
    tool_dirs = [str(p.parent) for p in (py, clang_bin, cmake_bin, ninja_bin) if p is not None]
    env.update(
        PATH=os.pathsep.join([*dict.fromkeys(tool_dirs), env.get("PATH", "")]),
        CMAKE_POLICY_VERSION_MINIMUM="3.5",
    )
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    src = kernel_source(parent, out)

    plat = src / "src/plat/albus"
    plat.mkdir(parents=True, exist_ok=True)
    parent.update(plat / "config.cmake", (HERE / "config.cmake").read_bytes())
    for name in PLAT_FILES[target]:
        parent.update(plat / name, (HERE / name).read_bytes())
    constants = Path("sel4/plat/api/constants.h")
    headers = src / "libsel4/sel4_plat_include"
    (headers / "albus" / constants).parent.mkdir(parents=True, exist_ok=True)
    parent.update(headers / "albus" / constants, (headers / "imx8mm-evk" / constants).read_bytes())

    kernel = out / "kernel"
    kernel_options = {
        "KernelPlatform": "albus",
        "KernelSel4Arch": "aarch64",
        "KernelIsMCS": "OFF",
        "KernelPrinting": "OFF",
        "KernelDebugBuild": "OFF",
        "KernelVerificationBuild": "OFF",
        "KernelArmExportVCNTUser": "ON",
        "KernelArmExportPTMRUser": "OFF",
        "KernelArmHypervisorSupport": "OFF",
        "KernelRootCNodeSizeBits": "16",
        "VioletHandsetBoard": "ON" if target == "albus" else "OFF",
        # QEMU bring-up runs one TCG core; the handset builds for its eight
        # (the MSM8953-Pro's two 4-core clusters), overridable with VIOLET_CORES.
        "KernelMaxNumNodes": "1" if target == "qemu" else (os.environ.get("VIOLET_CORES") or "8"),
    }
    subprocess.run(
        [
            str(cmake_bin or "cmake"), "-GNinja", "-S", src, "-B", kernel,
            "-DCMAKE_TOOLCHAIN_FILE=" + str(src / "llvm.cmake"),
            "-DTRIPLE=aarch64-none-elf",
            "-DPYTHON3=" + str(py),
            *[f"-D{k}={v}" for k, v in kernel_options.items()],
        ],
        env=env,
        check=True,
    )
    generated = [
        "include/sel4/" + f for f in ("shared_types_gen.h", "syscall.h", "invocation.h")
    ] + [
        "include/interfaces/sel4_client.h",
        "arch_include/arm/sel4/arch/invocation.h",
        "sel4_arch_include/aarch64/sel4/sel4_arch/invocation.h",
        "sel4_arch_include/aarch64/sel4/sel4_arch/types_gen.h",
    ]
    subprocess.run(
        [str(ninja_bin or "ninja"), "-C", kernel, "kernel.elf", *["libsel4/" + f for f in generated]],
        env=env,
        check=True,
    )
    return kernel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/sel4/albus-qemu-kernel"),
                        help="the kernel build directory (kernel/kernel.elf lands inside)")
    parser.add_argument("--target", choices=("qemu", "albus"), default="qemu")
    args = parser.parse_args()
    kernel = build(args.out, target=args.target)
    print(f"albus {args.target} kernel: {kernel / 'kernel.elf'}")


if __name__ == "__main__":
    main()
