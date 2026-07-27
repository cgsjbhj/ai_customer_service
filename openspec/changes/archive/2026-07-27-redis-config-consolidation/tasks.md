## 1. 核心配置层

- [x] 1.1 修改 `app/core/config.py`: 删除 `REDIS_URL`/`REDIS_DB`/`FASTSTREAM_REDIS_URL` 三个字段;新增 `REDIS_HOST`/`REDIS_PORT`/`REDIS_PASSWORD` 三个字段;新增模块常量 `_FASTSTREAM_REDIS_DB = 1`;新增 `FASTSTREAM_REDIS_URL` 为 `@property`(用 f-string 从三件套 + `_FASTSTREAM_REDIS_DB` 拼接)
- [x] 1.2 修改 `app/core/redis.py`: 删除 `_parse_redis_url` 函数及模块级解析调用;将 `_REDIS_HOST`/`_REDIS_PORT`/`_REDIS_PASSWORD` 改为直接从 `settings.REDIS_HOST`/`REDIS_PORT`/`REDIS_PASSWORD` 读取

## 2. FastStream 消费点配置统一

- [x] 2.1 修改 `utils/constants.py`: 删除 `DEFAULT_REDIS_URL` 常量;检查并清理其他模块对该常量的导入引用
- [x] 2.2 修改 `utils/producer.py`: 将 `os.getenv("FASTSTREAM_REDIS_URL", DEFAULT_REDIS_URL)` 改为 `settings.FASTSTREAM_REDIS_URL`;清理不再需要的 `os` import
- [x] 2.3 修改 `scheduler/scheduler.py`: 将 `_create_store` 默认 URL 从 `os.getenv("FASTSTREAM_REDIS_URL", DEFAULT_REDIS_URL)` 改为 `settings.FASTSTREAM_REDIS_URL`
- [x] 2.4 修改 `app/services/knowledge_service.py`: 将第 189 行的 `os.getenv("FASTSTREAM_REDIS_URL", ...)` 改为 `settings.FASTSTREAM_REDIS_URL`
- [x] 2.5 修改 `consumer/redis_streams_adapter.py`: 将 `__init__` 默认参数从 `DEFAULT_REDIS_URL` 改为 `redis_url: str = ""`,函数体内改为 `redis_url or settings.FASTSTREAM_REDIS_URL`

## 3. 测试修复

- [x] 3.1 修改 `tests/unit/test_async_core.py`: 删除 `DEFAULT_REDIS_URL` 的 `from utils.constants import ...` 及 `assert DEFAULT_REDIS_URL == ...` 断言行
- [x] 3.2 修改 `tests/unit/test_scheduler.py`: 重写 `TestCreateStore` 类中的 3 个测试——配置源语义从环境变量改为 settings，不再是 `patch.dict("os.environ")` 模式，需要改为 mock settings 或传显式参数;保留测试意图不变

## 4. 环境 & k8s 配置同步

- [x] 4.1 更新 `backend/.env.example`: 将 `REDIS_URL=redis://:foobared@127.0.0.1:6379/0` 拆成 `REDIS_HOST=127.0.0.1`/`REDIS_PORT=6379`/`REDIS_PASSWORD=foobared` 三行;删除 `FASTSTREAM_REDIS_URL` 注释行(如存在);添加注释说明业务缓存固定 `db=0`、队列固定 `db=1`
- [x] 4.2 更新 `backend/.env`: 同上(拆 REDIS_URL、删 FASTSTREAM_REDIS_URL)
- [x] 4.3 更新 `backend/.env.development`: 同上
- [x] 4.4 更新 `backend/.env.production`: 同上;特殊处理 `FASTSTREAM_REDIS_URL`——当前它配的 `host.docker.internal:6379/0` 与注释"独立 DB"矛盾,改后由代码保证 db=1
- [x] 4.5 修改 `k8s/configmap.yaml`: 删除 `REDIS_DB: "0"`;保留 `REDIS_HOST`/`REDIS_PORT`(改完后才真正生效)
- [x] 4.6 (验证)确认 `consumer/main.py` 和 `k8s/secret.yaml` 无需改——前者 `settings.FASTSTREAM_REDIS_URL` 名字不变无需动,后者 `REDIS_PASSWORD` 已存在无需动

## 5. 最终验证

- [x] 5.1 运行 `cd backend && .venv/bin/python -m pytest` 全量测试通过 (14 个 pre-existing 已知 failures 与本次改动无关)
- [x] 5.2 运行 `ruff format .` 和 `ruff check .` 格式化与静态检查无错误
