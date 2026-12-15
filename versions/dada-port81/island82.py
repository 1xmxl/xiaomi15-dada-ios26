from mod82 import *
import tempfile
t=runpy.run_path(str(w/'kk/tools/tests/test-fb-island.py'))
g=t['header_case'].__globals__
g['KERNEL']=w
for height in [2622,2670]:
 g['HEADER_HARNESS']=t['HEADER_HARNESS'].replace('2622',str(height))
 if height==2670:
  h=g['HEADER_HARNESS']
  i=h.index('    struct fb_island_mask m = build(1156, 2510);');j=h.index('    /* mirrored',i)
  h=h[:i]+"""    struct fb_island_mask m = build(1200, 2670);
    assert(m.x0==412 && m.y0==42 && m.w==376 && m.h==110);
    check_against_reference(&m,"dada O3");
    assert(cov(&m,600,42)==255 && cov(&m,600,151)==255 && cov(&m,412,42)==0);
    assert(cov(&m,412,97)>10 && cov(&m,412,97)<40 && cov(&m,413,97)>240);
"""+h[j:]
  i=h.index('    /* mirrored');j=h.index('    double sum',i)
  h=h[:i]+h[i:j].replace('578','600').replace('1155','1199').replace('93','97')+h[j:]
  g['HEADER_HARNESS']=h.replace('(1156.0 / 1206) * (2510.0 / 2670)','(1200.0 / 1206) * (2670.0 / 2670)')
 with tempfile.TemporaryDirectory() as temp:
  p=Path(temp)
  r=t['header_case'](p,'island')
  print(r.stdout, r.stderr[:350]);assert r.returncode==0
  if height==2622:
   run=g['run'];g['run']=lambda a,**kw:run(a+(['-nostdinc++'] if 'c++' in a else []),**kw);t['freestanding'](p);g['run']=run
