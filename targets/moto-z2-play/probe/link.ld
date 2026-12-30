ENTRY(_start)
SECTIONS
{
    . = 0x80008000;                 /* base 0x80000000 + kernel_offset 0x8000 */
    _image_start = .;
    .text : { *(.text.head) *(.text*) }
    .rodata : { *(.rodata*) }
    .data : { *(.data*) }
    .bss (NOLOAD) : {
        _bss_start = .;
        *(.bss*) *(COMMON)
        _bss_end = .;
    }
    . = ALIGN(16);
    _stack_bottom = .;
    . += 0x10000;                   /* 64 KiB stack */
    _stack_top = .;
    _image_end = .;
}
