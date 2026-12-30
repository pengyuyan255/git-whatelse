# git-whatelse

**提交前，看看还有哪个文件可能漏改了。**

[**在线猜五题 →**](https://pengyuyan255.github.io/git-whatelse/?lang=zh) · [安装](#快速开始) · [Codex 和 Claude Code](#编程助手) · [PR 自动检查](#pr-自动检查) · [复现回测](#回测) · [English](README.md)

[![Vite 实测。config.ts 的 43 次历史改动中，有 19 次也修改了 config.spec.ts。](docs/vite.png)](https://pengyuyan255.github.io/git-whatelse/?lang=zh)

换个例子。在 [Vite 的这次提交](https://github.com/vitejs/vite/commit/3567471998e3da315675086f44368e266c9c0e33)里，我们只展示 `utils.ts`，藏起 `__tests__/utils.spec.ts`。工具把这个测试文件排在第一位，因为之前 30 次修改中有 10 次两个文件[一起变动](https://github.com/vitejs/vite/commit/dbce0c6715f26ae602ebf983f87f153a3a8a6e60)。它也会猜错。比如[另一次改动](https://github.com/vitejs/vite/commit/2decae3422bfbb6357e3cc95ec8ee9c97f29e7f0)里，工具首推测试，实际一起改的是另一个源文件。

## 快速开始

需要 Python 3.9+ 和 Git 2.31+。[核心程序](whatelse.py)只有一个文件，运行时只依赖 Python 标准库和 Git，无需模型、API 密钥或后台服务。

在已激活的虚拟环境中安装[正式版](https://github.com/pengyuyan255/git-whatelse/releases/tag/v0.1.0)，然后在自己的仓库里检查暂存区。

```sh
python -m pip install https://github.com/pengyuyan255/git-whatelse/releases/download/v0.1.0/git_whatelse-0.1.0-py3-none-any.whl
git whatelse --demo
git whatelse --staged
```

也可以直接运行源码，跳过安装。

```sh
git clone https://github.com/pengyuyan255/git-whatelse.git
cd git-whatelse
python whatelse.py --demo
python whatelse.py -C /你的仓库路径 --backtest 200
```

演示命令使用虚构数据。历史少于 201 次提交时，可以改成 `--backtest 20`。系统上只有 `python3` 时，用它替换 `python`。打开仓库中的 `docs/index.html` 就能体验三组共 15 道中英双语盲测题，每题都能核对原始提交。

安装后，确认脚本可以通过 PATH 找到，再到想检查的仓库执行以下命令。

```sh
git whatelse                           # 对比 HEAD，合并查看暂存和未暂存的改动
git whatelse --staged                  # 只查暂存区，提示已改但尚未暂存的关联文件
git whatelse --base origin/main        # 检查分叉点到 HEAD 的已提交改动
git whatelse --files src/billing/tax.py
git whatelse --staged --format markdown
git whatelse --format json
```

默认忽略未跟踪文件。`--files` 接受相对仓库根目录的路径，请用正斜杠。`--base` 只用分叉点及之前的历史，不会把待检查的提交加入训练。程序不改文件、不暂存、不阻止提交。正常检查退出码为 0，参数或 Git 出错时为 2。

## 编程助手

确认助手运行的环境可以执行 `git whatelse --version`。把[技能目录](skills/git-whatelse)复制到待审查的项目中，按所用工具选择位置。

| 工具 | 复制后的文件位置 | 示例请求 |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/git-whatelse/SKILL.md` | `$git-whatelse 检查暂存区有没有漏改的测试。` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/git-whatelse/SKILL.md` | `/git-whatelse 对比 origin/main，检查这个分支。` |

技能会引导助手核实每条关联，区分已经动过但未暂存的文件，给出修改理由和历史证据。命令行程序在本地运行，编程助手可能将文件路径和提交号传给模型服务商，涉及私有仓库时请先核对数据范围。

## PR 自动检查

把 [examples/whatelse.yml](examples/whatelse.yml) 复制到目标仓库的 `.github/workflows/whatelse.yml`。示例使用只读仓库权限，在 [GitHub Actions 任务摘要](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands#adding-a-job-summary) 中生成清单。发现候选文件不会让检查失败，配置错误会报错。

示例固定了 [Action](action.yml) 的提交版本，使用完整历史，对比 [PR 试合并结果](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request) 和目标分支。可用 `top` 设置推荐文件数量，用 `history` 设置历史窗口。在 PR 之外运行时，需要给出 `base` 分支或提交号。

## 回测

每个仓库固定一个提交版本，沿第一父提交链获取 1,000 条记录。前 800 条用于初始化，后 200 条依次预测。对于改动 2 到 10 个路径的提交，轮流隐藏每个被修改的已有文件，其余路径作为线索。新增或删除的文件只作线索。同一提交的所有预测完成后，才把它计入历史。

| 固定版本 | 隐藏次数 | 前三名命中 | 只猜最常改的三个文件 | 至少给出一条建议 |
| --- | ---: | ---: | ---: | ---: |
| [Flask](https://github.com/pallets/flask/commit/49943b5a94413a530761350f04e896f76e8d620e) | 426 | 206（48.4%） | 101（23.7%） | 385 |
| [ripgrep](https://github.com/BurntSushi/ripgrep/commit/496a9db8afade4e21334133af92fabff15f7cf4e) | 220 | 72（32.7%） | 34（15.5%） | 179 |
| [Vite](https://github.com/vitejs/vite/commit/532716776412666f8f05de6c87fd114fe9241bf0) | 398 | 161（40.5%） | 56（14.1%） | 323 |
| **总计** | **1,044** | **439（42.0%）** | **191（18.3%）** | **887** |

基线与工具使用同一段历史，排除已展示和已知删除的路径。没有建议也计作未命中。同一提交内的多次测试有关联，锁文件、变更日志和自动生成文件也会影响结果。这个数字只能衡量隐藏文件找回率，无法推断真实缺陷检出率。

要核对表格和 15 道盲测题，请准备包含固定提交的本地完整仓库。可只传入其中一个路径。脚本不会更改检出的分支。

```sh
python benchmark.py --flask ../flask --ripgrep ../ripgrep --vite ../vite
python whatelse.py -C ../my-project --backtest 200 --format json --examples
```

## 工具怎么判断

默认查看最近 1,000 条第一父提交历史，合并提交对比第一父提交。忽略根提交、空提交和涉及超过 24 个路径的大改动。重命名按删除和新增处理。

已改文件 A 和候选文件 B 一起修改至少 3 次，且这些次数占 A 改动次数至少 30%，才会进入候选。排序分数为 `共同改动次数 / (A 的改动次数 + 2) × (1 − B 的改动次数 / 有效提交数)`。同一个候选只保留最强的一条关联，默认展示前三名。可用 `--history`、`--min-count`、`--min-share`、`--top` 调节。

新项目、频繁改名和浅克隆会让历史信号变弱。离线使用建议采用完整克隆，旧版 Git 操作部分克隆时可能自行请求缺失的对象。报告中含有文件名和提交号，分享到公开渠道前请检查内容。

## 参与开发

欢迎[分享一次命中或误报](https://github.com/pengyuyan255/git-whatelse/issues/1)。你暂存了什么改动？工具建议检查什么？这条建议有用吗？请用泛称代替真实文件名，省略私有路径、源码和提交号。

在项目目录运行 `python -m unittest discover -s tests -v` 即可执行测试。

[MIT 许可证](LICENSE)
