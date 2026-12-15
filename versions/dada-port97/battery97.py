from pathlib import Path as P
f='redwood_adsp.c'
s=P('orig',f).read_text()
a='static void\nbattmgr_thread('
if a not in s:a=s[s.rindex('static ',0,s.index('bool xiaomi_mca =')):s.index('\n{',s.rindex('static ',0,s.index('bool xiaomi_mca =')))]
print(a)
assert s.count(a)==1 and 'battmgr' in a and 'thread' in a
s=s.replace(a,'''/* Xiaomi MCA gives whole degrees, Qualcomm BATTMGR gives hundredths.
 * Keep the last valid thermal sample across partial charge-manager reads. */
static int32_t
d97_mca_temperature(int32_t previous, bool valid, uint32_t deg)
{
	return valid && deg > 0u && deg < 100u ? (int32_t)deg * 10 : previous;
}

'''+a)
a='''bool good = mca_get(MCA_PACK_VBAT, &mv) && mca_get(MCA_PACK_IBAT, &ma) && mca_get(MCA_PACK_TBAT, &deg) &&
		    mca_get(MCA_CHG_STATUS, &status);'''
assert s.count(a)==1
s=s.replace(a,'''bool electrical = mca_get(MCA_PACK_VBAT, &mv) && mca_get(MCA_PACK_IBAT, &ma);
		bool temperature = mca_get(MCA_PACK_TBAT, &deg);
		bool good = electrical && temperature && deg > 0 && deg < 100 &&
		    mca_get(MCA_CHG_STATUS, &status);
		lck_mtx_lock(&battmgr_lock);
		battmgr.raw_batt_deci_c = d97_mca_temperature(battmgr.raw_batt_deci_c, temperature, deg);
		lck_mtx_unlock(&battmgr_lock);''')
P(f).write_text(s)
p=P('build97.py')
s=p.read_text().replace('==4\nassert link','==5\nassert link').replace('1142 unchanged','1141 unchanged')
p.write_text(s)
