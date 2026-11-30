# 架构与内部机制

[首页](../README_zh.md) · [English](architecture.md) · [MCP 工具与 CLI](mcp-tools_zh.md) · [English MCP Tools](mcp-tools.md) · [Universal MCP](universal-mcp_zh.md) · [English Universal MCP](universal-mcp.md)

本文是[中文首页](../README_zh.md)背后的深度技术参考：运行时并发、六大核心机制、规划工作流、与 Antigravity `/swarm` / `/teamwork` 的组合玩法、多语言行为、仓库结构与安全护栏。

## 系统架构

```mermaid
flowchart LR
    U["开发者 (macOS / Linux / WSL2)"] --> A["Desktop App 账号 A (Neon 主规划与协调官)"]
    A -->|原生落盘| P[".agents/plans/*.md"]
    A --> M["MCP Server (mcp_server.py, 11 个工具)"]
    M -->|工作线程 + 读写锁| CR["Claude Runner (claude_runner.py)"]
    M -->|工作线程 + 读写锁| AR["Agy Runner (agy_runner.py)"]
    CR -->|写锁独占| SC["Claude CLI (claude_execute, 热会话 --resume)"]
    AR -->|写锁独占, Tier-2 兜底| AE["agy CLI 账号 B (agy_execute: hydrogen-xhigh)"]
    AR -->|读锁共享| AV["agy CLI 账号 B (agy_verify 一检: carbon-high)"]
    CR -->|读锁共享| OC["Claude CLI (claude_verify 重大改动二检: opus)"]
    AR -.->|读锁共享, 按需| AP["agy CLI 账号 B (agy_plan 规划分担)"]
    AR -.->|STATUS READY 宿主限定写入| P
    A -.->|UI / 双 CLI 均离线降级| CV["内置 self/research + Skills (桌面 Tier-3 / UI 1x)"]
    CR <-->|临时 GIT_INDEX_FILE 树| G["工作区与 Git 树 (不改动 .git/index)"]
    CR <-->|L1/L2/L3 + last_error + 会话索引| L[".agents/state/ (已 gitignore)"]
    AR <-->|agy:workspace + planner:workspace + 验收| L
```

### 运行时并发与进程隔离机制

- **宿主直连 MCP stdio（免沙盒弹窗）：** `mcp_server.py` 直接在本机宿主侧（macOS / Linux / WSL2）拉起，原生共用 `~/.claude` 与 `~/.gemini/antigravity-cli`，零终端确认弹窗。同一个服务器也可被 Claude Code、Cursor 等 stdio 客户端复用，详见 [universal-mcp_zh.md](universal-mcp_zh.md)。
- **同工作区读写锁（`JobManager`）：** 写作业（`claude_execute`、`claude_execute_start`、`agy_execute`、CLI `--rollback`）拿独占写锁；只读作业（`claude_verify`、`agy_plan`、`agy_verify`）拿共享读锁——因此 **`agy_verify` 与 `claude_verify` 可以真正并行执行双盲**，同时严防任何只读作业与写盘并发冲突（立即返回 `BUSY` 与 `active_job_id`）。
- **统一异步轮询与进程树强杀：** `claude_execute_start` 以及传 `async_mode: true` 的 `agy_plan` / `agy_execute` / `agy_verify` 均立即返回 `job_id`，统一复用 `claude_execute_status` / `claude_execute_cancel` 轮询或整树终止。
- **严格参数校验：** 对 `mode` / `diff_scope` 传入空字符串 `""` 会立即返回参数校验错误（`isError: true`），不再静默回退默认值。

## 核心原理与内部机制

### 1. 双账号 + 多引擎额度互补模型

