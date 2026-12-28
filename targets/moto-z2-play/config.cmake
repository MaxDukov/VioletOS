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
    # NUM_PPI 32, like every GICv2 platform in this tree (Step 6 survey): gic_common.h
    # fixes the PPI/SPI split at SPI_START=32 (16 SGI + 16 PPI slots per core) and the
    # declared value feeds the IRQ CNode math ((nodes-1)*NUM_PPI + MAX_IRQ), so 16 would
    # under-size it once more than one core runs.
    config_set(KernelARMPlatform ARM_PLAT albus)
    if(VioletHandsetBoard)
        list(APPEND KernelDTSList "src/plat/albus/board.dts" "src/plat/albus/albus-memory.dts")
        set(violet_timer_hz 19200000)
        # The handset's CPU reports 16-bit ASIDs: stay on upstream semantics.
        config_set(KernelArm8BitASID ARM_8BIT_ASID OFF)
    else()
        list(APPEND KernelDTSList "src/plat/albus/albus-qemu.dts")
        set(violet_timer_hz 62500000)
        # QEMU TCG (and HVF hosts): the cortex-a53 model reports 8-bit ASIDs,
        # which fails the kernel's 16-bit ASID check before userspace; run the
        # QEMU bring-up kernel on the 8-bit ASID rotation (aarch64-8bit-asid.patch).
        config_set(KernelArm8BitASID ARM_8BIT_ASID ON)
    endif()
    declare_default_headers(TIMER_FREQUENCY ${violet_timer_hz} MAX_IRQ 352 NUM_PPI 32
        TIMER drivers/timer/arm_generic.h INTERRUPT_CONTROLLER arch/machine/gic_v2.h)
endif()
add_sources(DEP "KernelPlatformAlbus" CFILES src/arch/arm/machine/gic_v2.c src/arch/arm/machine/l2c_nop.c)
