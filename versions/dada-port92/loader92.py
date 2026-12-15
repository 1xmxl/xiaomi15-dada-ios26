from pathlib import Path as P
import difflib
b=P('base.c').read_text().splitlines(True)
d=P('../dada-port90/loader.c').read_text().splitlines(True)
def donor(i,j):return ''.join(d[i-1:j])
def edit(i,j,txt):
 b[i-1]=txt
 for n in range(i,j):b[n]=''
def after(i,txt):b[i-1]+=txt
assert 'block_poll(void)' in b[2492] and 'kernel_mpidr' in b[4200]
after(825,donor(1182,1182)+donor(1187,1190)+donor(1194,1198))
after(1025,donor(1401,1408))
after(1760,donor(2568,2577))
after(1766,donor(2584,2585))
after(1768,donor(2589,2593))
edit(2492,2492,'static int\n')
for n in range(2493,2587):
 if b[n-1].strip()=='return;':edit(n,n,'\t\treturn 0;\n')
after(2589,'\treturn 1;\n')
after(2669,'\nstatic int usb_is_active(void);\n'+donor(2996,3012)+donor(3024,3082)+donor(5331,5667).replace('!plat_is_sm8750(PLAT)','PLAT != &platform_dada')+'\n')
edit(2683,2686,donor(5681,5696))
after(2750,donor(5760,5768))
edit(2790,2808,donor(5812,5966))
edit(2812,2815,donor(5970,5981))
after(3699,'\tcore0_idle_requested = 0u; /* only an explicitly paired payload may request OSI */\n')
after(3703,donor(6924,6927))
after(3734,'\tcore0_idle_prepare(this_mpidr, kernel_mpidr);\n')
after(3917,donor(7171,7173).replace('core0_psci_feat_ok ?', 'core0_psci_feat_ok && !usb_is_active() ?'))
after(4204,'\t\t\t\tcore0_idle_restore_pc("a kernel that did not start");\n')
after(4232,'\tcore0_idle_restore_pc("the kernel came back");\n')
after(4318,'static int usb_is_active(void) { return USB != NULL; }\n')
exec(P('handoff.py').read_text())
out=''.join(b)
P('dada92.c').write_text(out)
P('loader92.patch').write_text(''.join(difflib.unified_diff(P('base.c').read_text().splitlines(True),out.splitlines(True),'base.c','dada92.c')))



