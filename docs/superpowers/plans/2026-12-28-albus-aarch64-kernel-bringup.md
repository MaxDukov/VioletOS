# albus AArch64 kernel + QEMU GICv2 bring-up — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The repository builds a seL4 AArch64 kernel for the new `albus` platform (Moto Z2 Play, MSM8953-Pro) and boots it under QEMU virt with GICv2, passing the qemu64 bring-up checks plus an explicit interrupt-delivery proof.

**Architecture:** A target-local build script (the fogona precedent) adds `src/plat/albus/` to the pinned upstream tree without touching the delta-enforced existing builds. The qemu64 bring-up harness is generalized by two board-JSON facts (`--board`, optional GIC redistributor) and boots an `albus-qemu` board whose kernel.build points at the new script.

**Tech Stack:** Python 3 build scripts driving CMake/Ninja over the pinned seL4; board JSONs + `targets/board/board.py`; Rust (`root.rs`, `--cfg`-gated); QEMU `virt,gic-version=2,accel=tcg`.

**Spec:** `docs/superpowers/specs/2026-12-27-albus-aarch64-kernel-bringup-design.md` (in this worktree, approved). The plan argues from the spec; executors read both.

**Work:** everything happens in the worktree `/Users/maxdukov/git/VioletOS-albus`, branch `albus/z2-kernel-qemu-bringup`. Line numbers cited below come from a late-November tree — match by symbol name, not by line.

## Global Constraints

- Existing builds are frozen: no edits under `kernel/sel4/**` or `platform/**`. After every task that touches the harness, `make qemu64` is green and the sha256 of `build/sel4/qemu64/qemu64.bin` equals the baseline recorded in Task 4 step 1.
- The albus kernel applies **only** `linux-svc.patch` from `kernel/sel4/aarch64/`; none of the ellis patches (`ellis-timer`, `ellis-wifi`, `ellis-park`, `ellis-dynamic-timer`, `aarch64-8bit-asid`).
- Kernel options: `KernelIsMCS=OFF`, `KernelPrinting=OFF`, `KernelDebugBuild=OFF`, `KernelVerificationBuild=OFF`, `KernelArmExportVCNTUser=ON`, `KernelArmExportPTMRUser=OFF`, `KernelArmHypervisorSupport=OFF`, `KernelRootCNodeSizeBits=16`.
- `MAX_IRQ 352` (largest SPI in `albus_6.dts` is 315; 315+32 rounded up to the GIC's 32-line granularity). `NUM_PPI 16` — GICv2 PPIs are IDs 16–31; declaring 32 would swallow SPIs 32–47 including the PL011's INTID 33.
- QEMU runs **TCG only**: the `albus-qemu` board's emulator machine string is exactly `virt,gic-version=2,accel=tcg` (HVF would give a 24 MHz counter the 62.5 MHz headers don't match).
- CI untouched: no changes to `.github/workflows/**`, no `test-*` make targets.
- `targets/board/albus.json`'s RAM is a marked-unverified placeholder: base `0x80000000`, size `0x80000000` (2 GiB first bank of the 4/64 unit).
- Console strings in `root.rs` (`VioletOS qemu64: …`, `qemu64: done`, `qemu64: pid N …`) stay literally unchanged for every board — the byte-identity gate depends on it.

## Review Focus

