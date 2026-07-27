# GMCustomerService K8s 部署指南

## 前置条件

- Kubernetes 集群 ≥ 1.25
- 已安装 nginx-ingress-controller
- 镜像已推送到腾讯云 TCR（`ccr.ccs.tencentyun.com/gmcs/`）
- 集群节点总资源 ≥ 12 核 CPU + 24Gi 内存 + 400Gi 磁盘

## 部署前准备

1. **修改 Secret**：编辑 `k8s/secret.yaml`，将所有 `change-me-*` 替换为真实值
2. **修改 ConfigMap**：根据环境调整 `k8s/configmap.yaml` 中的 LLM_MODEL 等参数
3. **修改 Ingress 域名**：编辑 `k8s/ingress.yaml`，将 `gmcs.example.com` 替换为实际域名
4. **构建并推送镜像**：

```bash
# 后端三镜像（api / scheduler / consumer 各自独立，build context = backend/）
docker build -t ccr.ccs.tencentyun.com/gmcs/gm-backend-api:latest -f k8s/Dockerfile.backend-api backend/
docker push ccr.ccs.tencentyun.com/gmcs/gm-backend-api:latest
docker build -t ccr.ccs.tencentyun.com/gmcs/gm-backend-scheduler:latest -f k8s/Dockerfile.backend-scheduler backend/
docker push ccr.ccs.tencentyun.com/gmcs/gm-backend-scheduler:latest
docker build -t ccr.ccs.tencentyun.com/gmcs/gm-backend-consumer:latest -f k8s/Dockerfile.backend-consumer backend/
docker push ccr.ccs.tencentyun.com/gmcs/gm-backend-consumer:latest

# 前端镜像（build context = frontend/）
docker build -t ccr.ccs.tencentyun.com/gmcs/gm-frontend:latest -f k8s/Dockerfile.frontend frontend/
docker push ccr.ccs.tencentyun.com/gmcs/gm-frontend:latest
```

5. **StorageClass**：根据腾讯云集群配置，修改 `k8s/pvc.yaml` 中的 `storageClassName`

## 部署顺序

```bash
# 1. Namespace + 配置
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/secret.yaml

# 2. PVC（先创建，等待绑定）
kubectl apply -f k8s/pvc.yaml
kubectl get pvc -n gmcs  # 确认状态为 Bound

# 3. 中间件
kubectl apply -f k8s/deployment-postgres.yaml -f k8s/svc-postgres.yaml
kubectl apply -f k8s/deployment-redis.yaml -f k8s/svc-redis.yaml
kubectl apply -f k8s/deployment-qdrant.yaml -f k8s/svc-qdrant.yaml

# 等待中间件就绪
kubectl wait --for=condition=ready pod -l app=postgres -n gmcs --timeout=120s
kubectl wait --for=condition=ready pod -l app=redis -n gmcs --timeout=120s
kubectl wait --for=condition=ready pod -l app=qdrant -n gmcs --timeout=120s

# 4. 应用层（scheduler 先于 consumer：scheduler 的 initContainer 执行 DB 迁移）
kubectl apply -f k8s/deployment-backend-api.yaml -f k8s/svc-backend.yaml
kubectl apply -f k8s/deployment-backend-scheduler.yaml
kubectl apply -f k8s/deployment-backend-consumer.yaml
kubectl apply -f k8s/deployment-frontend.yaml -f k8s/svc-frontend.yaml

# 5. 路由入口
kubectl apply -f k8s/ingress.yaml

# 6. 验证
kubectl get pods -n gmcs
kubectl get svc -n gmcs
kubectl get ingress -n gmcs
```

## 升级指南

### 中间件升级（各自独立）

```bash
# PostgreSQL 升级（数据通过 PVC 保留）
kubectl set image deployment/postgres postgres=postgres:13.16 -n gmcs

# Redis 升级
kubectl set image deployment/redis redis=redis:8.2.1-alpine -n gmcs

# Qdrant 升级
kubectl set image deployment/qdrant qdrant=qdrant/qdrant:v1.18.3 -n gmcs
```

