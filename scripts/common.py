import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

from semantic import require

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "https://github.com/MetaCubeX/meta-rules-dat"
SITE, IP = "geo/geosite/cn", "geo/geoip/cn"
BRANCHES = ("meta", "sing", "loon")
CODEC = ROOT / ".cache" / ("codec.exe" if os.name == "nt" else "codec")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", *args], cwd=cwd, timeout=900, text=True).strip()


def retry(*args, **kwargs):
    for delay in (2, 5, None):
        try:
            return git(*args, **kwargs)
        except subprocess.SubprocessError:
            if delay is None:
                raise
            time.sleep(delay)


def fetch(folder):
    sha, ref = retry("ls-remote", "--exit-code", UPSTREAM, "refs/heads/meta").split()
    require(ref == "refs/heads/meta" and re.fullmatch("[a-f0-9]{40}", sha), "bad ref")
    git("init", "-q", str(folder))
    retry("fetch", "--depth=1", "--no-tags", UPSTREAM, sha, cwd=folder)
    check_tree(folder, sha)
    git("-c", "core.autocrlf=false", "checkout", "-q", "--detach", sha, cwd=folder)
    require(git("rev-parse", "HEAD", cwd=folder) == sha, "wrong snapshot")
    return sha


def check_tree(folder, sha):
    # Windows can check a symlink out as a regular text file.
    for line in git("ls-tree", "-r", sha, "--", "geo", "geo-lite", "asn", cwd=folder).splitlines():
        require(line.startswith(("100644 blob ", "100755 blob ")), f"non-file in snapshot {line}")


def safe(name):
    require(all(re.fullmatch(r"[A-Za-z0-9_@!+.-]+", p) and not p.endswith(".")
                and p.lower() != ".git" for p in name.split("/")), f"unsafe path {name}")
    return name


def inventory(src, custom, blacklist):
    groups, seen = {}, set()
    require(not src.is_symlink() and not src.is_junction(), "linked source")
    blocked = [safe(x.rstrip("/")) for x in blacklist]
    for root, base in [(src / x, src) for x in ("geo", "geo-lite", "asn")] + [(custom, custom.parent)]:
        require(not root.is_symlink() and not root.is_junction(), str(root))
        if not root.exists():
            continue
        require(root.is_dir(), str(root))
        for parent, dirs, files in root.walk(on_error=raise_error):
            for item in dirs + files:
                p = parent / item
                require(not p.is_symlink() and not p.is_junction(), f"link {p}")
            for item in files:
                p = parent / item
                name = safe(p.relative_to(base).as_posix())
                require(p.is_file() and name.lower() not in seen, name)
                seen.add(name.lower())
                if root == custom:
                    require(name.startswith("custom/") and name.endswith(".list"), name)
                elif any(name == x or name.startswith(x + "/") for x in blocked):
                    continue
                if p.suffix in (".sha256", ".sha256sum"):
                    target = p.with_suffix("")
                    fields = p.read_text("utf8").split()
                    require(len(fields) in (1, 2) and not target.is_symlink() and target.is_file() and
                            (len(fields) == 1 or fields[1].lstrip("*") == target.name)
                            and fields[0].lower() == digest(target.read_bytes()), name)
                    key = target.with_suffix("")
                else:
                    key = p.with_suffix("")
                groups.setdefault(key.relative_to(base).as_posix(), {})[name] = p
    require(SITE in groups and IP in groups, "missing full CN")
    return groups


def raise_error(exc):
    raise exc


class Codec:
    def __enter__(self):
        self.proc = subprocess.Popen([CODEC], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        return self

    def __call__(self, mode, path="", **extra):
        self.proc.stdin.write(dump(dict(Mode=mode, Path=str(path), **extra)))
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        require(line, f"codec failed on {mode} {path}")
        return json.loads(line)

    def __exit__(self, *args):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.proc.wait(timeout=15)
