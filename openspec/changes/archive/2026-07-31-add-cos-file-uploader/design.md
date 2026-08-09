## Context

项目当前仅有本地磁盘上传能力（`KNOWLEDGE_UPLOAD_DIR`），文件存储在单实例磁盘上，跨 Pod 不可访问。需要集成腾讯云 COS 对象存储，将 `utils/` 下新建的 `COSFileUploader` 作为公用工具，供前端 API 端点、消费者进程、定时任务等各模块复用。

约束：
- 项目全异步架构，COS SDK (`qcloud_cos`) 是同步库，必须用 `asyncio.to_thread` 包装
- 配置统一走 `Settings` 类（pydantic-settings），密钥不硬编码
- 遵循 `utils/` 目录定位：不依赖 `app`，可直接被消费者/定时任务引入

## Goals / Non-Goals

**Goals:**
- 封装 `COSFileUploader` 类，提供 `upload_bytes` 和 `upload_file` 两个异步方法
- 自动构造 Key：`ai-customer-service/{module_name}/{YYYY-MM-DD}/{file_name}`
- 返回 `CosUploadResult(file_name, access_url)`
- 配置项通过 Settings 从环境变量注入

**Non-Goals:**
- 不支持分块上传、断点续传（需求指定简单上传）
- 不设置文件过期时间/生命周期规则
- 不生成预签名 URL
- 不封装 COS 的其他操作（删除、列表等）

## Decisions

### 1. 上传方式：简单上传 (`put_object` / `put_object_from_local_file`)

选择了简单上传而非高级接口 `upload_file`，因为：
- 用户明确要求简单上传
- 客服场景附件通常是小文件（截图、文档），不需要分块上传

### 2. 参数设计：`module_name` + `file_name` + `content_type`

```python
async def upload_bytes(
    self, data: bytes, module_name: str, file_name: str, content_type: str = "application/octet-stream"
) -> CosUploadResult:
    key = f"ai-customer-service/{module_name}/{_today_cn()}/{file_name}"
    ...

async def upload_file(
    self, local_path: str, module_name: str, file_name: str, content_type: str = "application/octet-stream"
) -> CosUploadResult:
    key = f"ai-customer-service/{module_name}/{_today_cn()}/{file_name}"
    ...
```

- `module_name` 区分业务模块（如 `avatars`、`reports`），由调用方传入。校验规则：仅允许字母、数字、下划线、连字符，不能以 `/` 开头或结尾，不能包含 `..`
- `file_name` 是最终文件名
- `content_type` 可选的 MIME 类型，默认 `application/octet-stream`，调用方可传入 `image/png`、`application/pdf` 等以在浏览器中直接预览
- Key 中嵌入 `YYYY-MM-DD` 日期（UTC+8 时区），按天分目录便于后续生命周期管理

### 2.1 日期时区：显式 UTC+8

```python
def _today_cn() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
```

不使用 `date.today()`（依赖系统时区，容器默认为 UTC）。显式指定 UTC+8 确保与业务时区一致。

### 3. 同步 SDK 异步化：`asyncio.to_thread`

```python
async def upload_bytes(self, ...) -> CosUploadResult:
    return await asyncio.to_thread(self._upload_bytes_sync, data, key)
```

符合 `backend/CLAUDE.md` 中"库无 async 版本 + to_thread 包裹"的例外规则。

### 4. 返回值：`CosUploadResult` dataclass

```python
@dataclass
class CosUploadResult:
    file_name: str
    access_url: str
```

简单 dataclass，两个字段足够调用方使用。URL 格式：`https://{bucket}.cos.{region}.myqcloud.com/{Key}`。

### 5. 客户端初始化：惰性单例

`COSFileUploader` 在构造时立即创建 `CosS3Client`，模块级 `get_cos_uploader()` 函数（`lru_cache` 单例）返回共享实例，避免每次上传重新初始化。

## Risks / Trade-offs

| 风险 | 缓解 |
|------|------|
| COS 密钥泄露 | 通过环境变量注入，`.env` 文件不提交（已 gitignore） |
| COS SDK 同步阻塞事件循环 | `asyncio.to_thread` 隔离到线程池 |
| 同名文件覆盖 | Key 含日期前缀，不同天不冲突；同天同名文件 COS 默认覆盖（预期行为） |
| COS 服务不可用 | SDK 自身超时+异常传播给调用方处理 |
