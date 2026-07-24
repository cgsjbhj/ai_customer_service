## Why

项目目前仅支持本地开发环境（FastAPI + Uvicorn、FastStream 消费者、Asyncz 定时调度器、Vite 开发服务器），缺少容器化部署方案，无法在生产环境的 Kubernetes 集群中运行。需要生成完整的 K8s 部署文件和 Dockerfile，使项目具备容器化交付能力。

## What Changes

- 新增 `Dockerfile.backend`：后端统一镜像，支持 api/scheduler/consumer 三种运行模式
- 新增 `Dockerfile.frontend`：前端多阶段构建镜像，nginx 托管 Vue SPA
- 新增 `k8s/` 目录下的全套部署文件：
  - 中间件层（独立 Deployment + PVC + Service）：PostgreSQL 13、Redis 8.2、Qdrant 1.18.2
  - 应用层：frontend（1 副本）、backend-api（3 副本）、backend-worker（单副本含 scheduler + consumer 双容器）
  - ConfigMap + Secret 管理配置
  - Ingress 统一入口路由
- 中间件各自独立 Deployment，可单独升级重启，互不影响
- 前端独立 Deployment，可单独升级重启
- 后端 api 和 worker 使用同一镜像，统一升级重启

## Capabilities

### New Capabilities

- `k8s-deployment`: K8s 生产部署配置，包含 6 个 Deployment（postgres/redis/qdrant/frontend/backend-api/backend-worker）、5 个 Service、3 个 PVC、ConfigMap/Secret、Ingress 路由，以及 2 个 Dockerfile

### Modified Capabilities

<!-- No existing capabilities are modified by this infrastructure change -->

## Impact

- 新增文件：`Dockerfile.backend`、`Dockerfile.frontend`、`k8s/` 下 16 个 YAML 文件
- 镜像仓库：腾讯云 TCR（`ccr.ccs.tencentyun.com`）
- 不涉及任何应用代码变更
