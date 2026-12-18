"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const modules = process.env.DRAW_NODE_MODULES ?? path.join(
  process.env.USERPROFILE, ".cache", "codex-runtimes", "codex-primary-runtime", "dependencies", "node", "node_modules",
);
const executablePath = process.env.DRAW_CHROMIUM ?? path.join(
  process.env.LOCALAPPDATA, "ms-playwright", "chromium_headless_shell-1259", "chrome-headless-shell-win64", "chrome-headless-shell.exe",
);
const { chromium } = require(path.join(modules, "playwright"));
const output = process.argv[2] ? path.resolve(process.argv[2]) : path.join(__dirname, "evidence");
const address = pathToFileURL(path.join(__dirname, "report.html")).href;
const checks = [];
const traffic = [];
const errors = [];

function check(name, observed, expected) {
  assert.deepEqual(observed, expected, name);
  checks.push(name);
}

async function open(browser, width, height) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, offline: true });
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.protocol !== "file:") traffic.push(url.protocol);
  });
  await page.goto(address, { waitUntil: "load" });
  return { page, context };
}

async function run() {
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({
    executablePath, headless: true,
    args: ["--disable-gpu", "--disable-background-networking", "--disable-component-update", "--no-pings"],
  });
  try {
    const desktop = await open(browser, 1440, 900);
    const page = desktop.page;
    check("corrected third draw on open", [await page.locator("#period").inputValue(), await page.locator("#profile").inputValue()],
      ["D03", "corrected"]);
    check("modeled corrected monetary values", await page.locator(".metric-value").allTextContents(),
      ["$25,012.10", "$27,050.91", "$2,038.81"]);
    check("concrete wrong-rate control", await page.locator("#case-amount").textContent(), "$320.00 potential net overstatement");
    check("three held claims after correction", await page.locator(".hold-item").count(), 3);
    check("held amount ties to source", await page.locator("#held-total").textContent(), "$20,975.80 excluded");
    check("line-level invoice exhibit anchor", await page.locator("#case-source").getAttribute("href"), "exhibits.html#line-ME-003-01");
    check("desktop layout fits", await page.evaluate(() => document.documentElement.scrollWidth), 1440);
    await page.screenshot({ path: path.join(output, "draw-controls.png"), animations: "disabled", scale: "device" });

    await page.getByRole("button", { name: "Electrical" }).click();
    check("approved electrical invoices include the signed credit", await page.locator("#detail-rows .number").allTextContents(),
      ["$2,800.77", "-$950.26"]);
    check("credit link opens original source exhibit line", await page.getByRole("link", { name: /CR-003/ }).getAttribute("href"),
      "exhibits.html#line-CR-003-01");
    await page.selectOption("#profile", "baseline");
    check("baseline net and hold updated", [await page.locator(".metric-value").first().textContent(),
      await page.locator("#held-total").textContent()], ["$13,491.93", "$33,775.99 excluded"]);
    await page.selectOption("#period", "D02");
    const prior = await page.locator(".metric-value").allTextContents();
    await page.selectOption("#profile", "corrected");
    check("second draw identical in both versions", await page.locator(".metric-value").allTextContents(), prior);
    check("second draw independently quoted", prior, ["$44,692.92", "$48,003.16", "$3,310.24"]);
    await page.locator("#case-source").click();
    check("original ductwork work code and signed amount", await page.locator("#line-ME-003-01 td").allTextContents(),
      ["ME-003/01", "2026-11-06", "020Base", "Ductwork and equipment setting", "1", "$12,800.19", "$12,800.19"]);
    await page.emulateMedia({ media: "print" });
    check("four individually printable exhibit sections", await page.locator("section.sheet").count(), 4);
    check("page breaks isolate each exhibit", await page.locator("#E03").evaluate((item) => getComputedStyle(item).breakAfter), "page");
    await desktop.context.close();

    const mobile = await open(browser, 390, 844);
    check("mobile document fits viewport", await mobile.page.evaluate(() => document.documentElement.scrollWidth), 390);
    const table = mobile.page.getByRole("region", { name: "Scrollable schedule of values" });
    await table.focus();
    check("wide schedule scroll remains keyboard focusable", await table.evaluate((item) =>
      document.activeElement === item && item.scrollWidth > item.clientWidth), true);
    await mobile.context.close();
    check("no external requests", traffic, []);
    check("no browser errors", errors, []);
    const png = fs.readFileSync(path.join(output, "draw-controls.png"));
    const dimensions = [png.readUInt32BE(16), png.readUInt32BE(20)];
    check("high-resolution buyer image", dimensions, [2880, 1800]);
    fs.writeFileSync(path.join(output, "browser-checks.json"), JSON.stringify({
      browser: "Chromium " + browser.version(), mode: "file:// offline --disable-gpu", dimensions, checks,
    }, null, 2) + "\n");
    console.log(checks.length + " draw visual and exhibit checks passed");
  } finally {
    await browser.close();
  }
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
