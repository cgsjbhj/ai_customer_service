# 企微 C-SDK 库文件

## 用途

本目录存放企微会话内容存档 C-SDK 的 Linux x86_64 动态链接库文件。

## 文件

- `libWeWorkFinanceSdk_C.so` — 企微官方 SDK 编译产出（约 2MB）

## 来源

需从企微开发者中心（https://developer.work.weixin.qq.com/）下载 `libWeWorkFinanceSdk_C.so`。

## 版本

对应 SDK 包 sdk_x86_v3_20250205。

## 部署说明

- Docker 镜像需显式 COPY 此目录到容器。
- macOS 开发环境无法加载 `.so`，SDK 封装层会优雅降级（日志告警 + 跳过拉取）。
- 若 `.so` 文件缺失，不影响系统启动和调度器正常运行。
