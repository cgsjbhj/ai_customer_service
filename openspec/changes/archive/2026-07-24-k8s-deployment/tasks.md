## 1. Container images

- [x] 1.1 创建 `Dockerfile.backend` 统一后端镜像（基于 python:3.12-slim + uv，支持 api/scheduler/consumer 三种运行模式）
- [x] 1.2 创建 `Dockerfile.frontend` 多阶段构建镜像（Node v22 编译 Vue → Nginx alpine 托管，配置 `/api` 和 `/ws` 反向代理）
- [x] 1.3 确认 redis-py <8.0 客户端兼容 Redis 8.2 服务端

## 2. K8s 基础资源

- [x] 2.1 创建 `k8s/namespace.yaml`（Namespace: gmcs）
- [x] 2.2 创建 `k8s/configmap.yaml`（非敏感配置：DATABASE_URL、REDIS_URL、QDRANT_URL、LLM_MODEL 等）
- [x] 2.3 创建 `k8s/secret.yaml`（敏感数据：SECRET_KEY、LLM_API_KEY、DB 密码、QDRANT_API_KEY）
- [x] 2.4 创建 `k8s/pvc.yaml`（3 个 PVC：postgres 300Gi、redis 50Gi、qdrant 20Gi）

## 3. 中间件 Deployment + Service
- [x] 3.1 创建 `k8s/deployment-postgres.yaml` + `k8s/svc-postgres.yaml`
- [x] 3.2 创建 `k8s/deployment-redis.yaml` + `k8s/svc-redis.yaml`（AOF 持久化）
- [x] 3.3 创建 `k8s/deployment-qdrant.yaml` + `k8s/svc-qdrant.yaml`（挂载 qdrant_config.yaml）

## 4. 应用层 Deployment + Service
- [x] 4.1 创建 `k8s/deployment-frontend.yaml` + `k8s/svc-frontend.yaml`
- [x] 4.2 创建 `k8s/deployment-backend-api.yaml`（3 副本 + WebSocket sessionAffinity）
- [x] 4.3 创建 `k8s/deployment-backend-worker.yaml`（单副本，initContainer alembic + scheduler + consumer）
- [x] 4.4 创建 `k8s/svc-backend.yaml`（api-svc sessionAffinity: ClientIP）

## 5. 路由入口

- [x] 5.1 创建 `k8s/ingress.yaml`（`/` → frontend, `/api/*` → backend-api, `/ws/*` → backend-api）

## 6. 验证

- [x] 6.1 检查所有 YAML 语法正确性（`kubectl --dry-run=client`）
- [x] 6.2 确认资源配置与设计方案一致
- [x] 6.3 编写部署说明 README
