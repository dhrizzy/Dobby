/* CoreMark port for BZBZ: cycle counting, UART output and the seeds CoreMark expects. */
#include <stdarg.h>
#include "coremark.h"

#define UART (*(volatile ee_u32 *)0x80000004)

/* Performance-run seeds: with these, CoreMark checks its own CRCs ("Correct operation validated"). */
volatile ee_s32 seed1_volatile = 0x0;
volatile ee_s32 seed2_volatile = 0x0;
volatile ee_s32 seed3_volatile = 0x66;
volatile ee_s32 seed4_volatile = ITERATIONS;
volatile ee_s32 seed5_volatile = 0;

ee_u32 default_num_contexts = 1;

static CORE_TICKS start_ticks, stop_ticks;

static CORE_TICKS cycles(void)
{
    ee_u32 c;
    __asm__ volatile("csrr %0, cycle" : "=r"(c));
    return c;
}

void start_time(void) { start_ticks = cycles(); }
void stop_time(void) { stop_ticks = cycles(); }
CORE_TICKS get_time(void) { return stop_ticks - start_ticks; }

/* CoreMark wants seconds; a simulation has no wall clock, so report cycles/1e6 at a nominal
   1 MHz. CoreMark/MHz is then iterations / (ticks / 1e6), whatever the real clock is. */
secs_ret time_in_secs(CORE_TICKS ticks) { return ticks / 1000000; }

void portable_init(core_portable *p, int *argc, char *argv[])
{
    (void)argc;
    (void)argv;
    p->portable_id = 1;
}

void portable_fini(core_portable *p) { p->portable_id = 0; }

/* ------------------------------------------------------------------ a small printf */
static void putc_uart(char c)
{
    while (UART & 1)
        ;
    UART = (ee_u8)c;
}

static void put_num(ee_u32 v, unsigned base, int neg, int width, char pad)
{
    char buf[12];
    int n = 0;
    do {
        buf[n++] = "0123456789abcdef"[v % base];
        v /= base;
    } while (v);
    if (neg)
        buf[n++] = '-';
    while (width-- > n)
        putc_uart(pad);
    while (n)
        putc_uart(buf[--n]);
}

/* %d %i %u %x %s %c %% with an optional zero pad / width and an ignored 'l' (int is 32-bit) */
int ee_printf(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    for (; *fmt; fmt++) {
        if (*fmt != '%') {
            putc_uart(*fmt);
            continue;
        }
        char pad = ' ';
        int width = 0;
        if (*++fmt == '0')
            pad = '0';
        while (*fmt >= '0' && *fmt <= '9')
            width = width * 10 + (*fmt++ - '0');
        while (*fmt == 'l')
            fmt++;
        switch (*fmt) {
        case 'd':
        case 'i': {
            ee_s32 v = va_arg(ap, ee_s32);
            put_num(v < 0 ? -(ee_u32)v : (ee_u32)v, 10, v < 0, width, pad);
            break;
        }
        case 'u': put_num(va_arg(ap, ee_u32), 10, 0, width, pad); break;
        case 'x': put_num(va_arg(ap, ee_u32), 16, 0, width, pad); break;
        case 'c': putc_uart((char)va_arg(ap, int)); break;
        case 's':
            for (const char *s = va_arg(ap, const char *); *s; s++)
                putc_uart(*s);
            break;
        default: putc_uart(*fmt); break;
        }
    }
    va_end(ap);
    return 0;
}
