"""Called only by the trusted default-branch update job."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from common import BRANCHES, ROOT, git, retry
from semantic import require


def synchronize(args):
    subprocess.run(args, check=True)


def restore(heads, result):
    """Materialize a consistent previous snapshot without switching master."""
    for name in ("manifest.json", "unsupported.json"):
        blobs = {git("rev-parse", h+":rules/"+name) for h in heads.values()}
        require(len(blobs) == 1, f"inconsistent branch {name}")
    require(not result.exists(), "publication needs a fresh checkout")
    result.mkdir()
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        for branch, head in heads.items():
            folder = Path(tmp)/branch
            folder.mkdir()
            os.environ["GIT_INDEX_FILE"] = str(Path(tmp)/(branch+".index"))
            try:
                git("read-tree", head)
                git("--work-tree="+str(folder), "-c", "core.autocrlf=false", "checkout-index", "--all")
            finally:
                os.environ.pop("GIT_INDEX_FILE")
            if branch == "meta":
                for name in ("manifest.json", "unsupported.json"):
                    (folder/"rules"/name).rename(result/name)
            for name in ("geo", "geo-lite", "asn", "custom"):
                if (folder/name).exists():
                    (result/branch).mkdir(exist_ok=True)
                    (folder/name).rename(result/branch/name)


def publish():
    heads = {}
    for line in retry("ls-remote", "--heads", "origin", *("refs/heads/"+b for b in BRANCHES)).splitlines():
        oid, ref = line.split()
        heads[ref.split("/")[-1]] = oid
    require(not heads or set(heads) == set(BRANCHES), "incomplete remote snapshot")
    args = [sys.executable, "scripts/sync.py"]
    diag = ROOT/"diagnostics"
    diag.mkdir(exist_ok=True)
    result = ROOT/"rules"
    if heads:
        retry("fetch", "--no-tags", "--depth=1", "origin", *heads.values())
        restore(heads, result)
    if os.getenv("FULL_REBUILD") == "true":
        args.append("--full")
    if os.getenv("APPROVE_SHA"):
        args.extend(["--approve-sha", os.environ["APPROVE_SHA"]])
    synchronize(args)
    manifest = json.loads((result/"manifest.json").read_bytes())
    sha = manifest["upstream"]["sha"]
    refs = []
    with tempfile.TemporaryDirectory() as tmp:
        for branch in BRANCHES:
            folder = result/branch
            report = folder/"rules"
            report.mkdir()
            for name in ("manifest.json", "unsupported.json"):
                shutil.copyfile(result/name, report/name)
            for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
                shutil.copyfile(ROOT/name, folder/name)
            (report/"SOURCE").write_text(
                f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/tree/{os.environ['GITHUB_SHA']}\n",
                encoding="utf8")
            os.environ["GIT_INDEX_FILE"] = str(Path(tmp)/branch)
            git("--work-tree="+str(folder), "-c", "core.autocrlf=false", "add", "-f", "--", ".")
            tree = git("write-tree")
            parent = heads.get(branch)
            if parent and tree == git("rev-parse", parent+"^{tree}"):
                commit = parent
            else:
                parents = ["-p", parent] if parent else []
                commit = git("commit-tree", tree, *parents, "-m", f"Sync {sha}")
            refs.append(f"{commit}:refs/heads/{branch}")
        os.environ.pop("GIT_INDEX_FILE")
    if all(ref.startswith(heads.get(branch, "-")+":") for branch, ref in zip(BRANCHES, refs)):
        print("No branch changed, skipping push.")
        return
    git("push", "--atomic", "origin", *refs)


if __name__ == "__main__":
    publish()
