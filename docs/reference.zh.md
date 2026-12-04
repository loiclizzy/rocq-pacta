# rocq-pacta: 参考

[English](reference.md) · **中文** · [Français](reference.fr.md)

[README](../README.zh.md) · [使用指南](guide.zh.md) · [Spec 证据](evidence.zh.md) · [Agents](agents.zh.md) · **参考** · [设计取舍](design.zh.md) · [内部实现与限制](internals.zh.md)

全部命令、策略文件 `trust.json`、信任基里有什么、推荐的项目结构，以及能拦住什么。

---

## 命令

| 命令 | 作用 | 退出码 |
|---|---|---|
| （不带命令） | 说明当前目录是什么、下一步敲什么。什么都不启动 | 0 |
| `open [路径] [--port N] [--no-browser]` | 在浏览器里打开一个项目或一个 `.v` 文件；路径可以是项目里的任何子目录。不给路径且不在项目里时，页面会问打开哪个 | |
| `init [定理…] [--find 词] [--coqproject 文件]` | 为一个 Rocq 项目写第一份 `trust.json`。不带定理名时只列出项目里的定理 | 0 |
| `audit [add\|remove 定理…]` | 已配置的项目：列出正在审计的定理，加上或去掉。其余设置不动 | 0 |
| `status` | 每个定理一行：是否证完、签核状态、要读多少行 | 0 |
| `show [定理]` | 审阅单。`--explicit` 展开记号、隐式参数、强制转换；`--trusted` 连可信库的定义一起打印 | 0 |
| `diff [定理]` | 签核之后信任基变了什么 | 有变化为 1 |
| `sign 定理` | 记录一次人工签核，写入 `.trust/signoffs.json` | 0 |
| `verify` | Final check，CI 用。`--allow-unsigned`、`--strict`、`--skip-rocqchk`、`--report FILE` | 失败为 1 |
| `workspace new\|list\|status [名字]` | 建工作区，列出，查看其中的改动及归属 | 0 |
| `submit --workspace 名字 -m 说明` | 写入闸门 | 被拒绝为 1 |
| `proposals` | 列出待批准的提案，`--all` 含已处理的 | 0 |
| `proposal show\|approve\|reject <id>` | 查看、批准、驳回 | 0 |
| `gate [--base REF]` | 不走工作区时的 git 检查：相对某个 ref，是否动了只有人能改的文件 | 动了为 1 |
| `deps [--plan]` | 源码加载、但没有装的库，以及能提供它们的 opam 包；`--plan` 问 opam 安装会做什么，不安装 | 缺库或 Rocq 版本不对为 1 |
| `mutate` | 变异测试。`--only 文本`、`--max N`、`--all`、`--jobs N`、`--timeout 秒`、`--list` | 0 |
| `log` | 事件日志，`--verify` 检查哈希链 | 链断为 1 |
| `mcp --workspace 名字` | 启动 MCP 服务器（stdio） | |
| `serve [--port N] [--open] [--editor-url URL]` | 启动网页审阅台，只监听本机。`--editor-url` 是「在编辑器里打开」的链接模板 | |

`status`、`show`、`diff` 在源码未变时复用缓存；`sign`、`submit` 每次按当前源码增量重建；`verify` 每次全量重建。
`sign`、`proposal approve`、`proposal reject` 需要在终端里输入 `yes`（或传 `--yes`）。
凡是会编译的命令都接受 `--jobs N`，指定同时编译的文件数。

## 策略文件 `trust.json`

```json
{
  "coqproject": "_CoqProject",
  "theorems": ["Example.Check.sort_correct"],
  "spec_modules": ["Example.Spec", "Example.Check"],
  "subjects": ["Example.Sort.sort"],
  "trusted_libraries": ["Corelib", "Stdlib"],
  "allowed_axioms": [],
  "agent_paths": ["theories/Sort.v", "theories/SortProofs.v", "theories/Examples.v"]
}
```

- `theorems`：要审计的定理，全限定名。
- `coqproject`：项目文件，可以在子目录里；其中的路径相对于它所在的目录，可以含 `..`，但不能指到项目外。
- `spec_modules`：归人所有的模块。里面的定义出现在审阅单上，必须读。
- `subjects`：定理要验证的对象，全限定名。只有它们的类型进入信任基，函数体可以随便改。默认为空：不声明，就完整读。
- `trusted_libraries`：直接信任的外部库。其定义计入哈希，但不逐条列出。
- `allowed_axioms`：允许证明依赖的公理，全限定名。
- `agent_paths`：agent 可以直接改的文件，glob 模式，`*` 可跨目录。没列出的一律要人批准；spec 模块的文件即使匹配也受保护。
- 另有 `allowed_rocq_args`（`_CoqProject` 里允许的 `-arg`）和 `allowed_plugins`（允许 `Declare ML Module` 的插件）。

