import argparse
import json
import os
from pathlib import Path
import tempfile
from common import ROOT, Codec, fetch, git, dump, check_tree
from pipeline import build
from semantic import require


def compare(old, new, limit, approval=""):
    if not old:
        return {"initial": True}
    a, b = old["categories"], new["categories"]
    removed = sorted(set(a) - set(b))
    lost = sorted(k for k in a if set(a[k]["outputs"]) - set(b.get(k, {}).get("outputs", {})))
    reasons = []
    if len(b) < len(a)*(1-limit):
        reasons.append("category count")
    for field in ("domains", "4", "6"):
        def metric(doc):
            x = doc["cn"][field]
            return x if field == "domains" else int(x["addresses"])
        if abs(metric(new)-metric(old)) > metric(old)*limit:
            reasons.append(field)
    if old["cn"]["watch"] != new["cn"]["watch"]:
        reasons.append("watch")
    changes = dict(removed=removed, lost=lost, anomalies=reasons)
    if lost or removed or reasons:
        require(approval and approval == new["upstream"]["sha"], f"review required {changes}")
    return changes


def summary(message):
    print(message, flush=True)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as file:
            file.write(message + "\n\n")


def load(path):
    return json.loads(path.read_bytes())


def main(validate=False):
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, required=validate)
    parser.add_argument("--output-dir", type=Path, default=Path("rules"))
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--approve-sha", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--full", action="store_true", help="disable reuse of previous outputs")
    args = parser.parse_args()
    settings = load(ROOT/"config/settings.json")
    require(0 <= settings["change_limit"] < 1, "invalid threshold")
    dest = args.output_dir.absolute()
    require(not dest.is_symlink() and not dest.is_junction(), "unsafe output")
    if not validate and not args.dry_run:
        dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=None if validate or args.dry_run
                                     else dest.parent) as folder:
        tmp = Path(folder)
        src = args.source_dir or tmp/"source"
        if not args.source_dir:
            sha = fetch(src)
        else:
            sha = git("rev-parse", "HEAD", cwd=src) if (src/".git").exists() else "local"
            if sha != "local":
                check_tree(src, sha)
                require(not git("status", "--porcelain", "--untracked-files=all", "--",
                                "geo", "geo-lite", "asn", cwd=src), "dirty snapshot")
        summary(f"Upstream {sha}")
        stage = dest if validate else tmp/"result"
        baseline = args.baseline or dest/"manifest.json"
        old = None
        if not validate and (args.baseline or baseline.exists()):
            old = load(baseline)
        previous = None
        if old and not args.full and (dest/"unsupported.json").is_file():
            previous = dest
        stats = {}
        with Codec() as codec:
            report = build(src, stage, ROOT/"custom", settings, sha, codec, check=validate,
                           previous=previous, old=old, dry_run=args.dry_run, stats=stats,
                           skip_unchanged=not args.baseline and not validate)
        summary(f"Checked {len(report['categories'])} categories, "
                f"{report['unsupported']} unsupported. CN {report['cn']}")
        if validate:
            return
        summary(f"Incremental sync {stats}")
        if dest.exists():
            allowed = {"meta", "loon", "sing", "manifest.json", "unsupported.json"}
            require(dest.is_dir() and (not any(dest.iterdir()) or (
                    (dest/"manifest.json").is_file() and {p.name for p in dest.iterdir()} <= allowed)),
                    "refusing unrelated output directory")
        changes = compare(old, report, settings["change_limit"], args.approve_sha)
        summary(str(changes))
        if os.getenv("GITHUB_STEP_SUMMARY"):
            Path("diagnostics").mkdir(exist_ok=True)
            Path("diagnostics/changes.json").write_bytes(dump(changes))
        if not args.dry_run and not stats.get("unchanged"):
            if dest.exists():
                dest.rename(tmp/"previous")
            try:
                stage.rename(dest)
            except BaseException:
                if (tmp/"previous").exists():
                    (tmp/"previous").rename(dest)
                raise


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        summary(f"Failure {exc}")
        raise
