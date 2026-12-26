"""Reproduce published results using local clones. No checkout or fetch."""
import argparse
import json
from pathlib import Path
import re

import whatelse as w

# owner/repo, last commit, eligible commits, cases, answered, hits, baseline
SAMPLES = [
    ("pallets/flask", "49943b5a94413a530761350f04e896f76e8d620e", 111, 426, 385, 206, 101),
    ("BurntSushi/ripgrep", "496a9db8afade4e21334133af92fabff15f7cf4e", 76, 220, 179, 72, 34),
    ("vitejs/vite", "532716776412666f8f05de6c87fd114fe9241bf0", 124, 398, 323, 161, 56),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name, *_ in SAMPLES:
        parser.add_argument("--" + name.split("/")[1], help="path to a local clone")
    paths = vars(parser.parse_args())
    if not any(paths.values()):
        parser.error("provide one or more of --flask, --ripgrep, --vite")
    page = (Path(__file__).parent / "docs" / "index.html").read_text("utf-8")
    quiz = json.loads(re.search(r'<script id="cases" type="application/json">(.*?)</script>',
                                page, flags=re.S).group(1))
    for repo, tip, *expected in SAMPLES:
        directory = paths[repo.split("/")[1]]
        if not directory:
            continue
        rows = w.history(directory, tip, 1000)
        if len(rows) != 1000:
            raise SystemExit(f"Insufficient history for {repo}. Use a full clone.")
        opts = w.options(["--backtest", "200", "--format", "json", "--examples"])
        report = w.backtest(rows, opts)
        print(repo, tip, w.render(report, "text"), sep="\n")
        actual = [report[k] for k in ("commits", "cases", "answered", "hits", "baseline_hits")]
        if actual != expected:
            raise SystemExit(f"Changed results: expected {expected}, got {actual}")
        cases = {(r["commit"], r["visible"][0]): r for r in report["examples"]
                 if len(r["visible"]) == 1}
        checked = 0
        for project, oid, src, hidden, a, b, prediction, both, total in quiz:
            if project != repo:
                continue
            case = cases[oid, src]
            top = (case["suggestions"] or [{}])[0]
            result = (case["hidden"], top.get("path"), top.get("together"), top.get("source_changes"))
            if result != (hidden, prediction, both, total) or len({src, hidden, a, b}) != 4:
                raise SystemExit("Quiz data mismatch: " + oid)
            checked += 1
        if checked != 5:
            raise SystemExit("Expected five examples from " + repo)
        print(f"{checked} interactive examples verified.\n")


if __name__ == "__main__":
    main()
