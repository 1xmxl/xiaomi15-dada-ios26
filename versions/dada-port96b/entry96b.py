from pathlib import Path as P
import difflib
base=P('../dada-port96a')
for name in ('build96.py','pack96.py','audit96.py','collect96.py','review96.py'):
 s=(base/name).read_text().replace('dada-port96a','dada-port96b').replace("units=['hakios_bb_efs.c'","units=['redwood_input.c','hakios_bb_efs.c'").replace('5 objects','6 objects').replace('5, 1141','6, 1140').replace('set(files))==5','set(files))==6').replace("'port85-hakios_nx789j_modem.o']","'port85-hakios_nx789j_modem.o','port85-redwood_input.o']").replace("('hakios_bb_efs_check_layout',1)","('hakios_bb_efs_check_layout',2)").replace("b'D96 SCMI',","b'D96b GPT worker',b'D96 SCMI',")
 P(name).write_text(s)
p=P('redwood_input.c')
o=P('orig/redwood_input.c').read_text()
s=o.replace('#include <kern/clock.h>','#include <kern/clock.h>\n#include <kern/thread.h>\n#include <kern/sched_prim.h>')
i=s.index('void\nredwood_input_init(')
s=s[:i]+r'''/* Standalone metadata inspection. No modem, GPS, bridge, or EFS snapshot. */
static void
d96_gpt_worker(__unused void *arg, __unused wait_result_t wr)
{
	extern kern_return_t thread_terminate(thread_t thread);
	extern int hakios_bb_efs_check_layout(void);
	static int event96;
	uint64_t deadline;
	char line[96];
	loader_log_line("D96b GPT worker waiting\n");
	clock_interval_to_deadline(16000, NSEC_PER_MSEC, &deadline);
	if (assert_wait_deadline((event_t)&event96, THREAD_UNINT, deadline) == THREAD_WAITING)
		(void)thread_block(THREAD_CONTINUE_NULL);
	loader_log_line("D96b GPT worker reading metadata\n");
	int rc = hakios_bb_efs_check_layout();
	snprintf(line,sizeof(line),"D96 EFS metadata-only check rc=%d\n",rc);
	loader_log_line(line);
	thread_terminate(current_thread());
}

'''+s[i:]
s=s.replace('\t\thakios_nx789j_modem_init();',r'''		hakios_nx789j_modem_init();
	else {
		uint32_t check = 0, dada = 0;
		thread_t worker = THREAD_NULL;
		if (PE_parse_boot_argn("dada", &dada, sizeof(dada)) && dada == 1 &&
		    PE_parse_boot_argn("dada_gpt_check",&check,sizeof(check)) && check == 1) {
			if (kernel_thread_start(d96_gpt_worker,NULL,&worker) == KERN_SUCCESS)
				thread_deallocate(worker);
			else loader_log_line("D96b GPT worker failed\n");
		}
	}''')
p.write_text(s)
P('input.patch').write_text(''.join(difflib.unified_diff(o.splitlines(1),s.splitlines(1))))
p=P('hakios_bb_efs.c')
s=(base/p).read_text()
s=s.replace('#define EFS_LOG(fmt, ...)           printf(fmt, ##__VA_ARGS__)',r'''extern void loader_log_line(const char *);
#define EFS_LOG(fmt, ...) do { char msg96[256]; \
	snprintf(msg96,sizeof(msg96),fmt, ##__VA_ARGS__); loader_log_line(msg96); \
} while (0)''')
p.write_text(s)

