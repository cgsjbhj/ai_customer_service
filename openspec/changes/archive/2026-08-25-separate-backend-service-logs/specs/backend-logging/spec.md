## Purpose

定义后端三个进程（api / consumer / scheduler）日志按服务拆分写入独立子目录、并经 hostPath 挂载宿主机持久化的行为约定。

## ADDED Requirements

### Requirement: 日志按服务写入独立子目录

系统 SHALL 依据环境变量 `SERVICE_NAME` 将日志写入该服务专属子目录，使三个进程的日志互不混写。生产环境（Linux）日志根目录为 `/data/logs/gm_customer_service`，服务子目录为其下的 `{SERVICE_NAME}/`；非 Linux 本地环境的日志根目录为 `backend/logs/`，服务子目录同样为其下的 `{SERVICE_NAME}/`。`SERVICE_NAME` 未设置时 MUST 默认取 `api`。

#### Scenario: consumer 服务日志落入独立子目录

- **WHEN** 进程以 `SERVICE_NAME=consumer` 启动且为非 DEBUG 模式
- **THEN** 日志写入 `/data/logs/gm_customer_service/consumer/`（本地为 `backend/logs/consumer/`），而非根目录

#### Scenario: 未设置 SERVICE_NAME 默认归入 api

- **WHEN** 进程启动且未设置 `SERVICE_NAME` 环境变量
- **THEN** 日志默认写入 `api` 子目录，与既有 api 进程日志同目录

#### Scenario: 三个服务目录互不重叠

- **WHEN** api / consumer / scheduler 分别以 `SERVICE_NAME=api|consumer|scheduler` 启动
- **THEN** 三者日志分别落入 `api/`、`consumer/`、`scheduler/` 三个不同子目录，文件名仍为 `gm_customer_service_{time:YYYY-MM-DD}.log`

### Requirement: 日志目录经 hostPath 挂载宿主机

三个应用 Deployment 的日志容器 SHALL 通过 `volumeMounts` 将容器内 `/data/logs` 挂载到宿主机目录，Pod 级 `volumes` 使用 `hostPath`（`type: DirectoryOrCreate`）指向宿主机 `/data/logs/gm_customer_service`，使日志文件在 Pod 重建后仍保留在宿主机上。

#### Scenario: Pod 重建后日志保留

- **WHEN** 某服务 Pod 被删除并重建
- **THEN** 宿主机 `/data/logs/gm_customer_service/{SERVICE_NAME}/` 下的历史日志文件仍可读，不随容器临时文件系统一并销毁
