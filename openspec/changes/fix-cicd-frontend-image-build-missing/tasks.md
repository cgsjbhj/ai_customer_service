# Tasks

> 本变更只改 CI 配置与部署清单（`.gitlab-ci.yml`、`deploy/ci-template/`、`deploy/kubernetes/release/kustomization.yaml`），不改 `backend/`、`frontend/` 业务代码，不涉及 pytest/vitest。

## 1. 构建侧：tag artifact 输出与不可中断

- [x] 1.1 修改 `deploy/ci-template/build_docker_image_template.yaml`：`.build_and_push_docker_image_template` 在推送稳定 tag 之后追加写入 `image_tags_${CI_JOB_NAME}.env`（内容 `${IMAGE_TAG_VAR}=${DOCKER_TAG##*:}` 即裸 tag，`IMAGE_TAG_VAR` 为空时跳过），并为该 job 声明 `artifacts.paths: [image_tags_*.env]`。验证：`python -c "import yaml; yaml.safe_load(open('deploy/ci-template/build_docker_image_template.yaml', encoding='utf-8'))"` 解析通过，且 artifacts 声明存在。
- [x] 1.2 修改 `.gitlab-ci.yml` 的 4 个构建 job：分别增加 `variables.IMAGE_TAG_VAR`（`BACKEND_API_TAG` / `BACKEND_CONSUMER_TAG` / `BACKEND_SCHEDULER_TAG` / `FRONTEND_TAG`），并增加 `interruptible: false`。验证：YAML 解析通过，且 4 个 job 均含两个新键。

## 2. 部署侧：tag 注入与 rollout 校验

- [x] 2.1 修改 `deploy/kubernetes/release/kustomization.yaml`：`images[].newTag` 由 `${CI_COMMIT_REF_SLUG}-${CI_COMMIT_SHORT_SHA}` 改为 `${BACKEND_API_TAG}` / `${BACKEND_CONSUMER_TAG}` / `${BACKEND_SCHEDULER_TAG}` / `${FRONTEND_TAG}`。验证：本地构造 4 个变量执行 `envsubst < deploy/kubernetes/release/kustomization.yaml`，grep 断言 4 个新变量全部被替换、无 `${...}` 残留。
- [x] 2.2 修改 `.gitlab-ci.yml` 的 `deploy-release`：在 envsubst 之前 source 全部 `image_tags_*.env`，对未赋值的服务变量回退 `${CI_COMMIT_REF_SLUG}` 并 echo warning（标明该服务本次未构建、使用稳定 tag）。验证：本地 bash 复现该片段（构造 1 个 env 文件 + 导出 `CI_COMMIT_REF_SLUG=master`），断言已构建变量取 sha tag、未构建变量回退 `master`。
- [ ] 2.3 修改 `.gitlab-ci.yml` 的 `deploy-release`：`kubectl apply -k` 之后依次对 `gm-backend-api` / `gm-backend-consumer` / `gm-backend-scheduler` / `gm-frontend` 执行 `kubectl rollout status deployment/<name> -n gmcs --timeout=${ROLLOUT_TIMEOUT}`（job variables 默认 `ROLLOUT_TIMEOUT: 300s`），任一失败则 job 失败。验证：YAML 解析通过；对当前 gmcs 集群手动执行一次 4 条 `kubectl rollout status`（只读等待操作）均正常返回。

## 3. 校验与上线迁移（按 design.md Migration Plan）

- [ ] 3.1 全量静态校验：两个 YAML 均通过解析；在 GitLab 项目页打开 CI Lint / Pipeline editor 确认 include + anchors 展开后配置合法、4 个构建 job 规则未被破坏（MR: never / push+changes / web 全量三段仍在）。
- [ ] 3.2 迁移步骤 2：合并后在 GitLab UI 对 master 手动 Run pipeline（web 触发全量构建），观察：4 个构建 job 均产出 `image_tags_*.env` artifact，deploy 日志显示 4 个服务均为本次 sha tag、无回退 warning，4 个 Deployment rollout 全绿。此步同时刷新全部稳定 tag。
- [ ] 3.3 迁移步骤 3 验证 backend-only 场景（对应 spec「仅后端变更的部署不引用缺失的前端 tag」）：合并一个仅 backend 变更的 MR，预期只有 3 个后端构建 + deploy；deploy 日志出现 `FRONTEND_TAG` 回退 warning；集群中 `gm-frontend` 无 ImagePullBackOff Pod、无异常新 RS（`kubectl rollout status deployment/gm-frontend -n gmcs` 立即就绪）。
- [ ] 3.4 迁移步骤 4 验证前端场景（对应 spec「本次构建的服务使用精确 tag」）：合并一个含 `frontend/` 变更的 MR，预期 `build-fronten-image` 运行，`gm-frontend` 滚动到本次 commit-sha tag 且 rollout 绿；若快速连续合并两个 MR，前一流水线的构建不被取消（对应 spec「快速连续两次 push 不丢失前端构建」）。