- **账号 A（Desktop App）：** 专注原生规划、高频流畅人机对齐、MCP 编排、双盲结论汇总与浏览器 UI 验收。
- **账号 B（`agy` CLI）：** 承担**日常每次增量变更的一检跨厂商盲审**（`agy_verify` 默认 `gemini-4-carbon-high`）、Claude 触及额度限制或故障时的 **Tier-2 兜底执行**（`agy_execute` 默认 `gemini-4-hydrogen-xhigh`；实测 `agy 1.5.18` 模型名已内置档位，因此省略 `--mode` 且保持 `AGY_EFFORT=""`），并在超大仓库需要节省账号 A 额度时按需承担 `agy_plan`。
- **本地 `claude` CLI：** 默认主力执行写代码（`sonnet`），并在重大改动/高危/里程碑时并行担任 `opus` 二检盲审（或当 `agy` 不可用时无缝顶替主审）。
- **严格 `1x` 标准额度（零自定义代理倍率）：** `ai-teams` 全程运行在 `1x` 默认 / 内置代理上——`GEMINI.md` 规则、渐进式 `.agents/skills/*`，以及不带 `--agent` 的 `agy -p`——并在需要隔离的账号 A 上下文时使用内置 `self`/`research` 子代理，从而规避 `agy >= 1.5.17` 中 `4x` 的自定义代理额度倍率（`antigravity-cli#1890`）。该倍率是 Google 有意的计费策略（维护者在 #1890 中确认），`ai-teams` 只是保持在 `1x` 默认 / 内置代理上；倍率的适用范围以 Google 官方说明为准（有用户反馈 Enterprise Plus 项目未出现 `4x`）。

### 2. 按需规划分担（`agy_plan` 澄清闭环与宿主安全落盘）

仅当需要让账号 B 分担重型仓库规划时才调用 `agy_plan`。由于无头 CLI 不能在中途弹窗反问用户，`agy_plan` 围绕实测锁定的 `agy 1.5.18` 协议建立了完整闭环：

1. **实锤 `agy 1.5.18` 传参约定：** 统一使用 `--mode plan --output-format json --print-timeout <N>s --sandbox -p=<prompt>`（可选 `--model` / `--effort` / `--resume`）。**绝不同时传 `--disable-slash-commands`**（实测该参数会让 `--mode plan` 失效），改用以 `## ...` 开头的 Markdown 提示词规避斜杠展开，并由宿主控制 prompt 字节数 `<= 96,000` 字节以防触碰 Linux/WSL2 内核 `ARG_MAX` 限制。
2. **独立规划热会话（`planner:workspace`）与外部漂移：** 连续规划会复用 `session-index.json` 下的 `"planner:workspace"` 会话，并在每轮对话间发生手工改动时自动注入 `External Workspace Changes Since Your Last Turn`。
3. **结构化首行状态协议（fail-closed）：**
   - `STATUS: NEED_CLARIFICATION`（最多 3 个关键问题）-> 主界面账号 A 转问你 -> 拿到答复后用 `agy_plan(session_mode="resume", ...)` 续聊直到就绪；
   - `STATUS: READY` -> 返回完整计划（小更新仅输出 2-5 行 Delta Plan，复杂任务输出分步计划）；
   - `STATUS: BLOCKED` -> 明确缺失规格或前置文件。
4. **全程只读防篡改 + 宿主限定路径写入：** `agy` 进程运行期间强制开启前后目录快照校验（任何写盘立即置 `read_only_violation: true` 并拦截）；只有返回 `STATUS: READY` 且无违规时，才由 **Python 宿主** 将计划原子写入可选的 `save_plan_file`，且严格校验目标位于 `.agents/plans/` 目录内（拦截 `..` 与符号链接越狱）。

### 3. 工作区热会话、外部漂移与中断续接（`claude_execute*` -> `agy_execute`）

