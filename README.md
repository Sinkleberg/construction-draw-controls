# Construction draw controls

![A construction schematic shows how correcting a fictional draw work code avoided a modeled 320 dollar overstatement.](evidence/cover.png)

[Open the interactive review](report.html) · [View the buyer preview](evidence/draw-controls.png) · [Open the printable invoice exhibits](exhibits.html) · [Inspect the structured evidence](evidence/result.json)

This fictional workshop fit-out has three monthly progress draws, four schedule-of-values lines, two approved change orders and one pending change. The model ties each claim to an original dated invoice line and keeps the first two modeled approvals locked.

## Verified draw bridge

| Modeled amounts (USD) | Draw 01 | Draw 02 | Draw 03 corrected |
| --- | ---: | ---: | ---: |
| Prior approved gross | $0.00 | $55,000.78 | $103,003.94 |
| Approved current gross | $55,000.78 | $48,003.16 | $27,050.91 |
| Current retainage | $3,787.56 | $3,310.24 | $2,038.81 |
| Current net | $51,213.22 | $44,692.92 | **$25,012.10** |
| Cumulative gross | $55,000.78 | $103,003.94 | $130,054.85 |
| Cumulative retainage | $3,787.56 | $7,097.80 | $9,136.61 |
| Cumulative net | $51,213.22 | $95,906.14 | $120,918.24 |

- **Wrong code, same invoice amount.** [ME-003 line 01 on E03](exhibits.html#line-ME-003-01) shows $12,800.19 of Mechanical work at 10% retainage. The submission instead coded it as Electrical at 7.5%. Both line limits could accommodate that allocation. It would have overstated the modeled net by $320.00 even though submitted gross stayed $48,026.71. The baseline held it. Correcting the code cleared the line without changing either prior draw.
- **Three held claims remain.** The $10,500.75 [ME-002 repeat](exhibits.html#line-ME-002-01) was already approved in Draw 02. The $2,675.05 [finish upgrade](exhibits.html#line-FI-004-01) belongs to a pending change. The $7,800.00 [extra finish bill](exhibits.html#line-FI-005-01) exceeds the $5,098.70 balance available when reviewed. Together they make up $20,975.80 of held claims.
- **Prior-period credit.** [CR-003 line 01 on E03](exhibits.html#line-CR-003-01) applies a $950.26 credit to the original Electrical invoice from Draw 02. Draw 03 carries the credit and recalculates cumulative retainage for its work code. The earlier approval record stays unchanged.

## Five-minute review

1. Open the report at Draw 03. Flip **Review** from **Corrected** to **As submitted**. The disputed line moves to the held section. Switch back and open its original E03 line to check code 020 and $12,800.19.
2. Select **Electrical** in the schedule. The drill-down shows the approved $2,800.77 change and the $950.26 credit. Compare the signed amounts with the current line gross of $1,850.51.
3. Switch to Draw 02 and toggle both review versions. Confirm $44,692.92 current net and the same prior snapshot. Return to Draw 03 and inspect the three held originals.
4. Run the acceptance tests. The same-total historical edit is rejected, and the repeated corrected review makes zero file replacements.

## Reproduce

Use Python 3.12+ and a pre-existing writable scratch directory outside `sample/`.

```text
python -B review.py proof --scratch <scratch-directory> --output <fresh-evidence-directory>
python -B exhibits.py --output <scratch-directory>/exhibits.html
python -B -m unittest -v
```

To create a persistent local review in a fresh scratch file:

```text
python -B review.py publish baseline --state <scratch-directory>/current.json
python -B review.py publish corrected --state <scratch-directory>/current.json
python -B review.py publish corrected --state <scratch-directory>/current.json
```

The last step prints `unchanged` with zero replacements. A corrected review can replace the baseline only after the first two fully detailed snapshots and independently recorded prior values match. To recapture the visual from the packaged data, run `node report-smoke.cjs <scratch-directory>` with existing Playwright and Chromium. Set `DRAW_NODE_MODULES` and `DRAW_CHROMIUM` if those tools are outside the default bundled Windows locations.

## Modeled assumptions

- Original source pages E01–E04 are print-ready HTML exhibits generated from the invoice CSV. Each original line has its own stable page and line reference. Use landscape printing.
- Money uses integer USD cents. Retainage is rounded half-up on cumulative approved gross by work code. The current retainage equals the newly calculated cumulative amount less the prior amount. A signed credit reduces that work code’s cumulative basis.
- Base allowances and individual approved change allowances are separate. A change must be approved and effective on the invoice date. Pending changes and full over-limit claims stay on hold. Credits point to accepted positive lines from an earlier draw and cannot exceed the amount available.
- The example uses staged CSV files, one writer and fixed draw windows. It does not release payments, waive liens, establish lender certification, or replace contract interpretation.

## Three buyer-ready sentences

- I can build a draw review that ties each claimed amount to a dated invoice line and reconciles prior, current, and cumulative values.
- In a fictional third draw, I caught an equal-total coding error that would have overstated the modeled net by $320.00 and kept duplicate, pending, and over-limit claims on hold.
- For a reporting pilot, I can make the evidence easy to trace and verify that a corrected revision preserves prior approvals and replays without extra writes.
