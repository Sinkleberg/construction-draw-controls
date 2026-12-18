"use strict";

const data = window.DRAW_REVIEW;
const q = (id) => document.getElementById(id);
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const money = (cents) => usd.format(cents / 100);
const rate = (bps) => (bps / 100).toFixed(1).replace(/\.0$/, "") + "%";
const monthEnd = (value) => new Intl.DateTimeFormat("en-US", {
  year: "numeric", month: "long", day: "numeric", timeZone: "UTC",
}).format(new Date(value + "T00:00:00Z"));
const SCHEDULE = ["authorized_cents", "prior_gross_cents", "current_gross_cents", "current_retainage_cents",
  "current_net_cents", "cumulative_gross_cents"];
let selectedCode = null;
const HOLD_NAMES = {
  DUPLICATE: "Prior line billed again", MISCODED: "Wrong work code",
  PENDING_CHANGE: "Pending change", OVERBILL: "Over authorized balance",
  AMOUNT_MISMATCH: "Original amount differs", OUTSIDE_WINDOW: "Outside draw window",
  CREDIT_CONTROL: "Credit needs review", MISSING_SOURCE: "Missing original",
};

function make(tag, text, css) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (css) node.className = css;
  return node;
}

function metric(name, value) {
  const box = make("div", undefined, "metric");
  box.append(make("p", name, "metric-label"), make("strong", money(value), "metric-value"));
  return box;
}

function scheduleRow(values, label, meta, action) {
  const row = make("tr");
  const head = make("th", action ? undefined : label);
  head.scope = "row";
  if (action) {
    const button = make("button", label, "code-button");
    button.id = "scope-" + values.code;
    button.type = "button";
    button.setAttribute("aria-controls", "invoice-detail");
    button.setAttribute("aria-expanded", String(selectedCode === values.code));
    button.addEventListener("click", action);
    head.append(button);
  }
  if (meta) head.append(make("span", meta, "scope-meta"));
  row.append(head, ...SCHEDULE.map((key) => make("td", money(values[key]), "number")));
  return row;
}

function anchor(key) {
  return "exhibits.html#line-" + key.replace("/", "-");
}

function heldCard(row) {
  const box = make("article", undefined, "hold-item");
  box.append(make("h3", HOLD_NAMES[row.state]), make("strong", money(row.claimed_cents)));
  const description = make("p");
  if (row.source) {
    const source = make("a", row.key + " · " + row.source.page);
    source.href = anchor(row.key);
    description.append(source);
  } else description.textContent = row.key;
  box.append(description);
  return box;
}

function sourceDetails(review) {
  const panel = q("invoice-detail");
  const work = review.schedule.find((row) => row.code === selectedCode);
  panel.hidden = !work;
  if (!work) return;
  q("detail-title").textContent = work.scope + " invoice lines";
  q("detail-note").textContent = review.draw + " approved original amounts · " + money(work.current_gross_cents) + " total";
  const rows = review.decisions.filter((row) => row.state === "APPROVED" && row.source.code === selectedCode);
  q("detail-rows").replaceChildren(...rows.map((item) => {
    const row = make("tr");
    const ref = make("th");
    ref.scope = "row";
    const link = make("a", item.key + " · " + item.source.page, "text-link");
    link.href = anchor(item.key);
    ref.append(link);
    row.append(ref, make("td", item.source.bill_date), make("td", item.source.change_id || "Base allowance"),
      make("td", money(item.source.amount_cents), "number"));
    return row;
  }));
}

function draw() {
  const mode = q("profile").value;
  const period = q("period").value;
  const review = data[mode].draws.find((entry) => entry.draw === period);
  const totals = review.totals;
  q("period-caption").textContent = period + " · Through " + monthEnd(review.through_date);
  q("metrics").replaceChildren(metric("Modeled net this draw", totals.current_net_cents),
    metric("Approved current gross", totals.current_gross_cents), metric("Current retainage", totals.current_retainage_cents));
  q("schedule-note").textContent = money(totals.approved_change_cents) + " in approved changes · " +
    money(totals.pending_change_cents) + " pending · Cumulative net " + money(totals.cumulative_net_cents);
  q("schedule").replaceChildren(...review.schedule.map((row) =>
    scheduleRow(row, row.scope, row.code + " · " + rate(row.retainage_bps) + " retainage", () => {
      selectedCode = selectedCode === row.code ? null : row.code;
      draw();
      q("scope-" + row.code).focus();
    })));
  sourceDetails(review);
  q("totals").replaceChildren(scheduleRow(totals, "Total"));
  const blocked = review.decisions.filter((row) => row.state !== "APPROVED");
  q("held-total").textContent = money(totals.held_cents) + " excluded";
  q("held").replaceChildren(...(blocked.length ? blocked.map(heldCard) : [make("p", "No held claims in this draw.")]));
}

if (data?.schema_version === 1) {
  const caseFile = data.correction;
  q("case-amount").textContent = money(caseFile.net_overstatement_cents) + " potential net overstatement";
  q("case-detail").textContent = caseFile.invoice_line + " (" + money(caseFile.same_line_cents) + ") moved from " +
    caseFile.claimed_scope + " at " + rate(caseFile.claimed_bps) + " to " + caseFile.expected_scope + " at " +
    rate(caseFile.expected_bps) + ". Submitted gross stayed " + money(data.corrected.draws[2].totals.submitted_cents) + ".";
  const source = q("case-source");
  source.href = anchor(caseFile.invoice_line);
  source.textContent = "Open " + caseFile.page + " · " + caseFile.invoice_line;
  q("lock-status").textContent = data.review.frozen_prior_draws + " prior modeled approvals unchanged · " +
    data.replay.file_replacements + " file replacements on replay";
  draw();
  for (const id of ["profile", "period"]) q(id).addEventListener("change", () => { selectedCode = null; draw(); });
} else {
  q("error").hidden = false;
  q("error").textContent = "Saved draw evidence is unavailable.";
}
