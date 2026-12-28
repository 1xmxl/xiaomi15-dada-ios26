# 小米 15 V98 双系统构建记录

适用范围为本次 4 KiB 逻辑块、20 GiB darwin 和 12 GiB var 的专用布局。分区边界固定，不能在其他容量、DSU 或旧版 64 GB 布局上套用。工具只做离线构建，不包含 GPT 和设备写入脚本。

| LUN 0 分区 | 首块 | 末块（含） | 内容 |
| --- | ---: | ---: | --- |
| darwin | 55652864 | 60895743 | 23G90 APFS，分区内日志和 DADABOOT |
| var | 60895744 | 64041471 | 12 GiB HFSX |

在 [V98 构建步骤](V98-DSU.md) 的 build_v98_inputs.py 命令中增加 --dual32，指定新的输出文件。该选项在临时目录打补丁并编译另外两个 UFS 驱动。链接控制组仍为 V97i。链接成功后将新版 radio98-kernel 另存为 radio98-dual32-kernel，保留原 DSU 文件。下面的 ASSETS 指向已准备好的开发素材目录。

```sh
python tools/v98_dual32.py --daily "$ASSETS/dada97i-daily.bin" --kernel "$ASSETS/radio98-dual32-kernel" --mode three --output v98-dual32-three.img
```

显示模式还可指定 six。输出是放在 darwin 相对块 5061120 的 DADABOOT 载荷，不能作为 Android boot 镜像或整个系统卷使用。两种模式均保留 var_fs=hfs、ufs_write=1 和 ufs_native_only=1。内核只在分区名、起点、长度、块大小及逻辑单元匹配时开放 HFSX 设备。控制器另行限制写入边界。禁用旧的裸 var_store 访问，禁止迁入旧布局的数据。

用户态仍用原始 daily RAM 盘。启动时 init 会尝试从旧 var_store 读取，驱动将拒绝该访问，旧初始化程序仍有可能写入迁移标记。旧日志里的 21.6 GiB 没有更新。首次使用只允许全新空白的专用 var，因为 init 在识别不到 HFSX 时会尝试格式化。挂载失败会退回临时存储，需确认实际挂载点和跨重启持久化才能验收。

2026-12-28 离线构建核验结果如下。

| 文件 | SHA-256 |
| --- | --- |
| radio98-dual32-kernel | f3c0e10827ef2abbaed818a818c107bf300d9f338a1984134f6835c7efd9d8af |
| v98-dual32-three.img | c59f77d7a9a88eaba77f3c52d20a6c409c70a88526efc9593c035c1d493f73fa |
| v98-dual32-six.img | 6b7e50a4792da6777ee5d1e27c65212ede5517ad4b3e46c5844a3c4d6b47ca2a |