- **分引擎热会话隔离（`"workspace"` / `"agy:workspace"`）：** 修改 Plan 或更换 `plan_file` 不再丢弃已预热的 Claude 会话（`"workspace"`），而账号 B 的 **`agy_execute`** 拥有独立的 `"agy:workspace"` 会话桶。仅在 TTL `3600s`、累计 `30` 轮、`fresh` 模式或显式自定义 `session_key` 时轮转，保留 `fallback_fresh` 断线自愈。
- **非侵入 Git 树检查点与漂移注入：** 通过临时 `GIT_INDEX_FILE` 获取 `pre_run_tree` / `post_run_tree`（不改 `.git/index`、不建 commit/分支，自动遵循 `.gitignore`），在 `--resume` 前自动注入外部变更差量。
- **Claude 额度耗尽/报错后的增量接续：** 若 `claude_execute*` 在有状态或已部分写入磁盘（`run_changed_files`）时返回 `ERROR`，宿主会把中断上下文写入 `state.json["last_error"]`（不覆盖上一份完好 `checkpoint`），并在 `workspace-brief.md` 与 `claude_handoff(mode="continue")` 中生成 **`## Interrupted Run Recovery`**。切由 **`agy_execute`**（`gemini-4-hydrogen-xhigh`）接手时，会基于磁盘现状**增量补完未完成部分**，并在 `DONE` 时自动清理 `last_error` 与归档 `runs/exec-agy-*.md`；日后 Claude 额度恢复重新 `--resume` 时，也能通过外部漂移感知直接看到 `agy_execute` 写过的代码。

### 4. L1 / L2 / L3 分层状态与零 LLM 交接（`claude_handoff`）

| 层级 | 文件 | 预算 / 保留上限 | 作用与内容 |
| :--- | :--- | :--- | :--- |
| **L1** | `state.json` + `workspace-brief.md` | 简报严格 `<= 2048` 字节（原生 UTF-8） | 检查点（含各盲审方 `verdicts`）、中断恢复 `last_error`（若有）、产物符号表（自动剔除已删文件）与分源合并后的待处理问题（保留中文/日文摘要） |
| **L2** | `plan-history.md` | 滚动保留最新 `10` 条 | 精简 4 行台账（含 L3 指针），冷启动或轮转仅注入 **L1 + 最近 2 条 L2**（`<= 3072` 字节） |
| **L3** | `runs/<run_id>.md` | 滚动保留最新 `20` 个 | 完整执行（`exec-*.md` / `exec-agy-*.md`）与盲审日志（`verify-*.md` / `verify-agy-*.md`），仅 `claude_handoff` 按需读取或检索 |
| **索引** | `session-index.json` | 按 `session_key` 隔离 | 分别记录 `"workspace"`（Claude）、`"agy:workspace"`（`agy_execute`）与 `"planner:workspace"`（`agy_plan`） |

零 LLM 工具 **`claude_handoff`**（严格只读、绝不新建 `.agents/state/`）可按需输出 `512..12288` 字节（默认 `3072`）的 UTF-8 交接包（支持 `continue` 含中断恢复、`fix_review`、`new_plan`），并支持对 L1/L2/L3 进行不区分大小写的 `search_query` 本地检索。

### 5. 分级跨厂商独立盲审与分源状态同步（`agy_verify` + `claude_verify`）

- **分级触发策略：**
  - *琐碎改动*（错别字/注释/格式化）：跳过正式盲审，快速语法/构建检查；
  - *常规小步增量更新：* 默认运行 **`agy_verify`**（`gemini-4-carbon-high`，`diff_scope="last_run"`，仅审计单轮改动含未追踪新建文件；遇到大 diff 超过 `150s` 风险时传 `async_mode=true`）——零消耗账号 A 额度即可获得跨厂商盲审；
  - *重大改动 / 阶段里程碑 / 提交前 / PR 前 / 高危模块 / 主动复核：* 通过读写锁 **并行启动 `agy_verify` + `claude_verify`（`opus`）**（按需可把 `agy_verify` 覆写为 `gemini-4-neon-xhigh`），双方互不看对方报告与执行器自述，由主界面（账号 A）合并去重；若本轮经历过中断交接（`claude_execute` -> `agy_execute`），验收请显式传 **`diff_scope="workspace"`** 以完整审计两棒改动；
  - *CLI 不可用或 UI 实测：* `agy` 不可用或限流时平滑回落到 **`claude_verify`（`opus`）**；浏览器交互 UI 实测或双 CLI 均故障时，启动隔离的账号 A 内置子代理（浏览器 UI/沙盒校验用 `invoke_subagent(TypeName="self", Model="pro")`，静态只读审计用 `TypeName="research", Model="pro"`），遵循 `.agents/skills/fallback-verify/SKILL.md`。
