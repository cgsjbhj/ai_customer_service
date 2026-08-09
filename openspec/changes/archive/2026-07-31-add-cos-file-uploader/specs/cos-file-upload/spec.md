## ADDED Requirements

### Requirement: COSFileUploader 支持字节流上传

系统 SHALL 提供 `upload_bytes` 异步方法，接收 `bytes` 数据、`module_name`、`file_name` 和可选的 `content_type` 参数，上传至 COS 并返回 `CosUploadResult(file_name, access_url)`。

#### Scenario: 上传 PNG 图片到 avatars 模块
- **WHEN** 调用 `upload_bytes(data=png_bytes, module_name="avatars", file_name="user123.png", content_type="image/png")`
- **THEN** 文件上传到 Key `ai-customer-service/avatars/{today_cn}/user123.png`，ContentType 为 `image/png`，返回 `CosUploadResult(file_name="user123.png", access_url="https://{bucket}.cos.{region}.myqcloud.com/ai-customer-service/avatars/{today_cn}/user123.png")`

#### Scenario: 上传字节流未指定 ContentType
- **WHEN** 调用 `upload_bytes(data=b"hello", module_name="reports", file_name="data.txt")`
- **THEN** ContentType 默认为 `application/octet-stream`

#### Scenario: 上传空内容
- **WHEN** 调用 `upload_bytes(data=b"", module_name="reports", file_name="empty.txt")`
- **THEN** 上传空对象到 COS，返回正常 `CosUploadResult`

### Requirement: COSFileUploader 支持本地文件上传

系统 SHALL 提供 `upload_file` 异步方法，接收本地文件路径、`module_name`、`file_name` 和可选的 `content_type` 参数，上传至 COS 并返回 `CosUploadResult`。

#### Scenario: 上传本地导出的 Excel 文件
- **WHEN** 调用 `upload_file(local_path="/tmp/report.xlsx", module_name="reports", file_name="report.xlsx", content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")`
- **THEN** 文件上传到 Key `ai-customer-service/reports/{today_cn}/report.xlsx`，返回 `CosUploadResult(file_name="report.xlsx", access_url=...)`

#### Scenario: 本地文件不存在
- **WHEN** 调用 `upload_file(local_path="/tmp/nonexistent.txt", module_name="reports", file_name="nope.txt")`
- **THEN** 抛出异常（SDK 自身 FileNotFoundError）

### Requirement: Key 格式包含业务模块和 UTC+8 日期

上传到 COS 的对象 Key SHALL 遵循格式 `ai-customer-service/{module_name}/{YYYY-MM-DD}/{file_name}`，其中模块名为调用方传入，日期 SHALL 使用 UTC+8 时区的当前日期。`module_name` SHALL 仅包含字母、数字、下划线、连字符，且不能以 `/` 开头或结尾、不能包含 `..`。

#### Scenario: 同文件不同天上传不冲突
- **WHEN** 在 UTC+8 日期 2026-07-30 上传 `file_name="test.txt"`，次日再上传同名文件
- **THEN** 两次上传的 Key 分别为 `ai-customer-service/{module_name}/2026-07-30/test.txt` 和 `.../2026-07-31/test.txt`，互不冲突

#### Scenario: 模块名包含非法字符
- **WHEN** 调用 `upload_bytes(data=b"x", module_name="../etc", file_name="bad.txt")`
- **THEN** 抛出 `ValueError`

### Requirement: COS 配置项通过 Settings 注入

系统 SHALL 在 `Settings` 类中提供 `COS_SECRET_ID`、`COS_SECRET_KEY`、`COS_REGION`、`COS_BUCKET` 四个必填配置项，从环境变量读取，无默认值。

#### Scenario: 缺少必要配置
- **WHEN** 环境变量中未设置 `COS_SECRET_ID`
- **THEN** Settings 初始化时抛出 `ValidationError`

### Requirement: 上传操作不阻塞事件循环

`upload_bytes` 和 `upload_file` SHALL 通过 `asyncio.to_thread` 将同步 COS SDK 调用隔离到线程池执行，不阻塞 FastAPI 事件循环。

#### Scenario: 并发上传不相互阻塞
- **WHEN** 两个 `upload_bytes` 请求同时到达
- **THEN** 各自在线程池中独立执行，事件循环不被冻结
