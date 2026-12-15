from pathlib import Path as P
import difflib,shutil,runpy
runpy.run_path('align97a.py')
name='MiniIOSurface.cpp'
src=P('../dada-port90')/name
shutil.copyfile(src,P('orig')/name)
s=src.read_text()
a='\ts->kbase = (uint8_t *) s->memory->getBytesNoCopy();'
b='\tsh->seed = 1;\n'
assert s.count(a)==s.count(b)==1
t=s.replace(b,'').replace(a,a+'''
	/* The snapshot and the published surface start at the same generation.
	 * The producer can reuse its scratch pixels before the first GPU import. */
	s->shared()->seed = 1;''')
assert t.index('s->shared()->seed = 1;')<t.index('s->snapshotSeed = s->shared()->seed;')<t.index('gSurfaceTable[sid] = s;')
P(name).write_text(t)
P('surface.patch').write_text(''.join(difflib.unified_diff(s.splitlines(True),t.splitlines(True),'a/'+name,'b/'+name)))
f=P('build97a.py')
u=f.read_text().replace(" if f.name=='hakios_dada_touch.c':"," if f.name=='MiniIOSurface.cpp':\n  target='iokit/DEVELOPMENT/MiniIOSurface.cpo'\n  opts=[]\n if f.name=='hakios_dada_touch.c':").replace('==1\nassert link','==2\nassert link').replace('1145 unchanged','1144 unchanged')
f.write_text(u)
