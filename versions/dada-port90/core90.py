from pathlib import Path
s=Path("build90.py").read_text()
exec(s[:s.index("for n in ['MiniFramebufferIsland")].replace("+'90-kernel'", "+'91-kernel'").replace("'90-kernel'","'91-kernel'").replace("root/'dada-port89/", "root/'dada-port90/"))
old90=Path('merged.json').read_bytes()
p0=Path('psci-base.c').read_text()
u0=(root/'dada-port85/p82/redwood_ufs.c').read_text()
g0=(prev/'hakios_dada_cpu.c').read_text()
ref=Path('donor-ufs.c').read_text()
def section(x,start,end):
 i=x.index(start)
 return x[i:x.index(end,i)]
hooks=ref[ref.index('bool redwood_ufs_core0_is_suspended(void);'):ref.index('\n}',ref.index('if (last_err) *last_err = ufs_page->loader_native.core0_last_err;'))+3]
def hook(src,name):
 decl=re.search(r'(?:bool|void) '+name+r'\([^;]+\);',hooks).group()
 return re.sub('^#define '+name+' .*$', 'extern '+decl[:-1]+' __attribute__((weak));',src,flags=re.M)
p=hook(hook(p0,'redwood_ufs_core0_is_suspended'),'redwood_ufs_set_c0_xnu_idle')
g=hook(g0,'redwood_ufs_core0_stats')
u=u0.replace('#include <pexpert/pexpert.h>','#include <pexpert/pexpert.h>\n#include <pexpert/device_tree.h>')
def mailbox(z):
 return section(z,'\t\tvolatile uint32_t take_back;', '\n};')
u=u.replace(mailbox(u),mailbox(ref))
assert u.count('volatile uint32_t core0_idle_mode;')==1
u=u.replace('static volatile struct loader_block *ufs_page;','''static volatile struct loader_block *ufs_page;
/* The old loader also uses v3 but leaves these lines padded. Require a positive capability. */
static uint32_t core0_idle_cap;
_Static_assert(__builtin_offsetof(struct loader_block, kernel_native) -
    __builtin_offsetof(struct loader_block, loader_native) == 128, "mailbox offsets");
_Static_assert(sizeof(struct loader_block) == __builtin_offsetof(struct loader_block, kernel_native) + 128, "mailbox size");
static inline bool
core0_has_idle_mailbox(void)
{
	return __atomic_load_n(&core0_idle_cap, __ATOMIC_ACQUIRE) != 0u && ufs_page != NULL;
}
'''+hooks.replace('ufs_page != NULL','core0_has_idle_mailbox()').replace('if (ufs_page == NULL)', 'if (!core0_has_idle_mailbox())'))
u=u.replace('\tufs_parts = ufs_page->parts;', '''	{
		DTEntry chosen;
		const void *prop = NULL;
		unsigned int length = 0;
		uint32_t mode = 0;
		if (SecureDTLookupEntry(NULL, "/chosen", &chosen) == kSuccess &&
		    SecureDTGetProperty(chosen, "hakios,core0-idle", &prop, &length) == kSuccess &&
		    prop != NULL && length == sizeof(mode)) {
			memcpy(&mode, prop, sizeof(mode));
			if (mode == 1u || mode == 2u) {
				__atomic_store_n(&core0_idle_cap, mode, __ATOMIC_RELEASE);
			}
		}
	}
	ufs_parts = ufs_page->parts;''')
assert u.count('hakios,core0-idle')==1
assert g[g.index('static bool\ndada_uses_rm_governor'):]==g0[g0.index('static bool\ndada_uses_rm_governor'):]
units=[]
for name,x,y,incs in [('bsd/dev/redwood_ufs.c',u0,u,[]),('osfmk/arm64/psci_smp.c',p0,p,['-I',str(root/'dada-port87/donor')]),('bsd/dev/hakios_dada_cpu.c',g0,g,['-I',str(rm/'added/bsd')])]:
 diff(Path(name).name,x,y)
 units.append(Path(cc((name.split('/')[0]+'/DEVELOPMENT/'+Path(name).stem+'.o',name,y,incs))[1]))
for unit in units:
 syms=sp.check_output(['llvm-nm',unit],text=True)
 assert 'redwood_ufs_core0_' in syms
b=Path('../dada-port85/build85.py').read_text()
exec(b[b.index('def link('):b.index("link('display'")].replace("target=='cell'","target=='joined'").replace("+'85-kernel'","+'91-kernel'").replace("if f.name not in names","if f.name.removeprefix('port85-') not in names"))
link('joined',units)
assert old90==Path('merged.json').read_bytes()
assert len(Path('joined.filelist').read_text().splitlines())==1146

