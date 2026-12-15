from pathlib import Path as P
import os,re,json,hashlib
j=lambda p:json.loads(P(p).read_bytes())
h=lambda p:hashlib.sha256(P(p).read_bytes()).hexdigest()
d=P(P('current-session.txt').read_text().strip())
log=j(d/'live96.json')
assert not log['errors'] and len(log['log_sha256'])==9
for f,sha in log['log_sha256'].items():assert h(d/f)==sha
s=(d/max(log['log_sha256'])).read_text(errors='ignore')
assert 'D96d MPSS layout=0 part=modemfirmware_a ok=41 failed=1 bytes=74423631' in s
assert 'ipa_fws.mdt: open failed (err=2)' in s and 'D96 EFS metadata-only check rc=0' in s
assert 'SpringBoard[9]' in s
r=j('verified96d.json');e=j('verified96e.json')
assert j(d/'start.json')['image']==r['payloads']['a']['sha256']
for m in [r,e]:
 for slot,p in m['payloads'].items():
  assert h(P('internal')/p['file'])==p['sha256']
  assert not any(t.startswith(('bb=','mpss_','bb_')) for t in p['cmd'].split())
def objs(f):
 a=j(f)
 return {P(n).name:b for n,b in a.items() if not n.endswith('-kernel')}
a=objs('../dada-port96c/perf96.json')
b=objs('radio96e.json')
assert len(a)==len(b)==1146 and a.keys()==b.keys()
changed=sorted(k for k in a if b[k]!=a[k])
assert len(changed)==6
assert j('../dada-port96c/verified96.json')['ramdisk']==e['ramdisk']
assert P('test-e.log').read_text().strip().endswith('PASS') and P('extra.log').read_text().count('PASS')==2
xpc=sorted(set(re.findall(r'failed lookup: name = (com.apple.commcenter[\w.]+)',s)))
P('status.json').write_text(json.dumps(dict(complete=False,device='dada',session=d.name,usb_verified='V96d slot a',snapshot_count=9,late_sha256=h(d/'late.txt'),efs_metadata_rc=0,layout_conflicts=0,firmware_rc=5,ok_segments=41,stream_bytes=74423631,ipa_mdt_errno=2,missing_xpc=xpc,active_radio=False,offline_only='V96e',changed_vs_96c=changed,unchanged=1140),indent=2))
P('report.md').write_text(f'''# 小米 15 基带移植 · 2026-12-14

## V96d 实机结果

Android OS4.0.5.0.XOCCNXM 和 Fastboot 均报告 A 槽。安卓挂载记录确认 modem_a 在 /vendor/firmware_mnt，modemfirmware_a 在 /vendor/modem_firmware。设备树目录与 MPSS、DTB、IPA 的预留区起始地址对应，安卓未允许读取 reg 长度。

USB 临时启动后进入 SpringBoard。已核验 9 份采集记录及[最后一次诊断](./{d.name}/211603-088288.log)，另存了一次延后日志。四个 EFS 分区的元数据通过，内存检查报告 0 处冲突。MPSS 和 DTB 读通 41 个数据段，共读取 74,423,631 字节（含 MDT）。实机 MPSS 的 ELF 头有 43 项，本地参考只有 35 项，两者不能混用。

实机 ipa_fws.mdt 打开返回 2，整个检查返回 5。旧逻辑把首次读取失败和目录中缺文件都报成 2。日志不能确定哪一种发生了。CommCenter 的配置在 /redwood/LaunchDaemons 可见，实际 launchd.ios 的启动目录列表里没有它。服务查找仍失败，详见 [status.json](status.json)。

## V96e 离线版本

保留 A/B 槽一致性检查。让 UFS 就绪前的失败可重试，分别记录普通固件分区初始化结果和两个分区里的 IPA、GSI 文件名。将 23G90 原版 4 份配置通过 APFS 现有的内存目录机制提供给 /System/Library/LaunchDaemons，仅在指定启动参数、System 卷和已有 com.redwood.demo.plist 时启用。存在重名或对象号冲突就跳过。保留原版设备树选择条件。启动盘与 V96c 逐字节一致。未刷分区，基带诊断只读，原系统的 var_store 设置保留。

两次链接散列相同，1146 个对象中 1140 个与 V96c 一致，CPU、GPU、调度和显示未改。两套镜像均已解包核验。参考固件 36 段可读，模拟首次读取失败后可以恢复，非法槽和断读测试通过。TFTP 文件读取比对 541 条路径一致。模拟验证了服务配置按偏移读取、文件结尾、已有文件保护和普通文件转发。

## 未完成

V96e 未上机。下次 USB 临时启动需核对 D96e common、IPA 文件名、D96e job read、launchd 导入与服务日志。V96d、V96e 均未开启 MPSS 和基带桥，未读取 EFS 校准内容，未验证 SIM、注册、电话或移动数据。不能把读通固件当成基带已启动。未跑分。
''',encoding='utf8')
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
b=m.read_bytes()
mark='## 当前工作方式'.encode()
note='- 2026-12-14 V96d 已 USB 临时启动并结束采集，实机 A 槽 modemfirmware 读通 MPSS 和 DTB 共 41 段，ipa_fws.mdt 打开失败，CommCenter 未注册。V96e 已编译、打包和离线测试，修订缓存重试和系统目录只读服务配置，未上机，未开 MPSS。记录在 F:/dada-port96d/report.md。后续临时检查用 boot96e.py 和 collect96e.py。'.encode()
if note not in b:
 assert b.count(mark)==1
 nl=b'\r\n' if b'\r\n' in b[:256] else b'\n'
 tmp=m.with_suffix('.session96d.tmp')
 assert not tmp.exists()
 P('before-session96d.md').write_bytes(b)
 tmp.write_bytes(b.replace(mark,mark+nl+nl+note,1))
 assert m.read_bytes()==b
 os.replace(tmp,m)
print('verified',changed,xpc)
