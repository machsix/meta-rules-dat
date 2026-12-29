"""Emit policy-free rules. Validation parses the source independently."""
import ipaddress
import re
from collections import defaultdict


class Unsupported(ValueError):
    def __init__(self, line, content, reason):
        self.line, self.content = line, content
        super().__init__(reason)


def entries(text):
    for number, raw in enumerate(text.split("\n"), 1):
        value = raw.strip(" \t\r")
        if value and not value.startswith(("#", "//")):
            yield number, value


def domain(value):
    if len(value) > 253 or not all(re.fullmatch(r"[a-z0-9_-]{1,63}", label)
                                   for label in value.split(".")):
        raise ValueError("unsupported wildcard, IDN or invalid domain")
    return value


def network(value):
    if not re.fullmatch(r"[a-f0-9:.]+/[0-9]+", value):
        raise ValueError("expected CIDR with numeric prefix")
    net = ipaddress.ip_network(value, strict=True)
    return ("IP-CIDR" if net.version == 4 else "IP-CIDR6", str(net))


def convert(text, behavior):
    rules = set()
    count = 0
    for line, raw in entries(text):
        count += 1
        value = raw.lower()
        try:
            if behavior == "domain":
                if value.startswith("+."):
                    item = "DOMAIN-SUFFIX", domain(value[2:])
                elif value.startswith("."):
                    item = "DOMAIN-WILDCARD", "*." + domain(value[1:])
                else:
                    item = "DOMAIN", domain(value)
            elif behavior == "ipcidr":
                item = network(value)
            elif behavior == "classical":
                kind, arg = value.split(",")
                kind = kind.upper()
                if kind in ("DOMAIN", "DOMAIN-SUFFIX"):
                    item = kind, domain(arg)
                elif kind == "DOMAIN-KEYWORD" and re.fullmatch("[a-z0-9._-]+", arg):
                    item = kind, arg
                elif kind in ("IP-CIDR", "IP-CIDR6"):
                    item = network(arg)
                    if kind == "IP-CIDR6" and item[0] != kind:
                        raise ValueError("invalid IPv6")
                else:
                    raise ValueError("unsupported classical condition")
            else:
                raise ValueError("unknown provider")
        except ValueError as exc:
            raise Unsupported(line, raw, str(exc)) from exc
        rules.add(item)
    if not rules:
        raise Unsupported(0, "", "empty provider")
    return sorted(rules), count


def loon(rules, flag=False):
    return "".join(f"{k},{v}" + (",no-resolve" if flag else "") + "\n" for k, v in rules)


def sing(rules):
    fields = defaultdict(list)
    for k, v in rules:
        if k == "DOMAIN-WILDCARD":
            fields["domain_suffix"].append(v[1:])
        elif k.startswith("IP-"):
            fields["ip_cidr"].append(v)
        else:
            fields[k.lower().replace("-", "_")].append(v)
    # Separate IP and domain conditions to keep disjunction across field groups.
    return {"version": 2, "rules": [{k: sorted(v)} for k, v in sorted(fields.items())]}
