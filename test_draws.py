"""Check invoice extensions, frozen history, exact cents and printable traceability."""

from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest

from exhibits import make
from model import build, load, retained
from review import ROOT, SAMPLE, load_profile, promote, proof


class ExhibitIndex(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pages = set()
        self.lines = {}

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "section":
            self.pages.add(data["id"])
        if tag == "tr" and "data-source-key" in data:
            self.lines[data["data-source-key"]] = data["id"]


class DrawControlsTest(unittest.TestCase):
    def scratch(self):
        temp = tempfile.TemporaryDirectory(prefix="draw-acceptance-")
        self.addCleanup(temp.cleanup)
        return Path(temp.name)

    def test_exact_third_draw_gross_retainage_and_net_by_code(self):
        result = load_profile(SAMPLE, "corrected")
        latest = result["draws"][2]
        actual = [(row["code"], row["current_gross_cents"], row["current_retainage_cents"],
                   row["current_net_cents"], row["cumulative_net_cents"]) for row in latest["schedule"]]
        self.assertEqual(actual, [
            ("010", 669944, 33497, 636447, 4332042),
            ("020", 1280019, 128002, 1152017, 3762144),
            ("030", 185051, 13878, 171173, 2012015),
            ("040", 570077, 28504, 541573, 1985623),
        ])
        totals = latest["totals"]
        self.assertEqual((13005485, 913661, 12091824),
                         tuple(totals[f"cumulative_{key}_cents"] for key in ("gross", "retainage", "net")))

    def test_equal_total_miscoding_holds_then_corrects_and_quantifies_rate(self):
        result = proof(self.scratch())
        bad, good = (result[profile]["draws"][2] for profile in ("baseline", "corrected"))
        self.assertEqual(4802671, bad["totals"]["submitted_cents"])
        self.assertEqual(4802671, good["totals"]["submitted_cents"])
        key = result["correction"]
        self.assertEqual(("ME-003/01", "E03", "030", "020", 1280019, 32000, 2533210, 2501210),
                         tuple(key[x] for x in ("invoice_line", "page", "claimed_code", "expected_code", "same_line_cents",
                                                "net_overstatement_cents", "wrong_net_cents", "correct_net_cents")))

    def test_pending_duplicate_and_overbilling_stay_held_after_correction(self):
        latest = load_profile(SAMPLE, "corrected")["draws"][2]
        holds = {row["key"]: (row["state"], row["claimed_cents"]) for row in latest["decisions"]
                 if row["state"] != "APPROVED"}
        self.assertEqual({"ME-002/01": ("DUPLICATE", 1050075), "FI-004/01": ("PENDING_CHANGE", 267505),
                          "FI-005/01": ("OVERBILL", 780000)}, holds)
        self.assertEqual(2097580, latest["totals"]["held_cents"])
        self.assertEqual(600000, latest["schedule"][3]["pending_change_cents"])
        self.assertEqual(509870, latest["schedule"][3]["remaining_cents"])

    def test_approved_change_cap_is_separate_from_available_base(self):
        data, receipts = load(SAMPLE, "corrected")
        change = next(row for row in data["invoice-lines"] if row["invoice_id"] == "EL-003")
        change.update(rate_cents=370001, amount_cents=370001)
        requested = next(row for row in data["claims"] if row["invoice_id"] == "EL-003")
        requested["claimed_cents"] = 370001
        result = build(data, receipts, "corrected")["draws"][2]
        decision = next(row for row in result["decisions"] if row["claim_id"] == "Q03-03")
        self.assertEqual("OVERBILL", decision["state"])
        self.assertIn("350000", decision["reason"])

    def test_credit_has_real_negative_extension_and_half_up_ties(self):
        draw = load_profile(SAMPLE, "corrected")["draws"][2]
        credit = next(row for row in draw["decisions"] if row["invoice_id"] == "CR-003")
        self.assertEqual(("APPROVED", "EL-002/01", -1, -95026),
                         (credit["state"], credit["source"]["credit_ref"], credit["source"]["qty"], credit["claimed_cents"]))
        self.assertEqual(150003, retained(1500025, 1000))
        self.assertEqual(149258, retained(1990100, 750))
        self.assertEqual(104507, retained(2090130, 500))

    def test_frozen_prior_lineage_rejects_a_same_total_historical_reallocation(self):
        state = self.scratch() / "current.json"
        first = load_profile(SAMPLE, "baseline")
        promote(state, first)
        before = sha256(state.read_bytes()).hexdigest()
        data, receipt = load(SAMPLE, "corrected")
        for row in data["invoice-lines"]:
            if row["invoice_id"] == "ME-002":
                delta = 100 if row["line_no"] == "01" else -100
                row["amount_cents"] += delta
                row["rate_cents"] += delta
        for row in data["claims"]:
            if row["invoice_id"] == "ME-002" and row["draw"] == "D02":
                row["claimed_cents"] += 100 if row["line_no"] == "01" else -100
        tampered = build(data, receipt, "corrected")
        self.assertEqual(first["draws"][1]["totals"], tampered["draws"][1]["totals"])
        with self.assertRaisesRegex(ValueError, "change a frozen prior draw"):
            promote(state, tampered)
        self.assertEqual(before, sha256(state.read_bytes()).hexdigest())

    def test_bad_extension_rejected_and_same_draw_duplicate_excluded(self):
        data, receipt = load(SAMPLE, "corrected")
        data["invoice-lines"][0]["amount_cents"] += 1
        with self.assertRaisesRegex(ValueError, "quantity times rate"):
            build(data, receipt, "corrected")
        data, receipt = load(SAMPLE, "corrected")
        request = next(row for row in data["claims"] if row["claim_id"] == "Q03-05")
        data["claims"].append({**request, "claim_id": "Q03-05-D"})
        result = build(data, receipt, "corrected")["draws"][2]
        self.assertEqual(2705091, result["totals"]["current_gross_cents"])
        self.assertEqual("DUPLICATE", next(row["state"] for row in result["decisions"] if row["claim_id"] == "Q03-05-D"))

    def test_proof_replay_and_exact_packaged_result(self):
        output = proof(self.scratch())
        self.assertEqual({"status": "unchanged", "file_replacements": 0, "generation": 2, "file_byte_identical": True},
                         output["replay"])
        self.assertEqual(output["baseline"]["draws"][:2], output["corrected"]["draws"][:2])
        self.assertEqual(output, json.loads((ROOT / "evidence/result.json").read_bytes()))

    def test_source_exhibits_are_line_addressable_and_independent_of_claims(self):
        src, _ = load(SAMPLE, "baseline")
        fixed, _ = load(SAMPLE, "corrected")
        result = make(src["invoice-lines"])
        self.assertEqual(result, make(fixed["invoice-lines"]))
        self.assertEqual(result, (ROOT / "exhibits.html").read_text(encoding="utf-8"))
        index = ExhibitIndex()
        index.feed(result)
        self.assertEqual(index.pages, {"E01", "E02", "E03", "E04"})
        self.assertEqual(16, len(index.lines))
        self.assertEqual("line-ME-003-01", index.lines["ME-003/01"])


if __name__ == "__main__":
    unittest.main()
