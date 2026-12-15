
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
         let mut push = vec![0u8; plan.push.push_range.map_or(0, |(_, end)| end as usize)];
        let mut read = Vec::new();
        // The grid builtin's region, as the identity domains fill it: base 0, the threadgroup
        // size, and the grid.
        let region = region_bytes([0; 3], [GROUP * GROUPS, 1, 1], [GROUP, 1, 1]).expect("packs");
        for f in &plan.push.fields {
            let o = match f.loc {
                PushLoc::Push { offset } => offset as usize,
                PushLoc::ArgumentTable { .. } => panic!("{stem}: {f:?} spilled"),
            };
            match f.field {
                PushField::SlotGuestBase(s) => {
                    let (base, bind) = at[s.index as usize];
                    push[o..o + 8].copy_from_slice(&slot_word(base + bind).to_le_bytes());
                    read.push(s);
                }
                PushField::SlotBounds(s) => {
                    let (_, bind) = at[s.index as usize];
                    let bytes = [bits.len(), halves.len(), out.len()][s.index as usize];
                    push[o..o + 8].copy_from_slice(&bounds_word(bytes, bind));
                }
                PushField::ZeroAddress => {
                    push[o..o + 8].copy_from_slice(&ZERO_UNMAPPED.to_le_bytes())
                }
                PushField::DispatchRegion => push[o..o + 32].copy_from_slice(&region),
                _ => panic!("{stem}: unexpected push field {f:?}"),
            }
        }
        read.sort();
        assert_eq!(read, [slot(0), slot(1), slot(2)], "{stem}");
        let buffer = |(address, _): (u64, u64), bytes: &Vec<u8>| Buffer {
            slot: None,
            address: Some(address),
            bytes: bytes.clone(),
        };
        let res = Resources {
            buffers: vec![
                buffer(at[0], &bits),
                buffer(at[1], &halves),
                buffer(at[2], &out),
            ],
            push,
            spec: local_size(GROUP),
        };
        let cfg = Config {
            workgroups: [GROUPS, 1, 1],
            ..Config::default()
        };
        let got = run(&module, &cfg, res).unwrap_or_else(|e| panic!("{stem}: {e}"));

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
