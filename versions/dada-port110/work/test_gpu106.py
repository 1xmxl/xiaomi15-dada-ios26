"""Offline execution of selected GPU42 arm64e code from the packaged image."""
import hashlib, plistlib, struct, sys, tempfile, zipfile
from pathlib import Path
import pack_v103 as pack
import gpu106 as g
sys.path.insert(0,'F:/dada-port95/tmp/emu')
import unicorn as uc
from unicorn.arm64_const import UC_ARM64_REG_X0 as X, UC_ARM64_REG_PC as PC, UC_ARM64_REG_SP as SP

def corpus():
    records = []
    for path in sorted(Path('F:/15-ios-2/shader-cache').rglob('*.pack')):
        pack = path.read_bytes()
        assert g.digest(pack) == path.stem
        start = pack.index(b'm2vblob1')+24
        size = struct.unpack_from('<Q',pack,start-16)[0]
        data = pack[start:start+size]
        pos = 36
        for _ in range(struct.unpack_from('<I',data,32)[0]):
            typ,key,n = struct.unpack_from('<iII',data,(pos+3)&~3)
            pos = (((pos+3)&~3)+12+key+7)&~7
            assert typ==0 and pos+n<=len(data)
            assert key==(32 if struct.unpack_from('<I',data,pos+260)[0]==5 else 33)
            records.append(data[pos:pos+n])
            pos += n
        assert pos==size
    assert records, 'No local cache corpus'
    return records

def import_engine(code):
    u = uc.Uc(uc.UC_ARCH_ARM64,uc.UC_MODE_ARM)
    for page in [0xc000,0x1e1000]:
        u.mem_map(page,4096)
        u.mem_write(page,code[page:page+4096])
    cache,device,physical,table,stack=0x600000,0x601000,0x602000,0x604000,0x605000
    u.mem_map(cache,0x6000)
    u.mem_map(0x6ffb000,0x8000)
    for addr,value in [(cache+16,device),(device+112,physical),(physical+0x1618,table),(table,0xee4c98)]:
        u.mem_write(addr,struct.pack('<Q',value))
    u.reg_write(X+19,cache)
    u.reg_write(SP,stack)
    def apply(payload,kind,key,length):
        data = 0x7003000-len(payload)
        u.mem_write(data,payload)
        u.mem_write(stack+8,struct.pack('<QQ',0x7003000-length,0x7003000))
        for r,v in [(0,data),(23,key),(24,kind),(26,len(payload))]:
            u.reg_write(X+r,v)
        u.emu_start(0x1e1df4,0x1e1e24)
        assert u.reg_read(PC)==0x1e1e24 and u.reg_read(X+3)==data and u.reg_read(X+4)==len(payload)
        op = u.reg_read(X+5)
        assert op in (0,0xee4c98)
        return bool(op)
    return apply,u.ctl_flush_tb

def shader_decoder(code):
    # Run the actual ir3 reader separately from the selector. Mock the
    # allocator and memcpy. No decoding or uploading on a real GPU here.
    u=uc.Uc(uc.UC_ARCH_ARM64,uc.UC_MODE_ARM)
    u.ctl_set_cpu_model(uc.arm64_const.UC_CPU_ARM64_MAX)
    for page in (0x10a000,0x10b000,0x230000,0x2bf000,0x2ca000,0x49d000):
        u.mem_map(page,4096)
        u.mem_write(page,code[page:page+4096])
    base,dev,compiler,info,reader,shader,data,arena,stack=(
        0x800000,0x801000,0x803000,0x804000,0x805000,0x806000,0x807000,0x810000,0x820000)
    u.mem_map(base,0x21000)
    u.mem_write(dev+0x1b38,struct.pack('<Q',compiler))
    u.mem_write(compiler+0x188,struct.pack('<Q',info))
    u.mem_write(info+0x2e8,b'\1') # A8xx loads constants via the shader preamble
    def host(u,pc,size,opaque):
        nonlocal next_free
        if pc==0x2cac74:
            length=u.reg_read(X+1)
            assert next_free+length<=stack-4096
            u.reg_write(X,next_free)
            next_free+=(length+15)&~15
        else:
            dst,src,length=[u.reg_read(X+i) for i in range(3)]
            assert shader<=dst and dst+length<=next_free and data<=src and src+length<=arena
            u.mem_write(dst,bytes(u.mem_read(src,length)))
    for func in (0x2cac74,0x49db78):
        u.mem_write(func,bytes.fromhex('c0035fd6'))
        u.hook_add(uc.UC_HOOK_CODE,host,begin=func,end=func)
    next_free=arena
    def decode(payload):
        nonlocal next_free
        next_free=arena
        u.mem_write(shader,bytes(0x238))
        u.mem_write(data,payload)
        u.mem_write(reader,struct.pack('<QQQQ',data,data+len(payload),data,0))
        u.reg_write(SP,stack)
        for reg,v in ((19,dev),(20,shader),(21,reader)):
            u.reg_write(X+reg,v)
        u.emu_start(0x10a1a0,0x10a260,count=1024)
        assert u.reg_read(PC)==0x10a260 and u.reg_read(SP)==stack
        assert struct.unpack('<QQ',u.mem_read(reader+16,16))==(data+len(payload),0)
        variant,safe=struct.unpack('<QQ',u.mem_read(shader+0x28,16))
        assert variant==arena and safe==0
        u.reg_write(X+19,shader)
        u.reg_write(X+22,variant)
        u.emu_start(0x10bb38,0x10bb9c,count=40)
        assert u.reg_read(PC)==0x10bb9c
        return u.reg_read(X+25)
    return decode

