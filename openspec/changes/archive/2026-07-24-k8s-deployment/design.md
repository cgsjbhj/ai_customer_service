## Context

项目当前仅有本地开发环境配置，缺少容器化和 Kubernetes 部署能力。需要生成完整的 Dockerfile 和 K8s 部署文件，使项目能在腾讯云 TKE 集群中运行。

**当前状态**：
- 仅有 `Dockerfile.scheduler` 一个后端定时任务镜像定义
- 前端无 Dockerfile
- 无 K8s 部署文件
- 4 个独立进程：FastAPI Web（:8000）、FastStream Consumer（Redis Streams）、Asyncz Scheduler（每日群聊同步）、Vue 3 前端（Vite dev）
- 依赖 3 个中间件：PostgreSQL 13、Redis、Qdrant

**约束**：
- 镜像推送到腾讯云 TCR
- 中间件各自独立，可单独升级重启
- 前端独立升级重启
- 后端 API 和 Worker（Scheduler + Consumer）统一升级重启
- 后端 API 支持 1000 个 WebSocket 连接（3 副本分散承载）
- Qdrant 支持 10 万条 1024 维向量

## Goals / Non-Goals

**Goals:**
- 生成 `Dockerfile.backend`（api/scheduler/consumer 共享同一镜像）
- 生成 `Dockerfile.frontend`（多阶段构建：Node 编译 → Nginx 托管）
- 生成完整的 `k8s/` 部署文件（ConfigMap、Secret、PVC、Deployment、Service、Ingress）
- 中间件独立 Deployment + PVC，互不影响升级重启
- 前端 Service sessionAffinity: ClientIP（WebSocket 场景）
- Ingress 统一路由入口

**Non-Goals:**
- 不涉及 CI/CD Pipeline（镜像构建和推送流程另建变更）
- 不支持中间件高可用（PG 主从、Redis Sentinel/Cluster、Qdrant 集群）
- 不配置 HPA 自动扩缩容（后续按负载调整副本数）
- 不配置 TLS（后续 Ingress 加证书另建变更）
- 不包含 Helm Chart（直接裸 YAML 便于理解和定制）

## Decisions

### 1. 后端镜像策略：单镜像多命令

**选择**：一个 `Dockerfile.backend`，通过不同 `command` 区分 api/scheduler/consumer 三种运行模式。

**理由**：
- 三者共享完全相同的 Python 依赖（LangGraph、FastAPI、SQLAlchemy 等）
- 镜像层复用，构建和推送更快
- 镜像 Tag 一致，统一升级重启只需改一个 Tag
- 避免了 3 个独立 Dockerfile 的维护成本

**替代方案**：3 个独立 Dockerfile 各编译一份镜像 → 构建慢、Tag 管理复杂，否决。

### 2. 后端部署拆分：api 多副本 + worker 单副本

**选择**：`gm-backend-api`（Deployment, replicas=3）独立于 `gm-backend-worker`（Deployment, replicas=1, 含 scheduler + consumer 双容器）。

**理由**：
- Scheduler 必须单副本（定时任务重复执行会导致数据重复）
- API 需要 3 副本承载 1000 个 WebSocket 连接
- 两者用同一镜像 Tag，通过 `kubectl set image` 同时更新实现统一升级
- Pod 拆分后 API 可独立滚动更新，不影响 Worker 的定时任务

### 3. WebSocket 多副本会话亲和性

**选择**：`gm-backend-api-svc` 配置 `sessionAffinity: ClientIP`，超时 `86400`（24h），滚动更新 `maxUnavailable: 1`。

**理由**：同一客户端 IP 始终路由到同一 Pod，避免 WS 连接在 Pod 间反复跳转。滚动更新逐个替换 Pod，被替换 Pod 上的连接断开后客户端自动重连到存活 Pod。ClientIP 在 NAT 代理后可能不精确但不影响功能。

### 4. 数据库迁移：initContainer

**选择**：`gm-backend-worker` Deployment 在 scheduler 容器启动前，通过 initContainer 执行 `alembic upgrade head`。

**理由**：
- 保证迁移在 scheduler 和 consumer 启动前完成
- 避免 scheduler 自带的 alembic 和 api 容器之间的竞态
- 迁移失败时 Pod 不会启动，防止在未迁移的数据库上运行业务

### 5. 前端策略：Nginx 反向代理

**选择**：`Dockerfile.frontend` 多阶段构建，Nginx 托管 Vue SPA，配置 `/api/*` 和 `/ws/*` 反向代理到 `gm-backend-api-svc:8000`。

**理由**：
- 生产环境标准方案（Vite dev server 不适用于生产）
- Nginx 处理静态文件高效且内存占用低
- API 代理统一入口，前端无需知道后端具体 Pod IP

### 6. 存储策略

| 类型 | 方式 |
|------|------|
| 中间件（PG/Redis/Qdrant） | PVC（腾讯云 CBS SSD），独立生命周期 |
| 应用层（frontend/api/worker） | ephemeral-storage，无需 PVC |

### 7. 资源配置

| Deployment | 副本 | CPU req/lim | Mem req/lim | 存储 |
|------------|------|-------------|-------------|------|
| postgres | 1 | 1000m/2000m | 1Gi/2Gi | 300Gi PVC |
| redis | 1 | 500m/1000m | 1Gi/2Gi | 50Gi PVC |
| qdrant | 1 | 1000m/2000m | 2Gi/4Gi | 20Gi PVC |
| frontend | 1 | 100m/500m | 128Mi/256Mi | 1Gi ephemeral |
| backend-api | 3 | 1000m/2000m | 2Gi/4Gi | 2Gi ephemeral |
| backend-worker | 1 | s:100m/500m c:500m/1000m | s:256Mi/1Gi c:256Mi/1Gi | 2Gi ephemeral |

## Risks / Trade-offs

- **Redis 8.2 服务端 vs redis-py <8.0 客户端**：已确认兼容，但上生产前建议做一次端到端 Redis Streams 消费测试
- **单副本中间件无高可用**：PG/Redis/Qdrant 宕机会导致服务中断，后续可升级为 StatefulSet + 主从
- **ClientIP 会话亲和性**：在多层代理（CLB → Nginx → Service）后 ClientIP 可能变为上一跳 IP，可能导致 WS 连接分布不均。如果实际测试中发现严重不均，可考虑用 Cookie 亲和性（需 Nginx Ingress Controller）
- **滚动更新中断**：api 滚动更新时被替换 Pod 上的 WS 连接会断开（~100 连接短暂中断），客户端需实现自动重连机制
