"""FireDrill X. Local synthetic incident replay. Python 3.8+. No external services."""
import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "references"
CASES = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
IDS = [f"{key}{n}" for key, pair in CASES.items() for n in range(1, len(pair["rounds"]) + 1)]


def get(code):
    pair = CASES[code[0]]
    return pair, pair["rounds"][int(code[1]) - 1]


def dollars(cents):
    return f"${cents // 100}.{cents % 100:02d}"


def eligibility(gross, discount, threshold, basis, operator):
    amount = gross - discount if basis == "net" else gross
    return amount >= threshold if operator == ">=" else amount > threshold


def boundary(threshold):
    """Find the first nonnegative cent discount separating two inclusive rules."""
    if threshold < 1:
        raise ValueError("Use a positive integer threshold in cents.")
    for discount in range(threshold + 1):
        gross, net = (eligibility(threshold, discount, threshold, basis, ">=")
                      for basis in ("gross", "net"))
        if gross != net:
            return {"basket_cents":threshold, "threshold_cents":threshold,
                    "first_discount_cents":discount, "gross_free":gross, "net_free":net,
                    "control_without_coupon":"both free",
                    "scope":"Hold basket at threshold. Search discounts in increasing whole cents.",
                    "owner_question":"Does the rule apply before or after coupons?"}
    raise ValueError("No split found.")


def run(code, changed):
    """Return whether the target condition holds, plus a visible outcome."""
    _, case = get(code)
    s = case["state"].copy()
    if code[0] == "S":
        # Replay only rows actually received. Prefixes represent original product types.
        rows = [f"L{i+1:02}" for i in range(s["laptop_ids"])]
        rows += [f"M{i+1:02}" for i in range(s["monitor_ids"])]
        rows += [f"M{i+1:02}" for i in range(s["retries"])]
        laptops = sum(key.startswith("L") for key in rows) if changed else 0
        monitors = len(rows) - laptops
        ok = (laptops, monitors, len(set(rows))) == (12,28,40)
        return ok, f"{laptops} laptops / {monitors} monitors / {len(rows)} rows"
    if code[0] == "C":
        if changed:
            s["discount"] = 0
        free = eligibility(**s)
        return free, "free delivery" if free else "$5.00 delivery fee"
    if code[0] == "P":
        if changed:
            s["day"] = 0
        eligible = s["day"] == 0 and s["channel"] in s["mapped"] and s["price"] is not None
        return eligible, "Promotion " + dollars(s["price"]) if eligible else "Promotion absent"
    if changed:
        s["revision"] = 2
    revisions = {1:[12000,18000,5000], 2:[10000,20000,5000]}
    values = [s["overrides"].get(f"L{i:02}", v)
              for i,v in enumerate(revisions[s["revision"]], 1)]
    return values == revisions[2], " / ".join(map(dollars, values))


def opening(code):
    pair, _ = get(code)
    return {"title":pair["name"],"brief":pair["brief"],"available":pair["menu"]}


def task(code):
    pair, _ = get(code)
    return {"causes":dict(enumerate(pair["causes"],1)), "test":pair["test"],
            "actions":dict(enumerate(pair["actions"],1))}


def letters(value, limit):
    value = value.strip().upper()
    if value == "-":
        return ""
    if (not value or len(value)>limit or any(l not in "ABCD" for l in value)
            or len(set(value)) != len(value)):
        raise ValueError(f"Use up to {limit} distinct letters A to D, or - for none.")
    return value


def grade(code, seen, cite, cause, predict, action):
    pair, case = get(code)
    seen, cite = letters(seen,4), letters(cite,2)
    if set(cite) - set(seen):
        raise ValueError("Cite only evidence revealed in this round.")
    if cause not in range(4) or action not in range(4) or predict not in ("yes","no","skip"):
        raise ValueError("Invalid answer. Use 1–3 (0 skips) and yes, no or skip.")
    before, previous = run(code, False)
    after, replay = run(code, True)
    correct = "yes" if after else "no"
    if before or correct != case["prediction"]:
        raise ValueError("The scenario and key do not agree. Do not grade.")
    supporting = sorted(set(cite) & set(case["anchors"]))
    scores = {"evidence":15*len(supporting),
              "diagnosis":25 if cause == case["cause"] and set(supporting).intersection(case["decisive"]) else 0,
              "prediction":25 if predict == correct else 0,
              "prevention":20 if action == case["action"] else 0}
    return {"total":sum(scores.values()),"points":scores,"credited_clues":supporting,
            "decisive_clues":list(case["decisive"]),
            "expected":{"cause":pair["causes"][case["cause"]-1],"prediction":correct,
                        "action":pair["actions"][case["action"]-1]},
            "before":previous,"replay":replay,"explanation":case["reason"],
            "old_step":pair["sop"],"proposed_step":pair["checks"],
            "regression":case["regression"]}


