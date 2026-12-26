#!/usr/bin/env python3
"""git-whatelse: check a diff for files that usually change alongside it."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import islice
import json
import os
import re
import subprocess
import sys
from typing import Dict, List, Set, Tuple

__version__ = "0.1.0"
MAX_FILES = 24
MAX_CASE = 10


class UsageError(Exception):
    pass


def git(repo, *args):
    """Use plumbing-style output. Do not run a pager or an external diff."""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0")
    try:
        result = subprocess.run(
            ["git", "-C", repo, "--no-pager", "-c", "log.showSignature=false",
             "-c", "core.fsmonitor=false", *args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=False)
    except FileNotFoundError:
        raise UsageError("Git is required. Install Git and put it on PATH.") from None
    if result.returncode:
        raise UsageError(result.stderr.decode("utf-8", "replace").strip()
                         or "Git could not read the requested history.")
    return result.stdout


def revision(repo, ref):
    return git(repo, "rev-parse", "--verify", "--end-of-options",
               ref + "^{commit}").decode("ascii").strip()


def decode(raw):
    return raw.decode("utf-8", "surrogateescape")


def names(raw):
    return {decode(name) for name in raw.split(b"\0") if name}


@dataclass(frozen=True)
class Change:
    oid: str
    paths: Tuple[str, ...]
    modified: Tuple[str, ...] = ()
    deleted: Tuple[str, ...] = ()


def parse_log(raw):
    """With -z, an empty field marks each commit, even an empty commit.

    Status and path are separate fields. Only the first status may start
    with Git's LF separator. Pathnames themselves can contain newlines.
    """
    fields = iter(raw.split(b"\0")[:-1])
    pending = None
    paths, modified, deleted = [], [], []
    for field in fields:
        if not field:
            if pending:
                yield Change(pending, tuple(paths), tuple(modified), tuple(deleted))
            pending = next(fields).decode("ascii")
            paths, modified, deleted = [], [], []
        else:
            status = field.lstrip(b"\n")
            path = decode(next(fields))
            paths.append(path)
            if status == b"M":
                modified.append(path)
            elif status == b"D":
                deleted.append(path)
    if pending:
        yield Change(pending, tuple(paths), tuple(modified), tuple(deleted))


def history(repo, tip, count):
    raw = git(repo, "log", "--first-parent", "--diff-merges=first-parent",
              "--min-parents=1", "--no-renames", "--no-ext-diff", "--no-textconv",
              "--no-color", "--no-notes", "--format=%x00%H", "--name-status",
              "-z", "-n", str(count), tip, "--")
    return list(reversed(list(parse_log(raw))))


def context(args):
    repo = args.repo
    head = revision(repo, "HEAD")
    if args.base:
        ref = revision(repo, args.base)
        tip = git(repo, "merge-base", head, ref).decode("ascii").strip()
    else:
        tip = head
    diff = ["diff", "--name-only", "--no-ext-diff", "--no-textconv",
            "--no-renames", "-z"]
    if args.files:
        touched = set(args.files)
    elif args.base:
        touched = names(git(repo, *diff, tip, head, "--"))
    elif args.staged:
        touched = names(git(repo, *diff, "--cached", head, "--"))
    else:
        touched = names(git(repo, *diff, head, "--"))
    if args.base or args.files:
        live = names(git(repo, "ls-tree", "-r", "--name-only", "-z", head, "--"))
    else:
        live = names(git(repo, "ls-files", "--cached", "--full-name", "-z", "--", ":/"))
    unstaged = names(git(repo, *diff, "--")) if args.staged else set()
    return tip, touched, live, unstaged


class Index:
    """Store commit references per path instead of materializing every pair."""

    def __init__(self):
        self.rows: Dict[str, List[Change]] = defaultdict(list)
        self.counts: Counter = Counter()
        self.dead: Set[str] = set()
        self.used = 0
        self.skipped = 0

    def learn(self, commit):
        self.dead.difference_update(commit.paths)
        self.dead.update(commit.deleted)
        if not 1 <= len(commit.paths) <= MAX_FILES:
            self.skipped += 1
            return
        self.used += 1
        self.counts.update(commit.paths)
        for path in commit.paths:
            self.rows[path].append(commit)

    def predict(self, touched, args, live=None):
        best = {}
        for source in sorted(touched):
            rows = self.rows.get(source, ())
            if len(rows) < args.min_count:
                continue
            evidence = defaultdict(list)
            for change in rows:
                for target in change.paths:
                    if target in touched:
                        continue
                    if live is not None and target not in live:
                        continue
                    if live is None and target in self.dead:
                        continue
                    evidence[target].append(change.oid)
            for target, examples in evidence.items():
                n = len(examples)
                share = n / len(rows)
                if n < args.min_count or share < args.min_share:
                    continue
                # Penalize globally common files and shrink small samples.
                background = self.counts[target] / self.used
                score = (n / (len(rows) + 2)) * (1 - background)
                if target in best and best[target]["score"] >= score:
                    continue
                best[target] = dict(path=target, source=source, together=n,
                                    source_changes=len(rows), share=share,
                                    background=background, score=score,
                                    evidence=examples[-3:][::-1])
        ordered = sorted(best.values(), key=lambda r: (-r["score"], -r["together"], r["path"]))
        return ordered[:args.top]


def demo():
    api = "src/billing/tax.py"
    test = "tests/test_tax.py"
    docs = "docs/invoices.md"
    rows = [(api, test, docs)] * 3 + [(api, test)] * 4 + [(api,)]
    rows += [("web/cart.ts", "web/cart.test.ts")] * 10 + [("README.md",)] * 4
    return [Change("demo-%02d" % i, paths) for i, paths in enumerate(rows, 1)], {api}


def check(args):
    if args.demo:
        changes, touched = demo()
        tip, live, unstaged = "synthetic", None, set()
        mode = "demo"
    else:
        tip, touched, live, unstaged = context(args)
        changes = history(args.repo, tip, args.history) if touched else []
        mode = "base" if args.base else "staged" if args.staged else "files" if args.files else "worktree"
    index = Index()
    for change in changes:
        index.learn(change)
    suggestions = index.predict(touched, args, live)
    for item in suggestions:
        item["unstaged"] = item["path"] in unstaged
    return dict(mode=mode, tip=tip, used=index.used, skipped=index.skipped,
                changed=sorted(touched), suggestions=suggestions)


def backtest(changes, args):
    """Predict before learning. No access to the present-day file tree."""
    if len(changes) <= args.backtest:
        raise UsageError("Need more history than the test window. Try a smaller --backtest N.")
    train = changes[:-args.backtest]
    index = Index()
    for change in train:
        index.learn(change)
    cases = answered = hits = baseline_hits = commits = 0
    examples = []
    for change in changes[-args.backtest:]:
        if 2 <= len(change.paths) <= MAX_CASE and change.modified:
            commits += 1
            # Most common live paths, with stable first-seen tie breaking.
            popular = [p for p, _ in index.counts.most_common() if p not in index.dead]
            for hidden in change.modified:
                visible = set(change.paths) - {hidden}
                picks = index.predict(visible, args)
                baseline = list(islice((p for p in popular if p not in visible), args.top))
                rank = next((i for i, row in enumerate(picks, 1) if row["path"] == hidden), None)
                cases += 1
                answered += bool(picks)
                hits += rank is not None
                baseline_hits += hidden in baseline
                if args.examples:
                    examples.append(dict(commit=change.oid, visible=sorted(visible), hidden=hidden,
                                         rank=rank, suggestions=picks, baseline=baseline))
        index.learn(change)
    report = dict(mode="backtest", tip=changes[-1].oid, history=len(changes),
                  window=args.backtest, commits=commits, cases=cases, answered=answered,
                  hits=hits, baseline_hits=baseline_hits, top=args.top,
                  min_count=args.min_count, min_share=args.min_share)
    if args.examples:
        report["examples"] = examples
    return report


def printable(value):
    """Keep paths on one line, including in terminal and CI output."""
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in value)


def quote(value, markdown):
    value = printable(value)
    if not markdown:
        return value
    ticks = chr(96) * (1 + max((len(t) for t in re.findall(chr(96) + "+", value)), default=0))
    return ticks + " " + value + " " + ticks


def ratio(value, total):
    return f"{value}/{total} ({value / total:.1%})" if total else "n/a"


def render(report, fmt):
    if fmt == "json":
        return json.dumps(report, indent=2, ensure_ascii=True)
    md = fmt == "markdown"
    title = "### git-whatelse" if md else "git-whatelse"
    if report["mode"] == "backtest":
        r = report
        lines = [f"{title} · backtest · top {r['top']}",
                 f"{r['window']} commits held out · {r['commits']} eligible · {r['cases']} hidden files", "",
                 "- Recovered overall: " + ratio(r["hits"], r["cases"]),
                 "- Most-frequent baseline: " + ratio(r["baseline_hits"], r["cases"]),
                 "- Coverage: " + ratio(r["answered"], r["cases"]),
                 "- Recovered when answering: " + ratio(r["hits"], r["answered"])]
        if not r["cases"]:
            lines.append("No eligible changes. Try a larger test window.")
        return "\n".join(lines)
    if not report["changed"]:
        return title + " · No tracked changes in this comparison."
    if report["mode"] == "demo":
        title += " · demo (synthetic history)"
    lines = [f"{title} · {len(report['changed'])} changed · {report['used']} commits analyzed"]
    if report["skipped"]:
        lines.append(f"Skipped {report['skipped']} empty or broad commits.")
    for item in report["suggestions"]:
        target = quote(item["path"], md)
        source = quote(item["source"], md)
        examples = ", ".join(x[:10] for x in item["evidence"])
        flag = " (unstaged changes)" if item["unstaged"] else ""
        lines += ["", f"- [ ] Review {target}{flag}" if md else f"  Review {target}{flag}",
                  f"    Changed with {source} in {item['together']}/{item['source_changes']} commits "
                  f"({item['share']:.0%}).", f"    Evidence: {examples}"]
    if not report["suggestions"]:
        lines.append("No pairs met the thresholds. This does not prove the diff is complete.")
    return "\n".join(lines)


def positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def options(argv=None):
    parser = argparse.ArgumentParser(prog="git-whatelse", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-C", "--repo", default=".", help="Git repository (default: current directory)")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--staged", action="store_true", help="check only the index against HEAD")
    modes.add_argument("--files", nargs="+", metavar="PATH", help="query repo-relative paths at HEAD")
    modes.add_argument("--base", metavar="REF", help="check commits from merge-base(REF, HEAD) to HEAD")
    modes.add_argument("--demo", action="store_true", help="show an example without a repository")
    modes.add_argument("--backtest", type=positive, nargs="?", const=100, metavar="N",
                       help="replay the last N commits (default: 100)")
    parser.add_argument("--history", type=positive, default=1000, help="total history window (default: 1000)")
    parser.add_argument("--min-count", type=positive, default=3, help="minimum joint changes (default: 3)")
    parser.add_argument("--min-share", type=float, default=0.30, help="minimum joint fraction (default: 0.30)")
    parser.add_argument("--top", type=positive, default=3, help="suggestion cap (default: 3)")
    parser.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    parser.add_argument("--examples", action="store_true", help="include individual backtest cases in JSON")
    args = parser.parse_args(argv)
    if not 0 <= args.min_share <= 1:
        parser.error("--min-share must be between 0 and 1")
    if args.examples and not (args.backtest and args.format == "json"):
        parser.error("--examples requires --backtest and --format json")
    if args.backtest and args.backtest >= args.history:
        parser.error("--history must exceed --backtest")
    return args


def main(argv=None):
    args = options(argv)
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="backslashreplace")
        if args.backtest:
            report = backtest(history(args.repo, revision(args.repo, "HEAD"), args.history), args)
        else:
            report = check(args)
        print(render(report, args.format))
        return 0
    except (UsageError, OSError) as exc:
        print("git-whatelse: " + printable(str(exc)), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
