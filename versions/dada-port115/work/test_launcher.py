from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import sys,struct,contextlib,io
sys.path.insert(0,str(Path('F:/15ios/V115').resolve()))
import launch_v103_7core as l
base=l.unpack_xnup((l.OUT/'v103-dual32-cell-7core.bin').read_bytes())
def fake_run(cmd,**kwargs):
    assert not any(k in cmd for k in ['flash','erase','reboot','set_active'])
    calls.append(cmd[3])
    if cmd[3]=='stage':
        parts.append(Path(cmd[4]).read_bytes())
    if cmd[3]=='boot':assert Path(cmd[4]).name==('dada108-extra.img' if any(v.startswith('--extra-ram') for v in sys.argv) else 'dada92-usb.img')
for devs,cap in [([[]],0),([['wrong']],0),([['xnuloader']],0),([['DADA_DEVICE_SERIAL','other']],0),([['DADA_DEVICE_SERIAL'],['xnuloader']],0x8000000),([['DADA_DEVICE_SERIAL'],['xnuloader']],0x6000000)]:
 calls=[];parts=[]
 with patch.object(l,'run',fake_run),patch.object(l,'devices',side_effect=devs),patch.object(l.time,'sleep'),patch.object(l.subprocess,'run',return_value=SimpleNamespace(stdout='max-download-size: '+hex(cap),stderr='')),patch.object(sys,'argv',['launcher','--camst']),contextlib.redirect_stdout(io.StringIO()):
    try:l.main()
    except ValueError as e:
        assert not cap and 'Connect only Xiaomi' in str(e) and not calls
        continue
    assert cap and calls[0]=='boot' and calls[-1]=='oem'
    if cap==0x8000000:
        assert calls==['boot','stage','oem']
        loaded=l.unpack_xnup(parts[0])
        assert loaded['kernel']==base['kernel'] and loaded['ramdisk']==base['ramdisk'] and b'camst=1' in loaded['cmdline']
    else:
        assert calls==['boot','oem','stage','stage','oem']
        assert parts[0]==base['ramdisk'] and parts[1][32:32+len(base['kernel'])]==base['kernel'] and b'camst=1' in parts[1][-1100:]
        assert struct.unpack_from('<I',parts[1],4)[0]+8==len(parts[1])
for opt, mode in [('',0),('--prefer-gmem',0),('--extra-ram',0),('--extra-ram-10g',0),('--diag',0),('--legacy-scheduler',0),('--legacy-display',0),('--dual-ring',0),('--single-ring',0),('--legacy-clock',0),('--frame-info',0),('--camera-ui',2),('--desktop-only',3),('--ui-bench',5),('--ui-flow',5),('--ui-soak',4)]:
    calls=[];parts=[]
    argv = ['launcher']+([opt] if opt else [])
    with patch.object(l,'monitor_flow') as monitor,patch.object(l,'run',fake_run),patch.object(l,'devices',side_effect=[['DADA_DEVICE_SERIAL'],['xnuloader']]),patch.object(l.time,'sleep'),patch.object(l.subprocess,'run',return_value=SimpleNamespace(stdout='max-download-size: 0x03f00000',stderr='')),patch.object(sys,'argv',argv),contextlib.redirect_stdout(io.StringIO()):
        l.main()
    assert monitor.call_count==int(mode==5)
    assert calls==['boot','oem','stage','stage','oem']
    cmdline=parts[1][-1100:].split(b'cmdline\0')[-1]
    assert (b'cputop=15' in cmdline)==(opt=='--diag')
    assert (b'xram=1' in cmdline)==(opt=='--extra-ram')
    assert (b'xram=2' in cmdline)==(opt=='--extra-ram-10g')
    assert cmdline.count(b'tu-autotune=')==1
    assert cmdline.count(b'caenv=')==2 and b'm2v-dyn-fb=' not in cmdline
    for option in (b'CA_DISABLE_INLINE_SDFS',b'CA_DISABLE_FILTER_MERGING'):
        assert b'caenv='+option+b'=1' in cmdline
    assert (b'tu-autotune=4' if opt=='--prefer-gmem' else b'tu-autotune=0') in cmdline
    assert (b'camst=' in cmdline) == bool(mode)
    for flag in (b'fb85=0',b'dpu_us=1000'):
        assert (flag in cmdline) == (opt == '--legacy-display')
    assert (b'fast_pri=37' in cmdline) == (opt == '--legacy-scheduler')
    assert cmdline.count(b'dadagpu_preempt=')==1
    assert (b'dadagpu_preempt=0' if opt=='--single-ring' else b'dadagpu_preempt=1') in cmdline
    assert (b'fbfi=0' in cmdline) == (opt == '--legacy-clock')
    assert (b'fbfi=1' in cmdline) == (opt == '--frame-info')
    if mode:assert f'camst={mode}'.encode() in cmdline
with patch.object(sys,'argv',['launcher','--camst','--camera-ui']),contextlib.redirect_stderr(io.StringIO()):
    try:l.main()
    except SystemExit as e:assert e.code==2
    else:raise AssertionError('conflicting camera test modes')
with patch.object(l,'devices',side_effect=AssertionError('check must stay offline')),patch.object(sys,'argv',['launcher','--ui-flow','--frame-info','--check']):
    l.main()
assert '--cam' not in (l.OUT/'Start-USB.cmd').read_text()
print('USB mock OK: device checks, both transfer sizes, default camera off, exclusive test modes')