- **分源防覆盖（`open_issues_by_source`）：** 任一盲审绝不在干净工作区创建 `.agents/state/`；仅当 `.agents/state/` 已存在且无只读违规时，宿主按来源分别更新 `open_issues_by_source["agy"]` / `open_issues_by_source["claude"]`，即使 `claude_verify` 输出 `PASS` 也绝不会覆盖掉 `agy_verify` 尚未修复的 `FAIL` 问题。

### 6. CLI 专属安全回滚（`--rollback` / `-Rollback`）

回滚保持**仅限终端 CLI 调用**（不暴露 MCP 工具），在 Git 仓库根目录且无并发锁冲突时，使用临时索引从 `pre_run_tree` 恢复已修改/删除文件、清理新增文件与空目录，同时保留 `.git/index`、`.agents/state/` 与 `.gitignore` 文件，并同步销毁对应缓存会话。

## 规划方法与日常工作流

### 任务体量分级与路由矩阵

| 任务类型 | 规划侧策略 | 执行与会话策略 | 验收策略 |
| :--- | :--- | :--- | :--- |
| **极小 1-2 行文字调整** | 无需复杂规划 | 主界面直接小改 | 快速语法检查 |
| **小步增量更新** | **Antigravity Neon** 输出 2-5 行 Delta Plan（不写文件） | **`claude_execute`**（默认 `workspace` 热会话 + 自动外部漂移） | **`agy_verify`**（`gemini-4-carbon-high`，`diff_scope="last_run"`） |
| **中型 / 多步骤需求** | **Antigravity Neon**（写入 `.agents/plans/<nn>-<topic>.md`）或按需 `agy_plan` | **`claude_execute`** / `claude_execute_start`（传 `plan_file`） | 单步 `agy_verify`，里程碑并行 **`agy_verify` + `claude_verify`（`opus`）** |
| **需求存在歧义** | **Antigravity Neon** 直接提 <= 3 个澄清问题（或按需 `agy_plan`） | 等确认并批准后再执行 | 按分级执行 |
| **盲审打回修 Bug** | 针对 `open_issues_by_source` 给出修复指令 | **`claude_execute`**（或限流时用 `agy_execute`，`session_mode="resume"`，最多 3 轮） | 重跑对应打回方校验 |
| **重大 / 高危 / 提交 / PR** | **Antigravity Neon**（写清安全/迁移 DoD） | **`claude_execute`** | **并行双盲：** `agy_verify`（`carbon-high` 或 `neon-xhigh`）+ `claude_verify`（`opus`，`diff_scope="workspace"`） |
| **Claude 限流 / 双离线 / UI** | 原生 Neon / `claude_handoff(mode="continue")` | **Tier-2：** **`agy_execute`**（`gemini-4-hydrogen-xhigh`）；**Tier-3：** 内置 `self` 子代理 + `.agents/skills/fallback-execute` | 跨执行器恢复后用 `diff_scope="workspace"`；无 `agy` 切 `claude_verify`，UI/双离线走内置 `self`/`research` + `.agents/skills/fallback-verify` |

### 双账号多引擎接力时序图