1. **`NUM_PPI 32` would swallow SPI 33** — a reader would expect the UART interrupt to be claimable; with 32 PPI slots GICv2 classifies INTID 33 as PPI and the proof hangs forever. Pinned by Task 1 step 7 (grep the pinned tree's GICv2 platforms) and Task 5's negative test.
2. **HVF instead of TCG** — a reader would expect the entropy/tick lines to be truthful; under HVF the counter runs at 24 MHz against 62.5 MHz headers. Pinned by the machine string in Task 3's JSON and Task 6's full boot.
3. **An unguarded harness edit changes qemu64** — a reader would expect the default bring-up image to be bit-identical. Pinned by Task 4's baseline sha256 and the re-compare in Tasks 4 and 5.
4. **The placeholder RAM mistaken for a measured fact** — a reader would expect `albus.json` to say which numbers are unverified. Pinned by the `what` field text in Task 3, checked verbatim in that task.
5. **The proof line printed without delivery** — a reader would expect "uart irq delivered: ok" to appear only if a real interrupt arrived. Pinned by Task 5's negative test (`--no-irq-trigger`: the line must never appear within 10 s).

---

### Task 1: The albus platform builds (QEMU variant)

**Files:**
- Create: `targets/moto-z2-play/config.cmake` (replaces the scaffold's draft — it is untracked user work in the primary checkout; write fresh here)
- Create: `targets/moto-z2-play/albus-qemu.dts`
- Create: `targets/moto-z2-play/build.py`

**Interfaces:**
- Consumes: the shared kernel module `kernel/sel4/build.py` (`kernel_source()`, `update()`, upstream archive pinning) — used exactly as `targets/moto-g-play-2024/build.py:142-238` uses it.
- Produces: module contract `build(out, target="qemu") -> Path` (the kernel CMake build directory; `target` optional, default `"qemu"`), and CLI `--out DIR`, `--target {qemu,albus}`. Later tasks rely on: `targets/qemu64/build.py` `build_kernel()` loading this file via `board["kernel"]["build"]` and calling `build(out)`; the CLI `--target albus` in Task 2.

- [ ] **Step 1: Write `targets/moto-z2-play/config.cmake`** — exact content:

```cmake
# VioletOS: Moto Z2 Play (albus, Qualcomm MSM8953-Pro / Snapdragon 626), AArch64 kernel.
# QEMU bring-up variant by default (VioletHandsetBoard=OFF: 62.5 MHz TCG counter, QEMU
# base DTS); the handset variant (ON) builds against the factory-derived device tree at
# 19.2 MHz. No ELLIS_TIMER_GRANT: the EL0 physical timer is not exposed here.
declare_platform(albus KernelPlatformAlbus PLAT_ALBUS KernelArchARM)
if(KernelPlatformAlbus)
    declare_seL4_arch(aarch64)
    set(KernelArmCortexA53 ON)
    set(KernelArchArmV8a ON)
    # seL4 17 has no KernelArmGicV2 option: GICv2 is selected by leaving KernelArmGicV3
    # OFF and compiling src/arch/arm/machine/gic_v2.c (add_sources below).
    config_set(KernelARMPlatform ARM_PLAT albus)
    if(VioletHandsetBoard)
        list(APPEND KernelDTSList "src/plat/albus/board.dts" "src/plat/albus/albus-memory.dts")
        set(violet_timer_hz 19200000)
    else()
        list(APPEND KernelDTSList "src/plat/albus/albus-qemu.dts")
        set(violet_timer_hz 62500000)
    endif()
    declare_default_headers(TIMER_FREQUENCY ${violet_timer_hz} MAX_IRQ 352 NUM_PPI 16
        TIMER drivers/timer/arm_generic.h INTERRUPT_CONTROLLER arch/machine/gic_v2.h)
endif()
add_sources(DEP "KernelPlatformAlbus" CFILES src/arch/arm/machine/gic_v2.c src/arch/arm/machine/l2c_nop.c)
```

- [ ] **Step 2: Write `targets/moto-z2-play/albus-qemu.dts`** — the shape of `platform/sel4/board/qemu.dts` with GICv2 addresses (QEMU virt's fixed layout): `compatible = "linux,dummy-virt"`, `#address-cells = <2>`, `#size-cells = <2>`, one `cpu@0` (cortex-a53), `gic: interrupt-controller@8000000` with `compatible = "arm,cortex-a15-gic"`, `#interrupt-cells = <3>`, `reg = <0 0x08000000 0 0x1000 0 0x08010000 0 0x2000>`, `timer` (`arm,armv8-timer`, PPI interrupts as in `qemu.dts`, `clock-frequency = <62500000>`), `memory` node `reg = <0 0x40000000 0 0x40000000>` (1 GiB, matching the board JSON). No UART node (kernel printing is off), no chosen node.

- [ ] **Step 3: Write `targets/moto-z2-play/build.py`** — structure pinned (bodies follow `targets/moto-g-play-2024/build.py` `build_kernel()`):
  - `HERE`, `REPO` (`HERE.parents[1]`), `sys.path.insert(0, str(REPO / "tools"))`; parent module loaded via `importlib` from `REPO / "kernel/sel4/build.py"` (the fogona pattern, its `kernel_source(parent, out)` and `parent.update()`).
  - `PLAT_FILES`: `board.dts`, `albus-memory.dts`, `albus-qemu.dts` (each copied into `src/plat/albus/` only when the built variant needs it — matching `config.cmake`'s `KernelDTSList`), plus `config.cmake` always, plus `libsel4/sel4_plat_include/albus/sel4/plat/api/constants.h` copied from the `imx8mm-evk` file (both existing builds do this).
  - Patches: exactly `[REPO / "kernel/sel4/aarch64/linux-svc.patch"]`, applied idempotently the way `kernel/sel4/aarch64/build.py:157-162` applies its patches (`git apply --reverse --check` first). Do **not** run `gic-v3-mmio.py`.
  - `kernel_options` dict, passed as `-D` flags: `KernelPlatform=albus`, `KernelSel4Arch=aarch64`, `KernelIsMCS=OFF`, `KernelPrinting=OFF`, `KernelDebugBuild=OFF`, `KernelVerificationBuild=OFF`, `KernelArmExportVCNTUser=ON`, `KernelArmExportPTMRUser=OFF`, `KernelArmHypervisorSupport=OFF`, `KernelRootCNodeSizeBits=16`, `VioletHandsetBoard=ON|OFF` (from `target`), `KernelMaxNumNodes=1` for `qemu`, `os.environ.get("VIOLET_CORES") or 8` for `albus`.
  - `def build(out, target="qemu") -> Path`: validates target, runs the steps above, invokes cmake/ninja exactly like the fogona `build_kernel()` (toolchain discovery via `tools/violet_toolchain.py`), builds `kernel.elf` + the same five generated libsel4 headers fogona lists, returns the kernel build directory. CLI in `main()`: `--out` (default `build/sel4/albus-qemu-kernel`), `--target {qemu,albus}` (default `qemu`).
  - No CAS, no delta manifest (spec: Approaches, option 3).

- [ ] **Step 4: Build the QEMU-variant kernel**

Run: `python3 targets/moto-z2-play/build.py --target qemu --out build/sel4/albus-qemu-kernel`
Expected: exit 0; `build/sel4/albus-qemu-kernel/kernel/kernel.elf` exists.

- [ ] **Step 5: Verify the configuration took**

Run: `grep -E "KernelPlatform=|KernelArmGicV3" build/sel4/albus-qemu-kernel/kernel/CMakeCache.txt` and `grep -c "gic_v2" build/sel4/albus-qemu-kernel/upstream/src/plat/albus/config.cmake`
Expected: `KernelPlatform:STRING=albus`, `KernelArmGicV3:BOOL=OFF` (or absent), `gic_v2` present.

- [ ] **Step 6: Verify the PPI convention in the pinned tree**

Run: `grep -rn "NUM_PPI" build/sel4/albus-qemu-kernel/upstream/src/plat/*/config.cmake | grep -B0 -A0 ""`
Expected: every platform declaring `arch/machine/gic_v2.h` uses `NUM_PPI 16` (or the smallest GICv2 convention the tree shows — if a GICv2 platform in the tree uses a different value, stop and match it, adjusting the proof plan in Task 5 only if SPIs land in the PPI range).

- [ ] **Step 7: Commit**

```bash
git add targets/moto-z2-play/config.cmake targets/moto-z2-play/albus-qemu.dts targets/moto-z2-play/build.py
git commit -m "albus: build the seL4 AArch64 kernel for MSM8953 (QEMU variant)"
```

### Task 2: The handset DTS variant compiles

**Files:**
- Create: `targets/moto-z2-play/board.dts`
- Create: `targets/moto-z2-play/albus-memory.dts`

**Interfaces:**
- Consumes: `config.cmake`'s `VioletHandsetBoard=ON` branch (Task 1) and the CLI `--target albus` (Task 1).
- Produces: nothing downstream in this project; these files are the phone's kernel device facts later phases build on.

- [ ] **Step 1: Enumerate the factory reserved-memory nodes**

Run: `sed -n '/^\treserved-memory {/,/^\t};/p' ~/moto-z2-play-backup/dts/albus_6.dts | grep -E "@|reg ="`
Expected: the full list of carveouts with their `reg` values; `cont_splash_mem` (`0x90001000`, size `0x13ff000`) and `ramoops_mem` (`0xef000000`, size `0x80000`) are among them.

- [ ] **Step 2: Write `targets/moto-z2-play/board.dts`** — the shape of `targets/moto-g-play-2024/board.dts` (chosen/cpus/psci/memory/gic/timer), with albus values: `compatible = "motorola,albus", "qcom,msm8953"`; `chosen { seL4,kernel-devices = &gic, &timer; }` (no console: kernel printing is off); one `cpu@0` (compilation does not depend on the full CPU list; the handset's 8 cores come from `VIOLET_CORES`); `memory@80000000` node `reg = <0x0 0x80000000 0x0 0x80000000>` (the Task-3 placeholder bank, marked unverified there); `gic: interrupt-controller@b000000` with `compatible = "arm,cortex-a15-gic"`, `reg = <0x0 0x0b000000 0x0 0x1000 0x0 0x0b002000 0x0 0x1000>`; `timer` with `clock-frequency = <19200000>`.

- [ ] **Step 3: Write `targets/moto-z2-play/albus-memory.dts`** — the shape of `platform/sel4/board/moto64-memory.dts`: a `reserved-memory` node listing every carveout from Step 1 with the factory addresses, at minimum `cont_splash_mem` (`0x90001000`, `0x13ff000`) and `ramoops` (`0xef000000`, `0x80000`).

- [ ] **Step 4: Build the handset-variant kernel**

Run: `python3 targets/moto-z2-play/build.py --target albus --out build/sel4/albus-kernel`
Expected: exit 0; `kernel.elf` exists.

- [ ] **Step 5: Verify the phone's GIC reached the generated headers**

Run: `grep -c "0xb000000" build/sel4/albus-kernel/kernel/gen_headers/plat/machine/devices_gen.h`
Expected: at least 1.

- [ ] **Step 6: Commit**

```bash
git add targets/moto-z2-play/board.dts targets/moto-z2-play/albus-memory.dts
git commit -m "albus: the handset device tree and memory reservations (compiles, not booted)"
```

### Task 3: The two board descriptions

**Files:**
- Create: `targets/board/albus.json`
- Create: `targets/board/albus-qemu.json`

**Interfaces:**
- Consumes: nothing.
- Produces: `albus-qemu.json` is consumed by `targets/qemu64/build.py --board albus-qemu` (Task 4) through `boards.load()` — its `"kernel": {"build": "targets/moto-z2-play/build.py"}` is the Task 1 module contract; `"emulator"` is consumed by `boards.emulator()` in `run.py`. `albus.json` is data for later phases plus `board.py check`.

- [ ] **Step 1: Write `targets/board/albus-qemu.json`** — exact content:

```json
{
  "name": "albus-qemu",
  "title": "QEMU virt with GICv2: the albus bring-up kernel",
  "arch": "aarch64",
  "cpu": "cortex-a53",
  "cores": 1,
  "kernel": {"platform": "albus", "build": "targets/moto-z2-play/build.py", "timer_hz": 62500000, "interrupt_controller": "gic-v2"},
  "memory": {
    "ram": {"pa": "0x40000000", "size": "0x40000000", "what": "RAM QEMU gives the machine (-m 1G)"},
    "kernel_ram": [
      {"pa": "0x40000000", "size": "0x01000000"},
      {"pa": "0x41300000", "size": "0x00d00000"},
      {"pa": "0x42700000", "size": "0x01500000"}
    ],
    "regions": {
      "kernel": {"pa": "0x40000000", "size": "0x00400000", "what": "kernel image and its zeroed data"},
      "root": {"pa": "0x40400000", "size": "0x00400000", "va": "0x00100000", "what": "the bootstrap task's image and stack"},
      "loader": {"pa": "0x40800000", "size": "0x00040000", "what": "the entry stub and its boot page tables"},
      "staging": {"pa": "0x48000000", "size": "0x01000000", "what": "where QEMU loads the image before the stub copies it to the start of RAM"}
    }
  },
  "devices": {
    "uart": {"kind": "pl011", "pa": "0x09000000", "size": "0x1000", "irq": 33, "what": "serial console; SPI 1 = INTID 33, the interrupt-delivery proof"},
    "gic_distributor": {"kind": "gic-v2", "pa": "0x08000000", "size": "0x1000", "owner": "kernel"},
    "gic_cpu": {"kind": "gic-v2", "pa": "0x08010000", "size": "0x2000", "owner": "kernel"}
  },
  "emulator": {"binary": "qemu-system-aarch64", "machine": "virt,gic-version=2,accel=tcg", "memory": "1G"}
}
```

- [ ] **Step 2: Write `targets/board/albus.json`** — exact content:

```json
{
  "name": "albus",
  "title": "Motorola Moto Z2 Play (XT1710-09, Qualcomm MSM8953-Pro / Snapdragon 626)",
  "arch": "aarch64",
  "cpu": "cortex-a53",
  "cores": 8,
  "kernel": {"platform": "albus", "build": "targets/moto-z2-play/build.py", "timer_hz": 19200000, "interrupt_controller": "gic-v2"},
  "memory": {
    "ram": {"pa": "0x80000000", "size": "0x80000000", "what": "UNVERIFIED placeholder: first bank of the 4/64 unit (2 GiB); the bank layout hardens at the device probe"},
    "regions": {
      "cont_splash": {"pa": "0x90001000", "size": "0x13ff000", "what": "the bootloader's lit framebuffer, 1080x1920"},
      "ramoops": {"pa": "0xef000000", "size": "0x80000", "what": "pstore/ramoops console record"}
    }
  },
  "devices": {
    "gic_distributor": {"kind": "gic-v2", "pa": "0x0b000000", "size": "0x1000", "owner": "kernel"},
    "gic_cpu": {"kind": "gic-v2", "pa": "0x0b002000", "size": "0x1000", "owner": "kernel"},
    "uart": {"kind": "qcom-msm-hsl", "pa": "0x078af000", "size": "0x1000", "what": "blsp1_uart2, the factory console (ttyHSL0); no driver in this project"},
    "emmc": {"kind": "qcom-sdhci", "pa": "0x07824000", "size": "0x1000", "what": "eMMC core+hc+cmdq window; the driver comes later"}
  },
  "absent": ["display", "touch", "storage", "radio", "audio", "camera", "power"]
}
```

- [ ] **Step 3: Validate** — Run: `python3 targets/board/board.py check && python3 targets/board/board.py list`
  Expected: check exits 0 (the two new boards validate like `qemu64` does); `list` shows `albus` and `albus-qemu`.
  Then Run: `grep -c "UNVERIFIED placeholder" targets/board/albus.json` — Expected: `1` (the placeholder stays marked as such).

- [ ] **Step 4: Commit**

```bash
git add targets/board/albus.json targets/board/albus-qemu.json
git commit -m "albus: board descriptions for the handset and the QEMU bring-up"
```

### Task 4: The harness learns `--board` and GICv2

**Files:**
- Modify: `targets/qemu64/build.py` (`build()`/`boot_image()`/`main()`)
- Modify: `targets/qemu64/entry.S` (the two GIC redistributor blocks)
- Modify: `targets/qemu64/run.py` (`main()`, `boot()`)

**Interfaces:**
- Consumes: Task 1's `build(out)` module contract via `board["kernel"]["build"]`; Task 3's `albus-qemu.json`.
- Produces: `targets/qemu64/build.py --board NAME [--out DIR]` writes `DIR/{NAME}.bin` and `DIR/{NAME}.json` (plan carries `plan["board"]`); `targets/qemu64/run.py --board NAME` boots `DIR/{NAME}.json`. For `qemu64` every output name and byte stays as before. `stack.py` and `tools/run.py` (the system image) call `boot_image` with the `qemu64` board object and are unaffected. `boot_image` passes `-DGIC_V3=1` to `entry.S` only when the board has a `gic_redistributor` device, and omits the `GICR_IGROUPR0` define otherwise.

- [ ] **Step 1: Record the baseline byte hash**

Run: `python3 tools/build_sel4.py qemu64 && mkdir -p build/albus-plan && shasum -a 256 build/sel4/qemu64/qemu64.bin | tee build/albus-plan/qemu64-baseline.sha256`
Expected: exit 0; the hash line is recorded in `build/albus-plan/qemu64-baseline.sha256` (`build/` is git-ignored).

- [ ] **Step 2: Generalize `targets/qemu64/build.py`** — pinned changes:
  - `main()`: add `--board` (default `"qemu64"`); pass it into `build(out, board_name)`.
  - `build()`: `board = boards.load(board_name)`; the plan files become `(out / f"{board_name}.bin")` and `(out / f"{board_name}.json")`; the console prefix in the final `print` keeps its literal text.
  - `boot_image()`: `redistributor = board["devices"].get("gic_redistributor")`; when present, `defines["GICR_IGROUPR0"]` and `-DGIC_V3=1` as today; when absent, neither is emitted.
- [ ] **Step 3: Guard the GICv3 blocks in `targets/qemu64/entry.S`** — wrap each redistributor/`GICR_IGROUPR0` use in `#ifdef GIC_V3 … #endif` (two blocks: the boot-core setup and the `CORES > 1` per-core setup). The GICD_TYPER/`GICD_IGROUPR0` SPI-group block stays unguarded (GICv2 uses the same registers). No other change.

- [ ] **Step 4: Generalize `targets/qemu64/run.py`** — `main()`: add `--board` (default `"qemu64"`); `boot()` reads `(out / f"{board}.json")` and passes `plan["board"]` where it loads the board; the "done" stop line and `EXPECTED` stay as-is (Task 6 changes them).

- [ ] **Step 5: Build the albus bring-up image**

Run: `python3 targets/qemu64/build.py --board albus-qemu --out build/sel4/albus-qemu`
Expected: exit 0; `build/sel4/albus-qemu/albus-qemu.bin` and `albus-qemu.json` exist.

- [ ] **Step 6: qemu64 regression — behavior and bytes**

Run: `make qemu64 && shasum -a 256 build/sel4/qemu64/qemu64.bin`
Expected: the bring-up check passes as before, and the hash equals the one recorded in `build/albus-plan/qemu64-baseline.sha256`.

- [ ] **Step 7: Commit**

```bash
git add targets/qemu64/build.py targets/qemu64/entry.S targets/qemu64/run.py
git commit -m "qemu64 harness: boards select the kernel build and GIC flavor"
```

### Task 5: The interrupt-delivery proof

**Files:**
- Modify: `targets/board/board.py` (`constants()`)
- Modify: `targets/qemu64/root.rs` (new `#[cfg(violet_uart_irq)]` section + one call site)
- Modify: `targets/qemu64/build.py` (one rust-flag conditional)
- Modify: `targets/qemu64/run.py` (stdin trigger + `--no-irq-trigger`)

**Interfaces:**
- Consumes: `albus-qemu.json`'s `uart.irq` (33); `board.rs` constants via `boards.rust()`; `root.rs`'s existing UART mapping (`board::UART_PA` at `UART_VA`) and kernel-object helpers in `bootstrap.rs`/`space.rs`.
- Produces: board JSONs with a `uart` device carrying `"irq"` get `UART_IRQ` in their generated `board.rs`; the bring-up console gains exactly one line `uart irq delivered: ok (received 0x56)` when the proof passes. `run.py --no-irq-trigger` boots without writing the trigger byte.

- [ ] **Step 1: Emit `UART_IRQ` from the board constants** — in `board.py` `constants()`, when a `uart` device has an `"irq"` key, append `("UART_IRQ", number(device["irq"]), "the uart's interrupt (SPI)")`. `qemu64.json`'s uart has no `irq`, so its generated `board.rs` is unchanged.

- [ ] **Step 2: Write the proof in `targets/qemu64/root.rs`** — pinned:
  - `#[cfg(violet_uart_irq)] fn uart_irq_proof(...)`: allocate a notification object; claim `board::UART_IRQ` via the non-MCS form of `seL4_IRQControl_GetNotification` (no trigger argument) into a slot; block on the notification (`seL4_Recv`); after it signals, read the received byte from the PL011 data register through the existing `UART_VA` mapping and print exactly `"uart irq delivered: ok (received 0x{:02x})"`.
  - Call site: right after the `VioletOS qemu64: seL4 aarch64 kernel up…` line is printed and before the first test program starts: `#[cfg(violet_uart_irq)] uart_irq_proof();`.
  - Nothing outside `#[cfg(violet_uart_irq)]` changes.

- [ ] **Step 3: Gate the compilation in `targets/qemu64/build.py`** — in `build()`, when `board["devices"]["uart"].get("irq")` is set, append `"--cfg=violet_uart_irq"` to the `rust` flags used for the root crate only. The qemu64 compile command is untouched.

- [ ] **Step 4: Send the trigger from `targets/qemu64/run.py`** — `boot()`: `stdin=subprocess.PIPE`; add `trigger: bool` parameter; after the boot line (`"seL4 aarch64 kernel up"`) is seen and `trigger` is true, write `b"V"` to `process.stdin` and flush, once. `main()`: `--no-irq-trigger` sets `trigger=False`; default true.

- [ ] **Step 5: Positive test**

Run: `python3 targets/qemu64/build.py --board albus-qemu --out build/sel4/albus-qemu && python3 targets/qemu64/run.py --board albus-qemu --out build/sel4/albus-qemu`
Expected: the console shows `uart irq delivered: ok (received 0x56)`.

- [ ] **Step 6: Negative test — no trigger, no line**

Run: `python3 targets/qemu64/run.py --board albus-qemu --out build/sel4/albus-qemu --no-irq-trigger --seconds 10 | grep -c "uart irq delivered"`
Expected: `0` (the proof line never appears; the bootstrap then continues without it).

- [ ] **Step 7: qemu64 bytes still identical**

Run: `make qemu64 && shasum -a 256 build/sel4/qemu64/qemu64.bin`
Expected: the bring-up check passes; the hash equals the baseline in `build/albus-plan/qemu64-baseline.sha256`.

- [ ] **Step 8: Commit**

```bash
git add targets/board/board.py targets/qemu64/root.rs targets/qemu64/build.py targets/qemu64/run.py
git commit -m "albus bring-up: prove GICv2 interrupt delivery with the PL011 RX interrupt"
```

### Task 6: The albus expected list and `make albus-bringup`

**Files:**
- Modify: `targets/qemu64/run.py` (`EXPECTED` selection)
- Modify: `Makefile` (new target)
- Create: `targets/moto-z2-play/README.md`

**Interfaces:**
- Consumes: Task 5's proof line; Task 4's `--board` plumbing.
- Produces: `make albus-bringup` — build + boot + check, local only.

- [ ] **Step 1: Select the expected list by board in `targets/qemu64/run.py`** — define `ALBUS_EXPECTED = [EXPECTED[0], "uart irq delivered: ok (received 0x56)", *EXPECTED[1:]]` and a mapping `{"albus-qemu": ALBUS_EXPECTED}`; `missing()` receives `EXPECTED_BY_BOARD.get(board, EXPECTED)`; the "done" stop line and the success message keep their literal text.

- [ ] **Step 2: Add the make target** — in `Makefile`, next to the `qemu64` pair:

```make
.PHONY: albus-bringup
albus-bringup: setup
	$(PYTHON) targets/qemu64/build.py --board albus-qemu --out build/sel4/albus-qemu
	$(PYTHON) targets/qemu64/run.py --board albus-qemu --out build/sel4/albus-qemu --expect
```

- [ ] **Step 3: Write `targets/moto-z2-play/README.md`** — half a page: what the target is (Moto Z2 Play, MSM8953, GICv2), the two kernel variants and their commands, what the QEMU bring-up proves (kernel up, Linux ABI through the bootstrap, GICv2 interrupt delivery), what it does not (no loader, no drivers, no supervisor — point at the design doc and the port notes), the TCG-not-HVF note, and the cosmetic note that console lines keep their literal `qemu64:` prefixes.

- [ ] **Step 4: Full bring-up run**

Run: `make albus-bringup`
Expected: exit 0 with `every expected line was printed`, including the proof line.

- [ ] **Step 5: Commit**

```bash
git add targets/qemu64/run.py Makefile targets/moto-z2-play/README.md
git commit -m "albus: make albus-bringup checks the whole bring-up console"
```

### Task 7: Whole-project regression sweep

**Files:** none new; fixes if anything below fails.

- [ ] **Step 1: Host tests** — Run: `make test-unit`. Expected: green (includes `targets/board/test_board.py` over the new JSONs).
- [ ] **Step 2: Existing kernel delta checks** — Run: `python3 kernel/sel4/aarch64/build.py --check`. Expected: `delta.json matches the repository`.
- [ ] **Step 3: Board check** — Run: `python3 targets/board/board.py check`. Expected: green.
- [ ] **Step 4: qemu64 bring-up** — Run: `make qemu64 && shasum -a 256 build/sel4/qemu64/qemu64.bin`. Expected: green; hash equals the baseline.
- [ ] **Step 5: albus bring-up** — Run: `make albus-bringup`. Expected: green.
- [ ] **Step 6: Push the branch** — Run: `git push -u origin albus/z2-kernel-qemu-bringup`. Expected: the branch is on the remote; CI runs it on the fork rule (nothing new in CI; the Linux job's `make test-unit` covers the host tests).
