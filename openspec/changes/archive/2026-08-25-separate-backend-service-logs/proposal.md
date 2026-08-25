## Why

后端三个进程（`api` / `consumer` / `scheduler`）当前共用同一个 loguru logger（`backend/utils/logger_setup.py`），生产环境写死同一路径 `/data/logs/gm_customer_service/gm_customer_service_{日期}.log`，导致三服务日志混在同一个文件里、无法按来源区分排查；且该路径落在容器临时文件系统内、无任何卷挂载，Pod 重建即丢日志。需按服务拆分日志目录，并挂载到宿主机持久化。

## What Changes

- **按服务分目录写日志**：`logger_setup.py` 读取环境变量 `SERVICE_NAME`（默认 `api`），日志目录由固定 `/data/logs/gm_customer_service/` 变为 `/data/logs/gm_customer_service/{SERVICE_NAME}/`；非 Linux 本地环境对应 `backend/logs/{SERVICE_NAME}/`。文件名 `gm_customer_service_{time:YYYY-MM-DD}.log` 保持不变。
- **三个 Deployment 注入服务名**：`deployment-backend-{api,consumer,scheduler}.yaml` 主容器各注入 `SERVICE_NAME` 字面量（`api` / `consumer` / `scheduler`），使三服务写入互不重叠的子目录。
- **日志目录 hostPath 持久化**：三个 Deployment 的日志容器经 `volumeMounts` 挂载 `/data/logs`，Pod 级 `volumes` 用 `hostPath`（`type: DirectoryOrCreate`）指向宿主机 `/data/logs/gm_customer_service`，Pod 重建后日志保留。

## Capabilities

### New Capabilities

- `backend-logging`: 日志按 `SERVICE_NAME` 写入独立子目录的写入规则，以及日志目录经 hostPath 挂载宿主机持久化的部署约束。

### Modified Capabilities

<!-- 无：本变更不修改既有 spec 的行为要求。k8s-deployment 的「Application Deployments」仍描述旧的 worker 单 Pod 拓扑（与现状三 Deployment 分离的 drift 属历史遗留，不在本变更范围内修正）。 -->

## Impact

- 后端代码：`backend/utils/logger_setup.py`（新增 `SERVICE_NAME` 读取 + 目录拼接）。
- K8s 清单：`deploy/kubernetes/release/deployment-backend-api.yaml`、`deployment-backend-consumer.yaml`、`deployment-backend-scheduler.yaml`（注入 `SERVICE_NAME` + `volumeMounts` + `volumes` hostPath）。
- 无新增外部依赖、无数据库迁移、无 API 契约变更。
