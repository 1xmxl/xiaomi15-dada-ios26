from pathlib import Path as P
import json,difflib,shutil
d=P('../dada-port97e')
n='HakiosBaseband.cpp'
P('orig').mkdir(exist_ok=True)
shutil.copyfile(d/n,P('orig')/n)
s=old=(d/n).read_text()
def sub(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
sub('uint32_t                      d97d_success_mask;', '''uint32_t                      d97d_success_mask;
	uint32_t                      d97f_remaining, d97f_requests, d97f_chunks, d97f_done, d97f_error;''')
sub('/* ---- Host channel write dispatcher', '''/* K90 23G90 boot exchange. Consume only the requested RAM chunk and never
 * persist it or pass its contents to the physical modem. Lock held. */
static void
d97f_store32(uint8_t *p, uint32_t x)
{
	for (unsigned i = 0; i < 4; i++) p[i] = (uint8_t)(x >> (8U * i));
}

static void
d97f_start(hakios_bb_runtime *rt, struct hakios_bb_sahara_out *out)
{
	rt->d97f_remaining = 0;
	hakios_bb_sahara_start(&rt->sahara, out);
	if (out->count == 1 && out->len[0] == 48)
		d97f_store32(out->pkt[0] + 16, 0U);
}

static void
d97f_receive(hakios_bb_runtime *rt, const uint8_t *data, uint32_t len,
    struct hakios_bb_sahara_out *out)
{
	struct hakios_bb_sahara_state *st = &rt->sahara;
	out->count = 0;
	if (rt->d97f_remaining) {
		if (!data || !len || len > rt->d97f_remaining ||
		    st->phase != HAKIOS_BB_SAHARA_WAIT_HELLO_RESP) {
			rt->d97f_remaining = 0;
			st->phase = HAKIOS_BB_SAHARA_FAILED;
			rt->d97f_error++;
			return;
		}
		rt->d97f_remaining -= len;
		if (rt->d97f_remaining) return;
		uint8_t *p = out->pkt[0];
		d97f_store32(p, HAKIOS_BB_SAHARA_CMD_END_IMAGE_TX);
		d97f_store32(p + 4, 16U);
		d97f_store32(p + 8, st->image_id);
		d97f_store32(p + 12, 0U);
		out->len[0] = 16U;
		out->count = 1;
		st->phase = HAKIOS_BB_SAHARA_WAIT_DONE;
		rt->d97f_chunks++;
		return;
	}
	const unsigned before = (unsigned)st->phase;
	if (!data || len < 8U || data[6] || data[7] || ((uint32_t)data[4] | ((uint32_t)data[5] << 8)) != len ||
	    (before == HAKIOS_BB_SAHARA_WAIT_DONE && data[0] == HAKIOS_BB_SAHARA_CMD_DONE && len != 8U)) {
		st->phase = HAKIOS_BB_SAHARA_FAILED;
		rt->d97f_error++;
		return;
	}
	(void)hakios_bb_sahara_rx(st, data, len, out);
	if (st->phase == HAKIOS_BB_SAHARA_FAILED) rt->d97f_error++;
	if (before == HAKIOS_BB_SAHARA_WAIT_HELLO_RESP &&
	    st->phase == HAKIOS_BB_SAHARA_WAIT_DONE &&
	    st->host_mode == HAKIOS_BB_SAHARA_MODE_IMG_PENDING) {
		uint8_t *p = out->pkt[0];
		d97f_store32(p, HAKIOS_BB_SAHARA_CMD_READ_DATA);
		d97f_store32(p + 4, 20U);
		d97f_store32(p + 8, st->image_id);
		d97f_store32(p + 12, 0U);
		d97f_store32(p + 16, 4096U);
		out->len[0] = 20U;
		out->count = 1;
		st->phase = HAKIOS_BB_SAHARA_WAIT_HELLO_RESP;
		rt->d97f_remaining = 4096U;
		rt->d97f_requests++;
	}
	if (before == HAKIOS_BB_SAHARA_WAIT_DONE && st->phase == HAKIOS_BB_SAHARA_FINISHED)
		rt->d97f_done++;
}

/* ---- Host channel write dispatcher''')
sub('(void)hakios_bb_sahara_rx(&g_bb->sahara, data, len, &sahara_out);','d97f_receive(g_bb, data, len, &sahara_out);')
sub('hakios_bb_sahara_start(&g_bb->sahara, &sahara_out);','d97f_start(g_bb, &sahara_out);')
sub('hakios_bb_sahara_init(&g_bb->sahara, 0x15U);','g_bb->d97f_remaining = 0;\n\t\t\thakios_bb_sahara_init(&g_bb->sahara, 0x15U);')
sub('bool retry = d97d_retry_hello(ch->owner == nullptr, g_bb->modem_ready,','bool retry = !g_bb->d97f_remaining && d97d_retry_hello(ch->owner == nullptr, g_bb->modem_ready,')
sub('static void\nd97f_receive(','''static void
d97f_abandon(hakios_bb_runtime *rt)
{
	if (!rt->d97f_remaining) return;
	rt->d97f_remaining = 0;
	rt->d97f_error++;
	hakios_bb_sahara_init(&rt->sahara, rt->sahara.image_id);
}

static void
d97f_receive(''')
sub('if (bb_now_ms() - g_bb->d97e_open_ms >= 4900U)', '''d97f_abandon(g_bb);
			if (bb_now_ms() - g_bb->d97e_open_ms >= 4900U)''')
sub('unsigned slow = g_bb->d97e_slow_close', '''unsigned requests = g_bb->d97f_requests, left = g_bb->d97f_remaining;
	unsigned chunks = g_bb->d97f_chunks, done = g_bb->d97f_done, errors = g_bb->d97f_error;
	unsigned slow = g_bb->d97e_slow_close''')
sub('snprintf(line, sizeof(line), "D97e transport',r'''snprintf(line, sizeof(line), "D97f exchange phase=%u requests=%u left=%u chunks=%u done=%u errors=%u\n",
	    phase, requests, left, chunks, done, errors);
	loader_log_line(line);
	snprintf(line, sizeof(line), "D97e transport''')
P(n).write_text(s)
P(n+'.patch').write_text(''.join(difflib.unified_diff(old.splitlines(True),s.splitlines(True),'a/'+n,'b/'+n)))
x=(d/'build97e.py').read_text().replace('97e','97f').replace('97d','97e').replace(json.loads(P('../dada-port97d/verified97d.json').read_bytes())['kernel'],json.loads((d/'verified97e.json').read_bytes())['kernel'])
P('build97f.py').write_text(x)

