# git-whatelse

**Find tests, docs and configs your diff might be missing.** Run locally before a commit, ask your coding agent, or get a checklist on each pull request.

[**Play five real commits →**](https://pengyuyan255.github.io/git-whatelse/) · [Install](#quick-start) · [Codex & Claude Code](#coding-agents) · [GitHub Actions](#pull-requests) · [Benchmarks](#backtest) · [简体中文](README.zh-CN.md)

[![Terminal output on Vite at 53271677. The checker suggests config.spec.ts because it changed in 19 of 43 edits to config.ts.](docs/vite.png)](https://pengyuyan255.github.io/git-whatelse/?lang=en)

Can it recover a file we know changed? In [Vite commit 35674719](https://github.com/vitejs/vite/commit/3567471998e3da315675086f44368e266c9c0e33), we showed it `utils.ts` and hid `__tests__/utils.spec.ts`. The test came first. The two paths had changed together in 10 of the previous 30 edits to `utils.ts`. [Check the evidence](https://github.com/vitejs/vite/commit/dbce0c6715f26ae602ebf983f87f153a3a8a6e60) or [see a miss](https://github.com/vitejs/vite/commit/2decae3422bfbb6357e3cc95ec8ee9c97f29e7f0) where another source file changed instead.

## Quick start

Python 3.9+ and Git 2.31+. The checker is [one Python file](whatelse.py) with no third-party runtime dependencies. It runs locally without an API key, model, server, or telemetry.

In an active virtual environment, install the [published wheel](https://github.com/pengyuyan255/git-whatelse/releases/tag/v0.1.0) and try a staged diff.

```sh
python -m pip install https://github.com/pengyuyan255/git-whatelse/releases/download/v0.1.0/git_whatelse-0.1.0-py3-none-any.whl
git whatelse --demo
git whatelse --staged
```

Or run the source without installing anything.

```sh
git clone https://github.com/pengyuyan255/git-whatelse.git
cd git-whatelse
python whatelse.py --demo
python whatelse.py -C /path/to/your/repo --backtest 200
```

Use `python3` if needed. The demo uses synthetic data. For a shorter history try `--backtest 20`. With the CLI installed and on PATH, use the following commands inside the project being reviewed.

```sh
git whatelse                            # tracked changes against HEAD
git whatelse --staged                   # index only, including hints for unstaged work
git whatelse --base origin/main         # committed branch diff from its merge base
git whatelse --files src/billing/tax.py # query a path without editing anything
git whatelse --staged --format markdown # review checklist
git whatelse --format json              # structured evidence for tools
```

Run the checker in the repository you want to review. Use repo-root-relative paths with forward slashes for `--files`. Untracked files are outside the default comparison. With `--base`, history stops at the merge base and local uncommitted edits are excluded.

## Coding agents

With the CLI on your agent's PATH, copy the [git-whatelse skill folder](skills/git-whatelse) into the repository you want to review. Choose the directory for your tool.

| Tool | File after copying | Try this request |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/git-whatelse/SKILL.md` | `$git-whatelse Check my staged diff for missed tests.` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/git-whatelse/SKILL.md` | `/git-whatelse Review this branch against origin/main.` |

The skill asks the agent to inspect each suggestion and report evidence before proposing edits. Review the output before sending it to any model. The CLI works offline, but an agent may send paths and commit IDs to its provider.

## Pull requests

Copy [examples/whatelse.yml](examples/whatelse.yml) to `.github/workflows/whatelse.yml` in your project. It requests read-only repository contents and writes a checklist to the [job summary](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands#adding-a-job-summary). Suggestions leave the check green. Setup errors fail the step.

The example pins the [action](action.yml) by commit. It uses a full checkout to compare the [PR merge result](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request) against its base. Set `top` to change the number of suggestions or `history` to change the lookback. Outside a PR, supply a `base` ref or commit.

## Backtest

We took 1,000 first-parent commits per repository at the revisions below, trained on the first 800 and replayed the last 200. For each commit touching 2–10 paths, we hid each modified file in turn. Added or deleted files can be clues but are never hidden. Predictions only use earlier commits. We learn the entire commit after all its cases are scored.

| Snapshot | Hidden files | Found in top 3 | Most frequent 3 | Got any suggestion |
| --- | ---: | ---: | ---: | ---: |
| [Flask](https://github.com/pallets/flask/commit/49943b5a94413a530761350f04e896f76e8d620e) | 426 | 206 (48.4%) | 101 (23.7%) | 385 |
| [ripgrep](https://github.com/BurntSushi/ripgrep/commit/496a9db8afade4e21334133af92fabff15f7cf4e) | 220 | 72 (32.7%) | 34 (15.5%) | 179 |
| [Vite](https://github.com/vitejs/vite/commit/532716776412666f8f05de6c87fd114fe9241bf0) | 398 | 161 (40.5%) | 56 (14.1%) | 323 |
| **Total** | **1,044** | **439 (42.0%)** | **191 (18.3%)** | **887** |

The baseline picks the three most frequently changed paths in the same earlier history, excluding visible and known deleted paths. Silence counts as a miss. Multiple trials from one commit are correlated. Lockfiles, release notes and generated files can be easy wins. This experiment measures hidden-path recovery. It cannot tell you how often a real PR has a bug, or how many suggestions will be useful.

To verify all three results and all 15 quiz answers, use full local clones with the pinned commits available. No checkout changes are needed.

```sh
python benchmark.py --flask ../flask --ripgrep ../ripgrep --vite ../vite
python whatelse.py -C ../my-project --backtest 200 --format json --examples
```

## How it chooses

1. Walk first-parent history, comparing merges to their first parent. Skip root commits, empty changes and changes touching more than 24 paths when counting pairs. Treat renames as delete plus add.
2. For each changed path A, consider unchanged paths B seen with it at least three times and in at least 30% of A's edits. For staged checks, a suggested path with unstaged changes gets a flag.
3. Rank by `joint / (edits_A + 2) × (1 − edits_B / analyzed_commits)`. Keep the strongest link to each candidate and return up to three. The displayed fraction is historical frequency. The ranking score is a heuristic.
4. Inspect a cited commit with `git show --stat <id>` and decide whether the companion belongs in this change. The checker never stages edits or blocks a commit. Successful checks exit 0, usage and Git errors exit 2.

Tune `--history`, `--min-count`, `--min-share` and `--top`. New repos, rewritten history, paths that moved recently, shallow clones and bulk migrations can make evidence sparse. Use a full local clone for offline checks. Git itself may fetch missing objects in a partial clone on older versions. Reports contain paths and commit IDs, so review them before sharing.

## Play

[Play in your browser](https://pengyuyan255.github.io/git-whatelse/) or [download the offline edition](https://github.com/pengyuyan255/git-whatelse/releases/download/v0.1.0/index.html). Three sets of five real commits, in English and Chinese. You pick from three options while the tool gets a single guess from repository history. The handpicked game is separate from the full benchmark.

## Contributing

[Share a hit or miss](https://github.com/pengyuyan255/git-whatelse/issues/1). What did you stage, what did the tool suggest, and was it useful? Please use generic file names and leave private code, paths and commit IDs out of public issues.

Run the tests with `python -m unittest discover -s tests -v`.

[MIT](LICENSE)
