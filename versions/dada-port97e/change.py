from pathlib import Path as P
import json,difflib,shutil
d=P('../dada-port97d')
n='HakiosBaseband.cpp'
P('orig').mkdir(exist_ok=True)
shutil.copyfile(d/n,P('orig')/n)
s=old=(d/n).read_text()
def sub(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
sub('uint32_t                      d97d_success_mask;', '''uint32_t                      d97d_success_mask;
	bool                          d97e_registered;
	uint32_t                      d97e_starts[3];
	uint32_t                      d97e_errors, d97e_sent, d97e_sync;
	uint32_t                      d97e_early_close, d97e_slow_close;
	uint64_t                      d97e_open_ms;''')
sub('static void\nbb_reply_async(', 'static IOReturn\nbb_reply_async(')
sub('(void)HakiosBBAsyncHelper::deliver(ref, res, nullptr, 0U);\n\t\treturn;', 'return HakiosBBAsyncHelper::deliver(ref, res, nullptr, 0U);')
sub('(void)HakiosBBAsyncHelper::deliver(ref, res, vals, count);','return HakiosBBAsyncHelper::deliver(ref, res, vals, count);')
sub('(void)HakiosBBAsyncHelper::deliver(rd->ref, res, args, 1U);','''(void)HakiosBBAsyncHelper::deliver(rd->ref, res, args, 1U);
	/* Accepted asynchronous reads own their send right, including on abort. */
	IOUserClient::releaseAsyncReference64(rd->ref);''')
sub('if (g_bb->ch[fChannel].owner == this) {\n\t\tg_bb->ch[fChannel].owner = nullptr;', '''if (g_bb->ch[fChannel].owner == this) {
		if (fChannel == HAKIOS_BB_CH_SAHARA) {
			if (bb_now_ms() - g_bb->d97e_open_ms >= 4900U) g_bb->d97e_slow_close++;
			else g_bb->d97e_early_close++;
		}
		g_bb->ch[fChannel].owner = nullptr;''')
sub('ch->owner = this;\n\t\t\tif (fChannel < 32U)', '''if (!ch->owner && fChannel == HAKIOS_BB_CH_SAHARA)
				g_bb->d97e_open_ms = bb_now_ms();
			ch->owner = this;
			if (fChannel < 32U)''')
sub('/* A new SAHARA owner', '''namespace { static void d97e_publish_sahara(void); }

/* The method return transfers ownership. On a send error MIG cleans up. */
static IOReturn
d97e_start(uint32_t channel, IOExternalMethodArguments *args)
{
	bool track = channel == HAKIOS_BB_CH_SAHARA;
	if (!bb_is_async(args)) {
		if (track) (void)__atomic_fetch_add(&g_bb->d97e_sync, 1U, __ATOMIC_RELAXED);
		return kIOReturnSuccess;
	}
	if (track) {
		unsigned dir = (args->scalarInputCount && args->scalarInput && args->scalarInput[0] <= 1ULL)
		    ? (unsigned)args->scalarInput[0] : 2U;
		(void)__atomic_fetch_add(&g_bb->d97e_starts[dir], 1U, __ATOMIC_RELAXED);
	}
	IOReturn sent = bb_reply_async(args, kIOReturnSuccess, 0U);
	if (sent == kIOReturnSuccess) {
		IOUserClient::releaseAsyncReference64(args->asyncReference);
		if (track) (void)__atomic_fetch_add(&g_bb->d97e_sent, 1U, __ATOMIC_RELAXED);
	} else if (track) {
		(void)__atomic_fetch_add(&g_bb->d97e_errors, 1U, __ATOMIC_RELAXED);
	}
	return sent;
}

/* A new SAHARA owner''')
sub('''		if (bb_is_async(args)) {
			bb_reply_async(args, kIOReturnSuccess, 2U, img_len, 0ULL);
		}''','''		if (fChannel == HAKIOS_BB_CH_PBL && !g_bb->fake_boot)
			d97e_publish_sahara();
		if (bb_is_async(args)) {
			bb_reply_async(args, kIOReturnSuccess, 2U, img_len, 0ULL);
		}''')
sub('case 7U:  /* startChannelAsync(dir): MUST send 0-arg async completion (prevents th::init 5s timeout!) */','''case 7U: /* startChannelAsync(dir) */
		return d97e_start(fChannel, args);''')
sub('''	svc->registerService();
	return svc;''','''	if (ch_idx != HAKIOS_BB_CH_SAHARA || g_bb->fake_boot)
		svc->registerService();
	return svc;''')
sub('static uint32_t\nbb_count_servers_locked(','''/* The runtime retains the attached interface for the whole bridge lifetime.
 * Only match SAHARA after the first PBL sendImage, outside the bridge lock. */
static void
d97e_publish_sahara(void)
{
	AppleBasebandPCIInterface *svc = nullptr;
	IOLockLock(g_bb->lock);
	if (!g_bb->d97e_registered && g_bb->svc_ifaces[HAKIOS_BB_CH_SAHARA]) {
		g_bb->d97e_registered = true;
		svc = g_bb->svc_ifaces[HAKIOS_BB_CH_SAHARA];
	}
	IOLockUnlock(g_bb->lock);
	if (svc) svc->registerService();
}

static uint32_t
bb_count_servers_locked(''')
sub('''	for (uint32_t c = 0U; c < (uint32_t)HAKIOS_BB_CH_COUNT; c++) {
		rt->svc_ifaces[c] =''','''	/* Store the deferred interface before PBL can accept its first request. */
	for (uint32_t i = 0U; i < (uint32_t)HAKIOS_BB_CH_COUNT; i++) {
		uint32_t c = (i == HAKIOS_BB_CH_PBL) ? (uint32_t)HAKIOS_BB_CH_SAHARA :
		    ((i == HAKIOS_BB_CH_SAHARA) ? (uint32_t)HAKIOS_BB_CH_PBL : i);
		rt->svc_ifaces[c] =''')
sub('unsigned opened = g_bb->d97d_success_mask', '''unsigned slow = g_bb->d97e_slow_close, early = g_bb->d97e_early_close;
	unsigned visible = g_bb->d97e_registered ? 1U : 0U;
	unsigned opened = g_bb->d97d_success_mask''')
sub('snprintf(line, sizeof(line), "D97d sahara',r'''snprintf(line, sizeof(line), "D97e transport phase=%u visible=%u in=%u out=%u other=%u sync=%u sent=%u failed=%u short=%u long=%u\n",
	    phase, visible, __atomic_load_n(&g_bb->d97e_starts[0], __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->d97e_starts[1], __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->d97e_starts[2], __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->d97e_sync, __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->d97e_sent, __ATOMIC_RELAXED),
	    __atomic_load_n(&g_bb->d97e_errors, __ATOMIC_RELAXED), early, slow);
	loader_log_line(line);
	snprintf(line, sizeof(line), "D97d sahara''')
P(n).write_text(s)
P(n+'.patch').write_text(''.join(difflib.unified_diff(old.splitlines(True),s.splitlines(True),'a/'+n,'b/'+n)))
x=(d/'build97d.py').read_text().replace('97d','97e').replace('97c','97d').replace(json.loads(P('../dada-port97c/verified97c.json').read_bytes())['kernel'],json.loads((d/'verified97d.json').read_bytes())['kernel'])
P('build97e.py').write_text(x)


