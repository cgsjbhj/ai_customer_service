# 企微应用消息推送客户端单例化

## Why

企微应用消息推送当前散落在 3 个文件（`wecom_api_client.py` 纯 HTTP、`wecom_token_cache.py` 模块级 token 缓存、`wecom_notify_service.py` 业务编排），每次推送新建 `httpx.AsyncClient` 无连接复用；且 markdown 截断常量为 4000 字节，与企微官方 2048 字节上限不符，超限消息会被企微直接拒绝；同时接收人仅支持成员列表（touser），无法按标签（totag）推送，接收人变动需改配置重新部署。现 deploy 侧已配好 4 项 BOT 变量（含 `WEWORK_BOT_TAGS: '[24]'`），代码侧是唯一缺口。

## What Changes

- 新增 `app/core/wecom_app_client.py`：`WecomAppClient` 进程内单例类（模块级工厂函数 + 双检锁，对齐 `LLMClient`/`RedisClient` 惯例），持有复用的 `httpx.AsyncClient` 连接池与 access_token 缓存（提前 5min 刷新、asyncio.Lock 防并发、40014/42001 失效后 invalidate 并立即重试 1 次）
- 接收人三态契约：`send_text`/`send_markdown` 支持 `to_user`（成员）、`to_party`（部门）、`to_tag`（标签）任一组合，`@all` 透传
- 修正 markdown/text 内容截断为官方 2048 字节（现 4000 缺陷）
- 结构化返回 `WecomSendResult`（ok/errcode/errmsg/invalid_users/msgid），解析 `invaliduser` 等部分失败字段并记 warning
- `config.py` 新增 `WEWORK_BOT_TAGS: List[int]` 字段；`.env.example` 同步补 4 项 BOT 配置注释
- `wecom_notify_service.send_report_markdown` 内部改调 `get_wecom_client()`，对外签名不变（调用方 `chat_analysis_report` 零改动）
- 删除 `app/utils/wecom_api_client.py`、`app/utils/wecom_token_cache.py`（逻辑吸收进类，不留兼容包装）
- 三个进程入口（api lifespan / consumer broker / scheduler shutdown）挂 `close_wecom_client()` 优雅关闭连接池
- 新增单测：单例复用、token 缓存与并发刷新、失效重试、2048 截断、标签推送、invaliduser 解析、测试 reset 钩子（防 pytest 跨事件循环问题）

## Capabilities

### New Capabilities

- `wecom-app-push`: 企微自建应用消息推送客户端——单例生命周期、token 管理、接收人三态（成员/部门/标签）、内容截断边界、错误处理与部分失败语义

### Modified Capabilities

（无——现有 `chat_analysis_report` 调用方经 `wecom_notify_service` 间接使用，对外行为不变，无 spec 级变更）
