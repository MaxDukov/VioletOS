# The Moto Z2 Play (albus) seL4 kernel and its QEMU bring-up

This target builds a seL4 AArch64 kernel for the Moto Z2 Play (`albus`, XT1710-09,
Qualcomm MSM8953-Pro / Snapdragon 626, GICv2 interrupt controller) and boots a
first image of it under QEMU. Everything here runs on the Mac; the phone itself
is not needed yet.

## The two kernel variants

`targets/moto-z2-play/build.py` builds one pinned upstream seL4 tree
(`linux-svc.patch` + `aarch64-8bit-asid.patch`) in two variants, switched by
`--target` and by the board JSON the qemu64 harness loads:

- **QEMU bring-up kernel** (`--target qemu`, the default): `qemu-system-aarch64
  -M virt`'s GICv2 and its 62.5 MHz TCG counter, one core.
  `make albus-bringup` builds it and boots the qemu64 harness's image from it,
  checking the whole console:

      make albus-bringup        # build + boot + check, local only

- **Handset kernel** (`--target albus`): the factory-derived device tree
  (`board.dts` + `albus-memory.dts`) at the MSM8953's 19.2 MHz, eight cores.

      python3 targets/moto-z2-play/build.py --target albus --out build/sel4/albus-kernel

  Nothing in this variant is bootable on the phone yet: it has no loader, and
  the memory node is the unverified 2 GiB first-bank placeholder that covers
  all 14 factory carveouts — seL4 ignores `/reserved-memory` (`albus-memory.dts`
  only records the phone's facts for later phases, it does not constrain the
  kernel), so the real layout must later be expressed as exclusions in the
  memory node (the `moto-radio-memory.dts` pattern). The kernel variant
  compiles, and the board JSONs pass `targets/board/board.py check`; it has
  never been booted.

## What the QEMU bring-up proves

One boot under `make albus-bringup` shows the seL4 kernel up and the bootstrap
task running on the albus platform, the Linux ABI working through the bootstrap
task (static and musl programs run, faults are reported, they exit cleanly),
and — through the `uart irq delivered: ok (received 0x56)` line — the GICv2
actually delivering an interrupt (the PL011's RX SPI) to a user task.

## What it does not prove

No handset loader or packaging (Android boot image, aboot), no device drivers,
no supervisor or services: the bring-up image is only the kernel and the qemu64
bootstrap task. The design doc
(`docs/superpowers/specs/2026-12-27-albus-aarch64-kernel-bringup-design.md`)
records the scope and the decisions; the port notes
(`moto-z2-play-albus-violetos-port.md`, in the maintainer's primary checkout)
carry the handset phases that follow.

## Notes

- The QEMU boot runs under TCG, not HVF: the board's emulator string says
  `accel=tcg`. HVF would give the guest a 24 MHz counter, which the kernel's
  62.5 MHz headers don't match.
- Console lines keep their literal `qemu64:` prefixes on every board — the
  prefix is cosmetic, and the qemu64 byte-identity gate depends on those bytes.
