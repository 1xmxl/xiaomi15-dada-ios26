from pathlib import Path as P
f='hakios_dada_touch.c'
s=P('orig',f).read_text()
helper="""/* K90 slows idle polling. Dada has no proven IRQ wake, so keep bounded
 * polling and drain the entire queue at the original cadence on activity. */
static uint32_t
d97_touch_wait(unsigned *idle, uint32_t base, bool active, bool dark)
{
	if (active || base != 2000u) {
		*idle = 0;
		return base;
	}
	if (*idle < 80u) ++*idle;
	return *idle < 80u ? base : (dark ? 8000u : 4000u);
}

"""
s=s.replace('static void\ndada_touch_thread',helper+'static void\ndada_touch_thread').replace('(void)idle;', '''unsigned before = seen.messages, bad = seen.bad;''')
s=s.replace('sleep_us(poll_us);','''bool active = before != seen.messages || bad != seen.bad;
		for (unsigned i = 0; i < MAX_OBJECTS && !active; ++i) active = down[i];
		extern bool hakios_dada_panel_is_off(void) __attribute__((weak));
		bool dark = !active && idle >= 79u && hakios_dada_panel_is_off && hakios_dada_panel_is_off();
		sleep_us(d97_touch_wait(&idle, poll_us, active, dark));''')
assert s.count('d97_touch_wait(')==2
P(f).write_text(s)
b=P('build97.py')
s=b.read_text().replace(" if f.name=='hakios_dada_cpu.c':"," if f.name=='hakios_dada_touch.c':\n  target='bsd/DEVELOPMENT/hakios_dada_touch.o'\n  opts=[]\n if f.name=='hakios_dada_cpu.c':").replace('==3\nassert link','==4\nassert link').replace('1143 unchanged','1142 unchanged')
b.write_text(s)
