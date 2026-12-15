from pathlib import Path as P
import difflib,shutil,json
base=P('../dada-port97c')
P('orig').mkdir(exist_ok=True)
name='HakiosBaseband.cpp'
shutil.copyfile(P('../dada-port97')/name,P('orig')/name)
s=orig=(P('orig')/name).read_text()
def sub(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
sub('uint32_t                      client_opens;', '''uint32_t                      client_opens;
	uint32_t                      d97d_hellos;
	uint32_t                      d97d_reopens;
	uint32_t                      d97d_reads;
	uint32_t                      d97d_pops;
	uint32_t                      d97d_writes;
	uint32_t                      d97d_success_mask;''')
sub('IOReturn\nAppleBasebandPCIUserClient::externalMethod','''/* A new SAHARA owner cannot consume a HELLO already read by its predecessor.
 * Only restart the unfinished first handshake, never an active transfer. */
static inline bool
d97d_retry_hello(bool fresh, bool ready, int32_t stage, unsigned phase)
{
	return fresh && !ready && stage == HAKIOS_BB_EXEC_SBL &&
	    phase == HAKIOS_BB_SAHARA_WAIT_HELLO_RESP;
}

IOReturn
AppleBasebandPCIUserClient::externalMethod''')
sub('''		if (ch->owner == nullptr || ch->owner == this) {
			ch->owner = this;''','''		if (ch->owner == nullptr || ch->owner == this) {
			bool retry = d97d_retry_hello(ch->owner == nullptr, g_bb->modem_ready,
			    g_bb->bootstage, (unsigned)g_bb->sahara.phase);
			ch->owner = this;
			if (fChannel < 32U) g_bb->d97d_success_mask |= 1U << fChannel;''')
sub('''(g_bb->pbl_image_sent || g_bb->sahara.phase == HAKIOS_BB_SAHARA_IDLE)) {
				g_bb->pbl_image_sent = false;''','''(g_bb->pbl_image_sent || g_bb->sahara.phase == HAKIOS_BB_SAHARA_IDLE || retry)) {
				if (retry && !g_bb->pbl_image_sent) {
					g_bb->d97d_reopens++;
					hakios_bb_sahara_init(&g_bb->sahara, g_bb->sahara.image_id);
				}
				g_bb->d97d_hellos++;
				g_bb->pbl_image_sent = false;''')
sub('''	case 2U: /* write */
		return handleWrite(args);

	case 3U: /* read */
		return handleRead(args);''','''	case 2U: /* write */
		if (fChannel == HAKIOS_BB_CH_SAHARA)
			(void)__atomic_fetch_add(&g_bb->d97d_writes, 1U, __ATOMIC_RELAXED);
		return handleWrite(args);

	case 3U: /* read */
		if (fChannel == HAKIOS_BB_CH_SAHARA)
			(void)__atomic_fetch_add(&g_bb->d97d_reads, 1U, __ATOMIC_RELAXED);
		return handleRead(args);''')
sub('frame = bb_ch_pop_locked(c);','''frame = bb_ch_pop_locked(c);
			if (c == HAKIOS_BB_CH_SAHARA && frame.data) g_bb->d97d_pops++;''')
sub('bb_frame frame = bb_ch_pop_locked(fChannel);','''bb_frame frame = bb_ch_pop_locked(fChannel);
	if (fChannel == HAKIOS_BB_CH_SAHARA && frame.data) g_bb->d97d_pops++;''')
sub('unsigned sahara = (unsigned)g_bb->sahara.phase;', '''unsigned sahara = (unsigned)g_bb->sahara.phase;
	const bb_channel_queue *q = &g_bb->ch[HAKIOS_BB_CH_SAHARA];
	unsigned opened = g_bb->d97d_success_mask, opens = q->opens, pending = q->count;
	unsigned incoming = q->frames_in, outgoing = q->frames_out, dropped = q->frames_dropped;
	unsigned hellos = g_bb->d97d_hellos, retries = g_bb->d97d_reopens, pops = g_bb->d97d_pops;
	unsigned last = g_bb->sahara.last_cmd, owned = q->owner ? 1U : 0U;''')
sub('''	snprintf(line, sizeof(line), "D96j local phase=''',r'''	snprintf(line, sizeof(line), "D97d sahara phase=%u opened=%x opens=%u owner=%u hello=%u retries=%u reads=%u pops=%u writes=%u in=%u out=%u queued=%u dropped=%u last=%u\n",
	    phase, opened, opens, owned, hellos, retries,
	    __atomic_load_n(&g_bb->d97d_reads, __ATOMIC_RELAXED), pops,
	    __atomic_load_n(&g_bb->d97d_writes, __ATOMIC_RELAXED), incoming, outgoing, pending, dropped, last);
	loader_log_line(line);
	snprintf(line, sizeof(line), "D96j local phase=''')
P(name).write_text(s)
P(name+'.patch').write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+name,'b/'+name)))
x=(base/'build97c.py').read_text().replace('97c','97d').replace('97b','97c').replace('cc85ed1f9fc278afc7803c20a676f9c389d9f1d5a053e82100f275a2523b26c5',json.loads((base/'verified97c.json').read_bytes())['kernel'])
x=x[:x.index(' if f.name.startswith')]+""" built=P(cc(('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo','iokit/Kernel/'+f.name,f.read_text(),['-I',str(hdr),'-I',str(hdr/'dev')]))[1])
"""+x[x.index(' return built.replace'):]
P('build97d.py').write_text(x.replace('set(seq))==3','set(seq))==1').replace('1143 unchanged','1145 unchanged'))

