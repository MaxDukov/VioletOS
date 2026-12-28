# AArch64 seL4 kernel for the Moto Z2 Play (`albus`) and its QEMU bring-up

## Intent and why

The Moto Z2 Play (`albus`, XT1710-09, Qualcomm MSM8953-Pro / Snapdragon 626) port is being
prepared from factory dumps: the port notes live in the maintainer's primary checkout
(`moto-z2-play-albus-violetos-port.md`, untracked) and the device facts come from decompiled
DTBs in `~/moto-z2-play-backup/` (`albus_0..6.dts`; `albus_6.dts` is the reference: GICv2 at
`0x0b000000`/`0x0b002000`, ARMv8 generic timer at 19.2 MHz, `cont_splash_mem` framebuffer at
`0x90001000` size `0x13ff000`, eMMC sdhci-msm at `0x07824900`/`0x07824000`, ramoops at
`0xef000000`).

This project makes the repository able to **build** a seL4 AArch64 kernel for a new `albus`
platform and **boot it under QEMU virt with GICv2**, reusing the existing qemu64 bring-up
harness. Everything here is verifiable on the Mac; the phone itself is not needed. It is the
foundation the later handset phases (loader/packaging, drivers, supervisor) build on, per the
port notes' plan §5.2–§5.3; §5.1 (the device probe) is a separate manual step.

## Goals

1. `targets/moto-z2-play/` with:
   - `config.cmake` — platform `albus`: AArch64, Cortex-A53, ARMv8a, **GICv2** — selected the seL4 17 way: there is no `KernelArmGicV2` CMake option in the pinned tree, so `KernelArmGicV3` stays OFF and `src/arch/arm/machine/gic_v2.c` enters via `add_sources`, with the `gic_v2.h` headers declared; timer 19,200,000 Hz for the handset variant and 62.5 MHz for the QEMU variant, switched by the existing `VioletHandsetBoard` flag the way ellis's config.cmake switches its two variants; `MAX_IRQ` by the rule in Decided (the scaffold's 320 was wrong). No `ELLIS_TIMER_GRANT` (see Decided).
   - `board.dts` — the phone's kernel device tree, trimmed from `albus_6.dts` to what seL4's
     DTB-to-header generator needs (memory node, interrupt controller, timer), the way
     `targets/moto-g-play-2024/board.dts` is trimmed from its factory DTS.
   - `albus-memory.dts` — the reservations overlay (the `moto64-memory.dts` precedent):
     `cont_splash_mem`, `ramoops`, and every reserved-memory carveout `albus_6.dts` lists
     (TrustZone, modem, periferal/phr, qseecom, …), so the kernel's untyped memory never
     hands them out.
   - `build.py` — builds the albus kernel in the **fogona precedent**
     (`targets/moto-g-play-2024/build.py` `build_kernel()`): own `src/plat/albus/` inside the
     pinned upstream tree (via the shared `kernel/sel4/build.py` module: same pinned archive,
     `kernel_source()`, `update()`), libsel4 plat constants copied from `imx8mm-evk`, own
     CMake invocation with `-DKernelPlatform=albus`. Exposes the **same module contract** as
     `kernel/sel4/aarch64/build.py` (`build(out, target="qemu", stock=None)` returning the
     CMake build directory), with `--target qemu` (QEMU virt base DTS) and `--target albus`
     (phone base DTS). Patches applied: `linux-svc.patch` only, from the AArch64 set.
2. `targets/board/albus.json` — the phone: RAM base `0x80000000` with an **unverified**
   placeholder bank (4/64 unit; first bank 2 GiB — see Decided), framebuffer/cont_splash,
   ramoops, GICv2 addresses, timer
   19.2 MHz; every device without a driver listed as
   `absent` (the `qemu64.json` precedent), so `board.py check` accepts it now and grows as
   drivers land.
3. `targets/board/albus-qemu.json` — the QEMU bring-up machine: `virt,gic-version=2`, RAM
   1 GiB at `0x40000000`, PL011 at `0x09000000`, GICD `0x08000000`, GICC `0x08010000`,
   timer 62.5 MHz (TCG), 1 core, `kernel.build` pointing at `targets/moto-z2-play/build.py`.
4. The qemu64 harness (its `build.py`, `run.py`, `entry.S`/`stage.S`) learns two facts from
   the board JSON: a `--board` argument (default `qemu64`) and GICv2 (`interrupt_controller:
   "gic-v2"`; the GICv3-only `gic_redistributor` constant becomes optional). The entry stub's
   secondary-core/GICv3 code is compiled only when the board has it. With 1 core and GICv2
   the stub is straight-line: MMU on, enter the kernel.
