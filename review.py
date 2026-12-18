"""Run and publish a validated fictional draw review with frozen prior snapshots."""

import argparse
import csv
from decimal import Decimal, ROUND_HALF_UP
import json
import os
from pathlib import Path
import tempfile

from model import build, load, require, source_key


ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "sample"
EXPECTED = {
    ("D01", "either"): (5500078, 0, 5500078, 378756, 5121322, 5500078, 378756, 5121322),
    ("D02", "either"): (4800316, 0, 4800316, 331024, 4469292, 10300394, 709780, 9590614),
    ("D03", "baseline"): (4802671, 3377599, 1425072, 75879, 1349193, 11725466, 785659, 10939807),
    ("D03", "corrected"): (4802671, 2097580, 2705091, 203881, 2501210, 13005485, 913661, 12091824),
}
ORDERED_TOTALS = ("submitted_cents", "held_cents", "current_gross_cents", "current_retainage_cents", "current_net_cents",
                  "cumulative_gross_cents", "cumulative_retainage_cents", "cumulative_net_cents")


def bytes_for(data):
    return (json.dumps(data, indent=2, ensure_ascii=True, sort_keys=True) + "\n").encode("utf-8")


def load_profile(sample, profile):
    data, receipts = load(sample, profile)
    return build(data, receipts, profile)


def promote(path, candidate):
    new = bytes_for(candidate)
    if path.is_file():
        old_bytes = path.read_bytes()
        old = json.loads(old_bytes)
        if old_bytes == new:
            return {"status": "unchanged", "file_replacements": 0, "generation": old["generation"]}
        require(candidate["generation"] == old["generation"] + 1, "Expected the next submission generation.")
        require(old["prior_draws_sha256"] == candidate["prior_draws_sha256"] and old["draws"][:2] == candidate["draws"][:2],
                "Revised candidate would change a frozen prior draw.")
    else:
        require(candidate["generation"] == 1, "Create the baseline review first.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".draw-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(new)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"status": "updated", "file_replacements": 1, "generation": candidate["generation"]}


def independent_check(sample, result):
    # Read original invoice amounts and rates afresh, without the engine's rounding function.
    with (sample / "invoice-lines.csv").open(encoding="utf-8", newline="") as file:
        amounts = {source_key(row): int(row["amount_cents"]) for row in csv.DictReader(file)}
    with (sample / "schedule.csv").open(encoding="utf-8", newline="") as file:
        rates = {row["code"]: Decimal(row["retainage_bps"]) / 10000 for row in csv.DictReader(file)}
    with (sample / f'claims-{result["profile"]}.csv').open(encoding="utf-8", newline="") as file:
        all_submissions = list(csv.DictReader(file))
    old = dict.fromkeys(rates, 0)
    for draw in result["draws"]:
        phase = draw["draw"]
        expected = EXPECTED[phase, result["profile"] if phase == "D03" else "either"]
        require(tuple(draw["totals"][key] for key in ORDERED_TOTALS) == expected,
                f"Independent literal cash control failed in {phase}.")
        accepted = [row for row in draw["decisions"] if row["state"] == "APPROVED"]
        raw_total = sum(int(row["claimed_cents"]) for row in all_submissions if row["draw"] == phase)
        require(raw_total == draw["totals"]["submitted_cents"], "Original request total does not tie.")
        for line in draw["schedule"]:
            code = line["code"]
            this = sum(amounts[row["key"]] for row in accepted if row["source"]["code"] == code)
            total = old[code] + this
            before, after = (int((Decimal(figure) * rates[code]).quantize(Decimal(1), ROUND_HALF_UP))
                             for figure in (old[code], total))
            require(
                (this, total, after-before, after, total-after)
                == tuple(line[name] for name in ("current_gross_cents", "cumulative_gross_cents", "current_retainage_cents",
                                                 "cumulative_retainage_cents", "cumulative_net_cents")),
                f"Independent invoice/retainage check failed for {phase}/{code}.",
            )
            old[code] = total