def check_import(code):
    # Run GPU42's reader and import loop up to the insertion call. Verify
    # its arguments independently, without handing a foreign blob to a GPU.
    cpu = uc.Uc(uc.UC_ARCH_ARM64,uc.UC_MODE_ARM)
    for addr in (0xc000,0x1e1000,0x2be000,0x2bf000):
        cpu.mem_map(addr,4096)
        cpu.mem_write(addr,code[addr:addr+4096])
    cache, obj, stack, buf = 0x600000,0x602000,0x603000,0x700000
    cpu.mem_map(cache,0x4000)
    cpu.mem_map(0x610000,0x4000)
    shader=0xee4c98
    for addr,val in ((cache+16,0x610000),(0x610070,0x611000),(0x612618,0x613000),(0x613000,shader)):
        cpu.mem_write(addr,struct.pack('<Q',val))
    cpu.mem_map(buf,0x400000)
    cpu.reg_write(SP,stack)
    cpu.reg_write(X+19,cache)
    def step(start,end):
        cpu.emu_start(start,end,count=256)
        assert cpu.reg_read(PC)==end,hex(cpu.reg_read(PC))
    decisions=[0,0]
    decode=shader_decoder(code)
    def read(blob, historical=False):
        cpu.mem_write(buf,blob)
        cpu.mem_write(stack+8,struct.pack('<QQQQ',buf,buf+len(blob),buf+36,0))
        pos=36
        count=struct.unpack_from('<I',blob,32)[0]
        for _ in range(count):
            pos=(pos+3)&~3
            kind,ks,ds=struct.unpack_from('<iII',blob,pos)
            key=pos+12
            data=(key+ks+7)&~7
            pos=data+ds
            step(0x1e1d9c,0x1e1e24)
            eager = historical and struct.unpack_from('<I',blob,data+260)[0] in (0,4)
            assert [cpu.reg_read(X+i) for i in range(6)]==[cache,buf+key,ks,buf+data,ds,shader if eager else 0]
            if historical:
                decisions[int(eager)]+=1
                if eager:
                    assert decode(blob[data:pos])==0, 'GPU42 requested private memory on eager import'
        assert len(blob)==pos
        return count
    for kind in (0,1,-1):
        read(bytes(32)+struct.pack('<IiII',1,kind,3,4)+b'key'+bytes(5)+b'data')
    cpu.mem_write(stack+8,struct.pack('<QQQQ',buf,buf+58,buf+36,0))
    step(0x1e1d9c,0x1e1d0c)  # truncated entry fails before insertion
    packs=list(Path('F:/15-ios-2/shader-cache').rglob('*.pack'))
    counts=[]
    for path in packs:
        body=path.read_bytes()
        assert hashlib.sha256(body).hexdigest()==path.stem
        off=body.index(b'm2vblob1')
        size=struct.unpack_from('<Q',body,off+8)[0]
        assert 36<=size<=0x400000
        counts.append(read(body[off+24:off+24+size],True))
    assert decisions==[46,3070],decisions
    print('GPU42 historical import: deferred, eager',decisions,'eager private bytes: 0')
    # Differential controls using a known vertex record. Inject a nonzero
    # requirement at each position independently and let GPU42 measure it.
    select,_=import_engine(code)
    record=next(p for p in corpus() if struct.unpack_from('<I',p,260)[0]==0)
    assert select(record,0,33,4<<20)
    assert not select(record,0,33,(4<<20)+1)
    assert not select(record,-1,33,4<<20)
    assert not select(record[:-1],0,33,4<<20)
    assert not select(record[:-1]+b'\1',0,33,4<<20)
    for offset in (424,3360+struct.unpack_from('<I',record,268)[0]+156):
        p=bytearray(record)
        struct.pack_into('<I',p,offset,16384)
        assert decode(bytes(p))==16384
        assert not select(bytes(p),0,33,4<<20)
    print('OK: main and binning private-memory controls, size boundary, extra variant, untyped, short')
    # A NULL import actually selects raw ops. On first lookup Mesa dispatches
    # through the requested shader ops. Do not emulate OS pointer signing.
    raw,shader=0xeea9b0,0xee4c98
    cpu.reg_write(X+24,0)
    step(0x1e18d0,0x1e18e0)
    assert cpu.reg_read(X+24)==raw
    cpu.mem_map(0xee4000,4096)
    cpu.mem_write(shader+8,struct.pack('<Q',0x10a0d0))
    for current,stop in [(raw,0x1e1234),(shader,0x1e14b8)]:
        cpu.mem_write(obj,struct.pack('<Q16xQQQQ',current,buf,3,buf+8,4))
        cpu.reg_write(X,obj)
        cpu.reg_write(X+22,shader)
        step(0x1e11d8,stop)
        if current==raw:
            assert cpu.reg_read(X+8)==0x10a0d0
            assert [cpu.reg_read(X+i) for i in range(4)]==[cache,buf,3,stack+0x38]
            assert struct.unpack('<QQ',cpu.mem_read(stack+0x38,16))==(buf+8,buf+12)
    print('OK: raw import, truncation, first and repeat lookup. Historical files:',len(counts),'entries:',sum(counts))

