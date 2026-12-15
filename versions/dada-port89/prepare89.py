from pathlib import Path as P
import json
s=P('../dada-port88/pack88.py').read_text()
s=s.replace("prev=z.parent/'dada-port87'","prev=z.parent/'dada-port88'").replace("internal/port87-internal-unreleased","internal/port88-internal-unreleased").replace("verified87.json","verified88.json")
s=s.replace('b6042821eca00287d294817951ed09dcceb600551a2b684e93aead248a345e6e','0b7ac0313c2ae814124fbf4ad738539cf580c6c99c3078240f107e6b9f9ad063')
s=s.replace('merged88-kernel','merged89-kernel').replace('dada-port88/merged','dada-port89/merged').replace("meta['changes']","meta['components']").replace("(z/check)","(prev/check)").replace("dest=d/'port88","dest=d/'port89").replace("(z/'verified88","(z/'verified89")
s=s.replace("b'dadacpu_profile',","b'dadacpu_profile',b'active-touch frame intervals',b'gesture-active frame intervals',b'vm_compression_limit',b'_gARM_FEAT_TLBIRANGE',")
s=s.replace("  cmd=' '.join", """  import zipfile
  donor=json.loads(zipfile.ZipFile(z.parent/'dada-port87/donor.zip').read('payload.json'))['kernel_args'].split()
  omit=set('dadahot=950 dadacool=900 dadatoohot=1050 dadaddr=15498 dadaddr_idle=2048 dadacpu_khz=0 dadagpu_mhz=0 caenv=CA_DISABLE_TILE_SHADERS=1 psci_idle=1'.split())
  use=set('dadagpu_mhz=1100 vm_compression_limit=262144 pandora_tu_debug=nocb psci_idle=2'.split())
  assert omit<=set(args) and use<=set(donor)
  args=[t for t in args if t not in omit]+[t for t in donor if t in use]
  assert len(args)==len(set(t.split('=')[0] for t in args))
  assert set('dadacpu_profile=2 dadacpu=3 dada=1 dadagpu=6 dadascan_zc=1 m2v-dyn-fb=1 tu-autotune=0 caenv=CA_DISABLE_INLINE_SDFS=1'.split())<=set(args)
  assert len(files)==847 and h(base['ramdisk'])==meta['ramdisk']
  assert all(k in files[m][3] for k in (b'pandora_tu_debug',b'nocb',b'tu-autotune',b'm2v-dyn-fb'))
  cmd=' '.join""")
P('pack89.py').write_text(s)
