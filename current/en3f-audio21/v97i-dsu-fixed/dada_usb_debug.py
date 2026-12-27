"""Attach the SM8750 Dual-CDC worker and console to the Dada kernel."""
import json
from pathlib import Path
import subprocess

from rebuild_display_kernel import replace_once

REFERENCE = Path(__file__).resolve().parents[1] / 'hakios-pkr110-ios26/kernel'
USB_HEADER = '#include "pexpert/qcom_usb_debug.h"\n'
USB_MARKERS = (b'[DADA-USB]', b'QCOM USB WORKER', b'redwood-usb', b'dada_usb_stats',
               b'hakios,usb-handoff', b'Dada XNU Debug', b'D124 USB framebuffer')


def worker_source():
    patch = (REFERENCE / 'patches/xnu26-pkr110-core.patch').read_text()
    start = patch.index('+#if XNU_QCOM_USB_DEBUG\n+extern processor_t thread_bind(')
    end = patch.index('\n kern_return_t\n bsd_autoconf(void)', start)
    lines = patch[start:end].splitlines()
    if not all(line.startswith('+') for line in lines):
        raise ValueError('Unexpected USB worker patch')
    worker = '\n'.join(line[1:] for line in lines) + '\n'
    worker = worker.replace('[PKR110-USB]', '[DADA-USB]')
    worker = replace_once(worker, 'extern void loader_return_for(bool poweroff);\n\t\tloader_return_for(false);',
                          'extern void loader_return(void);\n\t\tloader_return();')
    worker = replace_once(worker, 'panel_dark = false;', 'panel_dark = hakios_dada_panel_is_off();')
    worker = replace_once(worker, '\tint enabled = 0;\n', '')
    worker = replace_once(worker, '\tint control_enabled = 0;\n', '')
    worker = replace_once(worker, '!PE_parse_boot_argn("qcom-usb-debug", &enabled, sizeof(enabled)) || enabled != 1',
                          '!qcom_usb_debug_want_enable()')
    return replace_once(worker, '''PE_parse_boot_argn("qcom-usb-ctl", &control_enabled, sizeof(control_enabled)) &&
	    control_enabled == 1''', 'qcom_usb_debug_want_control()')


def bsd_init(source):
    anchor = '#include <kern/sched_hygiene.h>\n'
    source = replace_once(source, anchor, anchor + USB_HEADER + '''#include <kern/cpu_number.h>
#include <kern/processor.h>
#include <kern/debug.h>
extern bool hakios_dada_panel_is_off(void);
extern void redwood_usb_data_init(void);
void qcom_usb_wake_worker(void);
''')
    anchor = '\t\tdevfs_kernel_mount(mounthere);'
    source = replace_once(source, anchor, anchor + '''
		if (qcom_usb_debug_want_enable()) {
			redwood_usb_data_init();
		}''')
    anchor = 'kern_return_t\nbsd_autoconf(void)'
    source = replace_once(source, anchor, worker_source() + '\n' + anchor)
    source = replace_once(
        source,
        '\tif (PE_parse_boot_argn("rd", dev_path, MAXPATHLEN)) {',
        '\tif (PE_parse_boot_argn("rd", dev_path, MAXPATHLEN) ||\n'
        '\t    PE_parse_boot_argn("rootdev", dev_path, MAXPATHLEN)) {',
    )
    return replace_once(source, '\tkminit();', '\tkminit();\n\tqcom_usb_start_worker_once();')


def framebuffer(source):
    anchor = '\tfRowBytes = vinfo.v_rowbytes;'
    return USB_HEADER + replace_once(source, anchor, anchor + r'''
	if (qcom_usb_debug_want_enable()) {
		struct qcom_usb_framebuffer panel = {
			.pixels = fBase,
			.bytes = (size_t)fRowBytes * fPanelHeight,
			.width = (uint32_t)fPanelWidth,
			.height = (uint32_t)fPanelHeight,
			.stride = (uint32_t)fRowBytes,
			.format = QCOM_USB_BGRA8888,
		};
		int registered = qcom_usb_debug_register_framebuffer(&panel);
		redwood_tl("D124 USB framebuffer %ux%u stride=%u registered=%d\n",
		    panel.width, panel.height, panel.stride, registered);
	}''')


def console(source):
    anchor = 'console_write(char *str, int size)\n{'
    source = replace_once(source, anchor, anchor + '''
	if (str != NULL && size > 0) {
		for (int offset = 0; offset < size;) {
			int bytes = size - offset;
			if (bytes > 16384) {
				bytes = 16384;
			}
			(void)qcom_usb_debug_write(str + offset, (size_t)bytes);
			offset += bytes;
		}
	}''')
    anchor = 'console_write_unbuffered(char c)\n{'
    return USB_HEADER + replace_once(source, anchor, anchor + '\n\tqcom_usb_debug_putc(c);')


