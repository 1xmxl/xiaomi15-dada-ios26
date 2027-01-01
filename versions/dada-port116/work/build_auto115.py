"""Only transform the pinned, regenerated 108 overlay. No block writes."""
from pathlib import Path
def generate(s):
    def edit(a,b):
        nonlocal s
        assert s.count(a)==1,(a,s.count(a))
        s=s.replace(a,b)
    edit('static void\nblock_start(void)', '#include "disk115.h"\nstatic void\nblock_start(int native115)')
    edit('bp->flags = BLOCK_PART_UNIT;',"""bp->flags = BLOCK_PART_UNIT;
        if(native115 && (u>=8 || bp->block_size!=BLOCK115 || bp->blocks<2 ||
           EFI_ERROR(units[u].bio->read_blocks(units[u].bio,units[u].bio->media->media_id,1,BLOCK115,block_buffer)) ||
           !stamp115(&bp->flags,&bp->reserved,block_buffer,BLOCK115))){
            print("D115 unit GPT missing\\n");return;
        }""")
    edit('block_start();',"""int native115=hc_requested && kernel_mpidr==this_mpidr;
        block_enabled=0;
        block_start(native115);
        if(native115){
            if(!block_enabled || !block_shared.native.hc_pa)return 0;
            unsigned matched=0;
            for(unsigned i=0;i<block_shared.parts;i++){
                struct loader_block_part *p=&block_shared.part[i];
                if(p->flags & BLOCK_PART_UNIT){matched|=4;continue;}
                if(str_eq(p->name,"darwin") || str_eq(p->name,"var")){
                    if(p->unit!=0)return 0;
                    matched |= str_eq(p->name,"darwin")?1:2;
                }
            }
            if(matched!=7)return 0;
        }""")
    a=s.index('other_cpu_start.probe_keys_pa = g_probe_keys_pa;')
    b=s.index('/* the last argument arrives',a)
    prep=s[a:b].replace('secondary_cpu_entry + 0x100);','secondary_cpu_entry + 0x200);')
    s=s[:a]+'prepare_secondary_cpu_entry();\n\t'+s[b:]
    key='static int64_t\nrun_on_other_cpu('
    edit(key,'static void\nprepare_secondary_cpu_entry(void)\n{\n\t'+prep.rstrip()+'\n}\n\n'+key)
    edit('jump_to_kernel(entry_va + slide, ba_pa);','prepare_secondary_cpu_entry();\n\t\t\tjump_to_kernel(entry_va + slide, ba_pa);')
    a=s.index('    unsigned mode108 = 0;')
    b=s.index('    struct dada_range added108',a)
    s=s[:a]+s[b:]
    edit('if (!choose_window(&pi)) {','int mode108=mode115(pi.cmdline);\n\tif (mode108<0 || !choose_window(&pi)) {')
    edit('if (win_size != 0) {\n\t\treturn 1;',"""int requested115=mode115(pi->cmdline);
    if(requested115<0)return 0;
    if (win_size != 0) {
        return requested115 || win_size==MAX_MEM_SIZE;""")
    edit('dada_claim(best_base, &best_size, pi->forced_base != 0)','dada_claim(best_base, &best_size, !requested115 || pi->forced_base != 0)')
    edit('uint64_t phys_base = win_base;',"""if(!low_dma || win_size<MAX_MEM_SIZE || (!mode108 && win_size!=MAX_MEM_SIZE))return 0;
    uint64_t phys_base = win_base;""")
    edit('static int usb_connected;', 'static int usb_connected,usb_started115;')
    edit('if (EFI_ERROR(USB->allocate_transfer_buffer(USB_CHUNK, (void **)&usb_rx_buf))', 'usb_started115=1;\n\tif (EFI_ERROR(USB->allocate_transfer_buffer(USB_CHUNK, (void **)&usb_rx_buf))')
    key='efi_status EFIAPI\nefi_main('
    edit(key,'#include "autoboot115.inc"\n'+key)
    edit('if (have_payload && pi.usb_mode && usb_start()) {\n\t\tflush_log();\n\t\tusb_command_loop();','if (have_payload && pi.usb_mode) {\n\t\tautoboot115();\n\t\treturn 0;')
    return s

def build_auto(s,src,work,base,flags,fw,offset,usb_payload,dt,tail,orig,split):
    from build_vm import build
    import gzip,struct,hashlib
    dest=base/'dada115.c'
    dest.write_text(generate(s),encoding='utf8',newline='\n')
    inputs=[src/'efi.h',src/'identity.h',dest]+[work/f for f in ('dada_ranges.h','dada_window.h','autoboot115.inc','disk115.h')]
    cmd=f"""clang-21 {flags} -c dada115.c -o dada115.obj
lld-link-21 /subsystem:efi_application /entry:efi_main /nodefaultlib /base:0xA1000000 /timestamp:0 /out:dada115.efi dada115.obj"""
    out=build(inputs,cmd+'\ncp dada115.efi one\n'+cmd,['dada115.efi','one'])
    efi=out['one']
    assert efi==out['dada115.efi'] and b'D115 DADABOOT verified' in efi
    (base/'dada115.efi').write_bytes(efi)
    body=bytearray(fw[:offset])+usb_payload(efi)
    struct.pack_into('<Q',body,16,len(body))
    k=gzip.compress(body,compresslevel=9,mtime=0)+dt
    hdr=bytearray(orig[:4096])
    struct.pack_into('<I',hdr,8,len(k))
    image=hdr+k+bytes(-len(k)%4096)+tail
    assert split(image)==(body,dt,tail)
    (base/'dada115-autoboot.img').write_bytes(image)
    print('PASS autoboot EFI x2, shim, DTB, tail',len(efi),len(image),hashlib.sha256(image).hexdigest())
