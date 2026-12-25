// Browser walk-through with Playwright. Usage: node ui_check.js <outdir> <dicom> <png>
const { chromium } = require("playwright");
const [out, dicom, png] = process.argv.slice(2);
const B = "http://127.0.0.1:8000";
const errors = [];
const log = (m) => console.log("•", m);
(async () => {
  const browser = await chromium.launch();
  const mk = async (vp = { width: 1440, height: 900 }) => {
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1 });
    const p = await ctx.newPage();
    p.on("pageerror", (e) => errors.push("pageerror: " + e.message));
    p.on("console", (m) => m.type() === "error" && !/401 \(Unauthorized\)/.test(m.text()) && errors.push("console: " + m.text()));
    p.on("response", (r) => r.status() >= 500 && errors.push("HTTP " + r.status() + " " + r.url()));
    return p;
  };
  const login = async (p, email) => {
    await p.goto(B + "/#/login"); await p.fill('input[type=email]', email); await p.fill('input[type=password]', "Demo#12345");
    await p.click('button[type=submit]'); await p.waitForSelector(".sidebar");
  };
  // public
  let p = await mk();
  await p.goto(B + "/"); await p.waitForSelector(".hero"); await p.screenshot({ path: out + "/01-landing.png" }); log("landing ok");
  await p.goto(B + "/#/doctors"); await p.waitForSelector(".dcard"); log("public doctor directory: " + (await p.locator(".dcard").count()) + " doctors");
  // patient
  await login(p, "patient@demo.local");
  await p.screenshot({ path: out + "/02-patient-dashboard.png" });
  await p.goto(B + "/#/upload"); await p.waitForSelector(".dropzone");
  await p.fill('input[placeholder^="e.g."]', "Browser test chest scan");
  await p.setInputFiles('input[type=file]', [dicom, png]);
  await p.waitForSelector(".fileitem");
  await p.locator("select").nth(1).selectOption({ label: "CT" });
  const docOpt = await p.locator("select").nth(2).locator("option").allTextContents(); log("doctor options: " + docOpt.join(" | "));
  await p.locator("select").nth(2).selectOption({ label: "Dr. Demo Radiologist · Radiology" });
  await p.screenshot({ path: out + "/03-upload.png", fullPage: true });
  await p.click("text=Submit case");
  await p.waitForSelector(".page-head h1:has-text('Browser test')", { timeout: 15000 });
  const code = (await p.locator(".page-head .mono").first().textContent()).trim(); log("case created " + code);
  await p.waitForSelector("text=Urgency classification model is not currently available.", { timeout: 20000 });
  log("patient sees explicit 'urgency model unavailable' message");
  await p.waitForSelector(".badge:has-text('Awaiting Doctor')", { timeout: 15000 }); log("status reached Awaiting Doctor");
  await p.screenshot({ path: out + "/04-patient-case.png", fullPage: true });
  await p.click("text=Open viewer"); await p.waitForSelector(".viewer .stage img[src]", { timeout: 10000 });
  await p.waitForTimeout(500); await p.screenshot({ path: out + "/05-patient-viewer.png" }); log("viewer renders DICOM");
  await p.keyboard.press("Escape");
  // doctor
  const d = await mk(); await login(d, "dr.radiology@demo.local");
  await d.screenshot({ path: out + "/06-doctor-dashboard.png" });
  await d.goto(B + "/#/queue"); await d.waitForSelector("tbody tr"); await d.screenshot({ path: out + "/07-doctor-queue.png" });
  await d.click("tbody tr >> nth=0"); await d.waitForSelector(".ws"); await d.waitForSelector(".viewer .stage img[src]", { timeout: 10000 });
  await d.click("text=Start review"); await d.waitForSelector("button:has-text('Confirm assessment')");
  // viewer interactions
  const stage = d.locator(".viewer .stage").first(); const box = await stage.boundingBox();
  await stage.hover(); await d.mouse.wheel(0, -300);
  await d.click("button[title='Window/Level']"); await d.mouse.move(box.x + 200, box.y + 200); await d.mouse.down(); await d.mouse.move(box.x + 260, box.y + 230, { steps: 5 }); await d.mouse.up();
  await d.click("button[title='Measure']"); await d.mouse.click(box.x + 150, box.y + 150); await d.mouse.click(box.x + 300, box.y + 200);
  await d.waitForTimeout(500);
  const hud = await d.locator(".hud").first().textContent(); log("viewer HUD: " + hud);
  await d.screenshot({ path: out + "/08-doctor-workspace.png" });
  await d.click("button[title='Compare']"); await d.waitForTimeout(800); log("compare panes: " + await d.locator(".pane").count());
  await d.click("button[title='Compare']");
  const ta = d.locator(".docbox textarea");
  await ta.nth(0).fill("Synthetic phantom image. No abnormality can be inferred."); await ta.nth(1).fill("Test assessment by browser check.");
  await d.click("button:has-text('Confirm assessment')"); await d.waitForSelector(".toast:has-text('confirmed')");
  await d.click("button:has-text('Generate report')"); await d.waitForSelector(".pdfview", { timeout: 10000 }); await d.keyboard.press("Escape");
  await d.click("button:has-text('Publish to patient')"); await d.click(".modal button:has-text('Publish')");
  await d.waitForSelector("button:has-text('Complete case')", { timeout: 10000 }); log("report published by doctor");
  // patient sees report
  await p.reload(); await p.waitForSelector("text=Doctor's report", { timeout: 10000 }); await p.screenshot({ path: out + "/09-patient-report.png", fullPage: true }); log("patient sees published report");
  await d.click("button:has-text('Complete case')"); await d.click(".modal button:has-text('Complete')"); await d.waitForTimeout(800);
  // hospital
  const h = await mk(); await login(h, "hospital@demo.local");
  await h.waitForSelector(".card.stat"); await h.screenshot({ path: out + "/10-hospital-dashboard.png", fullPage: true });
  await h.goto(B + "/#/hospital/doctors"); await h.waitForSelector("tbody tr"); await h.screenshot({ path: out + "/11-hospital-doctors.png" });
  await h.goto(B + "/#/hospital/analytics"); await h.waitForSelector(".chart"); await h.screenshot({ path: out + "/12-hospital-analytics.png", fullPage: true });
  await h.goto(B + "/#/hospital/cases"); await h.waitForTimeout(800);
  log("hospital case rows: " + await h.locator("tbody tr").count() + " (patient did not tick institutional consent, so 0 expected)");
  // mobile
  const m = await mk({ width: 390, height: 800 }); await m.goto(B + "/"); await m.waitForSelector(".hero"); await m.screenshot({ path: out + "/13-mobile-landing.png" });
  await login(m, "patient@demo.local"); await m.goto(B + "/#/cases"); await m.waitForSelector(".card"); await m.screenshot({ path: out + "/14-mobile-cases.png" });
  const overflow = await m.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2); log("mobile horizontal overflow: " + overflow);
  await browser.close();
  console.log(errors.length ? "\nERRORS:\n" + [...new Set(errors)].join("\n") : "\nNo console/page/5xx errors.");
})().catch((e) => { console.error("FAILED:", e.message); console.log([...new Set(errors)].join("\n")); process.exit(1); });
