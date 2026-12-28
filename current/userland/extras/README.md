# 用户空间辅助工具源码

本目录补齐了先前仓库里缺少的几份小米 15（dada）iOS 26.6.2（23G90）用户空间源码和权限配置，方便协作者查看和修改。

| 文件 | 用途 |
| --- | --- |
| `dada_register_apps.m` | 原生 `arm64e` 系统应用注册工具，用于把 `/Applications` 下的系统应用登记到主屏 |
| `dada-app-reg-entitlements.plist` | 应用注册工具配套权限配置 |
| `dada_settings_fix.m` | 设置应用相关修复源码 |
| `dada_swift_clock.c` | Swift 19.2 MHz 时基适配测试与辅助源码 |
| `dada_import_photo.m`、`photo_entitlements.plist`、`photo_info.plist` | 照片导入辅助程序及权限、配置 plist |
| `dada_install_geekbench.m`、`install_entitlements.plist` | Geekbench 5 安装辅助源码及权限 plist。代码里默认的 `192.168.137.1` 是 Windows 移动热点网关地址，使用前按本地环境调整 |

这批文件需要配合本地 iOS SDK、`clang` 和签名工具（例如 `rcodesign` 或 `ldid`）交叉编译。仓库内 `current/userland/` 另外保留了 `v43` 音频插件、`v46` persona、`v48` `var_store`、`v49` `init` 和 `libmini`。