def ask(prompt, valid):
    while True:
        text = input(prompt).strip().upper()
        if text in valid:
            return text
        print("Choose", ", ".join(valid))


def play(key, rounds):
    """Optional facilitator-free console run. Each round has a fresh clue ledger."""
    ids = [key+"1", key+"2"]
    random.shuffle(ids)
    results = []
    for number, code in enumerate(ids[:rounds], 1):
        pair, case = get(code)
        print(f"\nFireDrill X    |    Practice {number} of {rounds}    |    Synthetic case")
        print(pair["name"],"\n"+pair["brief"])
        print("\n".join(k+"  "+v for k,v in pair["menu"].items()))
        print("Cite two diagnostic clues for full evidence credit. A diagnosis needs direct support.")
        seen = ""
        while len(seen)<4:
            letter = ask("Choose a clue A–D or X to decide > ",list("ABCDX"))
            if letter == "X":
                break
            print(letter,case["clues"][letter])
            if letter not in seen:
                seen += letter
        print("\nWhich diagnosis fits?")
        for i,v in enumerate(pair["causes"],1):
            print(i,v)
        cause = int(ask("Cause 1–3 (0 skips) > ",list("0123")))
        while True:
            try:
                cite = letters(input("Cite up to two revealed clues, e.g. AB (- skips) > "),2)
                if set(cite) <= set(seen):
                    break
                print("That clue was not revealed.")
            except ValueError as exc:
                print(exc)
        print(pair["test"])
        predict = ask("Predict yes / no / skip > ",["YES","NO","SKIP"]).lower()
        for i,v in enumerate(pair["actions"],1):
            print(i,v)
        action = int(ask("Preventive action 1–3 (0 skips) > ",list("0123")))
        report = grade(code,seen or "-",cite or "-",cause,predict,action)
        results.append(report["total"])
        print("\nScore", str(report["total"])+"/100",report["points"])
        print("Diagnosis credit requires one of:", ", ".join(report["decisive_clues"]))
        print("Outcome:",report["before"],"→",report["replay"])
        for keyname,value in report["expected"].items():
            print(keyname.title()+":",value)
        for field in ("explanation","old_step","proposed_step","regression"):
            print(field.replace("_"," ").title()+":",report[field])
    print("Practice mean: %.1f/100" % (sum(results)/len(results)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    for name in ("open","clue","task","grade"):
        p = cmd.add_parser(name)
        p.add_argument("code",choices=IDS)
        if name=="clue":
            p.add_argument("letter",choices=list("ABCD"))
        if name=="grade":
            p.add_argument("--seen",required=True)
            p.add_argument("--cite",required=True)
            p.add_argument("--cause",type=int,required=True)
            p.add_argument("--predict",required=True)
            p.add_argument("--action",type=int,required=True)
    p = cmd.add_parser("play")
    p.add_argument("topic",choices=list(CASES),default="R",nargs="?")
    p.add_argument("--rounds",type=int,choices=[1,2],default=2)
    cmd.add_parser("boundary").add_argument("--threshold",type=int,default=10000)
    args = parser.parse_args()
    try:
        if args.command=="open":
            result = opening(args.code)
        elif args.command=="clue":
            result = {args.letter:get(args.code)[1]["clues"][args.letter]}
        elif args.command=="task":
            result = task(args.code)
        elif args.command=="grade":
            result = grade(args.code,args.seen,args.cite,args.cause,args.predict,args.action)
        elif args.command=="boundary":
            result = boundary(args.threshold)
        else:
            return play(args.topic,args.rounds)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except ValueError as exc:
        parser.error(str(exc))
    except (KeyboardInterrupt,EOFError):
        parser.exit(0,"\nPractice ended. No unfinished round was scored.\n")


if __name__=="__main__":
    main()
