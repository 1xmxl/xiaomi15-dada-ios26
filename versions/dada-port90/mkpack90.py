from pathlib import Path as P
import json
p=P('../dada-port89')
s=(p/'pack89.py').read_text()
s=s.replace("prev=z.parent/'dada-port88'","prev=z.parent/'dada-port89'").replace("internal/port88-internal-unreleased","internal/port89-internal-unreleased").replace("verified88.json","verified89.json")
s=s.replace('0b7ac0313c2ae814124fbf4ad738539cf580c6c99c3078240f107e6b9f9ad063','9976ec8dc8162321f9d99bd2f48603de4dd42fbe3cdb52b0fe1291be064f30bc')
s=s.replace('merged89-kernel','merged90-kernel').replace('dada-port89/merged','dada-port90/merged').replace("dest=d/'port89","dest=d/'port90").replace("(z/'verified89","(z/'verified90")
s=s.replace("b'dadacpu_profile',","b'dadacpu_profile',b'fb_clear_on_present',b'surf_clear_ms',b'10showLayers',b'13compositeRows',b'fbCompositeLayersRange',b'dadascan_zc_slots',b'dadascan_zc_pipe',")
s=s[:s.index(' for check in')] + """ assert 'Display gates PASS' in (z/'tests90.log').read_text()
 assert (z/'wait90.log').read_text().count('PASS')==2
""" +s[s.index(' with tempfile'):]
s=s[:s.index('  import zipfile')]+"""  args.extend(['dadascan_zc_slots=2','dadascan_zc_pipe=1'])
  assert set('psci_idle=2 dadagpu_mhz=1100 pandora_tu_debug=nocb'.split())<=set(args)
"""+s[s.index('  assert len(args)'):]
P('pack90.py').write_text(s)

