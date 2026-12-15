from pathlib import Path
import hashlib, json, re, zipfile
from hashlib import sha256
w=Path(__file__).resolve().parent
out=w.parent/'dada-v76-out'
old=w.parent/'dada-v75-work'
s=(w/'suite76.log').read_text(errors='replace')
failed=lambda log:sorted(re.findall(r'^test ([^ ]+) \.\.\. FAILED$',log,re.M))
init=(w/'control6.log').read_text(errors='replace')
pattern=r'test result: FAILED. (\d+) passed; (\d+) failed; (\d+) ignored; 0 measured; 0 filtered out;'
m=re.search(pattern,s)
assert m and tuple(map(int,m.groups()))==(2739,4,18),s[-350:]
assert set(failed(s)).issubset(failed(init)) and len(failed(s))==4
assert re.search('17667 cell',s) and re.search('17667 cell',init)
assert 'test tests::env_registry::all_knob_reads_are_centralized_in_env_vars ... ok' in s
assert 'the_blessed_table_is_the_file_the_parts_read ... ok' in s
assert 'test tests::engine_half_moves::every_half_pattern_moves_as_its_bits ... ok' in s
assert 'test tests::engine_identity::a_buffer_kernel_reads_each_slot_at_its_pushed_device_address ... ok' in s
assert 'test tests::engine_identity::repeated_half4_load_v76 ... ok' in (w/'final-ios.log').read_text()
assert 'test tests::engine_identity::repeated_half4_load_v76 ... ok' in (w/'lastinterp.log').read_text()
assert 'one staged package' in (w/'run-checks.log').read_text()
note='最终转译器单元测试 2739 项通过、18 项标记忽略、4 项失败。在同一工具链下，未改转译器也能复现这四项。两项关于缺失或同名特化的可见函数引用，原实现错误接受了本应拒绝的输入。一项是 AMD 设备配置的光追标志冲突。一项是历史输出哈希表不匹配，新旧各有 17667 格差异，未重写基准表。前两项与 GB6 的函数拼接有关联风险，未能证明引发了本次崩溃。另跑的缓存、身份寻址、半精度和配置检查 47 项通过。'
doc=(w/'notes76.md').read_text().replace('@SUITE@',note).replace('短缩这段代码','缩短这段代码')
assert '@SUITE@' not in doc
(out/'v76-notes.md').write_text(doc,encoding='utf8')
v=json.loads((w/'verified.json').read_text())
n='dada-v76-7core-usb.bin'
assert sha256((out/n).read_bytes()).hexdigest()==v[n]['sha256']
backend=json.loads((w/'backend76.json').read_text())
v.update(device_test=False,unit_tests=dict(passed=2739,failed=failed(s),ignored=18,also_failing_in_unmodified_translator=failed(init),focused=47),validation=json.loads((w/'validation.json').read_text()),mps_unchanged=158,offline_pipeline_median_ms=backend['host_vkCreateComputePipelines']['13']['median_ms'],semantics_version=2303)
(out/'dada-v76-verified.json').write_text(json.dumps(v,indent=2))
src=out/'dada-v76-source.zip'
with zipfile.ZipFile(src,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
 for name in ('kernel75.py','metal75.py','DAG75.hpp','metal75.diff','RedwoodGPU.cpp.diff','MiniIOMobileFramebuffer.cpp.diff','hakios_dada_cpu.c.diff','hakios_dada_dpu.c.diff','test75.py','dagtest.cpp','test75.log','dagtest.log','cpu75.json','notes75.md','refine75.py','present75.py','finish_kernel.py'):
  z.write(old/name,'v75/'+name)
 for name in ('patch76.py','translator76.diff','rust76.ps1','env-rust.ps1','link.ps1','pack76.py','config76.sh','host76.py','measure76.c','bench76.sh','longval.ps1','variants76.py','variants_profile.py','matrix76.py','real76.py','realtest76.py','try16.py','compare76.py','interp76.py','test76.rs','verify76.ll','validate76.py','test_capture76.py','test_parser76.py','run-checks.py','lastinterp.log','final-ios.log','run-checks.log','parser76.log','pack76.log','link.log','rust76.log','realfinal.log','validation.json','backend76.json','half830.json','runtime-id.txt','lf76.py','coverage76.py'):
  z.write(w/name,'v76/'+name)
 for f in (w/'results').glob('*'):z.write(f,'v76/results/'+f.name)
 for name in ('v76-notes.md','parse-v76-log.py','capture-v76.py','dada-v76-verified.json'):
  z.write(out/name,name)
 z.writestr('v76/test-summary.txt','\n'.join([t for t in s.splitlines() if t.startswith('test result:') or t.endswith(' ... FAILED')])+'\n')
 z.writestr('v76/SPIRV-Tools-revision.txt',json.loads((w/'rev76').read_text())['sha']+'\n')
with zipfile.ZipFile(src) as z:
 assert z.testzip() is None and len(set(z.namelist()))==len(z.namelist())
 print('archive content CRC OK',len(z.namelist()))
fn=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
files=sorted(p for p in out.iterdir() if p.is_file() and p.name!='SHA256SUMS')
assert len(files)==6 and len(list(out.glob('*.bin')))==1
(out/'SHA256SUMS').write_text(''.join(f'{fn(f)}  {f.name}\n' for f in files),encoding='ascii')
for row in (out/'SHA256SUMS').read_text().splitlines():
 h,name=row.split('  ')
 assert fn(out/name)==h
print('VERIFIED',len(files),'files',v[n]['sha256'])
mem=Path('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
before=mem.read_bytes()
marker='## 当前工作方式'.encode()
msg='- 2026-12-12 v76 七核 USB 仅离线验证，尚未上机。F:/dada-v76-out/dada-v76-7core-usb.bin，SHA256 '+v[n]['sha256']+'。临时启动，绝不刷分区。日志脚本 capture-v76.py 只读，一次启动单独采集到 F:/dada-v76-work/logs-v76-*。先看 v76-notes.md、dada-v76-verified.json 和 F:/dada-v76-work/backend76.json。内核和 Metal 拼接基于 v75，新增单循环只读 half4 转译、缓存版本 2303。8 个卷积样例在电脑端编译中位数降 27.48%，158 个 MPS 函数输出不变，不代表手机提分。CPU 未改策略，新增七核窗口、进程与 GPU 等待关联。2739 项通过，18 忽略，4 项旧失败，包括两个可见函数链接场景。重点判断上滑闪回、GB6 Metal 是否完成和同条件分数，避免重复跑分。'
if msg.encode() not in before:
 assert before.count(marker)==1
 eol=b'\r\n' if b'\r\n' in before[:1500] else b'\n'
 pos=before.index(b'\n',before.index(marker))+1
 (w/'project-memory-before76.md').write_bytes(before)
 mem.write_bytes(before[:pos]+eol+msg.encode()+eol+before[pos:])
 assert mem.read_bytes().replace(eol+msg.encode()+eol,b'',1)==before
print('project record OK')