哪些文件归 agent，永远按项目里的 `trust.json` 判定，不看工作区里的那份副本。

## 信任基里有什么

对定理的陈述（不是证明）做传递遍历，每个节点归入一类：

| 角色 | 含义 | 审阅单上 |
|---|---|---|
| `spec` | 定义在 spec 模块里 | 完整打印，必须读 |
| `subject` | 策略里声明的被验证对象，比如 `sort` | 只打印类型；函数体不在信任基里 |
| `axiom` | 证明依赖的公理 | 打印其陈述 |
| `outside_spec` | 影响陈述含义，却定义在 spec 模块之外 | 完整打印，并给出警告 |
| `trusted` | 来自可信库 | 只列名字 |

`subject` 只认在 `trust.json` 的 `subjects` 里声明、且陈述本身直接提到的项级别定义。类型、谓词、归纳类型不能当 `subject`；被别的定义的函数体引用到的也不能，这两种情况会给出警告并完整读。陈述直接提到、却没有声明的函数，审阅单上会提示可以声明。

## 推荐的项目结构

```text
theories/Spec.v        人写：规约
theories/Check.v       人写：最终定理，用 exact 引用 agent 的证明
theories/Sort.v        agent 写：实现
theories/SortProofs.v  agent 写：证明
theories/Examples.v    agent 写、人读：例子（Spec 证据）
trust.json             人管
.trust/signoffs.json   人管
.trust/answers.json    按例检查的回答
.trust/proposals/      闸门写，人批
.trust/log/            追加写
.trust/agents/         人拼的 agent 和打开的工具
```

`Check.v` 里写 `Theorem t : Spec.P Impl.f. Proof. exact Proofs.t. Qed.`，由内核的类型转换检查保证 agent 证的就是人写的那句话。

## 能拦住什么

下面每一行在 `tests/` 里都有对应测试。

| 情形 | 结果 |
|---|---|
| 换证明脚本、加引理、改 `sort` 的函数体 | 通过，哈希不变；经闸门直接生效 |
| 弱化 spec（去掉一个合取项） | 签核失效；经闸门变成提案 |
| 源码文本不变，但用一条 `Notation` 把 `/\` 改成 `\/` | 签核失效，`diff` 显示内核看到的差别 |
| 证明里引入公理 | Final check 失败；经闸门变成提案，即使只改了 agent 自己的文件 |
| `Admitted`、把定理写成 `Axiom` | 失败：未证明 |
| `Unset Guard Checking` 后写不终止的函数 | 失败：内核检查被关闭 |
| 源码里 `Declare ML Module` | 编译之前就拒绝 |
| `_CoqProject` 里加 `-arg -type-in-type` | 拒绝 |
| 目录里留着旧的或伪造的 `.vo` | 无影响，只用声明的源码重建 |
| 标准库实数这类封装在模块签名后的定义 | 不误报为公理，结果与 `Print Assumptions` 一致 |
| 在工作区里改 `trust.json` 给自己放权 | 变成提案 |
| 篡改工作区自己的记录文件 | 闸门不依赖它，放不出任何东西 |
| 往工作区的 `CLAUDE.md`、`.mcp.json`、`.claude/` 里写东西 | 闸门不看这些文件，送不进项目 |
| 证明工具里发 `BackTo`、`Quit`、`Redirect`、`Declare ML Module` | 拒绝 |
| 改动事件日志中间的一条 | `log --verify` 报出位置 |
| 网页接口不带令牌、`Host` 不对、来自别的站点 | 拒绝 |
| 你打开审阅页之后源码变了，再点签核 | 拒绝，要求重新加载审阅 |
| 证明还有未关的目标、或用了 `admit` 就想保存 | 拒绝 |
| 打开证明之后，文件在它上方被改了，再保存 | 拒绝，要求重新打开 |
| 删掉一个源文件，但它的旧 `.vo` 还在增量构建目录里 | 旧产物被清除，不会满足 `Require` |