5. A `make albus-bringup` target (local only, not in CI, not a `test-*` target) that builds
   and boots the albus kernel and checks the same console lines the qemu64 bring-up checks
   (bootstrap task up, entropy credited from counter samples across yields, hello programs
   exit 0, faults reported, done) **plus one explicit, EXPECTED-checked proof that the GICv2
   delivers an interrupt to a user task** (see Decided). The entropy line alone proves
   nothing about interrupt delivery — non-MCS scheduling does not wait for the tick — so
   without that extra line the anti-goal below has no teeth for the interrupt controller.

Success criteria: all of the above built and green; `make test-unit`, `make qemu64`,
`python3 kernel/sel4/aarch64/build.py --check` unchanged in behavior; the existing kernels'
CAS keys and delta manifests byte-identical.

## Non-goals (this project)

- The handset loader and packaging (Android boot image, `Image.gz`, aboot) — port notes §5.3,
  next project.
- The device probe (`fastboot boot` of a probe image) — port notes §5.1, a manual step.
- Any driver: display, touch, eMMC (sdhci-msm), PMIC, USB. The supervisor, services, Open
  Runtime on albus.
- Kernel serial printing: `KernelPrinting` stays OFF (as the 64-bit ellis build); the console
  comes from the bootstrap task mapping the UART. A kernel console driver for msm8953 (the
  `violet-pstore.c` precedent) belongs to the handset phase.
- Wi-Fi, Bluetooth, modem, verified boot for albus.

## Anti-goals (failure even if it builds)

- Any regression in the existing verified builds: the 32-bit ellis/fogona kernels, the 64-bit
  ellis kernel, `delta.json` manifests, CAS keys, or the qemu64 bring-up image's bytes.
- Claiming albus support by compiling alone: the QEMU boot must pass the full EXPECTED list,
  including the interrupt-delivery proof line (Decided) and the fault report.

## Constraints

- The pinned seL4 archive and the delta system stay authoritative for the existing kernels;
  this project adds a parallel target-local build instead of touching them (see Approaches).
- `KernelIsMCS=OFF` (as every kernel here), so no `CLK_MAGIC`/`CLK_SHIFT` are required;
  `KernelPrinting=OFF`, `KernelDebugBuild=OFF`, `KernelArmExportVCNTUser=ON`,
  `KernelArmExportPTMRUser=OFF` (the qemu64 option set, minus the ellis-specific ones).
- No HVF for the albus kernel in this project: the HVF-compat patches (8-bit ASID, dynamic
  CNTFRQ) stay ellis-only, so the bring-up runs under TCG (`-accel tcg`), whose 62.5 MHz
  counter matches the board JSON.
- GICv2 on AArch64 is an upstream-supported combination (`KernelArmGicV2`,
  `src/arch/arm/machine/gic_v2.c`, `arch/machine/gic_v2.h`) but new to this repository's
  AArch64 builds; if upstream's `gic_v2.c` carries a 32-bit assumption, the fix is a minimal
  albus-local patch applied by `targets/moto-z2-play/build.py` (never the shared patch set),
  recorded in the port notes.
- CI stays under 5 minutes: nothing new in `.github/workflows/ci.yml`, no `test-*` targets.
- The board validator's rules (page alignment, windows below 4 GiB, `absent` devices not
  described, …) apply to the two new board JSONs.

## Approaches

1. **Extend `kernel/sel4/aarch64/build.py` with an albus target** — rejected: one delta
   manifest would carry two platforms' options and nearest-verified configurations, entangling
   the CI-critical verified path for no gain.
2. **A third kernel directory (`kernel/sel4/albus64/`) with its own delta manifest** —
   rejected for now: the delta machinery needs a verified base to diff against, which does not
   exist yet; the fogona precedent shows a target-local build script suffices while the
   platform is stock upstream plus one patch.
3. **Chosen: `targets/moto-z2-play/build.py` in the fogona precedent**, exposing the
   `kernel/sel4/aarch64/build.py` module contract so the qemu64 harness's `build_kernel()`
   loads it straight from the board JSON's `kernel.build` field. The shared kernel scripts and
   manifests are untouched; the harness change is a guarded generalization (v2 vs v3), with
   `make qemu64` as the regression gate.

## Decided (my calls; the human picked approach B: repo-first, no phone needed)

- The QEMU bring-up runs under TCG, not HVF (exact 62.5 MHz timer; the HVF patches stay
  ellis-only). HVF support for albus is a follow-up when it matters for developer speed.
- `ELLIS_TIMER_GRANT` is OFF for the albus kernel in this project: the bring-up bootstrap does
  not use the EL0 physical timer. The grant (and the timekeeper design) comes back as a
  conscious decision when the supervisor lands on albus. (The scaffold's copy of
  `config_set(KernelEllisTimerGrant …)` is removed, not carried over.)