```mermaid
sequenceDiagram
    actor User as 开发者
    participant A as 账号 A Desktop App (Neon)
    participant MCP as MCP Server (RWLock 读写锁)
    participant Claude as Claude CLI (执行 / 二检)
    participant Agy as 账号 B agy CLI (兜底执行 / 一检 / 按需规划)

    User->>A: 提出需求或小步更新
    opt 超大仓库按需调用 agy_plan 分担
        A->>MCP: agy_plan(workspace_dir, request) [共享读锁]
        MCP->>Agy: --mode plan --sandbox --output-format json -p=...
        Agy-->>A: 返回澄清问题或 STATUS: READY
    end
    A-->>User: 呈现计划 (Delta 或 .agents/plans/*.md) 并请求批准
    User-->>A: 同意执行
    A->>MCP: claude_execute(plan, 授权范围, 验证命令) [独占写锁]
    MCP->>Claude: 热会话 --resume + 外部漂移 diff
    alt Claude 正常完成
        Claude-->>MCP: STATUS: DONE + 真实命令验证输出
    else Claude 触发额度限制或异常中断
        Claude-->>MCP: STATUS: ERROR (写入 last_error 与已改文件清单)
        A->>MCP: claude_handoff(mode="continue") + agy_execute [独占写锁]
        MCP->>Agy: --dangerously-skip-permissions --sandbox -m gemini-4-hydrogen-xhigh
        Agy-->>MCP: STATUS: DONE (增量续接完成并清除 last_error)
    end
    alt 常规增量更新
        A->>MCP: agy_verify(plan, diff_scope="last_run") [共享读锁]
        MCP->>Agy: 只读跨厂商一检 (gemini-4-carbon-high, 无 --resume)
        Agy-->>MCP: VERDICT: PASS 或 FAIL (source=agy)
    else 重大改动 / 里程碑 / 跨执行器恢复 (并行双盲)
        par 并行独立跨厂商双盲
            A->>MCP: agy_verify(plan, diff_scope="workspace") [共享读锁]
            A->>MCP: claude_verify(plan, diff_scope="workspace") [共享读锁]
            MCP->>Agy: 只读一检 (carbon-high / 可选 neon-xhigh)
            MCP->>Claude: 只读二检 (opus)
            Agy-->>MCP: VERDICT: PASS 或 FAIL (source=agy)
            Claude-->>MCP: VERDICT: PASS 或 FAIL (source=claude)
        end
    end
    A-->>User: 汇总去重后的最终证据与结论
```

## 与 Antigravity 原生 Swarm 和 Teamwork 的对比与组合玩法

Antigravity 内置的 `/swarm` 与 `/teamwork` 属于**平台内、单账号**原生多智能体编排（擅长同账号高并发拆模块与长周期自治）；而 `ai-teams` 是基于 MCP 构建的**跨厂商、多账号接力流水线**（擅长省配额、跨模型硬隔离盲审与温会话轻量迭代）。两者并不冲突，按**“分阶段接力、绝不同时写盘”**组合使用效果最佳。

### 核心维度对比：`ai-teams` vs `/swarm` vs `/teamwork`

| 维度 | `ai-teams`（本项目） | Antigravity `/swarm` | Antigravity `/teamwork` |
| :--- | :--- | :--- | :--- |
| **核心定位** | 跨引擎接力流水线（`规划 -> 执行 -> 盲审 -> 修复`） | 多 Worker 并行蜂群（把单个任务拆块同时做） | 长周期自治项目组（数小时至数天的大工程） |
| **账号与配额** | **多账号 / 跨厂商分流：** 主执行走本地 Claude CLI，日常盲审与限流兜底走账号 B `agy` | **单账号消耗（`Quota Heavy`）：** 所有 Worker 与 Verifier 共享当前 Antigravity 账号配额 | **单账号消耗：** 所有里程碑实现与评审角色共享当前 Antigravity 账号配额 |
| **协作拓扑** | 单写者 RWLock + 多只读并行审；通过 `.agents/state/` 跨引擎状态交接 | 多写者并行 worktree（`share` / `branch`），通过共享消息板 `@mention` 实时协作 | 范围访谈 -> 里程碑拆解 -> 自治实现 + Critic / Challenger / Auditor 多角色质检 |
| **验证 / 盲审机制** | **硬隔离跨厂商双盲审：** 审计方互不可见且不看执行器自述；宿主快照强制防只读篡改（`read_only_violation`） | 公开消息板协同复核（Verifier 可见全部 brief 与讨论记录） | 平台内置多角色批判与验收闭环 |
| **最佳适用场景** | 日常 80% 迭代开发、严格跨厂商盲审、节省主账号额度、外部 CLI 限流兜底 | 需求可清晰拆分为 3~8 个互不冲突模块、追求并发提速且配额充裕 | 从 0 到 1 的大工程、整库迁移等长程低人工介入任务 |

### 3 套实用组合玩法

