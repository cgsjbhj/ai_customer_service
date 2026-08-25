## Context

日志入口在 `backend/utils/logger_setup.py`（`utils` 无 app 依赖，消费者/定时任务直接引入）。当前生产（Linux）路径写死 `/data/logs/gm_customer_service/`，本地（非 Linux）落到 `backend/logs/`；`logger.add` 按天轮转、保留 15 天。三服务共用一个 logger，混写同一文件。

CI 部署清单为 `deploy/kubernetes/release/deployment-backend-{api,consumer,scheduler}.yaml`（`.gitlab-ci.yml` 经 kustomize 部署：`envsubst < deploy/kubernetes/release/kustomization.yaml` → `kubectl apply -k deploy/kubernetes/`）。`k8s/` 目录下的 deployment/svc 等 yaml 已废弃，仅 `k8s/Dockerfile.*` 仍用于镜像构建。api 为 3 副本 + Pod 反亲和（跨节点），consumer/scheduler 各 1 副本。现有 PVC 均为腾讯云 CBS `ReadWriteOnce`，无日志卷挂载。动机见 proposal.md - Why。

## Goals / Non-Goals

**Goals:**
- 三服务日志物理隔离，可独立检索与清理。
- 日志在 Pod 重建后保留，不随容器临时文件系统销毁。
- 改动最小化，复用既有 loguru 结构，不引入新框架/新依赖。

**Non-Goals:**
- 不做集中式日志采集/聚合（ELK、Loki 等），hostPath 下日志按节点分散是既定取舍。
- 不修正 `k8s-deployment` spec 中「worker 单 Pod」的历史 drift（与本变更无关）。
- 不改变日志格式、轮转与保留策略（仍按天轮转、保留 15 天）。

## Decisions

### 1. 服务名用环境变量 `SERVICE_NAME`（默认 `api`）

在 `logger_setup.py` 内用 `os.getenv("SERVICE_NAME", "api")` 读取，与既有 `DEBUG = os.getenv("DEBUG", ...)` 风格一致；`utils` 保持无 app 依赖，故不引入 pydantic `Settings`。

- 备选 A：复用 `APP_NAME`。否决——三个服务的 `APP_NAME` 在 configmap 中都是 `GMCustomerService`，无法区分。
- 备选 B：从进程入口（`sys.argv[0]` / `python -m consumer.main`）推断。否决——脆弱，且 `uvicorn app.main:app` 与 `python -m` 形态差异大，解析易错。

默认值取 `api`：本地开发 / 未显式注入时行为可预期，且 DEBUG 模式（本地默认）只写 stdout、不落文件，路径默认值影响有限。

### 2. 目录结构：根目录 + `{SERVICE_NAME}` 子目录

`_log_dir` 由 `/data/logs/gm_customer_service`（Linux）/ `backend/logs`（非 Linux）拼上 `SERVICE_NAME` 子目录。文件名保持 `gm_customer_service_{time:YYYY-MM-DD}.log` 不变（目录已足够区分服务，最小改动）。

`logger_setup.py` 已有 `_log_dir.mkdir(parents=True, exist_ok=True)`，会自动创建 `{SERVICE_NAME}/` 子目录，宿主机会自然形成 `api/`、`consumer/`、`scheduler/` 三个子目录。

### 3. 挂载方式：hostPath（`DirectoryOrCreate`）

三个 Deployment 的日志容器 `volumeMounts` 挂 `/data/logs`，Pod 级 `volumes` 用 `hostPath` 指向 `/data/logs/gm_customer_service`（`type: DirectoryOrCreate`，宿主机目录不存在时自动创建）。

- 备选 A：PVC。否决——现有存储类 `cbs-ssd` 是 `ReadWriteOnce`，api 3 副本反亲和跨节点时多节点挂不上；要聚合需另建 CFS/`ReadWriteMany` 存储类，超出本变更范围。
- 备选 B：emptyDir。否决——Pod 重建即清空，不满足「持久化」目标。

**取舍**：hostPath 下日志按节点分散（api 3 副本分属不同节点时，各节点只有本节点 Pod 的日志）；Pod 漂移到新节点后旧日志留在旧节点。此为用户已确认接受的取舍。

### 4. 服务名注入方式：deployment 内字面量 env

每个 Deployment 主容器 `env` 增加 `SERVICE_NAME` 字面量（`api` / `consumer` / `scheduler`），非敏感信息，不走 configmap/secret，直接写在各自清单里。

scheduler 的 initContainer `db-init` 不写业务日志，无需注入 `SERVICE_NAME`。

## Risks / Trade-offs

- [api 多副本跨节点，hostPath 日志分散] → 已在 Non-Goals 声明不做集中采集；单节点排查时从对应节点读取，或后续再引入采集侧。
- [宿主机日志目录无大小上限，可能撑满节点磁盘] → 现有 15 天保留 + 按天轮转已控制体量；如需更强约束后续可加 logrotate/独立磁盘分区（不在本次范围）。
- [多 Pod 复用同一 hostPath 根目录] → 因各服务再按 `SERVICE_NAME` 分子目录，且 hostPath 目录按节点本地隔离，同名服务多副本（仅 api）写同一子目录、按天分文件，不冲突。

## Migration Plan

1. 合并代码与 k8s 清单变更后，按仓库流程构建三服务镜像并部署。
2. `kubectl apply -k deploy/kubernetes/` 滚动更新三个 Deployment。
3. 回滚：恢复上一版镜像与清单即可；旧日志仍留在宿主机目录，不影响服务运行。
4. 无数据库迁移、无配置 schema 变更，回滚风险低。
