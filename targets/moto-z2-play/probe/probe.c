/* albus probe v2 — diagnostic payload for Moto Z2 Play (MSM8953).
 *
 * Writes a log into ramoops at 0xef000000 using the Linux pstore signature
 * (0x43474244) so it can be read after reboot via /sys/fs/pstore/console-ramoops.
 * Paints the bootloader framebuffer at 0x90001000 with a status colour.
 * Parses the DTB passed in x0 to extract memory banks, reserved-memory,
 * board-id, psci method, cpu count, uart and timer facts.
 */

typedef unsigned long u64;
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define PSTORE_BASE 0xef000000ul
#define PSTORE_SIZE 0x80000ul
#define PSTORE_SIG  0x43474244u

#define FB_BASE     0x90001000ul
#define FB_SIZE     0x13ff000ul

#define GICD_BASE   0x0b000000ul

extern u64 read_cntvct(void);
extern u64 read_gicd_typer(void);
extern void psci_reset(void);

struct pstore_buf { volatile u32 sig, start, size; volatile u8 data[]; };
static struct pstore_buf *pstore = (struct pstore_buf *)PSTORE_BASE;
static u32 pstore_len;
static u64 g_cntfrq;

static void pstore_sync(void) {
    pstore->start = pstore_len;
    pstore->size = pstore_len;
    pstore->sig = PSTORE_SIG;
    __asm__ volatile("dsb sy" ::: "memory");
}
static void pstore_init(void) { pstore_len = 0; pstore_sync(); }
static void pstore_putc(char c) {
    if (pstore_len < PSTORE_SIZE - 16) pstore->data[pstore_len++] = (u8)c;
}
static void pstore_puts(const char *s) { while (*s) pstore_putc(*s++); pstore_sync(); }
static void pstore_hex(u64 v) {
    static const char d[] = "0123456789abcdef";
    pstore_putc('0'); pstore_putc('x');
    int st = 0;
    for (int sh = 60; sh >= 0; sh -= 4) {
        u32 x = (u32)((v >> sh) & 15u);
        if (x || st || sh == 0) { pstore_putc(d[x]); st = 1; }
    }
    pstore_sync();
}
static void pstore_dec(u64 v) {
    char buf[24]; int i = 0;
    if (v == 0) { pstore_putc('0'); pstore_sync(); return; }
    while (v) { buf[i++] = (char)('0' + (v % 10)); v /= 10; }
    while (i--) pstore_putc(buf[i]);
    pstore_sync();
}
static void pstore_nl(void) { pstore_putc('\n'); pstore_sync(); }
static void logx(const char *s, u64 v) { pstore_puts(s); pstore_hex(v); pstore_nl(); }

static void fb_fill(u32 color) {
    volatile u32 *fb = (volatile u32 *)FB_BASE;
    u32 n = FB_SIZE / 4;
    for (u32 i = 0; i < n; i++) fb[i] = color;
    __asm__ volatile("dsb sy" ::: "memory");
}

static void delay_ms(u32 ms) {
    u64 freq = g_cntfrq ? g_cntfrq : 19200000ul;
    u64 target = read_cntvct() + (freq * ms) / 1000;
    while (read_cntvct() < target) { }
}

/* ---- minimal FDT parser ---- */
#define FDT_MAGIC       0xd00dfeedu
#define FDT_BEGIN_NODE  1u
#define FDT_END_NODE    2u
#define FDT_PROP        3u
#define FDT_NOP         4u
#define FDT_END         9u

struct fdt_header {
    u32 magic, totalsize, off_dt_struct, off_dt_strings, off_mem_rsvmap,
        version, last_comp_version, boot_cpuid_phys, size_dt_strings, size_dt_struct;
};

static inline u32 be32(u32 v) { return __builtin_bswap32(v); }

static unsigned long my_strlen(const char *s) { unsigned long n = 0; while (s[n]) n++; return n; }
static int my_strcmp(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return (int)(unsigned char)*a - (int)(unsigned char)*b; }
static int starts_with(const char *s, const char *pre) { while (*pre) { if (*s++ != *pre++) return 0; } return 1; }

static const char *fdt_string(const void *dtb, u32 off) {
    return (const char *)((const u8 *)dtb + be32(((const struct fdt_header *)dtb)->off_dt_strings) + off);
}

static const void *fdt_get_prop(const void *dtb, u32 node_off, const char *name, u32 *plen) {
    u32 off = node_off + 4;
    const char *n = (const char *)((const u8 *)dtb + off);
    off += (u32)((my_strlen(n) + 1 + 3) & ~3u);
    while (1) {
        u32 tag = be32(*(const u32 *)((const u8 *)dtb + off));
        if (tag == FDT_PROP) {
            u32 len = be32(*(const u32 *)((const u8 *)dtb + off + 4));
            u32 nameoff = be32(*(const u32 *)((const u8 *)dtb + off + 8));
            const char *pname = fdt_string(dtb, nameoff);
            if (my_strcmp(pname, name) == 0) { if (plen) *plen = len; return (const u8 *)dtb + off + 12; }
            off += 12 + ((len + 3) & ~3u);
        } else if (tag == FDT_BEGIN_NODE || tag == FDT_END_NODE || tag == FDT_END) {
            break;
        } else if (tag == FDT_NOP) {
            off += 4;
        } else {
            break;
        }
    }
    if (plen) *plen = 0;
    return 0;
}

static char path[512];
static int path_len;
static int len_stack[64];
static int depth;

static void path_push(const char *name) {
    len_stack[depth++] = path_len;
    path[path_len++] = '/';
    while (*name && path_len < (int)sizeof(path) - 1) path[path_len++] = *name++;
    path[path_len] = 0;
}
static void path_pop(void) {
    if (depth > 0) { path_len = len_stack[--depth]; path[path_len] = 0; }
}

