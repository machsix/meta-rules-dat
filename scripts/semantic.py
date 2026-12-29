"""Independent interpreters for simple providers, Loon and recovered SRS."""
import ipaddress
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def intervals(nets):
    result = []
    for start, end in sorted((int(n.network_address), int(n.broadcast_address)) for n in nets):
        if result and start <= result[-1][1] + 1:
            result[-1] = result[-1][0], max(result[-1][1], end)
        else:
            result.append((start, end))
    return result


def ancestors(name):
    while "." in name:
        name = name.split(".", 1)[1]
        yield name


class Scope:
    def __init__(self):
        self.exact, self.children, self.words = set(), set(), set()
        self.nets = {4: [], 6: []}

    def add(self, kind, value):
        value = value.lower()
        if kind == "ip":
            require(re.fullmatch(r"[\da-f:.]+/\d+", value), "invalid prefix")
            net = ipaddress.ip_network(value, strict=True)
            self.nets[net.version].append(net)
            return net.version
        if kind == "keyword":
            require(re.fullmatch(r"[a-z0-9._-]+", value), "bad keyword")
            self.words.add(value)
            return
        require(kind in ("exact", "suffix", "children") and len(value) <= 253 and
                all(re.fullmatch("[a-z0-9_-]{1,63}", x) for x in value.split(".")),
                f"invalid domain {value}")
        if kind != "children":
            self.exact.add(value)
        if kind != "exact":
            self.children.add(value)

    def canonical(self):
        def minimal(names):
            return {x for x in names if self.children.isdisjoint(ancestors(x))}
        return (minimal(self.exact), minimal(self.children), self.words,
                intervals(self.nets[4]), intervals(self.nets[6]))

    def matches(self, name):
        name = name.lower()
        return (name in self.exact or not self.children.isdisjoint(ancestors(name))
                or any(w in name for w in self.words))


def source(text, behavior):
    scope = Scope()
    for raw in text.splitlines():
        s = raw.strip().lower()
        if not s or s.startswith(("#", "//")):
            continue
        if behavior == "domain":
            if s[:2] == "+.":
                scope.add("suffix", s[2:])
            elif s[0] == ".":
                scope.add("children", s[1:])
            else:
                scope.add("exact", s)
        elif behavior == "ipcidr":
            scope.add("ip", s)
        else:
            k, v = s.split(",")
            version = scope.add({"domain": "exact", "domain-suffix": "suffix",
                                 "domain-keyword": "keyword", "ip-cidr": "ip",
                                 "ip-cidr6": "ip"}[k], v)
            require(k != "ip-cidr6" or version == 6, s)
    require(scope.exact or scope.children or scope.words or any(scope.nets.values()), "empty")
    return scope


def parse_loon(data, flag=False):
    text = data.decode("utf8")
    lines = text.splitlines()
    require(lines and text == "\n".join(sorted(set(lines))) + "\n", "Loon ordering or LF")
    scope = Scope()
    for row in lines:
        k, v, *flags = row.split(",")
        require(flags == (["no-resolve"] if flag else []), row)
        if k in ("IP-CIDR", "IP-CIDR6"):
            require(scope.add("ip", v) == (4 if k == "IP-CIDR" else 6), row)
        else:
            require(not flag, row)
            if k == "DOMAIN-WILDCARD":
                require(v.startswith("*."), row)
                scope.add("children", v[2:])
            else:
                require(k in ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"), row)
                scope.add({"DOMAIN": "exact", "DOMAIN-SUFFIX": "suffix",
                           "DOMAIN-KEYWORD": "keyword"}[k], v)
    return scope


def parse_sing(doc):
    scope = Scope()
    require(doc["version"] == 2 and doc["rules"], "bad sing version")
    for rule in doc["rules"]:
        require(len(rule) == 1, "unexpected compound rule")
        for field, values in rule.items():
            for v in values if isinstance(values, list) else [values]:
                if field == "domain_suffix" and v.startswith("."):
                    scope.add("children", v[1:])
                else:
                    scope.add({"domain": "exact", "domain_suffix": "suffix",
                               "ip_cidr": "ip", "domain_keyword": "keyword"}[field], v)
    return scope
