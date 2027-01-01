"""Independent on-disk readback. This file never opens a device or invokes a launcher."""
from pathlib import Path
import hashlib,struct,zlib,uuid
w=Path(__file__).resolve().parent
b=w.parent
root=b.parent
out=root/'V116'
assert b==Path('F:/15ios/v116-build')
def sha(x):return hashlib.sha256(x).hexdigest()
def v(name):return (out/name).read_bytes()
def u32(a,i):return int.from_bytes(a[i:i+4],'little')
def xnup(blob):
    assert blob[:4]==b'XNUP' and u32(blob,4)==len(blob)-8
    off=8;parts={}
    while off+24<=len(blob):
        k,n,flags=struct.unpack_from('<16sII',blob,off)
        off+=24
        if not k[0]:
            assert not any(k) and not n and not flags and off==len(blob)
            return parts
        key=k.split(b'\0')[0]
        assert k==key.ljust(16,b'\0') and key not in parts and not flags and n and n<=len(blob)-off
        parts[key]=blob[off:off+n]
        off+=n
        assert not any(blob[off:off+(-n%16)])
        off+=-n%16
    raise ValueError('missing XNUP terminator')
def loader(raw):
    assert raw[:8]==b'ANDROID!' and u32(raw,40)==4
    n=u32(raw,8)
    z=zlib.decompressobj(31);fw=z.decompress(raw[4096:4096+n])
    dt=z.unused_data
    assert z.eof and dt[:4]==bytes.fromhex('d00dfeed')
    assert int.from_bytes(fw[16:24],'little')==len(fw)
    offset=fw.index(b'XNUP')
    assert offset==0x3000b0
    loader=xnup(fw[offset:])
    assert set(loader)=={b'loader.efi',b'usb'} and loader[b'usb']==b'1\0'
    pe=loader[b'loader.efi']
    assert pe[:2]==b'MZ' and pe[u32(pe,60):][:6]==b'PE\0\0\x64\xaa'
    end=4096+n+(-n%4096)
    assert not any(raw[4096+n:end]) and len(raw)-end==8192
    return (raw[:8]+raw[12:4096],fw[:16]+fw[24:offset],dt,raw[end:]),pe
base=None
for name in ('dada92-usb.img','dada108-extra.img','dada115-autoboot.img'):
    data=v(name);parts,pe=loader(data)
    if base is None:base=parts
    assert base==parts
    if name.startswith('dada115'):
        assert pe==(b/'dada115.efi').read_bytes()
        assert b'D115 DADABOOT verified' in pe and b'D115 Dual32 partition identity mismatch' in pe
        for guid in ('3a4d646b-d2ce-54c3-aca4-5563632a5942','78489b2c-cfd5-5bea-809e-ad86a0adf1a9'):
            assert uuid.UUID(guid).bytes_le in pe
    else:assert data==(root/'V114'/name).read_bytes()
    print('PASS Android v4 + gzip/DTB/shim + inner XNUP + ARM64 EFI',name,len(pe),sha(data))
src=(b/'dada115.c').read_text('utf8')
orig=(b/'dada108.c').read_text('utf8')
from build_auto115 import generate
assert src==generate(orig)
assert orig== (root/'v114-build/dada108.c').read_text('utf8')
for key in ('block_is_darwin(', 'core0_idle_prepare(', 'wdt_arm('):
    def func(s):return s[s.index('\n'+key):s.index('\n}',s.index('\n'+key))]
    assert func(src)==func(orig)
disk=(w/'autoboot115.inc').read_text('utf8')
assert 'write_blocks' not in disk and 'write_blocks' not in (w/'disk115.h').read_text('utf8')
assert src.index('int mode108=mode115')<src.index('if (mode108<0 || !choose_window(&pi))')
assert '5000192' not in src+disk and '0x03f00000' not in disk
assert 'BLOCK_PART_GPT_CRC' in (w/'disk115.h').read_text('utf8')
assert b'D115 RAM released=' in v('radio103-dual32-kernel')
for f in ['scene114.h','scene114.m','inject_poster26.c','dada_window.h','dada_ranges.h','dada_perf.h','motion111.h','poll112.h']:
    assert (root/'work/v114'/f).read_bytes()==(w/f).read_bytes()
act=v('activity-v103.dylib')
assert (b/'activity/control114.dylib').read_bytes()==(root/'V114/activity-v103.dylib').read_bytes()
assert b'proc=Preferences phase=' in act and b'UIApplicationWillTerminateNotification' in act
assert (b/'activity/inject26.c').read_text('utf8').index('preferences115();return;') < (b/'activity/inject26.c').read_text('utf8').index('extern void begin114')
kernel=v('radio103-dual32-kernel')
assert sha(kernel)=='b639c0c0dedb3542bcfc3fb83e844d26b8d6e5b7549ff0e5e8feebc88ec5dd51'
live=xnup(v('v103-dual32-cell-7core.bin'))
prefix=b'debug=0x8 serial=3 lowdma=0xffffffff lowdma_mb=128 ufs_shared_pa=0x0000000000000000 '
def check(x,role):
    assert set(x)=={b'kernel',b'ramdisk',b'cmdline'} and x[b'kernel']==kernel and x[b'ramdisk']==live[b'ramdisk']
    assert x[b'ramdisk'][32:36]==b'NXSB' and kernel[:4]==bytes.fromhex('cffaedfe')
    cmd=x[b'cmdline'];assert cmd[-1]==0 and cmd.count(b'\0')==1
    n=len(cmd)-1;remain=1023-len(prefix)-n
    assert n<=920 and remain>=19
    tokens=cmd[:-1].decode('ascii').split()
    assert {'cpus=8','ufs=2','ufs_native=1','rd=md0','var_fs=hfs','dada_system=darwin','hv_wdt_pet=1','sample=0'}<=set(tokens)
    assert [s for s in tokens if s.startswith('bootcpu=')]==(['bootcpu=2'] if role=='usb' else [])
    assert ('ufs_native_only=1' in tokens)==(role!='usb')
    assert [s for s in tokens if s.startswith('xram=')]==(['xram=2'] if role=='10g' else [])
    print('PASS',role,'cmd',n,'margin',remain,'kernel',sha(kernel),'ramdisk',sha(x[b'ramdisk']))
    return tokens
check(live,'usb')
for role in ('safe','10g'):
    name='v116-standalone-8core-'+role
    raw=v(name+'.img')
    tag,n,crc=struct.unpack_from('<8sII',raw)
    assert tag==b'DADABOOT' and not any(raw[16:4096]) and 4096<=n<=128*1024**2
    assert len(raw)==4096+n+(-n%4096) and not any(raw[4096+n:])
    assert 5061120+len(raw)//4096<=5242880
    xn=raw[4096:4096+n]
    assert zlib.crc32(xn)==crc and xn==v(('v103-dual32-standalone-cell' if role=='safe' else name)+'.bin')
    cmd=check(xnup(xn),role)
    if role=='safe':
        assert raw==v('v103-dual32-standalone-cell.img')
        safe=cmd
    else:assert cmd==safe+['xram=2']
    print('PASS DADABOOT',role,n,'CRC32 %08x'%crc,len(raw)//4096,'blocks',sha(raw))
print('PASS V116 offline only. No attestation of live GPT, native UFS, cold boot or device state.')
