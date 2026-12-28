# P1 后摄单项测试

使用 fix40 配合 audio21-fix27p-camera.apfs。保留原 fix27p 作为对照。此版解决回退后缺失相机 M2 组件的问题，尚未验证预览和拍照。

- 以 27p 为底，恢复 30e 的 M2 v3 库和三张模式表。仅替换摄像头守护进程的旧手电筒加载项。仅 cameracaptured 加载 M2，前摄保持关闭。WebKit 注册、键盘、桌面和其余配置均维持 27p。
- 在本目录执行 `~/.local/bin/python3.12 -B build_camera.py`。校验两份输入镜像的 SHA-256，已有输出时仅验证。两次解包回读通过，1087 项仅五处变化，inject.conf 为 3937 字节。输出 SHA-256 为 `04a7c95e9d5be61555dfe5161dfe9f9f42fe8a70d0c550089303c3d7210ce974`。
- `../../logs/boot-fix40-fix30e-200s.log` 第 5277 行是 PID 129 被 Jetsam 0x4 回收。第 6546、7080 行重启后成功加载 M2。第 9257–9267 行读出双 ID 并创建一路流，第 10504–10506 行释放时两次计数均为零。没有看到 Camera 主程序启动或开始采集的证据。第 9259 行 hw_dma=0 为探测时初值，见 fix40-camera-src/annibale_camera_hw.inc 第 213 行和 annibale_camera_native.inc 第 539 行。不能据此判定 DMA 失效或相机导致卡启动。
- 分开采集进桌面、控制中心手电筒开关、相机后摄预览十秒、拍照保存和退出重开日志。运行 `python3 -B check_camera.py 文件名` 检查。多次 stop 可能是同一会话的重复回收，不能加总。需要目测预览、相册成片和手电筒，日志有帧数依然不能证明画面正确。若卡启动，保持同一内核换回原 27p 复核。
