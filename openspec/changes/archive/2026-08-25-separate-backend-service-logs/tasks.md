## 1. 日志按服务分目录

- [x] 1.1 `backend/utils/logger_setup.py`：新增 `SERVICE_NAME = os.getenv("SERVICE_NAME", "api")`（对齐既有 `DEBUG` 读取风格）
- [x] 1.2 `backend/utils/logger_setup.py`：`_log_dir` 拼接 `{SERVICE_NAME}` 子目录——Linux 为 `/data/logs/gm_customer_service/{SERVICE_NAME}`，非 Linux 为 `backend/logs/{SERVICE_NAME}`（保留 `mkdir(parents=True, exist_ok=True)` 自动建目录）
- [x] 1.3 保持文件名 `gm_customer_service_{time:YYYY-MM-DD}.log`、轮转/保留参数不变

## 2. k8s 注入服务名 + hostPath 挂载

- [x] 2.1 `deploy/kubernetes/release/deployment-backend-api.yaml`：主容器 `env` 增 `SERVICE_NAME=api`，`volumeMounts` 挂 `/data/logs`，Pod 级 `volumes` 增 `hostPath`（`/data/logs/gm_customer_service`，`type: DirectoryOrCreate`）
- [x] 2.2 `deploy/kubernetes/release/deployment-backend-consumer.yaml`：同上，`SERVICE_NAME=consumer`
- [x] 2.3 `deploy/kubernetes/release/deployment-backend-scheduler.yaml`：同上，`SERVICE_NAME=scheduler`（仅主容器 `scheduler`，initContainer `db-init` 不涉及日志写入）

## 3. 验证

- [x] 3.1 后端测试：`cd backend && .venv/bin/python -m pytest` → 823 passed / 12 failed（12 个均为既有 baseline 失败：security 时间敏感 + yjy mock + roles 数据污染，非本变更引入；覆盖率 79.37% ≥ 70%）
- [x] 3.2 静态检查：`cd backend && .venv/bin/python -m ruff check` 无告警
- [x] 3.3 本地抽查：设 `SERVICE_NAME=consumer` 且 `DEBUG=false`，确认写入 `backend/logs/consumer/`；`SERVICE_NAME=api` 确认写入 `backend/logs/api/`
- [x] 3.4 k8s 清单校验：`kubectl kustomize`（模拟 CI：`envsubst < release/kustomization.yaml` → `kubectl kustomize deploy/kubernetes/`）渲染 14 资源成功，3 处 `SERVICE_NAME`/`mountPath: /data/logs`/hostPath 注入正确
- [x] 3.5 `openspec validate separate-backend-service-logs --strict` 通过
