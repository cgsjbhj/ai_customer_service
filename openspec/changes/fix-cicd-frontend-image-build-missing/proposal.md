# Proposal

## Why

master 更新时经常出现"只触发 3 条后端构建流水线 → 部署，缺少 `build-fronten-image`"的情况，且部署后前端可能滚动卡死。根因是**条件构建与部署侧镜像引用不一致**：

1. **部署侧引用不存在的镜像 tag（核心缺陷）**：`.gitlab-ci.yml` 按 `changes` 路径条件构建（backend-only 的 push 只构建 3 个后端镜像，符合设计），但 `deploy/kubernetes/release/kustomization.yaml` 把全部 4 个服务的 `newTag` 都渲染为当前流水线的 `${CI_COMMIT_REF_SLUG}-${CI_COMMIT_SHORT_SHA}`。未被构建的服务（典型为前端）在镜像仓库中不存在该 tag，`kubectl apply` 仍会把它的 Deployment 滚到不存在的镜像 → 新 Pod ImagePullBackOff，因 `maxUnavailable: 0` 滚动更新永久卡住；而 `kubectl apply` 不等待 rollout，CI 仍显示绿色假成功。构建模板中"部署侧 kustomization 引用稳定 tag"的注释意图从未在 kustomization 落地。
2. **触发侧竞态（间歇性吞变更）**：`default: interruptible: true` 下，快速连续两次 master push（如连续合并两个 MR）时，前一条含前端构建的流水线被后一条取消，且后者的 `changes` diff 基准已包含前者提交 → 前端 job 不再运行，前端代码变更被静默吞掉、不部署。

## What Changes

- **部署引用真实存在的 tag**：每个 build job 产出 `image_tags_<job>.env` artifact（记录本服务本次构建的镜像 tag）；deploy job 通过已有的 optional `needs` 自动下载这些 artifact，仅对**本次实际构建**的服务注入 sha tag，未构建的服务回退到稳定 tag `${CI_COMMIT_REF_SLUG}`（该服务每次成功构建都会刷新此 tag，永远存在）。
- **kustomization 镜像 tag 按服务变量化**：`images[].newTag` 从统一的 sha tag 改为 `${BACKEND_API_TAG}` / `${BACKEND_CONSUMER_TAG}` / `${BACKEND_SCHEDULER_TAG}` / `${FRONTEND_TAG}`，由 deploy job 注入。
- **构建 job 禁止被冗余流水线取消**：4 个 build job 增加 `interruptible: false`，消除竞态吞变更；deploy job 保持可中断。
- **部署结果校验**：deploy job 在 `kubectl apply` 后对 4 个应用 Deployment 执行 `kubectl rollout status --timeout`，rollout 卡死时流水线显式失败，消除假成功。

不改变条件构建的路径规则本身（按变更范围构建对应镜像的设计保留）；不影响 MR 流水线行为（仍为 never）。

## Capabilities

### New Capabilities

- `cicd-pipeline`: GitLab CI/CD 流水线的镜像构建触发与部署镜像 tag 选择行为——条件构建规则、稳定 tag 兜底、部署 rollout 校验。

### Modified Capabilities

（无。`k8s-deployment` 的 requirements 不变：本次仅修改 CI 流水线行为与 release kustomization 的 tag 注入方式，不改变 Deployment 清单结构。）

## Impact

- `.gitlab-ci.yml`：4 个 build job 增加 `interruptible: false` 与 tag artifact；`deploy-release` 增加变量注入与 rollout 校验。
- `deploy/ci-template/build_docker_image_template.yaml`：`.build_and_push_docker_image_template` 增加 tag artifact 输出（新增 `IMAGE_TAG_VAR` 变量）。
- `deploy/kubernetes/release/kustomization.yaml`：`images[].newTag` 按服务变量化。
- 不改动 `backend/`、`frontend/` 业务代码；不涉及后端 API 契约与前端组件；无新增外部依赖。
- 风险提示（**破坏性变更预警**）：修复上线后的首次部署行为变化——backend-only 更新不再把前端滚到不存在的镜像 tag；若某服务从未成功构建过（稳定 tag 不存在），回退 tag 拉取会失败，需先在 GitLab UI 手动触发一次全量构建（web 触发本来就是全量）。
