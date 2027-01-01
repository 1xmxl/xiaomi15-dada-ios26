# Exact bytes shared by init generation, packaging and the independent readback.
NORMAL=3630
DIAG=3663
PO='/redwood/lib/po.dylib SpringBoard PosterBoard CollectionsPoster GradientPosterExtension KaleidoscopePoster AegirPoster Unity2025Poster UnityPoster WeatherPoster PridePosterExtension MonogramPosterExtension MercuryPosterExtension EmojiPosterExtension ClockPosterExtension PhotosPosterProvider'
SHA=('4509042b7dae2ac4e0b82150fb9bdabec45e233aa93a584b2d84f78a8667ce7b',
     '8782cf802d7c7de9e9cf936508fe1ff4ba11c56e00361a61b66a6b5d1c912a45')
def validate(raw,active):
    import hashlib
    assert len(raw)==(DIAG if active else NORMAL) and len(raw)<4095
    assert hashlib.sha256(raw).hexdigest()==SHA[int(active)]
    entries=[x.split() for x in raw.replace(b'\n',b';').split(b';') if x.strip()]
    assert [x for x in entries if x[0]==b'/redwood/lib/po.dylib']==[PO.encode().split()]
    assert len(set(PO.split()[1:]))==15
    lengths=[]
    for name in {n for x in entries for n in x[1:]}:
        paths=[x[0] for x in entries if name in x[1:]]
        assert len(paths)==len(set(paths))
        size=len(b'DYLD_INSERT_LIBRARIES='+b':'.join(paths))+1
        assert size<=512
        lengths.append(size)
    assert max(lengths)==344
    print('PASS profile',active,len(raw),SHA[int(active)],'max env',max(lengths))
def init_header():
    return '''#pragma once
static int diag_valid113(long n) { return n==%d && n<4095; }
static int normal_valid113(long n) { return n==%d && n<4095; }
'''%(DIAG,NORMAL)
