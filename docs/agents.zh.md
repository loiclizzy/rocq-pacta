# rocq-pacta: Agents

[English](agents.md) · **中文** · [Français](agents.fr.md)

[README](../README.zh.md) · [使用指南](guide.zh.md) · [Spec 证据](evidence.zh.md) · **Agents** · [参考](reference.zh.md) · [设计取舍](design.zh.md) · [内部实现与限制](internals.zh.md)

把 Claude Code 接到工作区、人拼出来的 agent、其他证明工具、MCP 工具和事件日志。

---

## Agents

agent 指在这台机器上运行的 AI 编程助手。它在一个**工作区**里干活：工作区是声明源码的一份私有副本，在 `.trust/workspaces/<名字>/`。它的改动回到项目只有一条路：**闸门**。

### 在页面上

侧栏的 **Agents** 从上到下：

- **Claude Code 卡片。** 先看这台机器上有没有 `claude`（PATH 和安装器常放的几个位置）。没有就给出官方的安装命令。有就只有一个主按钮 **Set up Claude Code and open it**：建一个叫 claude 的工作区，往里写 Claude Code 启动时会读的文件，在 macOS 上用 Terminal 打开它、运行 `claude`；别的系统给出一行命令。第一次启动时，Claude Code 会问是否信任这个文件夹、是否用 rocq-pacta 的工具，两个都答是。卡片底部根据事件日志显示连接状态：连着没有、哪个客户端、调了几次工具、最后一次是哪个、多久以前。
- **Agents you can run。** 自带三个：补全 Admitted、修编不过的证明、缩短证明，加上自己拼的。每个都能一键 **Run in Claude Code**：打开 Terminal，让 Claude Code 用这个 subagent 开工；还没设置过就先自动设置。自带的可以 **Customize** 一份自己的。
- **+ Build your own** 打开搭建页。左边是积木，分三组：做什么（全部 Admitted、某个文件的 Admitted、某一个引理、编不过的证明）、步骤（先试自动化、试 hammer、找引理、一步步写、检查文件、换个思路重试 N 次、过闸门提交、报告剩下的）、规则（不碰 spec、不加公理、短一点、不改名字和陈述、每个证明写一行说明）。拖到右边就加进去，在右边拖动调顺序，点一下也能加，× 删掉；文件从项目的源文件里选。下方实时显示 agent 会收到的指令全文。保存在项目的 `.trust/agents/<id>.json`，同时写进每个设置过 Claude Code 的工作区。agent 由 Claude Code 运行，rocq-pacta 不经手任何 API key。
- **More proof tools**：其它开源的 Rocq 工具，见下。
- **How it stays safe**：三步说明，以及按本项目 `trust.json` 说的规则：哪些改动直接生效（`agent_paths` 为空时直说「Nothing goes straight in」并告诉你在哪里加），哪些一定等你批准。
- **Workspaces**：每个工作区改了哪些文件、各自是直接生效还是等你批准、**Preview**（闸门会怎么处理，什么都不应用）、**Submit for the agent**（替 agent 过闸门，事件日志记的是 `human`），以及连接说明。其它支持 MCP 的应用（Codex、Gemini CLI、Cursor）折叠在最后：建一个工作区，按它卡片上的配置手动接。

一键设置写进工作区的文件：

| 文件 | 内容 |
|---|---|
| `.mcp.json` | rocq-pacta 的 MCP 服务器（证明工具和闸门），以及打开了的额外工具 |
| `CLAUDE.md` | 这个文件夹是什么、本项目 `trust.json` 里的规则、每个工具做什么、怎么交 |
| `.claude/settings.json` | 只对这个文件夹批准这些 MCP 工具，免得每一步都问；改文件照样会问 |
| `.claude/agents/*.md` | 可以运行的那些 agent，各一个 Claude Code subagent |

闸门只看声明的源码、`trust.json` 和 `_CoqProject`，这些文件 agent 怎么改都送不进项目。

### More proof tools

其它开源的 Rocq 工具，可以和 rocq-pacta 自己的工具一起交给 agent。每张卡片写着它做什么、谁做的、许可证、支持哪个 Rocq。事实取自各项目自己的页面（2026-11-22）。

