exec(open('audit88.py').read())
md=f'''# V88 小米 15 离线记录

未完成全部移植，未发布，未上机。用户只接受全部功能整合后的集中验收，期间不安排试用或跑分。本轮未操作手机。

## 版本和验证

内部镜像 SHA-256 为 {v['sha256']}。保留 V87 的完整 847 个文件系统节点与相同的 CPU 动态调频和温控设置。核对 1146 个链接输入，只有显示驱动和处理器电源管理两个目标发生变化。GPU53、Turnip GPU32、独立预热、既有亮度及 415,30 静态胶囊保留。主机和构建虚拟机均为离线构建流程，参见 verified88.json、audit88.json。

## 显示

V86 的 SwapWait 直接返回成功。V88 移入红魔按提交序号判断的忙碌返回和有界等待（最长 12 毫秒），三缓冲下由显示切换处理线程更新序号。超时仍保留旧缓冲引用，待后续确认安全才释放。同步超时后允许调用方继续执行，不能推断硬件已经完成。V86 旧帧日志不等于可见闪屏。

接入红魔的部分图层提交、保留与清除、窗口服务切换清理、活动帧优先定时和触摸恢复。未修改的保留图层跳过等待新提交的循环。保留小米的屏幕关闭行为，未启用依赖红魔唤醒回调的息屏间隔。Clang 与 GCC 分别在 ASan、UBSan 下运行 100000 次刷新和序号检查、65536 种图层组合，并用模拟锁和屏幕状态执行实际 SwapWait 方法。未覆盖实机多线程竞态和屏幕观感。

## 阻塞

V86 的 47 份旧日志能确认四个基带校准分区的设备名，不能确认小米的分区起止扇区、长度和类型。红魔代码按红魔自己的表校验，不能假设本机完全相同。未能落地分区布局适配，保留原校验，未启用基带。此版本和 V87 基带对象相同。仍缺本机权威布局及能保持系统正常激活流程的通信服务接入，旧日志存在四类服务查找失败。没有修改通信服务、读写手机基带分区或开启数据会话。

V88 没有控制中心、闪屏、桌面图标或性能的实机结论。不得以静态回读、主机模拟、代码链接或旧基线成绩宣称达到目标。
'''
P('report88.md').write_text(md,encoding='utf8')
with zipfile.ZipFile('evidence88.zip','w',zipfile.ZIP_DEFLATED) as f:
 for g in ['*.py','*.inc','*.patch','*.json','*.log','*.cpp','*.filelist','*.txt','report88.md','psci_smp.c']:
  for p in P('.').glob(g):f.write(p)
with zipfile.ZipFile('evidence88.zip') as f:assert f.testzip() is None
m=P('F:/download-edge/ios-dada/PROJECT_MEMORY.md')
s=m.read_text(encoding='utf8')
key='## 当前工作方式'
assert key in s
if 'dada-port88/report88.md' not in s:
 shutil.copy2(m,'memory-before88.md')
 note='- 2026-12-14 最新离线记录见 F:/dada-port88/report88.md。V88 接入红魔 SwapWait、图层与客户端交接、触摸恢复及刷新定时。未完成蜂窝接入，未上机，未发布。用户明确要求不要中间汇报、不要安排中间版本测试，等约定功能全部移植并核对同一份镜像后再联系。V86 仍为最后实测版本。'
 m.write_text(s.replace(key,key+'\n\n'+note,1),encoding='utf8')
print('archive checked',h(P('evidence88.zip')))