def panic(source):
    anchor = '\t\t\tfor (char *p = debug_buf_base; p < debug_buf_ptr; p++) {'
    source = replace_once(source, anchor, r'''			(void)qcom_usb_debug_write(debug_buf_base, (size_t)(debug_buf_ptr - debug_buf_base));
			qcom_usb_debug_putc('\n');
''' + anchor)
    anchor = '\tloader_return();\n\tfor (;;) {'
    return USB_HEADER + replace_once(source, anchor, '\tqcom_usb_debug_panic_drain();\n' + anchor)


def printf_source(source):
    # Capture each byte exactly once when the PE fallback is the console itself.
    for suffix, write in (('', 'console_write_char'), ('_unbuffered', 'console_write_unbuffered')):
        anchor = f'consdebug_putc{suffix}(char c)\n{{\n'
        source = replace_once(source, anchor + f'\t{write}(c);', anchor + '''	if (console_is_serial() || disable_serial_output || PE_kputc != console_write_unbuffered) {
		''' + write + '''(c);
	}''')
    return source


def pe_kprintf(source):
    anchor = 'static SIMPLE_LOCK_DECLARE(kprintf_lock, 0);'
    source = replace_once(source, anchor, '''static void
qcom_usb_tee(char c)
{
	if (PE_kputc != console_write_unbuffered) {
		qcom_usb_debug_putc(c);
	}
	if (PE_kputc != NULL && PE_kputc != qcom_usb_debug_putc) {
		PE_kputc(c);
	}
}

''' + anchor)
    anchor = '}\nSTARTUP(KPRINTF, STARTUP_RANK_FIRST, PE_init_kprintf);'
    source = replace_once(source, anchor, '''	if (qcom_usb_debug_want_enable() && PE_kputc == console_write_unbuffered) {
		PE_kputc = loader_log_putc;
	}
	(void)qcom_usb_debug_init();
''' + anchor)
    for fmt in ('fmt', 'format'):
        anchor = f'_doprnt_log({fmt}, &listp, PE_kputc, 16);'
        source = replace_once(source, anchor, anchor.replace('PE_kputc', 'qcom_usb_tee'))
    return USB_HEADER + source


REPLACEMENTS = (
    (Path('osfmk/console/serial_console.c'), 'd5a484afab3bfdd1e06fafa3d67c1d15a07afc847f84c010d7b3ff1fa54e8119', console),
    (Path('osfmk/kern/debug.c'), '4cd558bed57041b9e2474dcac89a02cf06511369e1c1f7cf4565b9304c352d9e', panic),
    (Path('osfmk/kern/printf.c'), 'eb848a67bd193fc11ef2fe7d82ebf9d6af3bf7f54ac6b4ea9eea0c2261be246c', printf_source),
    (Path('pexpert/arm/pe_kprintf.c'), '1ac03130bfeb4c44f34d828e2f129468d307cc72f85a99d6c515aff8710396e4', pe_kprintf),
)


def prepare(objects, work, environment):
    api = work / 'pexpert/qcom_usb_debug.h'
    api.parent.mkdir()
    header = (REFERENCE / 'pexpert/pexpert/qcom_usb_debug.h').read_text()
    anchor = 'int qcom_usb_debug_init(void);'
    api.write_text(replace_once(header, anchor, anchor + '''
int qcom_usb_debug_want_enable(void);
int qcom_usb_debug_want_control(void);'''))
    source = (REFERENCE / 'bsd/dev/redwood_usb_data.c').read_text()
    source = source[:source.index('extern void pkr110_fb_get_stats')] + source[source.index('void\nredwood_usb_data_init(void)'):]
    source = source.replace('pkr110_usb_stats', 'dada_usb_stats').replace('PKR110 USB-C', 'Dada USB-C')
    source = replace_once(source, 'extern void qcom_usb_wake_worker(void);',
                          'extern void qcom_usb_wake_worker(void);\nvoid redwood_usb_data_init(void);')
    data = work / 'redwood_usb_data.c'
    data.write_text(source)
    record = objects / 'bsd/DEVELOPMENT/bsd_init.o.json'
    spec = json.loads(record.read_text().strip().removesuffix(','))
    args = spec['arguments']
    obj = data.with_suffix('.o')
    args[args.index(spec['file'])] = str(data)
    args[args.index('-o') + 1] = str(obj)
    subprocess.run([*args, '-I', work], cwd=spec['directory'], env=environment, check=True)
    return str(obj)