typedef void (*fdt_cb_t)(const char *path, const void *dtb, u32 node_off, void *user);

static void fdt_walk(const void *dtb, fdt_cb_t cb, void *user) {
    const struct fdt_header *h = dtb;
    if (be32(h->magic) != FDT_MAGIC) return;
    u32 off = be32(h->off_dt_struct);
    path_len = 0; depth = 0; path[0] = 0;
    while (1) {
        u32 tag = be32(*(const u32 *)((const u8 *)dtb + off));
        u32 token_off = off;
        off += 4;
        if (tag == FDT_BEGIN_NODE) {
            const char *name = (const char *)((const u8 *)dtb + off);
            path_push(name);
            cb(path, dtb, token_off, user);
            off += (u32)((my_strlen(name) + 1 + 3) & ~3u);
        } else if (tag == FDT_END_NODE) {
            path_pop();
        } else if (tag == FDT_PROP) {
            u32 len = be32(*(const u32 *)((const u8 *)dtb + off));
            off += 8 + ((len + 3) & ~3u);
        } else if (tag == FDT_NOP) {
            /* skip */
        } else if (tag == FDT_END) {
            break;
        } else {
            break;
        }
    }
}

static void log_reg_cells(const char *label, const void *dtb, u32 node_off, const char *prop) {
    u32 len;
    const u32 *cells = fdt_get_prop(dtb, node_off, prop, &len);
    pstore_puts(label);
    if (!cells || len < 4) { pstore_puts(" (absent)"); pstore_nl(); return; }
    pstore_puts(":");
    for (u32 i = 0; i < len / 4; i++) { pstore_putc(' '); pstore_hex(be32(cells[i])); }
    pstore_nl();
}

static u32 cpu_count;

static void fdt_node_cb(const char *p, const void *dtb, u32 off, void *user) {
    (void)user;
    u32 len;
    const char *s;
    if (my_strcmp(p, "/") == 0) {
        log_reg_cells("root/qcom,msm-id", dtb, off, "qcom,msm-id");
        log_reg_cells("root/qcom,board-id", dtb, off, "qcom,board-id");
        s = fdt_get_prop(dtb, off, "model", &len);
        if (s) { pstore_puts("root/model: "); pstore_puts(s); pstore_nl(); }
        s = fdt_get_prop(dtb, off, "compatible", &len);
        if (s) { pstore_puts("root/compatible: "); pstore_puts(s); pstore_nl(); }
    } else if (starts_with(p, "/memory")) {
        log_reg_cells("memory/reg", dtb, off, "reg");
    } else if (starts_with(p, "/reserved-memory/")) {
        log_reg_cells(p, dtb, off, "reg");
    } else if (my_strcmp(p, "/psci") == 0) {
        s = fdt_get_prop(dtb, off, "method", &len);
        if (s) { pstore_puts("psci/method: "); pstore_puts(s); pstore_nl(); }
    } else if (starts_with(p, "/cpus/cpu@")) {
        cpu_count++;
    } else if (my_strcmp(p, "/timer") == 0 || my_strcmp(p, "/soc/timer") == 0) {
        log_reg_cells("timer/clock-frequency", dtb, off, "clock-frequency");
        log_reg_cells("timer/interrupts", dtb, off, "interrupts");
    } else if (starts_with(p, "/serial@78af000") || starts_with(p, "/soc/serial@78af000")) {
        log_reg_cells("uart/reg", dtb, off, "reg");
        log_reg_cells("uart/interrupts", dtb, off, "interrupts");
        s = fdt_get_prop(dtb, off, "status", &len);
        if (s) { pstore_puts("uart/status: "); pstore_puts(s); pstore_nl(); }
    }
}

void probe_main(u64 dtb, u64 el, u64 midr, u64 mpidr, u64 mmfr0, u64 cntfrq) {
    g_cntfrq = cntfrq;
    pstore_init();
    pstore_puts("=== albus probe v2 ===\n");
    logx("CurrentEL        ", el);
    logx("x0/DTB           ", dtb);
    logx("MIDR_EL1         ", midr);
    logx("MPIDR_EL1        ", mpidr);
    logx("ID_AA64MMFR0_EL1 ", mmfr0);
    logx("ASIDBits         ", (mmfr0 >> 4) & 0xf);
    logx("CNTFRQ_EL0       ", cntfrq);

    u64 gicd = read_gicd_typer();
    logx("GICD_TYPER       ", gicd);
    u32 itlines = (u32)(gicd & 0x1f) + 1;
    logx("GIC max INTID    ", (u64)itlines * 32);

    cpu_count = 0;
    if (dtb && be32(((const struct fdt_header *)dtb)->magic) == FDT_MAGIC) {
        pstore_puts("DTB magic OK\n");
        fdt_walk((const void *)dtb, fdt_node_cb, 0);
        pstore_puts("cpu nodes seen: ");
        pstore_dec(cpu_count);
        pstore_nl();
        fb_fill(0xff00ff00); /* green: success */
    } else {
        pstore_puts("DTB invalid\n");
        fb_fill(0xffff0000); /* red: bad DTB */
    }

    pstore_puts("=== probe done, resetting in 2 s ===\n");
    delay_ms(2000);
}

void probe_fault(u64 el, u64 esr, u64 elr, u64 far) {
    pstore_puts("FAULT\n");
    logx("EL ", el);
    logx("ESR", esr);
    logx("ELR", elr);
    logx("FAR", far);
    fb_fill(0xffff0000);
    delay_ms(1000);
    psci_reset();
    while (1) { }
}
