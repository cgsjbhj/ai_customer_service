# Design

## Context

当前流水线结构（见 proposal.md 的动机）：

- `.gitlab-ci.yml` 定义 4 个条件构建 job（`build-backend-api-image` / `build-backend-consumer-image` / `build-backend-scheduler-image` 共用 `.backend_build_rules`，`build-fronten-image` 用 `.frontend_build_rules`）+ 1 个 `deploy-release` job。
- 构建模板 `deploy/ci-template/build_docker_image_template.yaml` 已经在每次成功构建后额外推送分支名稳定 tag（`${DOCKER_TAG%-${CI_COMMIT_SHORT_SHA}}`，即 `:master`），注释明确写着"部署侧 kustomization 引用此 tag"——但 `deploy/kubernetes/release/kustomization.yaml` 的 4 个 `images[].newTag` 实际全部用 `${CI_COMMIT_REF_SLUG}-${CI_COMMIT_SHORT_SHA}`，设计意图未落地。稳定 tag 机制已存在，本次修复主要是把部署侧对齐过来。
- `deploy-release` 已用 `needs` + `optional: true` 引用 4 个构建 job，天然会下载存在 job 的 artifacts（`needs` 默认下载 artifacts）。
- `default: interruptible: true` 全局生效；构建模板基于 docker 18 镜像、shell executor。

## Goals / Non-Goals

**Goals:**

- 部署渲染出的每个服务镜像 tag 在镜像仓库中都真实存在（本次构建 → sha tag；未构建 → 稳定 tag 兜底）。
- 已启动的构建结果必达：不被冗余流水线自动取消。
- 部署假成功消除：rollout 卡死时流水线显式失败。

**Non-Goals:**

- 不修改条件构建的 `changes` 路径规则（按需构建的优化保留，MR 不构建的行为保留）。
- 不引入部署多环境/预览环境（仅 release）。
- 不做 registry API 存在性校验、不做镜像签名/漏洞扫描。
- 不做部署失败自动回滚（rollout undo 由人工决策）。

## Decisions

### D1：tag 传递用构建 job artifacts，不做 registry 查询、不放弃条件构建

每个构建 job 在推送成功后写一个 artifact 文件 `image_tags_${CI_JOB_NAME}.env`，内容为一行 `IMAGE_TAG_VAR 名=完整 tag`；deploy job 借助**已有的** optional `needs` 自动收到这些文件，`source` 合并后为缺失变量赋回退值。

实现载体：模板 `.build_and_push_docker_image_template` 末尾追加：

```yaml
after_script 的 push 之后（script 内）:
  if [ -n "${IMAGE_TAG_VAR:-}" ]; then
    # 注意：kustomize images.newTag 只接受裸 tag，必须剥掉 registry/repo（取最后一个冒号后）
    echo "${IMAGE_TAG_VAR}=${DOCKER_TAG##*:}" >> "image_tags_${CI_JOB_NAME}.env"
  fi
artifacts:
  paths:
    - image_tags_*.env
  when: on_success
```

4 个构建 job 各声明 `IMAGE_TAG_VAR: BACKEND_API_TAG / BACKEND_CONSUMER_TAG / BACKEND_SCHEDULER_TAG / FRONTEND_TAG`。未声明 `IMAGE_TAG_VAR` 的模板继承者自动跳过（向后兼容）。

**备选方案与否决理由：**

- *registry API 存在性检查*（deploy 时对每个 sha tag 发 HEAD，404 则回退稳定 tag）：不改构建 job，但 bitnami/kubectl 里要装 curl、处理 TCR 认证 token，且每次部署 4 次外网请求，复杂度和脆弱度都高于一个本地 env 文件。
- *放弃条件构建、每次全量构建 4 镜像*：实现最简单，但每次 backend-only 更新都要跑完整前端 yarn 构建（vue-tsc + vite build，分钟级），浪费明显且放弃了既有的按需构建设计。
- *部署统一用稳定 tag + rollout restart*：稳定 tag 文本不变，`kubectl apply` 不会产生 spec 变化，必须额外 restart 所有 Deployment——会让未变更的服务也无谓重启，且和现有 sha tag 精确追溯机制冲突。

