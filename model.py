"""Fictional draw controls at invoice-line, work-code and change-order grain."""

from collections import Counter
import csv
from datetime import date, timedelta
from hashlib import sha256
import io
import json
import re


PROFILES = {"baseline": 1, "corrected": 2}
FIELDS = {
    "draws": ("draw", "from_date", "through_date"),
    "schedule": ("code", "scope", "base_cents", "retainage_bps"),
    "change-orders": ("change_id", "code", "decision_date", "status", "cents"),
    "invoice-lines": ("invoice_id", "line_no", "bill_date", "page", "code", "change_id", "description",
                      "qty", "rate_cents", "amount_cents", "credit_ref"),
    "claims": ("draw", "claim_id", "invoice_id", "line_no", "claimed_code", "claimed_cents"),
    "prior-approved": ("draw", "code", "cumulative_gross_cents", "cumulative_retainage_cents", "cumulative_net_cents"),
}
IDS = {
    "draw": r"D0[1-3]", "code": r"[0-9]{3}", "claimed_code": r"[0-9]{3}", "line_no": r"[0-9]{2}",
    "invoice_id": r"[A-Z]{2}-[0-9]{3}", "claim_id": r"Q0[1-3]-[0-9]{2}(?:-[A-Z])?",
    "page": r"E0[1-4]", "change_id": r"CO-[A-Z][0-9]{2}", "credit_ref": r"[A-Z]{2}-[0-9]{3}/[0-9]{2}",
}
OPTIONAL = {"change_id", "credit_ref"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def cell(key, raw):
    if raw == "" and key in OPTIONAL:
        return ""
    require(raw and raw == raw.strip(), f"Missing or untrimmed value in {key}.")
    if key in IDS:
        require(re.fullmatch(IDS[key], raw), f"Invalid {key}: {raw}.")
    if key.endswith("_date"):
        require(date.fromisoformat(raw).isoformat() == raw, f"Invalid date in {key}.")
    if key.endswith("_cents") or key in {"cents", "retainage_bps", "qty"}:
        require(re.fullmatch(r"-?(?:0|[1-9][0-9]{0,8})", raw), f"Use exact integer input for {key}.")
        return int(raw)
    return raw


def load(sample, profile):
    require(profile in PROFILES, "Unknown submission profile.")
    data, receipts = {}, {}
    for table, fields in FIELDS.items():
        name = (f"claims-{profile}" if table == "claims" else table) + ".csv"
        raw = (sample / name).read_bytes()
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        require(next(reader, None) == list(fields), f"Unexpected columns in {name}.")
        pending = []
        for row in reader:
            require(len(row) == len(fields), f"Invalid row width at {name} line {reader.line_num}.")
            pending.append({key: cell(key, text) for key, text in zip(fields, row)})
        require(pending, f"No records in {name}.")
        data[table] = pending
        receipts[name] = {"sha256": sha256(raw).hexdigest(), "rows": len(pending)}
    return data, receipts


def source_key(row):
    return row["invoice_id"] + "/" + row["line_no"]


def unique(rows, key):
    found = {}
    for row in rows:
        value = key(row)
        require(value not in found, f"Duplicate controlled key {value}.")
        found[value] = row
    return found


def retained(gross_cents, bps):
    require(gross_cents >= 0 and 0 <= bps <= 10000, "Invalid cumulative basis for retainage.")
    return (gross_cents * bps + 5000) // 10000


def prepare(data):
    draws = sorted(data["draws"], key=lambda row: row["draw"])
    require([row["draw"] for row in draws] == ["D01", "D02", "D03"], "Expected three distinct draws.")
    for index, row in enumerate(draws):
        require(row["through_date"] >= row["from_date"], "Invalid draw window.")
        if index:
            before = date.fromisoformat(draws[index - 1]["through_date"])
            require((before + timedelta(days=1)).isoformat() == row["from_date"], "Draw windows must be contiguous.")
    schedule = unique(data["schedule"], lambda row: row["code"])
    for row in schedule.values():
        require(row["base_cents"] > 0 and 0 <= row["retainage_bps"] <= 10000, "Invalid schedule allowance or rate.")
    changes = unique(data["change-orders"], lambda row: row["change_id"])
    for row in changes.values():
        require(row["code"] in schedule and row["status"] in {"approved", "pending"} and row["cents"] > 0,
                "Invalid change order.")
    source = unique(data["invoice-lines"], source_key)
    for key, row in source.items():
        require(row["code"] in schedule, f"Unknown original work code on {key}.")
        require(row["qty"] and row["rate_cents"] > 0 and row["qty"] * row["rate_cents"] == row["amount_cents"],
                f"Original line extension does not equal quantity times rate on {key}.")
        change = row["change_id"]
        require(not change or (change in changes and row["code"] == changes[change]["code"]),
                f"Original change order does not belong to the work code on {key}.")
        credit = row["credit_ref"]
        require((row["qty"] < 0) == bool(credit), f"Original credit requires an exact positive source line on {key}.")
        if credit:
            original = source.get(credit)
            require(original and original["amount_cents"] > 0 and original["bill_date"] < row["bill_date"]
                    and (original["code"], original["change_id"]) == (row["code"], change),
                    f"Original credit has incompatible source line on {key}.")
    unique(data["claims"], lambda row: row["claim_id"])
    for claim in data["claims"]:
        require(claim["claim_id"].startswith("Q" + claim["draw"][1:] + "-"), "Claim ID and draw disagree.")
    return draws, schedule, changes, source


def allowances(schedule, changes, through):
    limit = {(code, ""): row["base_cents"] for code, row in schedule.items()}
    for change in changes.values():
        if change["status"] == "approved" and change["decision_date"] <= through:
            limit[change["code"], change["change_id"]] = change["cents"]
    return limit


def judgement(claim, row, drawn, accepted, seen, changes, bucket_totals, limit, credits):
    key = source_key(claim)
    if key in accepted or key in seen:
        return "DUPLICATE", "Invoice line already submitted in this or a prior approved draw."
    if row is None:
        return "MISSING_SOURCE", "No original invoice line matches this key."
    if not drawn["from_date"] <= row["bill_date"] <= drawn["through_date"]:
        return "OUTSIDE_WINDOW", "Original invoice date falls outside this draw."
    if claim["claimed_cents"] != row["amount_cents"]:
        return "AMOUNT_MISMATCH", "Claimed amount differs from the signed original invoice line."
    if claim["claimed_code"] != row["code"]:
        return "MISCODED", "Claimed work code differs from the original."
    change = row["change_id"]
    bucket = row["code"], change
    if change and (bucket not in limit or changes[change]["decision_date"] > row["bill_date"]):
        return "PENDING_CHANGE", "The change was not approved and effective on the invoice date."
    balance = limit[bucket] - bucket_totals[bucket]
    if row["amount_cents"] > balance:
        return "OVERBILL", f"Claim exceeds the remaining authorized allowance of {balance} cents."
    if row["credit_ref"]:
        positive = accepted.get(row["credit_ref"])
        if (positive is None or positive["draw"] == drawn["draw"] or
                credits[row["credit_ref"]] - row["amount_cents"] > positive["source"]["amount_cents"]):
            return "CREDIT_CONTROL", "Credit has no available positive amount from an earlier approved draw."
    return "APPROVED", "Invoice, dates, work code and allowance tie."


def line_summary(schedule, changes, drawn, opening, ending, limit):
    result = []
    for code, info in schedule.items():
        prior = sum(value for (key, _), value in opening.items() if key == code)
        cumulative = sum(value for (key, _), value in ending.items() if key == code)
        effective = sum(value for (key, _), value in limit.items() if key == code)
        pending = sum(change["cents"] for change in changes.values()
                      if change["code"] == code and change["status"] == "pending"
                      and change["decision_date"] <= drawn["through_date"])
        old_retain, new_retain = (retained(value, info["retainage_bps"]) for value in (prior, cumulative))
        result.append({
            "code": code, "scope": info["scope"], "base_cents": info["base_cents"], "retainage_bps": info["retainage_bps"],
            "approved_change_cents": effective - info["base_cents"], "pending_change_cents": pending, "authorized_cents": effective,
            "prior_gross_cents": prior, "current_gross_cents": cumulative - prior, "cumulative_gross_cents": cumulative,
            "prior_retainage_cents": old_retain, "current_retainage_cents": new_retain - old_retain,
            "cumulative_retainage_cents": new_retain, "prior_net_cents": prior - old_retain,
            "current_net_cents": cumulative - prior - new_retain + old_retain, "cumulative_net_cents": cumulative - new_retain,
            "remaining_cents": effective - cumulative,
        })
    return result


def prior_control(draws, independent):
    expected = unique(independent, lambda item: (item["draw"], item["code"]))
    fields = ("cumulative_gross_cents", "cumulative_retainage_cents", "cumulative_net_cents")
    actual = {(draw["draw"], row["code"]): tuple(row[key] for key in fields)
              for draw in draws[:2] for row in draw["schedule"]}
    approved = {key: tuple(row[name] for name in fields) for key, row in expected.items()}
    require(actual == approved, "Recreated prior draws differ from the frozen approval register.")


def build(data, receipts, profile):
    draws, schedule, changes, source = prepare(data)
    accepted, credits, bucket_totals, results = {}, Counter(), Counter(), []
    for drawn in draws:
        period = drawn["draw"]
        current = [row for row in data["claims"] if row["draw"] == period]
        require(current, f"No submitted claims for {period}.")
        current.sort(key=lambda candidate: (source.get(source_key(candidate), {}).get("bill_date", ""), candidate["claim_id"]))
        opening = bucket_totals.copy()
        limit = allowances(schedule, changes, drawn["through_date"])
        seen, decisions = set(), []
        for claim in current:
            key = source_key(claim)
            row = source.get(key)
            state, reason = judgement(claim, row, drawn, accepted, seen, changes, bucket_totals, limit, credits)
            decision = {**claim, "key": key, "source": row, "state": state, "reason": reason}
            decisions.append(decision)
            seen.add(key)
            if state == "APPROVED":
                accepted[key] = decision
                bucket_totals[row["code"], row["change_id"]] += row["amount_cents"]
                if row["credit_ref"]:
                    credits[row["credit_ref"]] -= row["amount_cents"]
        lines = line_summary(schedule, changes, drawn, opening, bucket_totals, limit)
        collected = {field: sum(row[field] for row in lines) for field in lines[0] if field.endswith("_cents")}
        submitted = sum(row["claimed_cents"] for row in decisions)
        held = sum(row["claimed_cents"] for row in decisions if row["state"] != "APPROVED")
        require(submitted == held + collected["current_gross_cents"], f"Claimed cents do not reconcile in {period}.")
        results.append({**drawn, "schedule": lines, "totals": {**collected, "submitted_cents": submitted, "held_cents": held},
                        "decisions": decisions})
    prior_control(results, data["prior-approved"])
    locked = json.dumps(results[:2], sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"profile": profile, "generation": PROFILES[profile], "draws": results,
            "prior_draws_sha256": sha256(locked).hexdigest(), "source_sha256": receipts}