**玩法 1：`/swarm` 并行冲刺 + `ai-teams` 跨厂商双盲终审 & 低成本收尾（最常用）**
*适用场景：* 中大型需求可拆成 3~6 个互不冲突的模块（如前端页面、后端接口、单测、文档），既要并发速度，又要跨厂商严格把关，且不想在修尾 bug 上继续消耗主账号额度。

1. **阶段 1（并发写代码）：** 新开一个 `/swarm` 专用对话拆模块并行开发，完成后合并回主工作区——**先不要 `git commit`**。
2. **阶段 2（跨厂商双盲终审）：** 等 `/swarm` 全部收工合并后，切回普通对话（不带 `/swarm`）发送：
   > “`/swarm` 的改动已经合并到工作区（未提交）。请并行调用 `agy_verify`（大改动使用 `async_mode=true`）和 `claude_verify`，传 `diff_scope="workspace"` 对整个未提交工作区做跨厂商双盲终审，重点检查跨模块接口一致性、边界条件与回归风险，并把两份结果去重汇总。”
3. **阶段 3（低成本修尾）：** 若双盲审报 `FAIL`，**不要再开 `/swarm`**，直接用 `claude_execute`（本地 Claude 额度）逐项修复，再跑 `agy_verify` 复审通过后 `git commit`。

**玩法 2：`agy_plan` 省额度出蓝图 + `/swarm` 照单并发写 + `ai-teams` 按蓝图验收**
*适用场景：* 大仓库需求尚未拆清，直接开 `/swarm` 摸底既费账号 A 额度，又容易导致多个 Worker 改到同一批文件产生冲突。

1. **阶段 1（账号 B 离线拆蓝图）：** 在普通对话中先让 `agy_plan` 只读扫库：
   > “请用 `agy_plan` 只读分析仓库，把需求拆成文件边界互不重叠的模块清单与接口契约，确认后保存到 `.agents/plans/01-feature.md`。”
2. **阶段 2（`/swarm` 照图并发施工）：** 确认 `.agents/plans/01-feature.md` 无误后，新开 `/swarm` 对话：
   > “`/swarm` 严格按 `.agents/plans/01-feature.md` 的模块边界和接口契约并行实现（每个独立模块派一个 worker），完成后合回主工作区，先不要 commit。”
3. **阶段 3（拿同一份蓝图做双盲核对）：** 切回普通对话，将 `plan_file=".agents/plans/01-feature.md"` 与 `diff_scope="workspace"` 一并传给 `agy_verify` + `claude_verify`，专门核查漏项与契约偏离。

**玩法 3：`/teamwork` 跑 0→1 大骨架 + `ai-teams` 接管 1→N 日常迭代**
*适用场景：* 新项目冷启动或整库大重构需要长程无人值守搭骨架，进入稳定期后切换为轻量高频维护。

1. **阶段 1：** 用 `/teamwork` 完成范围访谈、跑通 0→1 初始版本并 `git commit` 落盘。
2. **阶段 2：** 后续日常需求与小修小补全部回到普通对话，走 `ai-teams` 常规接力（`Neon 规划 -> claude_execute 温会话 -> agy_verify`）。即使中途再次运行 `/swarm` 批量改动文件，`claude_execute` 的外部漂移检测（`external_drift_injected`）也会自动把外部改动差量注入温会话，避免旧上下文覆盖新代码。

### 4 条防踩坑铁律

1. **分对话运行，勿混在同一个对话里：** `/swarm` 的 Coordinator 规则要求把技术活派给 swarm workers，容易与 `GEMINI.md` 中主会话调 `claude_execute` 的规则冲突。建议 `/swarm` 单独开一个对话冲刺，合并后再回普通对话跑 `ai-teams`。
2. **绝不同时写盘：** MCP 的 RWLock 只会互斥 `claude_execute` 与 `agy_execute`，无法锁住原生 `/swarm` 或 `/teamwork` 的 Worker。务必等原生团队彻底停手并合并落盘后，再调用 `ai-teams`。
3. **审原生改动必须用 `diff_scope="workspace"` 且先别 commit：** 默认 `diff_scope="last_run"` 只对比上次 `claude_execute` 的检查点，覆盖不到 `/swarm` / `/teamwork` 的改动。保持合并后的改动处于未提交状态并传 `diff_scope="workspace"`（若已 commit，则需通过 `extra_context` 明确指定 `git diff <base>..HEAD` 让只读审计器自行核对）。
4. **大合并盲审开启异步：** `/swarm` 一次合回几十个文件时，`agy_verify` 同步模式可能触及 `150s` 上限，显式开启 `async_mode=true` 并配合 `claude_execute_status` 轮询最稳。

