## Why

客服业务需要将附件（如用户上传的截图、后端生成的报表文件）持久化存储到腾讯云 COS 并提供访问地址。目前项目仅有本地磁盘上传能力（`KNOWLEDGE_UPLOAD_DIR`），缺少对象存储集成，跨实例无法共享文件。

## What Changes

- 在 `backend/utils/` 下新增 `COSFileUploader` 公用工具类，封装腾讯云 COS 简单上传
- 新增 COS 配置项（密钥、地域、桶名）到 `Settings`
- 添加 `qcloud_cos` Python SDK 依赖
- 支持两种上传方式：字节流（前端上传）和本地文件路径（后端自产文件）
- 上传 Key 统一前缀 `ai-customer-service/{module_name}/{YYYY-MM-DD}/{file_name}`
- 返回 `CosUploadResult`（文件名 + 访问地址）

## Capabilities

### New Capabilities

- `cos-file-upload`: COS 文件上传公用工具，封装腾讯云对象存储简单上传，支持字节流和本地文件两种输入，返回对象访问地址

### Modified Capabilities

_无_

## Impact

| 类别 | 影响 |
|------|------|
| 依赖 | `backend/pyproject.toml` 新增 `qcloud_cos` |
| 配置 | `backend/app/core/config.py` 新增 4 个 COS 必填字段 |
| 新增文件 | `backend/utils/cos_uploader.py` |
| 测试 | `tests/unit/test_cos_uploader.py` |
