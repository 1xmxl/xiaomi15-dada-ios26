from pathlib import Path as P
def rep(a,b):
 global s
 assert s.count(a)==1,(s.count(a),a)
 s=s.replace(a,b)
f='hakios_dada_cpu.c'
s=P('orig',f).read_text()
marker='/*\n * Two-stage touch boost classification'
rep(marker,P('daily97.inc').read_text()+'\n'+marker)
rep('uint32_t high96[2]', '''const char *model97 = hakios_soc_device();
	const bool daily97 = model97 && !strcmp(model97,"dada") && nx789j;
	struct d97_idle idle97 = {0};
	uint32_t trim97 = 0, release97 = 0, paired97 = 0, loaded97[2] = {0}, limited97[2] = {0};
	uint32_t high96[2]''')
rep('uint32_t leeway_ms = dada_gov_dark_leeway_ms','bool pair97 = false;\n\t\tuint32_t leeway_ms = dada_gov_dark_leeway_ms')
rep('if (!dark_sleep && touch_boost_ms != 0 && redwood_touch_last != 0) {','uint64_t stamp = __atomic_load_n(&redwood_touch_last, __ATOMIC_ACQUIRE);\n\t\t\tif (!dark_sleep && touch_boost_ms != 0 && stamp) {')
rep('if (t_now >= redwood_touch_last) {','if (t_now >= stamp) {')
rep('t_now - redwood_touch_last','t_now - stamp')
marker='sleep_ms = dada_gov_sleep_ms_w46(sleep_ms, dark_sleep, compute_burst);'
rep(marker,marker+'''
			pair97 = daily97 && g_cpu_profile == 2 && g_gov_eff == 1 && !dark_sleep &&
			    sleep_ms == WINDOW_MS && !w10_touch && !cam_live_sleep && !cold_boot_boost &&
			    !compute_burst && !wake_grace_ticks && !gpu_sustained && gpu_bright_idle &&
			    !batt_therm_lvl && !gpu_ema && !last_gpu_busy && touch_boost_ms &&
			    cpu_demand_khz[0] < DADA_GOV_W17_PERF_DEM_MAX_KHZ &&
			    cpu_demand_khz[1] < DADA_GOV_W17_PRIME_DEM_MAX_KHZ &&
			    __atomic_load_n(&g_gov_boost_armed, __ATOMIC_ACQUIRE) &&
			    d97_pair(ticks, idle97.still_ms, temp, gpu_temp, batt_dc);
			if (pair97) sleep_ms = 2u * WINDOW_MS;''')
rep('if (!panel_dark && touch_boost_ms != 0 && redwood_touch_last != 0) {','uint64_t stamp97 = __atomic_load_n(&redwood_touch_last, __ATOMIC_ACQUIRE);\n\t\tif (!panel_dark && touch_boost_ms != 0 && stamp97) {')
rep('now - redwood_touch_last, &since','now < stamp97 ? 0 : now - stamp97, &since')
sub='''			uint64_t submits_now = (hakios_dada_gpu_total_submits != NULL) ? hakios_dada_gpu_total_submits() : gpu_submits_was;
			bool gpu_new_submit = (submits_now != gpu_submits_was);'''
rep(sub,'''			/* Keep the original late submission check before GPU idle entry. */
			if (hakios_dada_gpu_total_submits) {
				submits_now = hakios_dada_gpu_total_submits();
				gpu_new_submit = (submits_now != gpu_submits_was);
			}''')
marker='		bool boosted = (touch_stage != 0u);'
rep(marker,sub.replace('\t\t\t','\t\t')+'''
		if (daily97) {
			bool protect = domains != 2 || eff_mode != 1 || g_cpu_profile != 2 ||
			    short_sample || panel_dark || cam_live || panel_woken || wake_grace_ticks ||
			    cold_boot_boost || touch_woken || compute_burst || gpu_sustained || gpu_burst_woken ||
			    gburst_since_ns < DADA_GPU_BURST_CPU_WIN_NS_W23E || gpu_new_submit ||
			    !gpu_speeds || !hakios_dada_gpu_total_submits || !cpu_online_mask;
			uint32_t orig = touch_stage;
			touch_stage = d97_stage(&idle97, orig, touch_since_ns, protect, window_ms,
			    max_cpu_busy, busy_sum[0]+busy_sum[1], gpu_busy, gpu_ema);
			if (orig != touch_stage) {
				if (touch_stage) trim97 += window_ms;
				else release97 += window_ms;
			}
		}
'''+marker)
rep('span96 += window_ms;', '''span96 += window_ms;
				for (uint32_t d = 0; d < 2; d++) {
					if (busy[d] >= 850u) {
						loaded97[d] += window_ms;
						if (cap[d] < dom[d].top_sustained) limited97[d] += window_ms;
					}
				}''')
rep('\n\t\t\tticks++;\n','''
			ticks++;
			if (pair97 && window_ms > WINDOW_MS) {
				ticks++;
				paired97++;
			}
''')
marker='span96 = high96[0] = high96[1] = 0;'
rep(marker,r'''say("D97 trim_ms=%u release_ms=%u pairs=%u busy_ms=%u,%u heat_ms=%u,%u\n",
						    trim97,release97,paired97,loaded97[0],loaded97[1],limited97[0],limited97[1]);
						trim97 = release97 = paired97 = 0;
						loaded97[0] = loaded97[1] = limited97[0] = limited97[1] = 0;
						'''+marker)
P(f).write_text(s)
f='HakiosBaseband.cpp'
s=P('orig',f).read_text()
rep('bb_publish_svc(IOService *provider, uint32_t ch_idx = ~0U)','bb_publish_svc(IOService *provider, uint32_t ch_idx = ~0U, const char *client = nullptr)')
rep('ok = ok && svc->attach(provider);','''/* As on K90, publish the actual user-client class before service matching. */
	if (ok && client) ok = svc->setProperty(kIOUserClientClassKey, client);
	ok = ok && svc->attach(provider);''')
for svc,provider in [('AppleBaseband','res'),('AppleBasebandPCIControl','pci_parent'),('AppleIPAppender','res')]:
 rep(f'bb_publish_svc<{svc}>({provider})',f'bb_publish_svc<{svc}>({provider}, ~0U, "{svc}UserClient")')
rep('bb_publish_svc<AppleBasebandPCIInterface>(pci_parent, c)','bb_publish_svc<AppleBasebandPCIInterface>(pci_parent, c, "AppleBasebandPCIUserClient")')
P(f).write_text(s)
s=P('../dada-port96j/build96j.py').read_text().replace('96j','97').replace('96i','96j').replace('402d1579f983cc05346f8208be51a898f37e0099b8cb4c58cd540bc9a753aac2','5fd05535e31f8b3e1ceef121066fc10d1c73959bae34f2cda33aa807dcd41ba6').replace('==2\nassert link','==3\nassert link').replace('1144 unchanged','1143 unchanged')
rep(" built=P(cc((target,",''' opts=['-I',str(hdr),'-I',str(hdr/'dev')]
 if f.name=='hakios_dada_cpu.c':
  target='bsd/DEVELOPMENT/hakios_dada_cpu.o'
  opts=['-Xclang','-target-feature','-Xclang','+tlb-rmi','-I',str(root/'dada-port86/rm/patches/xnu-12377/added/bsd')]
 built=P(cc((target,''')
rep("f.read_text(),['-I',str(hdr),'-I',str(hdr/'dev')]","f.read_text(),opts")
P('build97.py').write_text(s)

