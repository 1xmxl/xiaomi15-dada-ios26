from pathlib import Path
import shutil
root=Path("gpu-rt/crates")
td=Path("control/crates")
for f in ("env_vars.rs","cache/mod.rs","lower/access/mod.rs","lower/emit.rs","memory/leaf.rs","lower/access/emit.rs","lower/access/psb.rs","spirv/builder/module.rs"):
 p=Path("metal2vulkan/src")/f
 shutil.copyfile(root/p,td/p)
engine=td/"metal2vulkan/src/tests"
file=engine/'engine_identity.rs'
orig=(root/"metal2vulkan/src/tests/engine_identity.rs").read_text()
p=orig[orig.index('        let mut push =',orig.index('fn a_buffer_kernel_reads_each_slot_at_its_pushed_device_address')):]
p=p[:p.index('        let mut expected')]+p[p.index('        let res = Resources'):p.index('        assert_eq!(got.buffers[2]')]
p=p.replace('        read.sort();','        read.sort();')
p=p.replace('assert_eq!(read, [slot(0), slot(1), slot(2)]','assert_eq!(read, [slot(0), slot(1), slot(2)]')
h=(root/'metal2vulkan-validation/fixtures/public/engine/fmx_fma_precise.ll').read_text()
air=h[:h.index('  %5 =')]+"""  %ix = zext i32 %3 to i64
  %c = load i32, ptr addrspace(1) %0, align 4
  br label %loop
loop:
  %n = phi i32 [ 0, %4 ], [ %inc, %loop ]
  %z = zext i32 %n to i64
  %k = add i64 %ix, %z
  %ptr = getelementptr <4 x half>, ptr addrspace(1) %1, i64 %k
  %v = load <4 x half>, ptr addrspace(1) %ptr, align 8
  %a = fpext <4 x half> %v to <4 x float>
  %dst = getelementptr <4 x float>, ptr addrspace(1) %2, i64 %k
  store <4 x float> %a, ptr addrspace(1) %dst, align 16
  %inc = add i32 %n, 1
  %more = icmp ult i32 %inc, %c
  br i1 %more, label %loop, label %exit
exit:
  ret void
}

"""+h[h.index('attributes #0'):]
air=air.replace("fmx_fma_precise","verify76")
Path("verify76.ll").write_text(air)
test="""
#[test]
fn repeated_half4_load_v76() {
 let stem = "half830";
 let desc=DeviceDescription::from_khronos_json(include_str!("F:/dada-v76-work/half830.json"),None).unwrap();
 let device=Device::from_queries(desc, identity()).unwrap();
 let bc=assemble_text("verify76",include_str!("F:/dada-v76-work/verify76.ll")).unwrap();
 let (a,plan,module)=compile_kept(&bc,"verify76",device.profile()).unwrap();
 let (_,words)=link_and_validate(&a,device.profile()).unwrap();
 let dis=spirv_dis(&words);
 assert!(dis.contains("OpLoopMerge") && dis.lines().any(|l|l.contains("OpLoad %v4half") && l.contains("Aligned 8")),"{dis}");
 const GROUP:u32=64;
 const GROUPS:u32=256;
 let at=[(0x1_0000_0000u64,32u64),(0x2_0000_1000,16),(0x3_0000_2000,16)];
 let mut bits=vec![0u8;32];bits.extend(1u32.to_le_bytes());bits.extend([0;12]);
 let mut halves=vec![0xabu8;16];
 for x in 0..65536u32 {halves.extend((x as u16).to_le_bytes());}
 let out=vec![0xadu8;16+65536*4+16];
 """+p+"""
 assert_eq!(got.buffers[0],bits);
 assert_eq!(got.buffers[1],halves);
 let dst=&got.buffers[2];
 assert_eq!(&dst[..16],&[0xadu8;16]);
 assert_eq!(&dst[dst.len()-16..],&[0xadu8;16]);
 for i in 0..65536usize {
    let v=u32::from_le_bytes(dst[16+4*i..20+4*i].try_into().unwrap());
    let h=i as u16;
    if h & 0x7fff > 0x7c00 {assert!(f32::from_bits(v).is_nan());continue;}
    let sign=u32::from(h >> 15)<<31;
    let man=u32::from(h & 1023);
    let expected=sign | match (h>>10) & 31 {
       0 => (man as f32 * 2f32.powi(-24)).to_bits(),
       31 => 0x7f80_0000,
       e => ((u32::from(e)+112)<<23)|(man<<13)
    };
    assert_eq!(v,expected,"index={i}");
 }
 eprintln!("half4: all 65536 patterns match (NaNs by class), 64-bit addresses, input and guard bytes unchanged");
}
"""
file.write_text(orig+test)
Path("test76.rs").write_text(test)
