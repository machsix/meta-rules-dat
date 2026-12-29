import contextlib
import copy
import ipaddress
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import common
import sync
from convert import convert, loon, sing, Unsupported
from semantic import source, parse_loon, parse_sing, intervals
from pipeline import build


class Semantics(unittest.TestCase):
    def equivalent(self, text, kind):
        rules, _ = convert(text, kind)
        model = source(text, kind)
        result = parse_loon(loon(rules).encode())
        self.assertEqual(model.canonical(), result.canonical())
        self.assertEqual(model.canonical(), parse_sing(sing(rules)).canonical())
        return result

    def test_domains(self):
        model = self.equivalent("# c\r\nEXACT.net\r\nexact.net\n+.example.com\n"
                                ".child.org\n+.cn\nxn--fiqs8s\n", "domain")
        for name in ("exact.net", "example.com", "a.example.com", "a.b.example.com",
                     "a.child.org", "a.b.child.org", "cn", "abc.cn", "xn--fiqs8s"):
            self.assertTrue(model.matches(name), name)
        for name in ("x.exact.net", "notexample.com", "example.com.evil.test", "child.org"):
            self.assertFalse(model.matches(name), name)
        self.assertEqual(source("+.a\nb.a\n+.c.a", "domain").canonical(),
                         source("a\n.a", "domain").canonical())

    def test_classical(self):
        self.equivalent("DOMAIN,x\nDOMAIN-SUFFIX,t\nDOMAIN-KEYWORD,word\n"
                        "IP-CIDR,::/128", "classical")
        for row in ("DOMAIN-REGEX,x", "DOMAIN-WILDCARD,*.org", "DOMAIN,x,DIRECT",
                    "IP-CIDR6,1.2.3.4/32", "plain"):
            with self.assertRaises(Unsupported):
                convert(row, "classical")

    def test_invalid(self):
        for row in ("", "a.", "中文.com", "*.a", "*.*.a", "a.*.b", "a..b", "DOMAIN,a", "+."):
            with self.assertRaises(Unsupported):
                convert(row, "domain")
        for row in ("", "1.2.3.4", "1.2.3.4/24", "::1/64", "::/129", "1.1.1.1/33",
                    "1.2.3.4/32,DIRECT", "192.0.2.0/255.255.255.0"):
            with self.assertRaises(Unsupported):
                convert(row, "ipcidr")

    def test_ip(self):
        model = self.equivalent("0.0.0.0/32\n0.0.0.1/32\n0.0.0.0/31\n0.0.0.0/31\n"
                                "0.0.0.3/32\n::ffff:192.0.2.1/128\n", "ipcidr")
        self.assertEqual(intervals(model.nets[4]), [(0, 1), (3, 3)])
        self.assertEqual(len(model.nets[6]), 1)
        net = ipaddress.ip_network("2001:db8::/32")
        a, b = intervals([net])[0]
        for n, hit in [(a-1, False), (a, True), (b, True), (b+1, False)]:
            self.assertEqual(ipaddress.IPv6Address(n) in net, hit)

    def test_flags(self):
        for line, flag in [("IP-CIDR,::/0", False), ("IP-CIDR6,::/0,no-resolve", False),
                           ("IP-CIDR6,::/0", True), ("DOMAIN,x,DIRECT", False),
                           ("FINAL,PROXY", False), ("DOMAIN,x", True)]:
            with self.assertRaises(ValueError):
                parse_loon((line+"\n").encode(), flag)