def check_growth(code):
    cpu=uc.Uc(uc.UC_ARCH_ARM64,uc.UC_MODE_ARM)
    cpu.mem_map(0x10b000,4096)
    cpu.mem_write(0x10b000,code[0x10b000:0x10c000])
    cpu.mem_map(0x1e1000,4096)
    cpu.mem_write(0x1e1000,code[0x1e1000:0x1e2000])
    cpu.mem_map(0x11e000,4096)
    cpu.mem_write(0x11e76c,bytes.fromhex('c0035fd6'))
    dev,phy,info,cache,stack=0x600000,0x603000,0x606000,0x607000,0x608000
    cpu.mem_map(dev,0x9000)
    cpu.mem_write(dev+0x1b28,struct.pack('<Q',phy))
    cpu.mem_write(phy+0x2090,struct.pack('<Q',info))
    cpu.mem_write(info+0x34,struct.pack('<I',4096))
    cpu.mem_write(info+0x44,struct.pack('<I',6))
    cpu.reg_write(SP,stack)
    requests=[]
    def log(cpu,pc,size,user):
        assert cpu.reg_read(X)==0x4a1d90
        name,total=struct.unpack('<QQ',cpu.mem_read(stack,16))
        assert name==0x4a3c55
        requests.append(total)
        for i in range(18):cpu.reg_write(X+i,0xabcde)
    cpu.hook_add(uc.UC_HOOK_CODE,log,begin=0x11e76c,end=0x11e76c)
    for wave in (0,1):
        for quirk in (0,1):
            cpu.mem_write(info+0x303,bytes([quirk]))
            cpu.mem_write(stack+0x18,struct.pack('<I',wave))
            for need in (1,512,513,2049,4096,4097,8192,8193,16384):
                for reg,val in ((21,dev),(25,need),(26,cache),(27,cache+64)):
                    cpu.reg_write(X+reg,val)
                requests.clear()
                cpu.emu_start(0x10bbec,0x10bcc0,count=80)
                assert cpu.reg_read(PC)==0x10bcc0
                item=max(512,1<<(need-1).bit_length())
                per_sp=item*4096*(1+wave*quirk)
                assert struct.unpack('<II',cpu.mem_read(cache+72,8))==(item,per_sp)
                assert requests==[6*per_sp] and cpu.reg_read(X+25)==0x2910
                assert [cpu.reg_read(X+i) for i in range(8)]==[dev,0,cache+64,6*per_sp,0,7,8,0]
                assert code[0x4a3c55:0x4a3c5c]==b'pvtmem\0'
                assert struct.unpack('<Q',cpu.mem_read(stack,8))[0]==0x4a3c55
    print('OK: 36 GPU42 allocation sizes including per-wave hardware doubling')

