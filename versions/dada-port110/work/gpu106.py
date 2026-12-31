"""Prepare only the two graphics libraries from the NX789J v78 release."""
from pathlib import Path
import hashlib, plistlib, struct, subprocess, tempfile, zipfile

BASE = Path('F:/15ios/v110-build')
RELEASE = Path('F:/dada106/v78-boot-images.zip')
ZIP_HASH = '1a296994dca986ace353597aad9347ee5ece175598dbe74b269f52a1447a59e4'
METAL = 'RedwoodMetal'
TU = 'libvulkan_freedreno.dylib'
BUNDLE = '/lib/RedwoodMetal.bundle/'
RES = '_CodeSignature/CodeResources'
ORIGINAL = {METAL: '68ffc81e636c0e725b29b0909349e0f5ee154d6e4790e011fd23052678f0707e',
            TU: 'b9e8593676b68eb3ec4af1188c827d0e347552a510cc78264310af750ed33df0'}
IOKIT = b'/System/Library/Frameworks/IOKit.framework/IOKit'
MAC_IOKIT = IOKIT.replace(b'framework/',b'framework/Versions/A/')

def check(value, why):
    if not value:
        raise ValueError(why)

def digest(b):
    return hashlib.sha256(b).hexdigest()

def commands(data):
    check(struct.unpack_from('<III',data)==(0xfeedfacf,0x100000c,0x80000002),'expected arm64e')
    pos=32
    for _ in range(struct.unpack_from('<I',data,16)[0]):
        kind,size=struct.unpack_from('<II',data,pos)
        check(size>=8 and pos+size<=len(data),'bad Mach-O command')
        yield kind,pos,size
        pos+=size