with patch.object(l,'devices',side_effect=AssertionError('unexpected device access')):
    for arg,expected in [('--dadabatt-src 0',b'dadabatt_src=0'),('--dadabatt-src 2',b'dadabatt_src=2'),('--dadagov-sustain-ms 0',b'dadagov_sustain_ms=0')]:
        with patch.object(sys,'argv',['launcher','--check',*arg.split()]),patch.object(l,'pack_xnup',wraps=l.pack_xnup) as packed,contextlib.redirect_stdout(io.StringIO()):
            l.main()
            assert expected in packed.call_args.args[0]['cmdline'].rstrip(b'\0').split()
    for opts in ('--extra-ram --extra-ram-10g','--dadabatt-src 3','--dadagov-sustain-ms 0 --dadabatt-src 0'):
        with patch.object(sys,'argv',['launcher','--check',*opts.split()]),contextlib.redirect_stderr(io.StringIO()):
            try: l.main()
            except SystemExit as e: assert e.code==2
            else: raise AssertionError(opts)
    with patch.object(sys,'argv',['launcher','--check','--extra-ram','--diag','--frame-info','--ui-flow','--dadabatt-src','2']):
        try: l.main()
        except ValueError as e: assert 'command line' in str(e) or 'prefix' in str(e)
        else: raise AssertionError('oversize command line')
print('PASS CPU A/B tokens, invalid source and mutually exclusive modes, 920-byte rejection before device access')


with patch.object(l,'devices',side_effect=AssertionError('LLCC test must remain offline')):
    for flags in ('', '--extra-ram --diag','--extra-ram-10g --diag --frame-info --ui-flow',
                  '--single-ring --diag --extra-ram-10g --ui-soak --frame-info'):
        with patch.object(sys,'argv',['launcher','--check','--gpu-llcc',*flags.split()]),patch.object(l,'pack_xnup',wraps=l.pack_xnup) as packed:
            l.main()
            cmd = packed.call_args.args[0]['cmdline'].rstrip(b'\0')
            assert len(cmd)<=920 and cmd.split().count(b'dadagpu_llcc=1')==1
            assert [t.split(b'=')[1] for t in cmd.split() if t.startswith((b'dadagpu_preempt=',b'gq='))]==[b'0' if 'single-ring' in flags else b'1']
    with patch.object(sys,'argv',['launcher','--gpu-llcc','--extra-ram-10g','--diag','--ui-flow','--frame-info','--dadabatt-src','0','--check']):
        try: l.main()
        except ValueError as e: assert 'command line' in str(e) or 'prefix' in str(e)
        else: raise AssertionError('oversized LLCC combination')
print('PASS LLCC default/alias/dual/single, over-budget refusal before any device call')

from itertools import product
orig = base['cmdline'].rstrip(b'\0').decode('ascii')
sizes, margins = [], []
for sm,mem,sample,diag,llcc,single,flow,frame,ap,off in product(range(3),range(3),*[range(2)]*8):
    argv = ['--check','--sensors-v2',str(sm)]
    if off and flow: continue
    if off: argv.append('--scene-backoff-off')
    if ap: argv.append("--adsp-ssc-2ms")
    if mem: argv.append(['','--extra-ram','--extra-ram-10g'][mem])
    for active,name in zip((sample,diag,llcc,single,flow,frame),('sample','diag','gpu-llcc','single-ring','ui-flow','frame-info')):
        if active: argv.append('--'+name)
    args = l.parse_args(argv)
    cmd, margin, test = l.make_cmdline(orig,args,mem)
    toks = cmd.split()
    assert (int(args.extra_ram)+2*int(args.extra_ram_10g))==mem and test==5*flow
    assert toks.count('sbo=1')==off
    assert toks.count('s2=1')==sample*diag and toks.count('ap2=2')==ap
    assert toks.count('sample=0')==1-sample and toks.count('cputop=15')==diag
    assert [v for v in toks if v.startswith('xram=')]==([f'xram={mem}'] if mem else [])
    assert [v for v in toks if v.startswith('sv=')]==([] if sm==1 else [f'sv={sm}'])
    assert sum(t in ('dadagpu_llcc=1','gl=1') for t in toks)==llcc
    sizes.append(len(cmd.encode('ascii')))
    margins.append(margin)
    try: l.make_cmdline(orig+' padding='+'x'*128,args,mem)
    except ValueError as err: assert 'prefix' in str(err) or 'command line' in str(err) or 'cmdline length' in str(err)
    else: raise AssertionError('oversize accepted')
with contextlib.redirect_stderr(io.StringIO()):
    for invalid in ['3','-1','x']:
        try: l.parse_args(['--sensors-v2',invalid])
        except SystemExit as e: assert e.code==2
        else: raise AssertionError(invalid)
assert len(sizes)==1728 and max(sizes)<=920 and min(margins)>=19
for tier in ('','--extra-ram','--extra-ram-10g'):
    with patch.object(l,'devices',side_effect=AssertionError('offline only')),patch.object(sys,'argv',['launcher','--check','--sample','--diag','--scene-backoff-off',*tier.split()]),patch.object(l,'pack_xnup',wraps=l.pack_xnup) as packed:
        l.main()
        assert packed.call_args.args[0]['cmdline'].rstrip(b'\0').split().count(b'sbo=1')==1
with contextlib.redirect_stderr(io.StringIO()):
    try:l.parse_args(['--check','--scene-backoff-off','--ui-flow'])
    except SystemExit as e:assert e.code==2
    else:raise AssertionError('dual test mode')
print(f'PASS V115 {len(sizes)} command lines, {len(sizes)} overflow rejections, 3 invalid modes, max={max(sizes)}/920 prefix_margin_min={min(margins)}')
