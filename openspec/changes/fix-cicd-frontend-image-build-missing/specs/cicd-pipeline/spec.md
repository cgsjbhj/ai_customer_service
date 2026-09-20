# Spec Delta

## Purpose

定义 master 分支 CI 流水线的镜像构建触发规则、镜像 tag 发布约定，以及部署阶段如何为本流水线未构建的服务选择真实存在的镜像 tag，并保证部署结果可观测（rollout 卡死不得假成功）。

## ADDED Requirements

### Requirement: master 推送按变更范围条件构建镜像

master 分支 push 流水线中，系统 SHALL 仅构建提交变更范围所命中的服务镜像：变更命中某服务的构建路径集合时构建该服务，未命中则跳过。merge request 流水线 SHALL 不构建任何镜像。GitLab UI 手动触发（web，master 分支）SHALL 全量构建所有服务镜像。

#### Scenario: 仅后端变更的 push

- **WHEN** master push 的变更仅命中后端路径（backend/ 及后端 Dockerfile）
- **THEN** 三个后端镜像构建 job 运行，前端镜像构建 job 被跳过

#### Scenario: 前端变更的 push

- **WHEN** master push 的变更命中前端路径（frontend/ 或前端 Dockerfile）
- **THEN** 前端镜像构建 job 运行

#### Scenario: CI 配置变更触发全量构建

- **WHEN** master push 的变更包含 CI 配置文件（流水线定义或构建模板）
- **THEN** 全部四个服务镜像构建 job 运行

#### Scenario: merge request 不构建

- **WHEN** 流水线来源为 merge_request_event
- **THEN** 所有镜像构建 job 均不运行

#### Scenario: UI 手动触发全量构建

- **WHEN** 在 GitLab UI 对 master 分支手动 Run pipeline
- **THEN** 全部四个服务镜像构建 job 运行

### Requirement: 每次成功构建发布双 tag

每个服务镜像每次成功构建 SHALL 推送两个 tag：commit-sha tag（含提交短 SHA，供本次部署精确引用）与分支名稳定 tag（每次该服务成功构建后滚动更新）。某服务未被构建时，其稳定 tag MUST NOT 被更新。

#### Scenario: 构建成功推送双 tag

- **WHEN** 某服务镜像构建成功
- **THEN** 镜像仓库中该服务的 commit-sha tag 与分支名稳定 tag 均指向本次构建的镜像

#### Scenario: 跳过的服务稳定 tag 不变

- **WHEN** 某服务的构建 job 因变更范围未命中而被跳过
- **THEN** 该服务的分支名稳定 tag 仍指向其最近一次成功构建的镜像

### Requirement: 部署仅引用实际存在的镜像 tag

部署阶段渲染清单时，每个服务的镜像 tag SHALL 满足：本流水线实际构建的服务使用本次构建的 commit-sha tag；未构建的服务回退到该服务的分支名稳定 tag。任何服务 MUST NOT 被指向从未推送过的镜像 tag。

#### Scenario: 仅后端变更的部署不引用缺失的前端 tag

- **WHEN** 本次流水线仅构建了三个后端镜像后执行部署
- **THEN** 三个后端 Deployment 使用本次 commit-sha tag
- **THEN** 前端 Deployment 使用 gm-frontend 最近一次成功构建的稳定 tag
- **THEN** 前端新 Pod 正常拉取镜像并就绪，不出现 ImagePullBackOff

#### Scenario: 本次构建的服务使用精确 tag

- **WHEN** 本次流水线构建了前端镜像
- **THEN** 前端 Deployment 使用本次 commit-sha tag 并滚动到新版本

#### Scenario: 构建产物在部署侧可识别

- **WHEN** 部署阶段确定各服务的镜像 tag
- **THEN** 本流水线实际运行过的构建 job 的产物信息可用，据此区分"本次构建"与"回退"

### Requirement: 已启动的构建不被后续流水线取消

同分支新流水线触发自动取消冗余流水线时，正在运行的镜像构建 job SHALL NOT 被取消，其构建结果必须落地（成功推送或显式失败）。由此，被新流水线的变更基准"吞掉"的提交所触发的构建不会丢失。

#### Scenario: 快速连续两次 push 不丢失前端构建

- **WHEN** 含前端变更的 master push 触发流水线 A（前端构建运行中），随后仅含后端变更的 master push 触发流水线 B
- **THEN** 流水线 A 的前端构建完成并推送镜像
- **THEN** 流水线 B 的部署中前端回退到该稳定 tag，前端代码变更最终生效

### Requirement: 部署结果校验失败则流水线失败

部署执行 apply 后，系统 SHALL 等待四个应用 Deployment（gm-backend-api、gm-backend-consumer、gm-backend-scheduler、gm-frontend）rollout 完成；任一在超时时间内未就绪，流水线 MUST 标记为失败，不得出现"apply 成功但 rollout 卡死"的假成功。

#### Scenario: rollout 卡死显式失败

- **WHEN** apply 后某应用 Deployment 因镜像拉取失败或就绪探针失败在超时内未就绪
- **THEN** 部署 job 失败，流水线整体为失败状态

#### Scenario: 全部就绪则部署成功

- **WHEN** apply 后四个应用 Deployment 均在超时时间内完成 rollout
- **THEN** 部署 job 成功
