# backend-config Specification

## Purpose
TBD - created by archiving change init-backend. Update Purpose after archive.
## Requirements
### Requirement: APP_ENV 决定加载的配置文件

系统 SHALL 通过读取真实环境变量 `APP_ENV` 来决定加载哪一份 `.env` 文件：`development` → `.env.development`，`staging` → `.env.staging`，`production` → `.env.production`。`APP_ENV` 本身 MUST NOT 出现在任何 `.env` 文件中。

#### Scenario: APP_ENV 为 development

- **WHEN** 进程启动且真实环境变量 `APP_ENV=development`
- **THEN** 配置加载器读取 `.env.development` 文件填充配置

#### Scenario: APP_ENV 未设置

- **WHEN** 进程启动且未设置 `APP_ENV` 环境变量
- **THEN** 系统默认 `APP_ENV=development` 并加载 `.env.development`

#### Scenario: APP_ENV 为非法值

- **WHEN** `APP_ENV` 被设置为 `development|staging|production` 之外的值
- **THEN** 应用启动立即失败并给出明确错误信息，禁止静默回退到默认环境

### Requirement: 配置值优先级

配置项的取值优先级 SHALL 为：真实环境变量 > 对应 `.env.{APP_ENV}` 文件 > 代码默认值。真实环境变量 MUST 始终覆盖文件中的同名值。

#### Scenario: 环境变量覆盖文件值

- **WHEN** `.env.production` 中 `DEBUG=false`，而进程环境变量设置 `DEBUG=true`
- **THEN** 运行时 `settings.DEBUG` 为 `True`

### Requirement: 必填敏感配置启动校验

`SECRET_KEY` 与 `LLM_API_KEY` MUST 定义为无默认值的必填项。当对应来源（环境变量或 `.env` 文件）均未提供时，应用 MUST 在启动阶段失败，禁止以空值运行。

#### Scenario: 生产环境缺少 SECRET_KEY

- **WHEN** `APP_ENV=production` 且 `.env.production` 与环境变量均未提供 `SECRET_KEY`
- **THEN** 应用启动抛出校验错误，进程不进入服务就绪状态

### Requirement: 配置单例访问

系统 SHALL 通过 `app.core.config.settings` 提供全局唯一配置实例，并使用 `@lru_cache` 缓存以避免重复构造。同一进程内多次访问 MUST 返回同一实例。

#### Scenario: 多处导入复用单例

- **WHEN** 不同模块分别 `from app.core.config import settings`
- **THEN** 它们拿到的是同一个 `Settings` 实例

### Requirement: 提交配置模板而忽略真实环境文件

仓库 MUST 包含 `.env.example` 作为配置模板，且 `.gitignore` MUST 忽略 `.env`、`.env.development`、`.env.staging`、`.env.production`，仅放行 `.env.example`。

#### Scenario: 真实环境文件不被提交

- **WHEN** 在 `backend/` 下创建 `.env.development` 并执行 `git status`
- **THEN** `.env.development` 不出现在待提交列表中

