from save_progress import c,save,P,json
from audit97c import verify
import subprocess as sp,sys
p=c/'compare_bridge.py'
s=p.read_text(encoding='utf8')
if 'failed_channel_mask' not in s:
 s=s.replace("return {k:int(v) for k,v in re.findall(r'(\\w+)=(-?\\d+)',line)}",r"""fields={k:int(v,16 if k in ('channels','ifaces') else 10) for k,v in re.findall(r'(\w+)=(-?[a-f0-9]+)\b',line)}
  if 'channels' in fields:fields['failed_channel_mask']=fields.pop('channels')
  return fields""").replace("channels=any(row.get('channels',0)>0 for row in opens)","qmux_client=any(row.get('ifaces',0)&0x30 for row in opens)").replace('ctrl=ctrl,channels=channels','ctrl=ctrl,qmux_client=qmux_client').replace("'ctrl','channels'","'ctrl','qmux_client'")
 s=s.replace(" print('V97b',old)", """ assert signals('D96j opens phase=4 bb=6 ctrl=1 ifaces=1f channels=ff')['qmux_client']
 assert not signals('D96j opens phase=4 bb=6 ctrl=0 ifaces=3 channels=30')['qmux_client']
 print('V97b',old)""")
 p.write_text(s,encoding='utf8')
sp.run([sys.executable,'compare_bridge.py'],check=True,stdout=sp.DEVNULL)
folder=P((c/'current-session-97c.txt').read_text().strip())
audit=verify(c,'97c',folder)
new=json.loads((c/'comparison.json').read_bytes())['V97c']
assert new['link_ok'] and new['process_running'] and not new['qmux_client'] and not new['two_way']
assert audit['diagnostic_complete'] and audit['shutdown_verified'] and not audit['registered_rounds']
assert len(set(row.split(' bb=')[1] for row in audit['opens']))==1
assert all(v['mode']['op']==5 and v['sim']['primary']==7 and v['sim']['usim0']==7 and v['net']['reg']==2 for v in audit['rounds'].values())
assert audit['usb_errors']==0 and audit['logs']==24 and audit['ready_ms']==[668]
f=c/'report.md'
s=f.read_text(encoding='utf8').replace('实际运行时路径、进程权限和接管结果仍需上机确认。','运行结果见下。')
if '## 真机结果' not in s:
 s=s.replace('## 验证与恢复','''## 真机结果

A 槽临时启动，24 份快照，USB 错误为零。[V97b 和 V97c 对照](comparison.json)及[完整核验](bridge.log)均通过。链接已生效，源目录与链接路径的内核查找均返回 0。CommCenter 已运行，基础接口从 11 次增加到 43 次。PBL 与 SAHARA 成功创建用户客户端，掩码 0x03。第一槽 USIM 三次均就绪，主应用已分配。基带 668 ms 就绪，发现 55 项服务。三轮仍为低功耗模式 5，注册状态 2，未附着，控制客户端、QMUX 客户端及双向收发为零。60 秒结束后正常关停，EFS LUN5 复核零改写。

核对 [桥接源码](../dada-port97/HakiosBaseband.cpp) 后发现旧日志的 channels 字段仅统计打开失败掩码，0 不能用来推断所有通道都没打开。ifaces 的第 0、1 位对应 PBL 和 SAHARA，第 4、5 位对应 QMUX1、QMUX2。resets=46 是复位类方法调用计数，不能当作物理重启次数。实际基带启动前已到 SBL，在随后的 5 个快照里 SAHARA 都停留在 WAIT_HELLO_RESP，硬件 READY 后 bootstage=2 也没有改变这个阶段。仍需区分握手消息未读、未回复和重复打开后遗漏发送。不能据此判定 SIM 或射频硬件有问题。

## 验证与恢复''')
 f.write_text(s,encoding='utf8')
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
raw=m.read_bytes()
m.write_bytes(raw.replace('V97c 仅桥接模式补 /private/preboot 到 /redwood 的只读目录链接，离线核验通过，未上机。'.encode(),'V97c 临时桥接已核验，24 份日志，路径成功，第一槽 USIM 和主应用就绪。PBL、SAHARA 客户端已打开，5 个快照均等待 HELLO_RESP，尚无 QMUX 客户端或注册，正常关停，EFS 复核零改写。channels 字段仅为失败掩码。'.encode(),1))
save(c,'97c',[dict(folder=folder.name,**new,**{k:audit[k] for k in 'logs usb_errors ready_ms registered_rounds shutdown_verified'.split()})])