def coding_control(baseline, corrected):
    current = corrected["draws"][-1]
    bad, = [row for row in baseline["draws"][-1]["decisions"] if row["state"] == "MISCODED"]
    good, = [row for row in current["decisions"] if row["claim_id"] == bad["claim_id"]]
    require(good["state"] == "APPROVED" and good["claimed_cents"] == bad["claimed_cents"] and good["key"] == bad["key"],
            "The coding correction must preserve the original dollars and invoice line.")
    gross = good["claimed_cents"]
    books = {row["code"]: row for row in current["schedule"]}
    right, wrong = books[good["claimed_code"]], books[bad["claimed_code"]]
    hypothetical = []
    for item, change in ((right, -gross), (wrong, gross)):
        basis = item["cumulative_gross_cents"] + change
        cents = int((Decimal(basis) * Decimal(item["retainage_bps"]) / 10000).quantize(Decimal(1), ROUND_HALF_UP))
        require(0 <= basis <= item["authorized_cents"], "Wrong-code control must fit both schedule allowances.")
        hypothetical.append(cents - item["cumulative_retainage_cents"])
    difference = -sum(hypothetical)
    require(difference == 32000, "Wrong code must produce the independently expected net difference.")
    return {"claim": bad["claim_id"], "invoice_line": bad["key"], "page": bad["source"]["page"],
            "expected_code": right["code"], "expected_scope": right["scope"], "claimed_code": wrong["code"],
            "claimed_scope": wrong["scope"], "expected_bps": right["retainage_bps"], "claimed_bps": wrong["retainage_bps"],
            "same_line_cents": gross, "eligible_gross_cents": current["totals"]["current_gross_cents"],
            "correct_net_cents": current["totals"]["current_net_cents"],
            "wrong_net_cents": current["totals"]["current_net_cents"] + difference, "net_overstatement_cents": difference}


def proof(scratch, sample=SAMPLE):
    baseline = load_profile(sample, "baseline")
    corrected = load_profile(sample, "corrected")
    for candidate in (baseline, corrected):
        independent_check(sample, candidate)
    evidence = coding_control(baseline, corrected)
    with tempfile.TemporaryDirectory(prefix="draw-proof-", dir=scratch) as temp:
        review = Path(temp) / "current.json"
        initial = promote(review, baseline)
        changed = promote(review, corrected)
        bytes_before = review.read_bytes()
        repeated = promote(review, corrected)
        require(repeated["file_replacements"] == 0 and bytes_before == review.read_bytes(),
                "Corrected replay must leave the saved bytes identical.")
        require(baseline["draws"][:2] == corrected["draws"][:2], "Prior modeled approvals changed.")
    return {"schema_version": 1, "fictional": True, "monetary_unit": "USD cents", "baseline": baseline, "corrected": corrected,
            "correction": evidence, "replay": {**repeated, "file_byte_identical": True},
            "review": {"initial": initial, "corrected": changed, "frozen_prior_draws": 2,
                       "prior_draws_sha256": corrected["prior_draws_sha256"]}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    run = sub.add_parser("proof")
    run.add_argument("--scratch", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    apply = sub.add_parser("publish")
    apply.add_argument("profile", choices=("baseline", "corrected"))
    apply.add_argument("--state", type=Path, required=True)
    args = cli.parse_args()
    try:
        if args.command == "proof":
            result = proof(args.scratch)
            require(not args.output.resolve().is_relative_to(SAMPLE.resolve()), "Use a destination outside the source.")
            args.output.mkdir(parents=True, exist_ok=True)
            data = bytes_for(result)
            (args.output / "result.json").write_bytes(data)
            (args.output / "result.js").write_bytes(b"window.DRAW_REVIEW = " + data.rstrip(b"\n") + b";\n")
            print("Three draws, approved changes, credits, per-line retainage, frozen prior approvals and zero-write replay verified.")
        else:
            require(not args.state.resolve().is_relative_to(SAMPLE.resolve()), "Use a state path outside the source.")
            print(json.dumps(promote(args.state, load_profile(SAMPLE, args.profile)), sort_keys=True))
    except (ValueError, OSError, csv.Error) as error:
        cli.exit(1, f"Draw review rejected: {error}\n")


if __name__ == "__main__":
    main()