- The phone DTS variant is built (compiles) but never booted in this project: there is no
  loader yet. It is validated by compiling and by `board.py check` against `albus.json`.
- `MAX_IRQ` and the full reserved-memory list are facts to extract from `albus_6.dts` during
  implementation; the known anchors are `cont_splash_mem` and `ramoops` (above).
- The bring-up console prefix: `root.rs` prints `VioletOS qemu64: …`. If the prefix is a
  constant, parameterize it from the board name (smallest diff); otherwise leave the string
  and note it in the run's output.
- **Interrupt-delivery proof (my call):** the albus bring-up must print, and EXPECTED must
  require, one line that only passes if the GICv2 delivers an interrupt to a user task.
  Suggested mechanism: the bootstrap requests the PL011 RX SPI over `seL4_IRQControl` into a
  notification, and the run harness writes a byte into the guest console; a timer PPI is the
  alternative only if this kernel (no grant patch) lets user level enable one without
  conflicting with the kernel's own tick. Compiled out for the qemu64 board (a board-JSON
  fact, so the branch vanishes), and the check verifies `qemu64.bin` stays byte-identical.
- **`MAX_IRQ` rule (my call):** the largest SPI referenced in `albus_6.dts` + 32 (PPIs),
  rounded up to the GIC's 32-line granularity, cross-checked against the hardware's
  `GICD_TYPER` line count at the device probe. The DTS's largest SPI is 315 → INTID 347 →
  `MAX_IRQ 352`. The scaffold's `MAX_IRQ 320` is recorded as wrong (it would cut every SPI
  ≥ 288, including ones the DTS references), along with its non-existent
  `set(KernelArmGicV2 ON)` — both are scaffold drafts, not facts.
- **Timer variant switch (my call):** one `config.cmake`, two variants via the existing
  `VioletHandsetBoard` flag — 62.5 MHz + QEMU base DTS when OFF (the bring-up kernel),
  19.2 MHz + phone DTS when ON. Headers that disagree with the machine are a lying fact this
  repository does not tolerate (`board.py` FACTS already cross-checks qemu64's timer), and
  the ellis precedent shows the shape.
- **Phone RAM placeholder (measured variant, unverified layout):** the unit is the **4/64**
  retail variant, so 4 GiB total — but msm8953 splits 4 GiB across banks (commonly a second
  bank above 4 GiB, which `board.py`'s single-range `memory.ram` cannot express), and the
  DTS's `memory` node is empty (aboot fills it). `albus.json` and the handset DTS pin the
  first bank `0x80000000`, size 2 GiB (`0x80000000`), explicitly marked unverified —
  under-declaring is safe (the kernel just sees less RAM). The bank layout hardens from the
  device probe (§5.1) or a TWRP read (`/proc/device-tree/memory/reg`); if a second bank
  exists, extending `board.py`'s schema for it is a noted follow-up, not this project.
- The builder check (2026-12-27) raised exactly these four points; each is folded into the
  bullets above.
- Naming: `make albus-bringup` for this target; `make albus64` stays free for the future
  handset image, matching `moto`/`moto64` convention.

## Left to the builder

- The smallest diff that keeps `targets/qemu64/build.py`, `entry.S`, `stage.S` byte-identical
  in output for the `qemu64` board (guards keyed off the board JSON, compile-time where
  possible).
- How `boards.emulator()` expresses `-accel tcg` for the albus board (JSON field or the
  machine string) within the validator's schema.
- Whether `root.rs`'s UART/entropy logic needs any GICv2 awareness at all (it should not: it
  maps the UART and samples the counter; the kernel owns the GIC).
- The exact trimming of `albus_6.dts` into `board.dts` and the enumeration of reserved-memory
  nodes into `albus-memory.dts` (the largest-SPI scan that feeds the `MAX_IRQ` rule, too).
- Whether upstream's `gic_v2.c` compiles cleanly for aarch64-none-elf in this pinned tree
  (see Constraints for the fallback).

## References

- Port notes (primary checkout, untracked): `moto-z2-play-albus-violetos-port.md`; factory
  DTS dumps: `~/moto-z2-play-backup/dts/albus_6.dts`.
- Fogona build precedent: `targets/moto-g-play-2024/build.py` (`build_kernel()`), its
  `config.cmake` and `board.dts`.
- qemu64 harness: `targets/qemu64/README.md`, `build.py`, `run.py`, `entry.S`, `root.rs`;
  board schema: `targets/board/README.md`, `board.py`.
- AArch64 kernel build contract: `kernel/sel4/aarch64/build.py` (`build()`), patches and
  delta enforcement (`delta.json`, `delta.py`).