## 多语言团队支持

仓库内所有规则、工作区技能（`.agents/skills/*/SKILL.md`）、Python 引擎与命令行脚本均为**纯 ASCII 英文**（节省提示词 Token 并避免编码问题），同时内嵌**母语回复规则**（状态标签保持英文，说明文字匹配提问者语言）；从 `v2.4.0` 起，运行态 `.agents/state/workspace-brief.md`、`open_issues` 与 `handoff_markdown` 会完整保留中文/日文 UTF-8 摘要，不再被替换为 `?`。

## 目录结构

**`ai-teams` 仓库**同时承载文档门面、跨平台 CI、离线测试套件与安装器工具，这些内容都不会复制进目标项目：

```text
ai-teams/                                        # 本仓库（文档 + 工具链）
├── .gitattributes                               # Linguist 统计：生成式安装器、.agents/ Python/CLI、docs
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── config.yml                           # Issue 选择器（仅指向文档）
│   │   ├── bug_report.yml                       # Bug 报告表单
│   │   └── feature_request.yml                  # 功能建议表单
│   ├── workflows/
│   │   └── ci.yml                               # 跨平台 CI（ubuntu/macos/windows，Python 3.9/3.12）
│   └── PULL_REQUEST_TEMPLATE.md                 # PR 检查清单（依赖、ASCII、安装器同步）
├── GEMINI.md                                    # 双账号四步规则 + Tier-2 执行兜底、双盲并行与护栏
├── LICENSE                                      # Apache License 2.0
├── README.md                                    # English landing page
├── README_zh.md                                 # 简体中文 landing page
├── CHANGELOG.md                                 # 发布历史（Keep a Changelog 风格）
├── CONTRIBUTING.md                              # 贡献指南、本地验证与高价值方向
├── docs/
│   ├── architecture.md                          # Architecture & internal design (English)
│   ├── architecture_zh.md                       # 本文（中文）
│   ├── mcp-tools.md                             # MCP tools, CLI, setup (English)
│   ├── mcp-tools_zh.md                          # MCP 工具、CLI、初始化与验证清单（中文）
│   ├── universal-mcp.md                         # 任意客户端 MCP 接入：Claude Code、Cursor、Windsurf (English)
│   └── universal-mcp_zh.md                      # 任意 MCP 客户端接入指南（中文）
├── .agents/                                     # 部署进目标项目（受管）
│   ├── skills/
│   │   ├── fallback-execute/SKILL.md            # Tier-3 账号 A 内置 self 执行员规范（1x）
│   │   └── fallback-verify/SKILL.md             # 只读 UI / 双离线审计规范（1x）
│   ├── plans/                                   # 可选：主界面保存或 agy_plan 按需落盘的计划文件
│   ├── scripts/                                 # 统一收口到 .agents/scripts/，绝不与业务目录 scripts/ 冲突
│   │   ├── claude-exec.sh                       # macOS / Linux / WSL2 Claude 执行/盲审/交接/回滚入口
│   │   ├── claude-exec.ps1                      # Windows PowerShell Claude 执行/盲审/交接/回滚入口
│   │   └── agy-exec.sh                          # macOS / Linux / WSL2 agy 一检盲审 / 兜底执行 / 按需规划入口
│   ├── state/                                   # 运行时自动生成的本地连续性缓存（已默认 gitignore）
│   │   ├── .gitignore                           # 自动忽略全部本地缓存文件（*）
│   │   ├── state.json                           # L1 检查点、last_error、产物映射与 open_issues_by_source
│   │   ├── workspace-brief.md                   # L1 精简 UTF-8 工作区简报（<= 2KB）
│   │   ├── plan-history.md                      # L2 滚动台账（最近 10 条精简记录）
│   │   ├── runs/                                # L3 完整日志（exec-* / exec-agy-* / verify-*；上限 20）
│   │   └── session-index.json                   # 热会话索引（'workspace' / 'agy:workspace' / 'planner:workspace'）
│   └── plugins/
│       └── claude-executor/
│           ├── plugin.json                      # Antigravity 插件清单（v2.6.1）
│           ├── mcp_config.json                  # MCP stdio 入口（含 AGY_VERIFY_MODEL 与 AGY_EXECUTE_MODEL）
│           ├── claude_runner.py                 # 读写锁、Git 树检查点、L1/L2/L3、Claude 执行与二检引擎
│           ├── agy_runner.py                    # 账号 B agy CLI 一检盲审、兜底执行与按需规划引擎
│           └── mcp_server.py                    # 多线程非阻塞 MCP Server（暴露 11 个工具）
├── tests/                                       # 仅本仓库：离线测试套件（伪造 claude/agy 二进制，不联网）
│   ├── __init__.py                              # 测试包标记，便于 unittest 发现
│   ├── mock_cli.py                              # 伪造 claude/agy CLI 生成器与场景辅助函数
│   ├── test_agy_runner.py                       # Agy 解析、CLI 参数、计划校验与端到端测试
│   ├── test_build_installers.py                 # 安装器字节级漂移与 POSIX/PowerShell 对等测试
│   ├── test_claude_runner.py                    # Claude 引擎：读写锁、执行/盲审、回滚与预检测试
│   ├── test_mcp_server.py                       # MCP JSON-RPC 初始化/探测/工具列表与调用测试
│   └── test_repo_docs.py                        # Markdown 链接/锚点、Quick Start cd、YAML 与门禁测试
└── scripts/                                     # 仅存在于本仓库（工具链，不会生成进业务根目录）
    ├── init-ai-team.sh                          # macOS / Linux / WSL2 一键初始化/升级脚本（10 文件 + Git/.gitignore）
    ├── init-ai-team.ps1                         # Windows PowerShell 一键初始化/升级脚本（9 文件 + Git/.gitignore）
    └── build_installers.py                      # 从 .agents/ + GEMINI.md 重新生成两个安装器；--check 检测漂移
```