def run(code, status):
    cpu=uc.Uc(uc.UC_ARCH_ARM64,uc.UC_MODE_ARM)
    cpu.mem_map(0x100000,0x10000)
    cpu.mem_write(0x100000,code[0x100000:0x110000])
    cache=0x710000
    cpu.mem_map(cache,0x1000)
    cpu.mem_write(cache,b'\x77'*96)
    dev=0x810000
    shader=0x910000
    for i,val in {0:status,19:shader,21:dev,25:10512,26:cache,27:cache+64,28:10448}.items():
        cpu.reg_write(X+i,val&0xffffffffffffffff)
    calls=[]
    for fn in (0x307ddc,0x49de38,0x116f74,0x49de58):
        if fn!=0x49de58: cpu.mem_map(fn&~4095,4096)
        cpu.mem_write(fn,bytes.fromhex('c0035fd6')) # return to caller
        def stub(u,pc,size,user):
            calls.append((pc,u.reg_read(X)))
            if pc==0x116f74: assert u.reg_read(X+1)==shader+56
            for i in range(18):u.reg_write(X+i,0x4444)
        cpu.hook_add(uc.UC_HOOK_CODE,stub,begin=fn,end=fn)
    target=0x10c484 if status else 0x10bcf8
    cpu.emu_start(0x10bcc4,target,count=32)
    assert cpu.reg_read(PC)==target
    if status:
        assert cpu.reg_read(X+26)==status&0xffffffffffffffff
        assert calls==[(0x307ddc,cache),(0x49de38,dev+10448),(0x116f74,dev+10512),(0x49de58,dev+10448)]
        assert cpu.mem_read(cache,96)==b'\x77'*64+bytes(16)+b'\x77'*16
    else:
        assert not calls and cpu.mem_read(cache,96)==b'\x77'*96

def main():
    payload=pack.unpack_xnup((pack.OUT_DIR/'v103-dual32-cell-7core.bin').read_bytes())
    with zipfile.ZipFile(g.RELEASE) as archive:
        vendor=archive.read('vendor_boot.img')
    original=pack.unpack_xnup(vendor[4096:4096+struct.unpack_from('<I',vendor,24)[0]])
    def display_options(parts):
        return sorted(t for t in parts['cmdline'].rstrip(b'\0').split()
                      if t.startswith((b'caenv=',b'm2v-dyn-fb=',b'tu-autotune=',b'dadagpu=',b'metal=')))
    assert display_options(payload)==display_options(original)
    assert b'dadagpu_preempt=1' in payload['cmdline'].split()
    assert b'dadagpu_mhz=1100' in original['cmdline'].split()
    assert payload['kernel']==(pack.OUT_DIR/'radio103-dual32-kernel').read_bytes()
    assert hashlib.sha256(payload['kernel']).hexdigest()=='4c3beafe236fa212138e8257d0fd06fa087aa690083e8ae072a2fe81f79cbd6e'
    icon=(pack.OUT_DIR/'libdada-icon-flat.dylib').read_bytes()
    assert icon==(Path(__file__).resolve().parent/'libdada-icon-flat.dylib').read_bytes()
    assert all(t in icon for t in (b'RW_SPOTLIGHT_ICON_FIX',b'flow104c',b'page104b installed',b'calendarIconImageProviderHasChanged:',b'Spotlight'))
    previous=Path('F:/dada106/outputs/V106c')
    if previous.is_dir():
        for name in ['libdada-camera-media-v103.dylib',
                     'libdada-camera-preload.dylib','dada92-usb.img']:
            assert (previous/name).read_bytes()==(pack.OUT_DIR/name).read_bytes(),name
    with tempfile.TemporaryDirectory(dir=g.BASE) as tmp:
        path=Path(tmp)/'disk.apfs'
        path.write_bytes(original['ramdisk'])
        with pack.volume(path) as vol:
            original_driver=pack.inode(vol,g.BUNDLE+g.TU).contents()
        path.write_bytes(payload['ramdisk'])
        with pack.volume(path) as vol:
            read=lambda name: pack.inode(vol,g.BUNDLE+name).contents()
            tu,metal,manifest=read(g.TU),read(g.METAL),plistlib.loads(read(g.RES))
            assert manifest['files'][g.TU]==hashlib.sha1(tu).digest()
            assert manifest['files2'][g.TU]['hash2']==hashlib.sha256(tu).digest()
            assert manifest['files']['Info.plist']==hashlib.sha1(read('Info.plist')).digest()
    for blob,n in [(metal,3),(tu,15)]:
        deps,exports,_=g.inspect(blob)
        assert len(exports)==n and g.IOKIT in deps and g.MAC_IOKIT not in deps
    assert b'nx789j-g66-w74' in metal and b'METAL2VULKAN_APP_PRESENT_WAIT_SCHED' in metal
    assert b'libvulkan_freedreno_gpu42.dylib' in tu
    expected=g.patch_turnip(original_driver)
    assert tu[0xc000:0x49d3a8]==expected[0xc000:0x49d3a8]
    assert g.inspect(tu)[2][0]==0xc5f8
    check_import(tu)
    check_growth(tu)
    for status in [0,-1,-2,-4,-13,0xfffffffe]:run(tu,status)
    print('OK: packaged arm64e code, successful allocation, five errors, lock order, resources and signed pages')

if __name__=='__main__':main()
