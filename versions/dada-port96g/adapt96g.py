from pathlib import Path as P
import re,shutil,json,hashlib
base=P('../dada-port96f')
name='hakios_nx789j_modem.c'
P('orig').mkdir(exist_ok=True)
shutil.copyfile(base/name,P('orig')/name)
for f in ['test.py','test_guard.c','HakiosBaseband.cpp','hakios_dada_wifi.c']:shutil.copyfile(base/f,f)
s=(base/name).read_text()
def one(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
# Scan directly by ID in the live path. Keep inventory enumeration separate.
one('smem_scan_items_ro(const','smem_scan_filtered_ro(const')
one('uint32_t *free_bytes_out)\n{','uint32_t *free_bytes_out, uint32_t wanted)\n{')
one('hdr.free_uncached > hdr.size || hdr.free_cached > hdr.size)', '''hdr.size > smem_sz - part_off || hdr.free_uncached < sizeof(hdr) ||
	    hdr.free_uncached > hdr.free_cached || hdr.free_cached > hdr.size)''')
a=s.index('static unsigned\nsmem_scan_filtered_ro')
b=s.index('static const struct mpss_smem_item *',a)
t=s[a:b]
x=t.index('\t\tif (count < max)')
y=t.index('\t\tat += adv;',x)
t=t[:x]+'''		uint32_t room = hdr.free_uncached - at - (uint32_t)sizeof(ent);
		if (ent.padding_header > room || ent.size > room - ent.padding_header) {
			break;
		}
		uint32_t adv = (uint32_t)sizeof(ent) + ent.padding_header + ent.size;
		if (wanted == ~0U || wanted == ent.item) {
			if (count < max) {
				out[count].item = ent.item;
				out[count].offset = part_off + at + (uint32_t)sizeof(ent) + ent.padding_header;
				out[count].size = ent.size - ent.padding_data;
			}
			count++;
			if (wanted != ~0U) return count;
		}
'''+t[y:]
t=t.replace('cacheline == 0 ||','cacheline == 0 || cacheline > hdr.size ||')
x=t.index('\t\tif (count < max)',t.index('step_back ='))
y=t.index('\t\tif (ent.size + step_back > at)',x)
t=t[:x]+'''		if (ent.size > at - hdr.free_cached) break;
		if (wanted == ~0U || wanted == ent.item) {
			if (count < max) {
				out[count].item = ent.item;
				out[count].offset = part_off + at - ent.size;
				out[count].size = ent.size - ent.padding_data;
			}
			count++;
			if (wanted != ~0U) return count;
		}
'''+t[y:]
s=s[:a]+t+'''static unsigned
smem_scan_items_ro(const volatile uint8_t *base, uint32_t smem_sz,
    uint32_t part_off, uint32_t cacheline, struct mpss_smem_item *out, unsigned max,
    uint32_t *free_bytes_out)
{
	return smem_scan_filtered_ro(base, smem_sz, part_off, cacheline, out, max, free_bytes_out, ~0U);
}

'''+s[b:]
a=s.index('\tstruct mpss_smem_item *list;',s.index('\nmpss_smem_find_item('))
b=s.index('\n}',a)
s=s[:a]+'''	struct mpss_smem_item hit = { 0 };
	if (size_out) *size_out = 0;
	if (item_id > 0xffffU) return 0;
	for (unsigned p = 0; p < 2; p++) {
		uint32_t cl = 0, psz = 0;
		uint32_t part = smem_find_partition_ro(base, smem_sz, pairs[p][0], pairs[p][1], &cl, &psz);
		if (part && smem_scan_filtered_ro(base, smem_sz, part, cl, &hit, 1, NULL, item_id)) {
			if (size_out) *size_out = hit.size;
			return hit.offset;
		}
	}
	return 0;'''+s[b:]
one('\tfor (uint32_t a = 0; a < (uint32_t)sizeof(struct mpss_smp2p_item); a += 4U) {','''	if (sz < sizeof(struct mpss_smp2p_item) || (off & 3U) || off > smem_sz || sz > smem_sz - off) {
		say("D96g rejected SMP2P output size=%u\\n", sz);
		return 0;
	}
	for (uint32_t a = 0; a < (uint32_t)sizeof(struct mpss_smp2p_item); a += 4U) {''')
one('static void\nmpss_smp2p_handle_ack(','''/* Inbound SMP2P only. Read no bytes outside item 435, even on shutdown. */
static unsigned
d96g_snapshot(const volatile uint8_t *base, uint32_t bytes, uint32_t off, uint32_t len,
    struct mpss_smp2p_item *w)
{
	memset(w, 0, sizeof(*w));
	if (!off) return 1;
	if (len < SMP2P_OFF_NAME(0) || off > bytes || len > bytes - off) return 2;
	uint32_t copy = len < sizeof(*w) ? len : (uint32_t)sizeof(*w);
	if (!smem_peek_ro(base, bytes, off, w, copy)) return 2;
	if (w->magic != SMP2P_MAGIC || (w->version & 0xffU) != SMP2P_VER_1) return 3;
	if (w->local != SMEM_HOST_MPSS || w->remote != SMEM_HOST_APPS) return 4;
	if (!w->total || w->total > 16U || w->valid > w->total ||
	    SMP2P_OFF_NAME(w->total) > copy) return 5;
	return 0;
}

static void
mpss_smp2p_handle_ack(''')
a=s.index('\nmpss_m1_run(')
t=s[a:]
t,n=re.subn(r'smp2p_in_off != 0U && (?:smp2p_in_sz >= sizeof\((?:prev_w|in_w)\) && )?\s*smem_peek_ro\(\(const volatile uint8_t \*\)smem_va, smem_sz, smp2p_in_off, &(\w+), sizeof\(\1\)\) &&\s*\1.magic == SMP2P_MAGIC'.replace('&& ','&&\\s*'),r'd96g_snapshot((const volatile uint8_t *)smem_va, smem_sz, smp2p_in_off, smp2p_in_sz, &\1) == 0U',t)
assert n==5,n
s=s[:a]+t
one('\t\tuint64_t next_wait_log_ms = 1000ULL;', '''		uint64_t next_wait_log_ms = 1000ULL;
		uint32_t diag_last = ~0U, diag_count = 0U;
		uint64_t diag_next = 0ULL;
		say("D96g handshake ipa=%u wait=%u aop=%u out=%u\\\\n", ipa_en ? 1U : 0U,
		    MPSS_L2_READY_WAIT_MS, aop_on ? 1U : 0U, smp2p_out_off != 0U ? 1U : 0U);'''.replace('\\\\n','\\n'))
one('''			if (d96g_snapshot((const volatile uint8_t *)smem_va, smem_sz, smp2p_in_off, smp2p_in_sz, &in_w) == 0U) {
				bool cur_rdone''','''			unsigned snap = d96g_snapshot((const volatile uint8_t *)smem_va,
			    smem_sz, smp2p_in_off, smp2p_in_sz, &in_w);
			uint64_t elapsed = now_ms() - t_boot;
			int slave = snap ? -1 : smp2p_find_entry(&in_w, "slave-kernel");
			int ipa_idx = snap ? -1 : smp2p_find_entry(&in_w, "ipa");
			uint32_t sv = slave < 0 ? 0U : in_w.entry[slave].value;
			uint32_t diag = snap | ((uint32_t)(slave + 1) << 8) | ((sv & 0xffU) << 16);
			if (diag_count < 16U && (diag != diag_last || elapsed >= diag_next)) {
				say("D96g rx ms=%u status=%u bytes=%u version=%u valid=%u total=%u slave=%d state=0x%x ipa=%d\\\\n",
				    (uint32_t)elapsed, snap, smp2p_in_sz, in_w.version & 0xffU, (unsigned)in_w.valid,
				    (unsigned)in_w.total, slave, sv, ipa_idx);
				diag_count++;
				diag_last = diag;
				diag_next = elapsed + 2000ULL;
			}
			if (snap == 0U) {
				bool cur_rdone'''.replace('\\\\n','\\n'))
one('if (ok_rails != (uint32_t)(sizeof(rf_rails) / sizeof(rf_rails[0]))) {\n\t\t\t\tsay("mpss-m1:', '{\n\t\t\t\tsay("mpss-m1:')
P(name).write_text(s,newline='\n')
print('updated',n)
