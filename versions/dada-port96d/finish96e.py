from pathlib import Path as P
import json,hashlib,re,plistlib,os
j=lambda f:json.loads(P(f).read_bytes())
h=lambda f:hashlib.sha256(P(f).read_bytes()).hexdigest()
d=P(P("current-session-e.txt").read_text().strip())
m=j('verified96e.json')
a=j(d/'start.json')
assert a['image']==m['payloads']['a']['sha256']==h(a['payload'])
assert a['kernel']==m['kernel']==h('radio96e-kernel')
r=j(d/'live96.json')
assert not r['errors'] and len(r['log_sha256'])==12
for f,b in r['log_sha256'].items():assert h(d/f)==b
p=d/max(r['log_sha256'])
s=p.read_text(encoding='utf8',errors='replace')
assert all(t in s for t in ['dada_cc=1 dada_slot=1','D96 EFS metadata-only check rc=0','D96e common=modem_a rc=0 MPSS ok=41 fail=0','D96e modem_a ipa_fws.mdt bytes=4204','D96d MPSS layout=0 part=modemfirmware_a ok=44 failed=0 bytes=74447419','D96d firmware read check rc=0','D96e System CommCenter jobs=4 ro','CommCenter [17]) <Notice>: job state = running','Successfully spawned CommCenterMobileHelper','com.apple.CommCenter.plist, error = 138'])
for name,digest in m['jobs'].items():
 assert h(P('stock')/name)==digest and 'D96e job read '+name in s
assert not re.search(r'panic\(cpu|com.apple.CommCenter \[17\]\).*exited',s)
cc,nc=[plistlib.loads(P('stock/com.apple.CommCenter'+suffix+'.plist').read_bytes()) for suffix in ['','-noncellular']]
assert cc['_LimitLoadToDeviceTree']==nc['_LimitLoadFromDeviceTree']=='baseband'
miss=re.findall(r'failed lookup: name = (com.apple.commcenter[\w.]+)',s)
assert miss==['com.apple.commcenter.carrierspace.xpc']*2
assert set(miss).issubset(set(cc['MachServices'])-set(nc['MachServices']))
new=dict(session=d.name,image=a['image'],test_end=r['end'],snapshots=12,last_log=p.name,slot='a',efs_metadata_rc=0,layout_conflicts=0,mp_ss_dtb_segments=41,ipa_segments=3,ok_segments=44,stream_bytes=74447419,firmware_rc=0,commcenter='running noncellular',cellular_import_error=138,missing_xpc=sorted(set(miss)),active_radio=False,complete=False)
(d/'checks96e.json').write_text(json.dumps(new,indent=2))
st=j('status.json')
if 'V96d' not in st:
 st.pop('offline_only',None)
 st=dict(V96d=st)
st.update(V96e=new,complete=False)
P('status.json').write_text(json.dumps(st,indent=2))
report=P('report.md')
t=report.read_text(encoding='utf8').split('## 未完成')[0].split('## V96e 实机')[0]
report.write_text(t+f'''## V96e 实机验证

2026-12-14，A 槽 USB 临时启动。12 份日志的 SHA-256 已核对。[最后一份日志](./{d.name}/{p.name}) 和 [核验记录](./{d.name}/checks96e.json) 已保存。

- EFS 元数据检查返回 0，内存布局检查未发现冲突。modemfirmware_a 读通 MPSS 和设备树 41 段，modem_a 找到 ipa_fws.mdt 并读通另外 3 段。合计 74,447,419 字节，44 段成功，0 段失败。只验证读取和布局，未执行固件认证或启动。
- launchd 读取了 4 份原版配置，CommCenter 以非蜂窝模式运行，MobileHelper 已启动。V96d 的四类查找失败中，只有 carrierspace.xpc 还出现，最后一份日志中共两次。其余三项未再报查找失败，未逐个进行功能调用。
- 蜂窝版要求设备树中有 baseband 节点。此版未启用 MPSS 或基带桥，launchd 拒绝加载蜂窝配置并返回 138。下一步需验证基带硬件启动、桥接和蜂窝版服务，再检查 SIM 和网络注册。本轮未刷分区，未跑分。
''',encoding='utf8')
memp=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=memp.read_bytes()
mark='## 当前工作方式'.encode()
note='- 2026-12-14 V96e 已完成 A 槽 USB 临时验证，12 份日志已核验。MPSS、DTB、IPA 共 44 段全部可读，布局无冲突。CommCenter 非蜂窝模式运行，蜂窝配置报 138，carrierspace.xpc 仍缺失。未启动 MPSS 或基带桥，未验证 SIM。详见 F:/dada-port96d/report.md 和 status.json。'.encode()
if note not in b:
 assert b.count(mark)==1
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 tmp=memp.with_suffix('.session96e.tmp')
 assert not tmp.exists()
 P('before-session96e.md').write_bytes(b)
 tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert memp.read_bytes()==b
 os.replace(tmp,memp)
assert j('status.json')['V96e']==j(d/'checks96e.json')
print(new)