### 前端升级（独立）

```bash
docker build -t ccr.ccs.tencentyun.com/gmcs/gm-frontend:v2 -f k8s/Dockerfile.frontend frontend/
docker push ccr.ccs.tencentyun.com/gmcs/gm-frontend:v2
kubectl set image deployment/gm-frontend frontend=ccr.ccs.tencentyun.com/gmcs/gm-frontend:v2 -n gmcs
```

### 后端升级（api / scheduler / consumer 各自独立）

三镜像拆分后各自独立发布。**涉及数据库 schema 变更时，必须先升级 scheduler**（其 initContainer 执行 alembic 迁移），再升级 api / consumer，否则新代码会命中旧 schema 报错。

以 scheduler 为例（注意 scheduler 与 db-init 两个容器共用同一镜像，需一起更新）：

```bash
docker build -t ccr.ccs.tencentyun.com/gmcs/gm-backend-scheduler:v2 -f k8s/Dockerfile.backend-scheduler backend/
docker push ccr.ccs.tencentyun.com/gmcs/gm-backend-scheduler:v2
kubectl set image deployment/gm-backend-scheduler scheduler=ccr.ccs.tencentyun.com/gmcs/gm-backend-scheduler:v2 -n gmcs
kubectl set image deployment/gm-backend-scheduler db-init=ccr.ccs.tencentyun.com/gmcs/gm-backend-scheduler:v2 -n gmcs
kubectl rollout status deployment/gm-backend-scheduler -n gmcs
```

api / consumer 同理，按下表替换镜像名与 Deployment：

| 角色 | Dockerfile | Deployment | 容器名 |
|------|-----------|------------|--------|
| API | k8s/Dockerfile.backend-api | gm-backend-api | api |
| Scheduler | k8s/Dockerfile.backend-scheduler | gm-backend-scheduler | scheduler (+ db-init) |
| Consumer | k8s/Dockerfile.backend-consumer | gm-backend-consumer | consumer |

## 资源配置速查

| Deployment | 副本 | CPU req/lim | Mem req/lim | 存储 |
|------------|------|-------------|-------------|------|
| postgres | 1 | 1000m/2000m | 1Gi/2Gi | 300Gi PVC |
| redis | 1 | 500m/1000m | 1Gi/2Gi | 50Gi PVC |
| qdrant | 1 | 1000m/2000m | 2Gi/4Gi | 20Gi PVC |
| gm-frontend | 1 | 100m/500m | 128Mi/256Mi | 1Gi ephemeral |
| gm-backend-api | 3 | 1000m/2000m | 2Gi/4Gi | 2Gi ephemeral |
| gm-backend-scheduler | 1 | 100m/500m | 256Mi/1Gi | 500Mi/1Gi ephemeral |
| gm-backend-consumer | 1（可扩） | 500m/1000m | 256Mi/1Gi | 500Mi/1Gi ephemeral |

## 常见问题

**Q: initContainer 报错 alembic 连不上数据库？**
A: 确认 postgres Pod 已就绪，检查 Secret 中的 POSTGRES_PASSWORD 是否正确。

**Q: WebSocket 连接断开后连到不同 Pod？**
A: Service 已配置 `sessionAffinity: ClientIP`（24h 超时），如果客户端 IP 因 NAT 变化，属正常现象，客户端需实现重连。

**Q: 如何扩容？**
A: API：`kubectl scale deployment/gm-backend-api --replicas=5 -n gmcs`
   Consumer：`kubectl scale deployment/gm-backend-consumer --replicas=3 -n gmcs`
   （Scheduler 不可扩容，单实例保证定时任务不重复执行）

**Q: PVC 如何扩容？**
A: 腾讯云 CBS 支持在线扩容：`kubectl edit pvc postgres-pvc -n gmcs`，修改 `storage` 值
