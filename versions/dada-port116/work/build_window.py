"""Make the optional USB loader. Never modify the installed loader or disk."""
from pathlib import Path
import argparse, gzip, struct, tempfile, zlib
from gpu106 import check, digest, BASE
from build_vm import build
def usb_payload(efi):
    body=struct.pack('<16sII',b'loader.efi',len(efi),0)+efi+bytes(-len(efi)%16)
    body+=struct.pack('<16sII16s',b'usb',2,0,b'1\0')+bytes(24)
    return struct.pack('<4sI',b'XNUP',len(body))+body

src=Path('F:/dada-port92')
work=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--max-ram',action='store_true')
maximum=parser.parse_args().max_ram
define='-DDADA_RAM_MAX' if maximum else ''
orig=(src/'internal/dada92-usb.img').read_bytes()
check(digest(orig)=='5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656','USB image')
def split(img):
    size=struct.unpack_from('<I',img,8)[0]
    z=zlib.decompressobj(31)
    fw=z.decompress(img[4096:4096+size])
    check(z.eof and z.unused_data[:4]==bytes.fromhex('d00dfeed'),'device tree')
    return fw,z.unused_data,img[4096+((size+4095)&~4095):]
fw,dt,tail=split(orig)
offset=fw.index(b'XNUP')
old=(src/'dada92.efi').read_bytes()
check(fw[offset:]==usb_payload(old),'unexpected loader')
code=(src/'dada92.c').read_bytes()
check(digest(code)=='c6c9c33d91686c1ef2bb2467c3528d875033cd73574b0c85c5fe30a9546ebec5','dada92 source')
s=code.decode().replace('\r\n','\n')
key='static int\nchoose_window('
check(s.count(key)==1,'window entry')
s=s.replace(key,'#include "dada_window.h"\n\n'+key)
lo=s.index('\tif (best_size > MAX_MEM_SIZE)')
hi=s.index('\tprint("phys window',lo)
s=s[:lo]+'\tefi_status s = dada_claim(best_base, &best_size, pi->forced_base != 0);\n'+s[hi:]
# Do not let the old unsigned overlap calculation wrap on short descriptors.
lo=s.index('\t\tif (lo < pay_hi && hi > pay_lo)')
hi=s.index('\t\tlo = (lo + BASE_ALIGN',lo)
s=s[:lo]+'''        if (hi <= lo || d->pages > ((~0ULL-lo)>>12)) continue;
        if (lo < pay_hi && hi > pay_lo) {
            uint64_t before = lo < pay_lo ? pay_lo-lo : 0;
            uint64_t after = hi > pay_hi ? hi-pay_hi : 0;
            if (!before && !after) continue;
            if (before > after) hi = pay_lo;
            else lo = pay_hi;
        }
        if (lo > ~0ULL-(BASE_ALIGN-1)) continue;
'''+s[hi:]
key='uint64_t phys_base = win_base;'
check(s.count(key)==1,'run_kernel entry')
s=s.replace(key,key+"""
    unsigned mode108 = 0;
    for (const char *c = pi.cmdline; *c; ++c) {
        if ((c == pi.cmdline || c[-1] == ' ') && starts_with(c, "xram=") &&
            (c[5] == '1' || c[5] == '2') && (!c[6] || c[6]==' ')) mode108 = c[5]-'0';
    }
    struct dada_range added108[DADA_NR];
    uint64_t dram108 = phys_base;
    unsigned nr108 = dada_extra(mode108, phys_base, win_size, low_dma, LOW_DMA_SIZE, added108, &dram108);
""")
key='dt_prop_u64(&w, "dram-base", phys_base);\n\tdt_prop_u64(&w, "dram-size", win_size);'
check(s.count(key)==1,'chosen dram')
s=s.replace(key,"""dt_prop_u64(&w, "dram-base", dram108);
    dt_prop_u64(&w, "dram-size", phys_base + win_size - dram108);
    if (nr108) dt_prop(&w, "extra-ram-ranges", added108, nr108 * sizeof(added108[0]));""")
(BASE/'dada108.c').write_text(s,encoding='utf8',newline='\n')
flags='-DDADA_RAM_RUN=0 -Werror --target=aarch64-unknown-windows -ffreestanding -fno-builtin -fno-stack-protector -fshort-wchar -mgeneral-regs-only -O1 -Wall -Wextra -Wno-unused-parameter -DPAYLOAD_BASE=0xA8000000ULL -DPAYLOAD_MAX_SIZE=0x10000000ULL'
with tempfile.TemporaryDirectory(dir=BASE) as td:
    d=Path(td)
    (d/'extra.c').write_text(s,encoding='utf8',newline='\n')
    products=build([src/'efi.h',src/'identity.h',src/'dada92.c',work/'test_window.c',
                    work/'dada_window.h',work/'dada_ranges.h',d/'extra.c'],f"""
        for f in dada92 extra; do
            clang-21 {flags} {define} -c $f.c -o $f.obj
            lld-link-21 /subsystem:efi_application /entry:efi_main /nodefaultlib /base:0xA1000000 /timestamp:0 /out:$f.efi $f.obj
        done
        cc -O1 -fsanitize=address,undefined -no-pie {define} test_window.c -o test_window
        ./test_window""", ['dada92.efi','extra.efi'])
    check(products['dada92.efi']==old,'baseline did not reproduce')
    efi=products['extra.efi']
    check(b'dada108: extended window' in efi,'missing fallback')
    body=bytearray(fw[:offset])+usb_payload(efi)
    struct.pack_into('<Q',body,16,len(body))
    k=gzip.compress(body,compresslevel=9,mtime=0)+dt
    hdr=bytearray(orig[:4096])
    struct.pack_into('<I',hdr,8,len(k))
    out=hdr+k+bytes(-len(k)%4096)+tail
    check(split(out)==(body,dt,tail) and body[offset+32:offset+32+len(efi)]==efi,'round trip')
    (BASE/'dada108-extra.img').write_bytes(out)
    print('Extended USB loader',digest(out))

from build_auto115 import build_auto
build_auto(s,src,work,BASE,flags,fw,offset,usb_payload,dt,tail,orig,split)
