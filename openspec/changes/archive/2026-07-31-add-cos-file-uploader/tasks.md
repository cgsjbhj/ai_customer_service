## 1. 依赖与配置

- [x] 1.1 在 `backend/pyproject.toml` 添加 `cos-python-sdk-v5` 依赖
- [x] 1.2 在 `backend/app/core/config.py` 的 `Settings` 类新增 `COS_SECRET_ID`、`COS_SECRET_KEY`、`COS_REGION`、`COS_BUCKET` 四个必填字段（`Field(...)`）

## 2. COSFileUploader 核心实现

- [x] 2.1 新建 `backend/utils/cos_uploader.py`，实现 `CosUploadResult` dataclass 和 `COSFileUploader` 类
- [x] 2.2 实现 `upload_bytes` 异步方法（接收 bytes + content_type，Key 含 module_name + UTC+8 日期，返回 CosUploadResult）
- [x] 2.3 实现 `upload_file` 异步方法（接收本地文件路径 + content_type，返回 CosUploadResult）
- [x] 2.4 实现模块级 `get_cos_uploader()` 单例工厂函数

## 3. 测试

- [x] 3.1 新增 `tests/unit/test_cos_uploader.py`，覆盖 module_name 校验、Key/URL 构造、upload_bytes、upload_file、单例工厂
- [x] 3.2 运行全量后端测试，确认无回归（211 passed，2 已知污染失败与本变更无关）

## 4. K8s 部署配置

- [x] 4.1 在 `k8s/configmap.yaml` 添加 `COS_REGION`、`COS_BUCKET`
- [x] 4.2 在 `k8s/secret.yaml` 添加 `COS_SECRET_ID`、`COS_SECRET_KEY`
- [x] 4.3 在 `k8s/deployment-backend-api.yaml` 注入 COS 环境变量
- [x] 4.4 在 `k8s/deployment-backend-consumer.yaml` 注入 COS 环境变量
- [x] 4.5 在 `k8s/deployment-backend-scheduler.yaml` 注入 COS 环境变量（scheduler 容器 + initContainer）

## 5. 代码质量

- [x] 5.1 运行 `ruff format backend/` 和 `ruff check backend/` — All checks passed!
