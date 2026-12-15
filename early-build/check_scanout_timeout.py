"""Exercise the patched scanout buffer transitions with deterministic MMIO."""

import argparse
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


STUBS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#define TUNABLE(type, name, key, initial) type name = initial
#define MIN(a, b) ((a) < (b) ? (a) : (b))
static void say(const char *fmt, ...) { (void)fmt; }
#define INTF(n) ((n) * 0x1000)
#define INTF_FRAME_COUNT 0xac
#define INTF_LINE_COUNT 0xb0
#define __builtin_arm_dsb(value) ((void)(value))
#define PIPES 1
#define SAVED 6
#define MDP 0
#define CTL(x) (x)
#define CTL_FLUSH 100
#define CTL_START 101
#define SSPP_SRC_SIZE 0
#define SSPP_SRC_XY 1
#define SSPP_OUT_SIZE 2
#define SSPP_OUT_XY 3
#define SSPP_SRC0_ADDR 4
#define SSPP_YSTRIDE0 5

typedef uintptr_t vm_offset_t;
static const struct { uint32_t base; } sspp[] = {{0}};
static const uint32_t saved_regs[] = {0, 1, 2, 3, 4, 5};
static struct {
    bool ready, on_panel, need_start, pending, sample_latch;
    uint32_t intf;
    uint64_t programmed_at;
    vm_offset_t mdss;
    uint32_t ctl, pipes, flush, saved[PIPES][SAVED], panel_w, panel_h;
    uint32_t buffer_pa[2], buffer_bytes;
    uint8_t *buffer[2];
    int shown;
    uint32_t stride, w, h;
    unsigned long long shows, waits_long;
} sc;
static bool held, hold_on_write;
static unsigned kicks, reads;
static uint64_t mach_absolute_time(void) { static uint64_t v = 1000; return ++v; }
static void absolutetime_to_nanoseconds(uint64_t t, uint64_t *out) { *out = t * 1000; }
static uint32_t dpu(vm_offset_t addr) {
    if (addr == CTL_FLUSH) {
        reads++;
        return held ? sc.flush : 0;
    }
    assert(addr == INTF(sc.intf) + INTF_FRAME_COUNT || addr == INTF(sc.intf) + INTF_LINE_COUNT);
    return 0;
}
static void wr(vm_offset_t addr, uint32_t value) {
    (void)value;
    if (addr == CTL_FLUSH) {
        kicks++;
        held = hold_on_write;
    }
}
static void delay(unsigned us) { (void)us; }
static void IOSleep(unsigned ms) { (void)ms; }
"""

CHECKS = r"""
int main(void) {
    uint8_t first[32] = {0}, second[32] = {0};
    sc.ready = true;
    sc.on_panel = true;
    sc.flush = sc.pipes = sc.intf = 1;
    scan_latch_stride = 1;
    sc.panel_w = sc.panel_h = 2;
    sc.shown = -1;
    sc.buffer_bytes = sizeof(first);
    sc.buffer[0] = first;
    sc.buffer[1] = second;
    assert(hakios_dada_scanout_buffer(16) == first);
    assert(!hakios_dada_scanout_buffer(33));
    hold_on_write = true;
    assert(hakios_dada_scanout_show(8, 2, 2));
    assert(kicks == 1 && sc.shown == 0 && sc.pending && sc.sample_latch);
    unsigned before = reads;
    hakios_dada_scanout_idle_probe();
    assert(kicks == 1 && reads == before + 1 && sc.pending && sc.sample_latch);
    assert(!hakios_dada_scanout_buffer(16));
    assert(!hakios_dada_scanout_panel());
    assert(!hakios_dada_scanout_show(8, 2, 2));
    assert(kicks == 1 && sc.shown == 0 && sc.pending);
    held = false;
    before = reads;
    hakios_dada_scanout_idle_probe();
    assert(kicks == 1 && reads == before + 1 && !sc.pending && !sc.sample_latch);
    before = reads;
    hakios_dada_scanout_idle_probe();
    assert(reads == before);
    assert(hakios_dada_scanout_buffer(16) == second && !sc.pending);
    assert(!hakios_dada_scanout_panel());
    assert(kicks == 2 && sc.on_panel && sc.pending);
    assert(!hakios_dada_scanout_buffer(16));
    held = false;
    assert(hakios_dada_scanout_panel() && !sc.pending);
    assert(hakios_dada_scanout_buffer(16) == first);
    scan_async = 0;
    assert(hakios_dada_scanout_show(8, 2, 2));
    assert(sc.pending && !hakios_dada_scanout_buffer(16));
    held = false;
    assert(hakios_dada_scanout_buffer(16) == second);
    hold_on_write = false;
    assert(hakios_dada_scanout_show(8, 2, 2));
    assert(!sc.pending && hakios_dada_scanout_buffer(16) == first);
    puts("PASS: first flip, idle probe, async timeout, fallback timeout, retry, sync timeout, recovery");
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline_source', type=Path)
    args = parser.parse_args()
    relative = Path('bsd/dev/hakios_dada_dpu.c')
    patch_dir = Path(__file__).resolve().parent
    with TemporaryDirectory(prefix='dada-scanout-test-') as temporary:
        work = Path(temporary)
        target = work / relative
        target.parent.mkdir(parents=True)
        target.write_bytes((args.baseline_source / relative).read_bytes())
        for name in ('timeout', 'latch', 'idle-probe'):
            patch = patch_dir / f'xnu-dada-scanout-{name}.patch'
            subprocess.run(['git', 'apply', '--include=' + relative.as_posix(), patch], cwd=work, check=True)
        source = target.read_text()
        wait_and_kick = source.split('static bool\nflush_taken', 1)[1].split('\nint hakios_dada_scanout_init', 1)[0]
        scanout = source.split('uint8_t *hakios_dada_scanout_buffer', 1)[1].split('\n/*\n * The run is about to end', 1)[0]
        scanout = re.sub(r'\n\tif \(sc\.shows % 1024.*?\n\t}\n', '\n', scanout, flags=re.S)
        harness = work / 'check.c'
        harness.write_text(STUBS + '\nstatic uint32_t scan_latch_stride;\nstatic bool\nflush_taken' + wait_and_kick +
                           '\nuint8_t *hakios_dada_scanout_buffer' + scanout + CHECKS)
        runner = work / 'check'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined', harness,
                        '-o', runner], check=True)
        subprocess.run([runner], check=True)


if __name__ == '__main__':
    main()
