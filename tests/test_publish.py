"""Exercise real Git trees and commits in an isolated local repo. No network."""
import json
import os
from pathlib import Path
import shutil
import contextlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import common
import publish


class Publication(unittest.TestCase):
    def test_three_trees_and_noop(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GITHUB_REPOSITORY": "OWNER/REPO", "GITHUB_SHA": "a"*40
        }):
            root = Path(tmp)
            common.git("init", "-q", cwd=root)
            for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
                shutil.copyfile(ROOT/name, root/name)
            heads = {}
            calls = []

            def local(*args):
                if args[0] == "push":
                    self.assertEqual(args[1:3], ("--atomic", "origin"))
                    calls.append(args[3:])
                    for ref in args[3:]:
                        sha, name = ref.split(":refs/heads/")
                        heads[name] = sha
                    return ""
                return common.git(*args, cwd=root)

            def remote(*args):
                if args[0] == "fetch":
                    return ""
                self.assertEqual(args[0], "ls-remote")
                return "\n".join(f"{v}\trefs/heads/{k}" for k, v in heads.items())

            def sync_stub(*args, **kwargs):
                result = root/"rules"
                for branch in common.BRANCHES:
                    folder = result/branch/"custom"
                    if heads:
                        self.assertEqual((folder/"payload").read_bytes(), branch.encode())
                    else:
                        folder.mkdir(parents=True)
                        (folder/"payload").write_bytes(branch.encode())
                (result/"manifest.json").write_text(json.dumps({"upstream": {"sha": "b"*40}}))
                (result/"unsupported.json").write_text("[]")

            # Run subprocess.check_output in the fixture repo, never in the user's repo.
            with contextlib.chdir(root), patch.object(publish, "ROOT", root), \
                 patch.object(publish, "git", side_effect=local), \
                 patch.object(publish, "retry", side_effect=remote), \
                 patch.object(publish, "synchronize", side_effect=sync_stub):
                publish.publish()
                self.assertEqual(set(heads), set(common.BRANCHES))
                for branch, sha in heads.items():
                    self.assertEqual(local("show", sha+":custom/payload"), branch)
                    self.assertNotIn("diagnostics", local("ls-tree", "--name-only", sha))
                shutil.rmtree(root/"rules")
                publish.publish()
                self.assertEqual(len(calls), 1)