def inspect(data, *, require_exports=True):
    deps=set()
    exports=set()
    text=None
    verified=False
    for kind,pos,size in commands(data):
        if kind in (12,0x80000018,0x8000001f,0x80000023):
            name=pos+struct.unpack_from('<I',data,pos+8)[0]
            deps.add(data[name:pos+size].split(b'\0')[0])
        if kind==2:
            start,count,strings,_=struct.unpack_from('<4I',data,pos+8)
            for i in range(start,start+count*16,16):
                offset,typ=struct.unpack_from('<IB',data,i)
                if typ & 15 == 15:
                    exports.add(data[strings+offset:data.index(0,strings+offset)])
        if kind==25:
            for sect in range(pos+72,pos+size,80):
                if data[sect:sect+7]==b'__text\0':
                    addr,length,offset=struct.unpack_from('<QQI',data,sect+32)
                    check(addr==offset,'unexpected text mapping')
                    text=(offset,data[offset:offset+length])
        if kind==29:
            sig=struct.unpack_from('<I',data,pos+8)[0]
            be=lambda at: struct.unpack_from('>I',data,at)[0]
            check(be(sig)==0xfade0cc0,'missing code signature')
            for i in range(be(sig+8)):
                cd=sig+be(sig+16+8*i)
                if be(cd)!=0xfade0c02 or data[cd+37]!=2: continue
                limit,step=be(cd+32),1<<data[cd+39]
                check(limit==sig and be(cd+28)==(limit+step-1)//step,'page count')
                for j in range(be(cd+28)):
                    off=cd+be(cd+16)+32*j
                    check(hashlib.sha256(data[j*step:min((j+1)*step,limit)]).digest()==data[off:off+32],'signed page mismatch')
                verified=True
    check(verified and text and (exports or not require_exports) and deps,'missing executable data')
    return deps,exports,text

def install_import_policy(out):
    # Extend the first executable section into its existing alignment space.
    # No sections, data pointers, unwind records or entry points move.
    llvm = Path('C:/Program Files/LLVM/bin')
    with tempfile.TemporaryDirectory(dir=BASE) as td:
        obj = Path(td)/'gpu42.o'
        raw = obj.with_suffix('.bin')
        subprocess.run([llvm/'clang.exe','-target','aarch64-none-elf','-c',
                        Path(__file__).with_name('gpu42_import.S'),'-o',obj],check=True)
        subprocess.run([llvm/'llvm-objcopy.exe','-O','binary','--only-section=.text',obj,raw],check=True)
        code = raw.read_bytes()
    def branch(pc, target):
        delta = target-pc
        check(-2**27 <= delta < 2**27 and delta%4==0,'GPU42 branch')
        return struct.pack('<I',0x14000000 | ((delta//4)&0x3ffffff))
    check(code.endswith(bytes.fromhex('1f2003d5')) and 4<len(code)<=0x600,'GPU42 import code')
    old = 0xc6bc
    start = old-len(code)
    text = next(p+72 for k,p,_ in commands(out) if k==25 and out[p+8:p+14]==b'__TEXT')
    check(out[text:text+7]==b'__text\0' and
          struct.unpack_from('<QQII',out,text+32)==(old,0x490cec,old,2) and
          not any(out[start:old]),'GPU42 section geometry')
    struct.pack_into('<QQI',out,text+32,start,0x490cec+len(code),start)
    out[start:old] = code[:-4]+branch(old-4,0x1e1e14)
    out[0x1e1dfc:0x1e1e00] = branch(0x1e1dfc,start)

def patch_turnip(data):
    # Only GPU42 from this release. The pointer and two uint32_t capacities
    # occupy [x26+64, x26+80). x27 points at the first field across the call.
    check(digest(data)==ORIGINAL[TU],'unrecognized Turnip build')
    check(data[0x10bbd4:0x10bbdc]==bytes.fromhex('fb031aaa610f44f8'),'cache layout')
    check(data[0x10bcc4:0x10bcf8]==bytes.fromhex(
        'a0010034f40300aae0031aaa43f00794a0021c8b58480e94a002198b61e20091'
        'a42c0094a0021c8b5b480e94fa0314aae4010014'),'retry block')
    # Keep the original success branch and all four call targets. Save the
    # error directly in callee-saved x26 instead of copying via x20.
    out=bytearray(data)
    out[0x10bcc8:0x10bcd4]=bytes.fromhex('fa0300aa 7f7f00a9 600301d1')
    # mov x26,x0 / stp xzr,xzr,[x27] / sub x0,x27,#64
    for pc in range(0x10bcd0,0x10bcf0,4):
        word=struct.unpack_from('<I',data,pc)[0]
        if word>>26==0x25: word-=1  # BL moved forward one instruction
        struct.pack_into('<I',out,pc+4,word)
    # Eagerly load ordinary small graphics shaders like v78. Preserve Mesa's
    # raw-data path for other entries, including any private memory request.
    check(data[0x1e1df0:0x1e1e28]==bytes.fromhex(
        'e8f80737 e30300aa 050080d2 d800f837 680a40f9 083940f9 080d4bf9'
        ' 480000b4 055978f8 e00313aa e10319aa e20317aa e4031aaa 86feff97'),
        'GPU42 pipeline cache import')
    install_import_policy(out)
    # The skipped eager-dispatch instructions now hold a leaf tail call to
    # GPU42's rate-limited Darwin log. Only run at pvtmem growth, never on
    # cache hits. Darwin variadic args are on the stack: name, byte count.
    check(data[0x4a1d90:0x4a1d9c]==b' | %s: %llu\0' and
          data[0x4a3c55:0x4a3c5c]==b'pvtmem\0','GPU42 growth log format')
    check(data[0x10bc2c:0x10bc48]==bytes.fromhex(
        '0a030034 0a0d4c39 19228552 ca020034 29791f53 494f00b9 13000014') and
          data[0x10bc8c:0x10bca4]==bytes.fromhex(
        '19228552 084540b9 037d091b c81c0090 08553191 e80300f9'),'GPU42 growth branch')
    # Hoist both w25=0x2910 assignments to the common path. Preserve the
    # per-wave quirk, then compute the size and reload x3 after the log.
    out[0x10bc2c:0x10bc48]=bytes.fromhex(
        '19228552 ea020034 0a0d4c39 aa020034 29791f53 494f00b9 12000014')
    out[0x10bc8c:0x10bca4]=bytes.fromhex(
        '084540b9 037d091b c81c0090 08553191 59580394 e30740f9')
    # stp x8,x3,[sp] / adrp+add x0,format / b dw_log (returns to 0x10bca0).
    out[0x1e1e00:0x1e1e14]=bytes.fromhex(
        'e80f00a9 00160090 00403691 58f2fc17 1f2003d5')
    return bytes(out)

def prepare(tmp, volume, inode, unpack):
    check(digest(RELEASE.read_bytes())==ZIP_HASH,'NX789J v78 archive digest')
    with zipfile.ZipFile(RELEASE) as z:
        vendor=z.read('vendor_boot.img')
    payload=vendor[4096:4096+struct.unpack_from('<I',vendor,24)[0]]
    disk=tmp/'graphics.apfs'
    disk.write_bytes(unpack(payload)['ramdisk'])
    with volume(disk) as v:
        files={name:inode(v,BUNDLE+name).contents() for name in (METAL,TU,RES,'Info.plist')}
    signer=next(Path('G:/15系统/ios26-dada/build/native-mesh/tools').rglob('rcodesign.exe'))
    paths={k:tmp/Path(k).name for k in files}
    paths['Info.plist'].write_bytes(files['Info.plist'])
    for name in (TU,METAL):
        data=files[name]
        check(digest(data)==ORIGINAL[name],name)
        deps,exports,text=inspect(data)
        if name==TU:
            data=patch_turnip(data)
            start=next(struct.unpack_from('<Q',data,p+104)[0] for k,p,_ in commands(data) if k==25 and data[p+8:p+14]==b'__TEXT')
            text=(start,data[start:text[0]+len(text[1])])
        else:
            check(b'nx789j-g66-w74' in data and b'METAL2VULKAN_APP_PRESENT_WAIT_SCHED' in data,'missing app wait')
        check(data.count(MAC_IOKIT)==1 and MAC_IOKIT in deps,'IOKit dependency')
        data=data.replace(MAC_IOKIT,IOKIT.ljust(len(MAC_IOKIT),b'\0'))
        paths[name].write_bytes(data)
        args=['--binary-identifier','com.apple.RedwoodMetal' if name==METAL else 'libvulkan_freedreno_gpu42.dylib']
        if name==METAL:
            args+=['--info-plist-file','Info.plist','--code-resources-file','CodeResources']
        subprocess.run([signer,'sign',*args,name],cwd=tmp,check=True)
        signed=paths[name].read_bytes()
        deps2,exports2,text2=inspect(signed)
        check(deps2==deps-{MAC_IOKIT}|{IOKIT} and exports==exports2,'library interface mismatch')
        check(text2==(text[0],data[text[0]:text[0]+len(text[1])]),'unexpected executable change')
        if name==TU:
            resources=plistlib.loads(files[RES])
            resources['files'][TU]=hashlib.sha1(signed).digest()
            resources['files2'][TU]['hash2']=hashlib.sha256(signed).digest()
            paths[RES].write_bytes(plistlib.dumps(resources))
        print('V107',name,digest(signed),len(exports),'exports')
    return paths
