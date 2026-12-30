"""Read UTF-8 CSV snapshots. No network calls, writes, formula evaluation or repair."""
import argparse
import csv
import json
import re
import sys
from collections import defaultdict


def quote(value):
    return json.dumps(value, ensure_ascii=True)


def read(path, key, fields):
    groups = defaultdict(list)
    issues = 0
    with open(path, encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        names = rows.fieldnames or []
        if len(names) != len(set(names)) or not {key, *fields}.issubset(names):
            raise ValueError("Expected unique headers including " + ", ".join([key, *fields]))
        for row in rows:
            if None in row or None in row.values():
                raise ValueError(f"Uneven CSV row ending on line {rows.line_num}")
            raw = row[key]
            ident = raw.strip()
            if not ident:
                print(f"BLANK {key} at CSV line {rows.line_num}, excluded from matching")
                issues += 1
            elif raw != ident:
                print(f"WHITESPACE {key} at CSV line {rows.line_num}, using {quote(ident)}")
            groups[ident].append(row)
    if not groups:
        print("EMPTY snapshot")
        issues += 1
    for ident, group in groups.items():
        if ident and len(group) > 1:
            print(f"DUPLICATE {key}={quote(ident)} x{len(group)}, excluded from matching")
            issues += 1
    return groups, issues


def money(cents, signed=False):
    sign = "-" if cents < 0 else "+" if signed and cents else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def amounts(path, side):
    print(f"[{side}]")
    groups, issues = read(path, "line_id", ["amount"])
    known = missing = 0
    for ident, group in groups.items():
        for row in group:
            s = row["amount"].strip()
            if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]{1,2})?", s):
                print(f"{'INVALID' if s else 'MISSING'} amount line_id={quote(ident)}")
                row["amount"] = None
                missing += 1
                continue
            whole, _, frac = s.lstrip("+-").partition(".")
            cents = int(whole) * 100 + int(frac.ljust(2, "0"))
            row["amount"] = -cents if s.startswith("-") else cents
            known += row["amount"]
    total = None if missing or not groups else known
    print(f"Raw rows={sum(map(len, groups.values()))} total=" +
          (money(total) if total is not None else f"UNKNOWN (known subtotal={money(known)})"))
    return groups, total, issues + missing


def diff(left, right):
    a, ta, ia = amounts(left, "left")
    b, tb, ib = amounts(right, "right")
    print("[right minus left]")
    print("Raw net=" + ("UNKNOWN" if ta is None or tb is None else money(tb - ta, True)))
    matched = changed = net = absolute = 0
    gaps = ia + ib
    for ident in sorted((a.keys() | b.keys()) - {""}):
        if ident not in a or ident not in b:
            print(f"ONLY {'left' if ident in a else 'right'} line_id={quote(ident)}, delta UNKNOWN")
            gaps += 1
            continue
        if len(a[ident]) != 1 or len(b[ident]) != 1:
            continue
        x, y = a[ident][0]["amount"], b[ident][0]["amount"]
        if x is None or y is None:
            print(f"UNKNOWN delta line_id={quote(ident)} left={money(x) if x is not None else '?'} "
                  f"right={money(y) if y is not None else '?'}")
            continue
        matched += 1
        if x != y:
            print(f"CHANGED line_id={quote(ident)} left={money(x)} right={money(y)} delta={money(y-x, True)}")
            changed += 1
            net += y - x
            absolute += abs(y - x)
    print(f"Matched={matched} changed={changed} matched net={money(net, True) if matched else 'UNKNOWN'} "
          f"sum of absolute changes={money(absolute) if matched else 'UNKNOWN'}")
    print("Status=" + ("INCOMPLETE" if gaps else "DIFFERENCES" if changed else "MATCH"))


def broken(s):
    # Only obvious error markers outside quoted strings. This is not a formula parser.
    body = re.sub(r'"(?:[^"]|"")*"', '', s)
    return s == "=" or bool(re.search(r"#(?:REF!|DIV/0!|VALUE!|N/A\b|NAME\?|NUM!|NULL!|SPILL!|CALC!)", body, re.I))


def formulas(path):
    groups, issues = read(path, "cell", ["formula", "expected_formula"])
    checked = findings = 0
    for ident, group in groups.items():
        if not ident or len(group) != 1:
            continue
        actual, expected = (group[0][k].strip() for k in ("formula", "expected_formula"))
        if not expected.startswith("=") or broken(expected):
            kind = "UNKNOWN_EXPECTATION"
            issues += 1
        elif not actual:
            kind = "MISSING"
        elif broken(actual):
            kind = "BROKEN"
        elif actual == expected:
            kind = "MATCH"
        elif not actual.startswith("=") or re.fullmatch(r"=\s*[+-]?[0-9]+(?:\.[0-9]+)?", actual):
            kind = "HARDCODED"
        else:
            kind = "MISMATCH"
        print(f"{kind} cell={quote(ident)} actual={quote(actual)} expected={quote(expected)}")
        checked += kind != "UNKNOWN_EXPECTATION"
        findings += kind not in ("MATCH", "UNKNOWN_EXPECTATION")
    print(f"Text comparisons={checked} findings={findings} (no evaluation)")
    print("Status=" + ("INCOMPLETE" if issues else "DIFFERENCES" if findings else "MATCH"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    compare = commands.add_parser("diff", help="Compare unique trimmed line_id and decimal amount")
    compare.add_argument("left")
    compare.add_argument("right")
    commands.add_parser("formulas", help="Compare formula text against expected_formula").add_argument("path")
    args = parser.parse_args()
    try:
        if args.command == "diff":
            diff(args.left, args.right)
        else:
            formulas(args.path)
    except (OSError, ValueError, csv.Error) as exc:
        sys.exit("Input error (discard partial output): " + quote(str(exc)))