| 工具 | 怎么装 | 说明 |
|---|---|---|
| rocq-live | 一键：装进 `~/.cache/rocq-pacta/agent-tools/venvs/rocq-live`，私有的 Python 环境 | 实时证明会话，14 个工具，不需要 coq-lsp；需要 switch 里有 `coqtop` 或 `rocq` |
| rocq-mcp（LLM4Rocq） | 一键：私有 Python 环境，从 git 装（不在 PyPI 上）；要 Python 3.11 以上 | 13 个工具；交互的那些需要 switch 里有 `pet`（opam 包 `coq-lsp`，9.1 有，9.2 还没有发布） |
| CoqHammer tactics | 一键：走装库时那套有保护的 opam 安装 | `sauto` 等，「Try hammer」积木用到；`hammer` 本身还要外部证明器 |
| rocq-mcp-evolve | 给命令 | 要 `opam pin`；OCaml 5.0 到 5.2 上编不了 |
| RocqSolid | 给命令 | 要用它自己打过补丁的 coq-lsp 换掉 switch 里的 coq-lsp，Python 3.11 以上 |
| Tactician | 给命令 | 要 `opam pin`，`tactician inject` 会改 switch 的构建方式并提议重编所有 Rocq 包，`tactician enable` 改你的 coqrc；只有 9.1 |
| rocq-skills | 给命令，在 Claude Code 里装 | Claude Code 插件：`/rocq:prove` 等命令和四个 subagent |

一键安装都先显示要运行的命令再装。Python 的装进各自的私有环境，不碰系统的 Python，装失败就删掉，可以 **Remove**。opam 的只在只是新增包时装；会改动已装包时列出会变的包（例如在一个 Rocq 9.1 的 switch 里装 CoqHammer tactics 会把 `rocq-stdlib` 从 9.2.0 降到 9.0.0），只给命令。装好的 MCP 服务器有一个开关 **Give it to Claude Code**，打开后写进工作区的 `.mcp.json`，在项目的 switch 里运行。另装的服务器只在工作区里工作，它们的调用不进 Activity 日志；能把改动送进项目的只有 rocq-pacta 的 `trust_submit`。

折叠里列着用不了的几个和原因：AutoRocq（Rocq 9.0，要 OpenAI 一类的 API key，没有 MCP）、CoqPilot（VS Code 扩展，要 Coq 8.19 的 coq-lsp）、Rango（研究产物，评测脚本加训练好的模型）、Cobblestone（只有复现包）。

### 在命令行

```bash
opam exec --switch=<switch> -- rocq-pacta workspace new agent1 -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta submit -C example --workspace agent1 -m "说明改了什么"
```

`submit` 先在空目录里把工作区重建一遍，然后按下面的规则处理：

| 改动 | 结果 |
|---|---|
| 只动 `agent_paths` 里的文件，有签核的定理信任基不变，原本干净的定理仍然干净 | 直接写入项目 |
| 动了 spec 模块、`trust.json`、`_CoqProject`，或不在 `agent_paths` 里的文件 | 生成提案，项目不变 |
| 只动自己的文件，但引入了公理，或改变了某个有签核的定理的信任基 | 生成提案，项目不变 |
| 工作区编译不过 | 拒绝，不生成提案 |
| 项目里同一个文件在此期间也被改了 | 拒绝，要求先对齐 |

提案是一个完整的变更集：spec 的改动和为它调整过的证明一起批准、一起落地。人这边：

```bash
opam exec --switch=<switch> -- rocq-pacta proposals -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta proposal show <id> -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta proposal approve <id> -C example
```

`proposal show` 给出受保护文件的文本 diff，以及每个定理信任基在内核层面的变化。agent 附的说明标注为「未经验证」。批准一个提案不等于签核新的陈述：批准之后原签核过期，Final check 会失败，直到人用 `diff` 看过并重新 `sign`。

### MCP 工具

一键设置之外，任何支持 MCP 的应用都可以这样接，并把 agent 的工作目录设为工作区目录：

```json
{
  "mcpServers": {
    "rocq-pacta": {
      "command": "opam",
      "args": ["exec", "--switch=<switch>", "--", "/abs/path/bin/rocq-pacta",
               "mcp", "--workspace", "agent1", "-C", "/abs/path/project"]
    }
  }
}
```

| 工具 | 作用 |
|---|---|
| `rocq_check` | 增量编译工作区，返回第一个错误的文件和行号 |
| `rocq_open` | 在某个引理的证明开头或某一行之后打开证明状态，返回状态句柄和目标 |
| `rocq_step` | 在一个状态上运行 tactic。成功返回新句柄，旧句柄仍有效，可以从同一状态试多条路；失败则什么都不变 |
| `rocq_goals` | 查看某个状态的目标 |
| `rocq_query` | 只读查询：`Search`、`Check`、`Print`、`About`、`Locate`、`Compute` 等 |
| `trust_status` | 闸门现在会怎么处理工作区：哪些改动要人批准，定理是否都证完 |
| `trust_sheet` | 审阅者看到的审阅单 |
| `trust_submit` | 过闸门。唯一能改动项目的工具 |

证明工具不写任何文件：agent 用它们探索，再自己把走通的脚本写进工作区的文件。

### 事件日志

每次工具调用、提交、提案、批准、签核、一键设置和运行 agent 都追加到 `.trust/log/events.jsonl`，每条记录带上一条的哈希：

```bash
opam exec --switch=<switch> -- rocq-pacta log -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta log --verify -C example
```