只有受管集合——`.agents/**` 与 `GEMINI.md`，外加幂等 `.gitignore` 托管块与可选的 `git init`——会被写入目标项目。`README*.md`、`CHANGELOG.md`、`CONTRIBUTING.md`、`docs/`、`.github/`、`scripts/init-ai-team.*`、`scripts/build_installers.py` 与 `tests/` 均只保留在本仓库中。

## 工程与安全护栏

1. **多层只读与防篡改防线：** `claude_verify`、`agy_plan` 与 `agy_verify` 前后均采集工作区文件快照，一旦发现未授权写入立即置 `read_only_violation: true` 并判失败；盲审在干净仓库绝不创建 `.agents/state/`。
2. **执行/只读通道严格物理隔离：** `agy_verify`（`allow_bash=true` 时）与 `agy_plan` 锁定 `--mode plan --dangerously-skip-permissions [--sandbox]` 放行只读 Shell 检测并由宿主前后快照防篡改（`allow_bash=false` 时省略 `--dangerously-skip-permissions`）；只有 `agy_execute` 在独占写锁下不传 `--mode`。
3. **宿主路径约束写入（`save_plan_file`）：** `agy` 进程自身严禁写文件；仅当返回 `STATUS: READY` 且无违规时由宿主 Python 校验路径严格位于 `<workspace>/.agents/plans/` 内后再原子写入。
4. **最多 3 轮自愈 + 拒绝编造：** 同一失败最多修复 3 轮，缺少规格或入口直接 `BLOCKED`。

---

[首页](../README_zh.md) · [English](architecture.md) · [MCP 工具与 CLI](mcp-tools_zh.md) · [English MCP Tools](mcp-tools.md) · [Universal MCP](universal-mcp_zh.md) · [English Universal MCP](universal-mcp.md)
