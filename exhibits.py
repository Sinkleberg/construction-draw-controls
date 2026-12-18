"""Render original fictional invoices as four stable, printable HTML exhibits."""

import argparse
from html import escape
from pathlib import Path

from model import load
from review import ROOT, SAMPLE


STYLES = """
:root{color-scheme:light;font:15px "Segoe UI",system-ui,sans-serif;color:#202c39}
body{max-width:930px;margin:25px auto;padding:0 15px;background:#f3f3f0}
a{color:#1a516d}.intro{margin:0 0 25px}
.sheet{border:1px solid #d8ddd9;padding:22px;background:white;margin:16px 0;min-width:0}
h1,h2,p{margin:0}p{margin-top:7px}h2{font-size:21px}.sub{color:#4b5d6c;font-size:13px}
table{width:100%;border-collapse:collapse;margin-top:18px;text-align:left;font-variant-numeric:tabular-nums}
th,td{padding:8px 6px;border-bottom:1px solid #dfe4e6;vertical-align:top}
th{background:#ecf3f4;font-size:12px}.n{text-align:right;white-space:nowrap}td{font-size:13px}
small{display:block;color:#495e68;margin-top:3px}tr:target{background:#fff2d7}
.table-wrap{overflow:auto}
@page{size:A4 landscape;margin:14mm}
@media print{body{max-width:none;margin:0;padding:0;background:white}.intro{display:none}
.sheet{break-after:page;margin:0;padding:0;border:0}.sheet:last-child{break-after:auto}
.table-wrap{overflow:visible}}
"""
PAGE_NAMES = {"E01": "September progress invoices", "E02": "October progress invoices",
              "E03": "November work and credit", "E04": "November finish invoices"}


def money(value):
    amount = abs(value)
    return ("-" if value < 0 else "") + f"${amount // 100:,}.{amount % 100:02d}"


def make(rows):
    groups = {page: [] for page in PAGE_NAMES}
    for row in rows:
        groups[row["page"]].append(row)
    pages = []
    for page, records in groups.items():
        lines = []
        for row in records:
            inv, line = escape(row["invoice_id"]), escape(row["line_no"])
            ref = inv + "/" + line
            note = row["credit_ref"] and "Credit against " + row["credit_ref"]
            tag = escape(row["change_id"] or "Base")
            description = escape(row["description"]) + (f'<small>{escape(note)}</small>' if note else "")
            lines.append(
                f'<tr id="line-{inv}-{line}" data-source-key="{ref}"><td><strong>{ref}</strong></td>'
                f'<td>{escape(row["bill_date"])}</td><td>{escape(row["code"])}<small>{tag}</small></td>'
                f'<td>{description}</td><td class="n">{row["qty"]}</td>'
                f'<td class="n">{money(row["rate_cents"])}</td><td class="n">{money(row["amount_cents"])}</td></tr>'
            )
        pages.append(
            f'<section id="{page}" class="sheet" aria-labelledby="title-{page}">'
            f'<h2 id="title-{page}">Exhibit {page} | {PAGE_NAMES[page]}</h2>'
            '<p class="sub">Fictional source invoice lines. Signed amounts in USD.</p>'
            '<div class="table-wrap"><table><thead><tr><th scope="col">Invoice / line</th>'
            '<th scope="col">Dated</th><th scope="col">Work code</th><th scope="col">Description</th>'
            '<th class="n" scope="col">Qty</th><th class="n" scope="col">Unit amount</th>'
            '<th class="n" scope="col">Line amount</th></tr></thead><tbody>'
            + "\n".join(lines) + "</tbody></table></div></section>"
        )
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width, initial-scale=1"><title>Fictional invoice exhibits</title><style>'
        + STYLES + '</style></head><body><header class="intro"><h1>Original invoice exhibits</h1>'
        '<p><a href="report.html">Back to draw review</a></p>'
        '<p>Print in landscape. The exhibit ID and invoice line identify each original record.</p></header><main>'
        + "\n".join(pages) + "</main></body></html>\n"
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=ROOT / "exhibits.html")
    args = cli.parse_args()
    source, _ = load(SAMPLE, "baseline")
    args.output.write_text(make(source["invoice-lines"]), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