def offline(mode, path=None, **kwargs):
    # Only the protocol is stubbed. Native integration is exercised separately.
    if mode == "match":
        model = source("\n".join(kwargs["Domains"]), "domain")
        return {x: model.matches(x) for x in kwargs["Queries"]}
    if mode == "compile":
        Path(path).with_suffix(".srs").write_bytes(path.read_bytes())
    if mode in ("compile", "read"):
        return json.loads(path.read_bytes())
    return path.read_text()


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base/"input"
        shutil.copytree(ROOT/"tests/fixtures", self.src)
        self.out = self.base/"output"
        self.config = {"blacklist": [], "watch": ["example.org"]}

    def run_build(self, codec=offline, check=False):
        return build(self.src, self.out, self.base/"custom", self.config, "a"*40, codec, check)

    def test_all(self):
        report = self.run_build()
        self.assertEqual(report["unsupported"], 1)
        self.assertFalse((self.out/"loon/geo/geosite/bad.list").exists())
        self.assertTrue((self.out/"meta/geo/geosite/bad.list").exists())
        self.assertEqual(report, self.run_build(check=True))
        before = {p: p.read_bytes() for p in self.out.rglob("*") if p.is_file()}
        self.run_build()
        self.assertTrue(all(p.read_bytes() == b for p, b in before.items()))
        (self.out/"loon/geo/geoip/cn-no-resolve.list").write_bytes(b"IP-CIDR6,::/0\n")
        with self.assertRaisesRegex(ValueError, "content mismatch"):
            self.run_build(check=True)

    @unittest.skipUnless(common.CODEC.exists(), "run prepare.py for native integration")
    def test_native(self):
        with common.Codec() as codec:
            self.run_build(codec)
            self.run_build(codec, True)

    def test_collision_and_filter(self):
        path = self.src/"geo/geoip/cn-no-resolve.list"
        path.write_text("::/0")
        with self.assertRaises(ValueError):
            self.run_build()
        self.config["blacklist"] = ["geo/geoip/cn-no-resolve.list", "geo/geosite/bad.list"]
        self.assertEqual(self.run_build()["unsupported"], 0)
        for value in ("../x", "/x", "x\\y", ".git/HEAD"):
            with self.assertRaises(ValueError):
                common.safe(value)

    def test_mrs_checksum(self):
        path = self.src/"geo/geosite/cn.mrs"
        path.write_text("wrong")
        with self.assertRaises(ValueError):
            self.run_build()
        path.with_suffix(".list.sha256").write_text("a"*64)
        with self.assertRaises(ValueError):
            self.run_build()

    def test_empty_pair_and_custom(self):
        empty = self.src/"geo/geosite/empty"
        for ext in (".list", ".mrs"):
            empty.with_suffix(ext).write_bytes(b"")
        custom = self.base/"custom"
        custom.mkdir()
        (custom/"shop@!cn.list").write_bytes(b"DOMAIN,Shop.invalid\r\n")
        report = self.run_build()
        self.assertEqual(report["unsupported"], 2)
        self.assertEqual(report["categories"]["geo/geosite/empty"]["outputs"], {})
        self.assertEqual((self.out/"meta/custom/shop@!cn.list").read_bytes(),
                         (custom/"shop@!cn.list").read_bytes())
        self.assertEqual((self.out/"loon/custom/shop@!cn.list").read_bytes(),
                         b"DOMAIN,shop.invalid\n")
        self.assertTrue((self.out/"sing/custom/shop@!cn.srs").is_file())
        (self.src/"geo/geosite/cn.mrs").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "empty upstream"):
            self.run_build()

    def test_mrs_only(self):
        path = self.src/"geo/geosite/cn.list"
        path.rename(path.with_suffix(".mrs"))
        report = self.run_build()
        self.assertTrue(report["categories"]["geo/geosite/cn"]["mrs_verified"])
        self.assertTrue((self.out/"meta/geo/geosite/cn.list").exists())

    def test_dry_run(self):
        with patch.object(sys, "argv", ["sync", "--dry-run", "--output-dir", str(self.out),
                                         "--source-dir", str(self.src)]), \
             patch.object(sync, "Codec", return_value=contextlib.nullcontext(offline)):
            sync.main()
        self.assertFalse(self.out.exists())

    def test_guards(self):
        report = self.run_build()
        changed = copy.deepcopy(report)
        changed["cn"]["6"]["addresses"] = "1"
        del changed["categories"]["geo/geosite/bad"]
        for sha in ("", "b"*40):
            with self.assertRaises(ValueError):
                sync.compare(report, changed, .1, sha)
        self.assertTrue(sync.compare(report, changed, .1, "a"*40)["removed"])

    def test_incremental(self):
        custom = self.base/"custom"
        custom.mkdir()
        local = custom/"local.list"
        local.write_text("old.test")
        upstream = self.src/"geo/geosite/extra.list"
        upstream.write_text("extra.test")
        report = self.run_build()

        def update(expected, *, old=None):
            compiled = []
            def codec(mode, path=None, **kwargs):
                if mode == "compile":
                    compiled.append(path.stem)
                return offline(mode, path, **kwargs)
            out = self.base/("stage"+str(len(list(self.base.iterdir()))))
            stats = {}
            result = build(self.src, out, custom, self.config, "b"*40, codec,
                           previous=self.out, old=old or report, stats=stats)
            self.assertCountEqual(compiled, expected)
            self.assertEqual(result, build(self.src, out, custom, self.config, "b"*40,
                                           offline, check=True))
            return out, stats

        _, stats = update([])
        self.assertEqual(stats, dict(reused=5, rebuilt=0, removed=0))
        local.write_text("changed.test")
        stage, _ = update(["local"])
        self.assertEqual((stage/"meta/custom/local.list").read_text(), "changed.test")
        self.assertEqual((self.out/"meta/custom/local.list").read_text(), "old.test")
        local.write_text("old.test")
        upstream.write_text("new.test")
        update(["extra"])
        upstream.write_text("extra.test")
        upstream.with_suffix(".mrs").write_text("extra.test")
        update(["extra"])
        upstream.with_suffix(".mrs").unlink()
        (self.out/"sing/geo/geosite/extra.srs").write_bytes(b"corrupt")
        update(["extra"])
        upstream.unlink()
        stage, stats = update([])
        self.assertEqual(stats["removed"], 1)
        self.assertFalse((stage/"sing/geo/geosite/extra.srs").exists())
        different = copy.deepcopy(report)
        different["tools"]["pipeline"] = 0
        update(["cn", "cn", "local"], old=different)

    def test_failure_keeps_output(self):
        self.run_build()
        previous = (self.out/"manifest.json").read_bytes()
        with patch.object(sys, "argv", ["sync", "--output-dir", str(self.out)]), \
             patch.object(common, "git", side_effect=subprocess.CalledProcessError(1, "git")), \
             patch.object(common.time, "sleep"):
            with self.assertRaises(subprocess.CalledProcessError):
                sync.main()
        for invalid in ("", "192.0.2.0/24", "192.0.2.1/24"):
            (self.src/"geo/geoip/cn.list").write_text(invalid)
            with patch.object(sys, "argv", ["sync", "--output-dir", str(self.out),
                                             "--source-dir", str(self.src)]), \
                 patch.object(sync, "Codec", return_value=contextlib.nullcontext(offline)):
                with self.assertRaises(ValueError):
                    sync.main()
            self.assertEqual(previous, (self.out/"manifest.json").read_bytes())