### D2：kustomization 按服务变量化，回退在 deploy job 内完成

`deploy/kubernetes/release/kustomization.yaml` 的 `images[].newTag` 改为 `${BACKEND_API_TAG}` / `${BACKEND_CONSUMER_TAG}` / `${BACKEND_SCHEDULER_TAG}` / `${FRONTEND_TAG}`。deploy job 在 `envsubst` 之前：

```sh
for f in image_tags_*.env; do [ -f "$f" ] && . "$f"; done   # 本流水线构建的服务 → sha tag
: "${BACKEND_API_TAG:=${CI_COMMIT_REF_SLUG}}"               # 未构建 → 稳定 tag（:master）
: "${BACKEND_CONSUMER_TAG:=${CI_COMMIT_REF_SLUG}}"
: "${BACKEND_SCHEDULER_TAG:=${CI_COMMIT_REF_SLUG}}"
: "${FRONTEND_TAG:=${CI_COMMIT_REF_SLUG}}"
```

envsubst 只替换已导出的变量，四个变量此时必有值，不会出现未替换残留。`CI_COMMIT_REF_SLUG` 在 master 上即 `master`，与构建模板推送的稳定 tag 命名严格一致（`STABLE_TAG="${DOCKER_TAG%-${CI_COMMIT_SHORT_SHA}}"`）。

回退时打印一行 warning（"FRONTEND_TAG 回退稳定 tag，本次未构建前端镜像"），便于排查"为什么前端没更新"。

### D3：4 个构建 job 设 `interruptible: false`，deploy 保持默认可中断

构建是幂等且分钟级的，正确性（变更不丢）优先于取消提速；deploy job 保持 `interruptible: true`，新 push 到来时旧部署被取消并由新流水线重新部署更新的内容。备选"保持可中断 + 事后比对 registry"需要额外的对账机制，成本不成比例，否决。

### D4：apply 后 rollout 校验，失败不自动回滚

`kubectl apply -k` 之后对 4 个应用 Deployment 依次执行 `kubectl rollout status deployment/<name> -n gmcs --timeout=300s`。qdrant statefulset 与中间件不属于本流水线产物，不校验。超时/失败时流水线红，输出 `kubectl get pods` 现场便于定位；不做自动 `rollout undo`（自动回滚可能掩盖配置错误，交人工决策）。超时值放 job variables，便于调整。

## Risks / Trade-offs

- [某服务从未成功构建过，稳定 tag 不存在，回退仍会拉取失败] → 上线迁移步骤强制先 UI 手动 Run pipeline 一次全量构建刷新全部稳定 tag；deploy 日志对回退情况打 warning 提示。
- [首次切换后，运行旧 sha tag 的服务会滚动到稳定 tag（同一 digest 的一次无害重启）] → 接受，一次性行为。
- [`interruptible: false` 使紧急修复需等待前一条构建完成] → 构建分钟级；确需中止可手动 cancel job，权衡后接受。
- [多构建 job 的 artifact 同名解压覆盖] → 文件名含 `CI_JOB_NAME` 天然隔离，且 glob source 顺序无关。
- [`needs` 不下载 artifacts 的配置退化（`artifacts: false`）] → 不设置该参数，保持默认下载；tasks 中含验证步骤。
- [rollout status 超时误报（仓库拉取慢）] → 300s 默认可调；失败仅标红流水线，不自动回滚。

## Migration Plan

1. 合并本变更（仅 CI 配与 kustomization，无业务代码）。
2. 在 GitLab UI 对 master **手动 Run pipeline** 一次：web 触发全量构建，刷新 4 个服务的稳定 tag，并验证 4 个 Deployment rollout 全绿。
3. 观察一次 backend-only MR 合并：预期 3 个后端构建 + deploy，前端 Deployment 无变更滚动、无 ImagePullBackOff。
4. 再观察一次含前端变更的 MR 合并：预期 `build-fronten-image` 运行、前端滚到新 sha tag。
5. 回滚：revert 本变更 MR 即恢复旧行为（kustomization 回到全量 sha tag 渲染），无数据/外部状态迁移。

## Open Questions

（无）
