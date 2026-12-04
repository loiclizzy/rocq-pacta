# rocq-pacta

[English](README.md) · **中文** · [Français](README.fr.md)

> *Pacta sunt servanda*：约定必须遵守。你签核的定理，必须一直是你签核的那一个。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/project-zh-dark.png">
  <img src="docs/images/project-zh-light.png" alt="rocq-pacta 的项目页：一个被审计的定理在等人签核；它依赖的声明（2 个供人阅读，6 个只有内核需要，7 个凭信任接受），以及 spec 如何构成" width="100%">
</picture>

LLM agent 写证明，内核检查证明，人只负责确认「定理说的是不是我想要的」。rocq-pacta 给这个人提供：

1. 每个定理的**信任基**：陈述、它依赖的全部定义、证明用到的公理。这是人必须读的全部内容。
2. 对信任基的**签核**。签的是内核项的哈希，不是源码文本。
3. **Final check**（`verify`）：从声明的源码干净重建，跑 `rocqchk`，检查策略，比对签核。
4. 给 agent 的**写入闸门**：只动证明的改动直接生效；动到 spec、策略、公理的改动等人批准。
5. **Agents**：一键把 Claude Code 接到工作区，带 MCP 证明工具；每一步记进事件日志。
6. 本地的**网页审阅台**：审阅单、提案、台账，以及签核和批准这两个只有人能做的动作。
7. **证明台**：亲手写或修一个证明，单步毫秒级响应。
8. **Spec 证据**：帮人判断陈述对不对：例子、探测、变异测试，以及给不读 Rocq 的人用的**按例检查**。
9. **用话写**：说出什么应该成立、证明该怎么走，Claude Code 写出 Rocq 草稿；做决定的是 Rocq 和你。

证明脚本和实现可以随便改，签核不受影响；spec 改一个字符（哪怕只是换了记号的含义），验证就会失败。

## 安装

需要 [opam](https://opam.ocaml.org/doc/Install.html) 和 Python 3.9 或更新的版本（macOS 和大多数 Linux 自带）。工具装进一个有 Rocq 9.1 或 9.2 的 opam switch，Rocq 插件在安装时就按这个 switch 编译好。

还没有装了 Rocq 的 switch 时：

```bash
opam switch create rocq-9.2 4.14.2
```

```bash
opam install --switch=rocq-9.2 dune rocq-core.9.2.0 rocq-stdlib
```

把工具装进这个 switch（opam 会问两次，都回答 yes）：

```bash
opam pin add --switch=rocq-9.2 rocq-pacta https://github.com/loiclizzy/rocq-pacta.git
```

打开它，起始页上就有示例项目：

```bash
opam exec --switch=rocq-9.2 -- rocq-pacta open
```

在 shell 里激活这个 switch 后（`eval $(opam env --switch=rocq-9.2)`），直接敲 `rocq-pacta` 就行。更新：

```bash
opam update rocq-pacta && opam upgrade --switch=rocq-9.2 rocq-pacta
```

卸载用 `opam remove rocq-pacta`。另外工具还用两处：最近打开的项目记在 `~/.config/rocq-pacta/`；未配置项目的构建、你那份示例项目和在页面上装的工具放在 `~/.cache/rocq-pacta/`；把这两个目录也删掉。

**从源码运行**（开发工具本身时）：

```bash
git clone https://github.com/loiclizzy/rocq-pacta.git
```

```bash
cd rocq-pacta && opam exec --switch=rocq-9.2 -- bin/rocq-pacta open example
```

这时插件在第一次运行时编译（放进 `_build/`，约一分钟），源码变了会自动重编；更新用 `git pull`。

## 快速开始

`rocq-pacta open` 启动本地服务器并打开浏览器，一切从这里开始。只输入 `rocq-pacta`，它会告诉你接下来输入什么。

在命令行上对示例项目做同样的事（只敲 `rocq-pacta` 会显示你那份示例在哪里；从源码运行时就是 `example/` 目录）。显示人要读的内容：

```bash
opam exec --switch=<switch> -- rocq-pacta show -C example
```

签核：

```bash
opam exec --switch=<switch> -- rocq-pacta sign -C example
```

跑 Final check：

```bash
opam exec --switch=<switch> -- rocq-pacta verify -C example --report trust-report.json
```

[使用指南](docs/guide.zh.md)逐步讲解这些，附示例输出。

## 能拦住什么

| 情形 | 结果 |
|---|---|
| 换证明脚本、加引理、改 `sort` 的函数体 | 通过，哈希不变；经闸门直接生效 |
| 弱化 spec（去掉一个合取项） | 签核失效；经闸门变成提案 |
| 源码文本不变，但用一条 `Notation` 把 `/\` 改成 `\/` | 签核失效，`diff` 显示内核看到的差别 |
| 证明里引入公理 | Final check 失败；经闸门变成提案，即使只改了 agent 自己的文件 |
| `Admitted`、把定理写成 `Axiom` | 失败：未证明 |
| `Unset Guard Checking` 后写不终止的函数 | 失败：内核检查被关闭 |

完整的表在[参考](docs/reference.zh.md#能拦住什么)里，每一行都有对应的测试。

## 文档

| 页面 | 内容 |
|---|---|
| [使用指南](docs/guide.zh.md) | 打开项目、出问题时、命令行、网页审阅台、证明台、用话写 |
| [Spec 证据](docs/evidence.zh.md) | 例子、探测、变异测试、按例检查 |
| [Agents](docs/agents.zh.md) | 工作区里的 Claude Code、拼出来的 agent、MCP 工具、事件日志 |
| [参考](docs/reference.zh.md) | 命令、`trust.json`、信任基、项目结构、能拦住什么 |
| [设计取舍](docs/design.zh.md) | 每个部分为什么这样做 |
| [内部实现与限制](docs/internals.zh.md) | 大项目、实现、已知限制、测试 |

## 许可证

MIT，见 [LICENSE](LICENSE)。
