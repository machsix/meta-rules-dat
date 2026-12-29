import os
import stat
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
import json
import shutil
from common import SITE, IP, UPSTREAM, Codec, digest, dump, inventory
from convert import Unsupported, convert, entries, loon, sing
from semantic import require, source, parse_loon, parse_sing


def behavior(key, text):
    if key.startswith("custom/"):
        first = next((x for _, x in entries(text)), "")
        return "classical" if "," in first else "ipcidr" if "/" in first else "domain"
    if "/classical/" in key:
        return "classical"
    if "/geosite/" in key:
        return "domain"
    if "/geoip/" in key or key.startswith("asn/"):
        return "ipcidr"
    return "unknown"


def probes(text, scope, codec, watch):
    names = sorted(scope.exact | scope.children)
    queries = set(watch)
    for x in names[::max(1, len(names)//24)] + sorted(scope.exact - scope.children)[:8]:
        queries.update([x, "a."+x, "a.b."+x, "not"+x, x+".evil.test"])
    expected = {x: scope.matches(x) for x in sorted(queries)}
    native = codec("match", Domains=[x.lower() for _, x in entries(text)], Queries=sorted(queries))
    require(native == expected, "Mihomo differential mismatch")
    return {x: native[x] for x in watch}


def worker(groups, out, config, check):
    with Codec() as codec:
        return batch(groups, out, config, codec, check)


def batch(groups, out, config, codec, check):
    categories, issues, cn, written = {}, [], {}, set()

    def emit(name, data=None):
        path = out / name
        require(name.lower() not in written, f"collision {name}")
        written.add(name.lower())
        if not check and data is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        actual = path.read_bytes()
        require(actual and (data is None or actual == data), f"content mismatch {name}")
        return digest(actual)

    def process(key):
        files = groups[key]
        hashes = {name: digest(p.read_bytes()) for name, p in files.items()}
        outputs = {}
        record = categories[key] = dict(sources=hashes, outputs=outputs, status="unsupported",
                                        minimum_loon_build=None, input_count=0, output_count=0)
        name = key + ".list"
        binary = files.get(key + ".mrs")
        raw = files[name].read_bytes() if name in files else None
        if raw:
            outputs["meta/"+name] = emit("meta/"+name, raw)
            require(outputs["meta/"+name] == hashes[name], name)
        text = raw.decode("utf8") if raw is not None else ""
        kind = record["behavior"] = behavior(key, text)
        if raw == b"" or (binary and binary.stat().st_size == 0):
            raise Unsupported(0, "", "empty upstream provider")
        if binary and kind not in ("domain", "ipcidr"):
            raise Unsupported(0, "", "unknown MRS behavior")
        decoded = codec(kind, binary) if binary else None
        if raw is None:
            if not decoded:
                raise Unsupported(0, "", "no supported provider file")
            text = decoded
        record["input_count"] = sum(1 for _ in entries(text))
        rules, count = convert(text, kind)
        model = source(text, kind)
        expected = model.canonical()
        if binary:
            try:
                same = source(decoded, kind).canonical() == expected
            except ValueError:
                same = False
            if not same:
                raise Unsupported(0, key+".mrs", "MRS and text disagree")
            record["mrs_verified"] = True
        if raw is None:
            outputs["meta/"+name] = emit("meta/"+name, text.encode())
        record["minimum_loon_build"] = 1008 if any(k == "DOMAIN-WILDCARD" for k, _ in rules) else None
        pure_ip = all(k.startswith("IP-") for k, _ in rules)
        for flag in ([False, True] if pure_ip else [False]):
            target = "loon/" + key + ("-no-resolve" if flag else "") + ".list"
            data = loon(rules, flag).encode()
            require(parse_loon(data, flag).canonical() == expected, target)
            outputs[target] = emit(target, data)
        doc = sing(rules)
        require(parse_sing(doc).canonical() == expected, key+" JSON")
        js, srs = "sing/"+key+".json", "sing/"+key+".srs"
        outputs[js] = emit(js, dump(doc))
        recovered = codec("read", out/srs) if check else codec("compile", out/js)
        require(parse_sing(recovered).canonical() == expected, key+" SRS")
        outputs[srs] = emit(srs)
        record.update(status="verified", input_count=count, output_count=len(rules))
        if key == SITE:
            require(expected[0] or expected[1], "empty CN domains")
            cn["domains"] = len(expected[0] | expected[1])
            cn["watch"] = probes(text, model, codec, config["watch"])
        if key == IP:
            for version, spans in zip((4, 6), expected[3:]):
                require(spans, f"CN missing IPv{version}")
                cn[str(version)] = dict(input=len(model.nets[version]),
                                        output=len(set(model.nets[version])),
                                        addresses=str(sum(b-a+1 for a, b in spans)))

    for key in groups:
        try:
            process(key)
        except Unsupported as exc:
            if key in (SITE, IP):
                raise ValueError(f"{key}:{exc.line} {exc.content} {exc}") from exc
            issues.append(dict(category=key, paths=sorted(groups[key]), line=exc.line,
                               content=exc.content, reason=str(exc), minimum_loon_build=None))
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from exc
        except Exception as exc:
            raise RuntimeError(f"{key}: {exc}") from exc
    return categories, issues, cn, written


# Bump pipeline for any change to conversion or validation semantics.
TOOLS = {"mihomo": "1.19.36", "sing-box": "1.14.12", "pipeline": 1}


def reusable(key, files, record, previous):
    if not record or record["sources"].keys() != files.keys():
        return False
    if any(digest(p.read_bytes()) != record["sources"][name] for name, p in files.items()):
        return False
    expected = {"meta/"+key+".list"}
    if record["status"] == "verified":
        expected.update(("loon/"+key+".list", "sing/"+key+".json", "sing/"+key+".srs"))
        optional = "loon/"+key+"-no-resolve.list"
        if record["behavior"] == "ipcidr" or optional in record["outputs"]:
            expected.add(optional)
    elif record["status"] == "unsupported":
        if not record["outputs"]:
            expected.clear()
    else:
        return False
    if record["outputs"].keys() != expected:
        return False
    for name, sha in record["outputs"].items():
        p = previous/name
        try:
            valid = stat.S_ISREG(p.lstat().st_mode) and digest(p.read_bytes()) == sha
        except FileNotFoundError:
            return False
        if not valid:
            return False
    return True


def reuse(groups, previous, old):
    kept, errors = {}, []
    if not old or old.get("schema_version") != 1 or old.get("tools") != TOOLS:
        return kept, errors
    unsupported = {row["category"]: row for row in
                   json.loads((previous/"unsupported.json").read_bytes())}

    def inspect(key):
        record = old["categories"].get(key)
        if not reusable(key, groups[key], record, previous):
            return None
        return record

    keys = list(groups)
    with ThreadPoolExecutor(max_workers=32 if os.name == "nt" else 8) as pool:
        for start in range(0, len(keys), 2048):
            chunk = keys[start:start+2048]
            for key, record in zip(chunk, pool.map(inspect, chunk)):
                if not record:
                    continue
                if record["status"] == "unsupported":
                    if key not in unsupported or key in (SITE, IP):
                        continue
                    errors.append(unsupported[key])
                kept[key] = record
            if start and start % 20480 == 0:
                print(f"Compared {start+len(chunk)}/{len(keys)} categories", flush=True)
    for key in kept:
        if key not in (SITE, IP):
            del groups[key]
    return kept, errors


def stage_cached(kept, previous, out):
    for record in kept.values():
        for name in record["outputs"]:
            target = out/name
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.hardlink_to(previous/name)
            except OSError:
                shutil.copyfile(previous/name, target)


def build(src, out, custom, config, sha, codec, check=False, *,
          previous=None, old=None, dry_run=False, stats=None, skip_unchanged=False):
    groups = inventory(src, custom, config["blacklist"])
    removed = len(old["categories"].keys() - groups.keys()) if old else 0
    names = {key.lower() for key in groups}
    require(len(names) == len(groups), "case collision")
    for key in names:
        if key+"-no-resolve" in names:
            require(behavior(key, "") == "domain" and not key.startswith("custom/"),
                    f"derived name collision {key}")
    kept, issues = reuse(groups, previous, old) if previous and not check else ({}, [])
    categories = kept.copy()
    written = {name.lower() for r in categories.values() for name in r["outputs"]}
    if stats is not None:
        stats.update(reused=len(categories), rebuilt=len(groups.keys() - categories.keys()),
                     removed=removed)
    cn = {}
    for key in (SITE, IP):
        # Always revalidate both complete CN sets, even when SRS compilation is skipped.
        cached = key in categories
        records, _, metrics, paths = batch({key: groups.pop(key)}, previous if cached else out,
                                            config, codec, check or cached)
        if cached:
            require(records[key] == categories[key], f"stale CN metadata {key}")
        categories.update(records)
        cn.update(metrics)
        written.update(paths)
    print("CN", cn, flush=True)
    workers = min(8, os.cpu_count() or 1)
    if len(groups) < 500:
        results = [batch(groups, out, config, codec, check)]
    else:
        keys = sorted(groups, key=lambda k: (k.startswith("asn/"), k))
        with ProcessPoolExecutor(workers) as pool:
            futures = []
            for i in range(0, len(keys), 4000):
                for j in range(workers):
                    chunk = {k: groups[k] for k in keys[i+j:i+4000:workers]}
                    if chunk:
                        futures.append(pool.submit(worker, chunk, out, config, check))
            results = []
            for i, f in enumerate(as_completed(futures)):
                try:
                    results.append(f.result())
                except Exception:
                    for task in futures:
                        task.cancel()
                    raise
                if i % 8 == 0:
                    print(f"Validated batches {i+1}/{len(futures)}", flush=True)
    for records, errors, _, paths in results:
        require(written.isdisjoint(paths), "output collision")
        categories.update(records)
        issues.extend(errors)
        written.update(paths)
    issues.sort(key=lambda row: row["category"])
    cn["equivalent"] = True
    report = dict(schema_version=1, upstream=dict(repository=UPSTREAM, branch="meta", sha=sha),
                  tools=TOOLS,
                  categories=categories, cn=cn, unsupported=len(issues))
    if skip_unchanged and stats is not None and len(kept) == len(categories) and report == old:
        stats["unchanged"] = True
        return report
    if not dry_run:
        stage_cached(kept, previous, out)
    if not check:
        out.mkdir(parents=True, exist_ok=True)
    for name, data in (("manifest.json", report), ("unsupported.json", issues)):
        path = out/name
        written.add(name)
        if check:
            require(path.read_bytes() == dump(data), name)
        else:
            path.write_bytes(dump(data))
    if check:
        for p in out.rglob("*"):
            require(not p.is_symlink() and (p.is_dir() or p.relative_to(out).as_posix().lower() in written), str(p))
    return report
