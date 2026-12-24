/* Uses the site like a person would and checks what really changed on the server.

   Needs the demo server (invented data, never the real one) and Playwright:
     DATA_DIR=/tmp/kd KAIRO_ENV_FILE=/dev/null KAIRO_FAKE_NOW=2026-12-17T10:05 BRAIN_ENABLED=false python scripts/demo.py
     ... the same variables plus PORT=8431 ... python -m app.main
     node scripts/ui_check.cjs [http://127.0.0.1:8431] */
const { chromium } = require("playwright");
const U = process.argv[2] || "http://127.0.0.1:8431";
let bad = 0;
const ok = (what, pass, more = "") => { if (!pass) bad++; console.log(`${pass ? "ok  " : "FAIL"} ${what}${pass ? "" : "  " + more}`); };

(async () => {
  const b = await chromium.launch();
  const c = await b.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, locale: "ro-RO", timezoneId: "Europe/Bucharest", reducedMotion: "reduce" });
  const get = async (u) => (await c.request.get(U + u)).json();
  const today = () => get("/api/today");
  const p = await c.newPage();
  p.setDefaultTimeout(4000);
  await p.clock.setFixedTime(new Date("2026-12-17T10:05:20+02:00"));
  p.on("pageerror", (e) => ok("no page errors", false, e.message));
  const toast = async () => { const t = p.locator(".toast"); await t.waitFor(); return t.innerText(); };
  const step = async (name, fn) => { try { await fn(); } catch (e) { ok(name, false, e.message.split("\n").slice(0, 3).join(" ")); await p.goto(U + "/"); } };

  await step("login", async () => {
    await p.goto(U + "/");
    for (const d of "1234") await p.click(`.pad button:text-is("${d}")`);
    await p.waitForFunction(() => document.querySelector(".pinpad .err").textContent);
    ok("a wrong PIN is refused in words", /PIN/.test(await p.innerText(".pinpad .err")));
    for (const d of "0000") await p.click(`.pad button:text-is("${d}")`);
    await p.waitForSelector(".arc svg");
    ok("the right PIN opens the day", true);
  });

  await step("tick and undo", async () => {
    const id = (await today()).next.id, state = async () => (await today()).day.items.find((x) => x.id === id).state;
    await p.click(".next-do .primary");
    await toast();
    ok("Făcut closes the plan", (await state()) === "done", await state());
    await p.click(".toast button");
    await p.waitForTimeout(500);
    ok("Anulează opens it again", (await state()) === "planned", await state());
  });

  await step("move a plan", async () => {
    const n = (await today()).next;
    await p.click('.next-do .btn:text-is("Mută")');
    await p.click('dialog .btn:text-is("+1 oră")');
    await p.waitForSelector("dialog", { state: "detached" });
    const after = (await today()).day.items.find((x) => x.id === n.id);
    ok("+1 oră counts from the plan's own hour", after.time === `${String(+n.time.slice(0, 2) + 1).padStart(2, "0")}${n.time.slice(2)}`, `${n.time} → ${after.time}`);
    const tokens = (await today()).tokens_left;
    await p.waitForTimeout(400);
    await p.click('.plan-body:has-text("cycling")');
    await p.click('dialog .btn:text-is("+30 min")');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("more than an hour ahead, moving costs nothing", (await today()).tokens_left === tokens, `${tokens} → ${(await today()).tokens_left}`);
  });

  await step("add, edit, delete money", async () => {
    await p.click('.tabbar .tab:has-text("Bani")');
    const top = async () => (await get("/api/finance/overview?period=month")).transactions[0];
    const total = async () => (await get("/api/finance/overview?period=month")).total_minor;
    const before = await total();
    await p.click('.page-head .btn');
    await p.click('dialog .btn.primary');
    ok("no amount, no entry", /sum/.test(await p.innerText("dialog .err")));
    await p.fill(".amount-field input", "1.234,50");
    await p.fill('dialog .input', "scaun de birou");
    await p.click('dialog .btn.primary');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("1.234,50 is read the Romanian way", (await top()).amount_minor === 123450, JSON.stringify(await top()));
    await p.click('.lines .line:has-text("Scaun de birou")');
    await p.fill(".amount-field input", "200");
    await p.click('dialog .chip:text-is("Revolut")');
    await p.click('dialog .btn.primary');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("amount and account can be corrected", (await top()).amount_minor === 20000 && (await top()).account === "Revolut");
    await p.waitForTimeout(400);
    await p.click('.lines .line:has-text("Scaun de birou")');
    await p.click('dialog .btn:has-text("Șterge")');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("deleting puts the total back", (await total()) === before, `${before} ${await total()}`);
    await p.click('.toast button:has-text("Anulează")');
    await p.waitForTimeout(400);
    ok("and Anulează brings it back", (await top()).amount_minor === 20000);
  });

  await step("accounts", async () => {
    await p.click('.lines .line:has-text("Revolut") >> nth=0');
    await p.fill(".amount-field input", "1000");
    await p.click('dialog .btn.primary');
    await p.waitForSelector("dialog", { state: "detached" });
    const acc = async (n) => (await get("/api/finance/overview?period=month")).accounts.find((a) => a.name === n).balance_minor;
    ok("a balance can be corrected", (await acc("Revolut")) === 100000);
    const cash = await acc("Cash");
    await p.waitForTimeout(400);
    await p.click('.lines .line:has-text("Revolut") >> nth=0');
    await p.click('dialog .seg button:has-text("Mută")');
    await p.fill(".amount-field input", "250");
    await p.click('dialog .chip:text-is("Cash")');
    await p.click('dialog .btn.primary');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("money moves between accounts", (await acc("Revolut")) === 75000 && (await acc("Cash")) === cash + 25000);
    await p.fill(".search input", "benzina");
    await p.waitForTimeout(600);
    const seen = await p.locator(".lines h3.day ~ button .t, .lines li > button.line .t").allInnerTexts();
    ok("search ignores diacritics and case", (await p.locator('.line:has-text("Benzină")').count()) > 0, seen.slice(-3).join());
  });

  await step("sell from stock", async () => {
    await p.goto(U + "/bani/pokemon");
    const left = async () => (await get("/api/finance/project/pokemon"));
    const q = (await left()).items[0].qty_remaining;
    await p.click('.btn:has-text("Am vândut")');
    await p.fill(".amount-field input", "320");
    await p.click('dialog .seg button:has-text("pe drum")');
    await p.click('dialog .btn.primary');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("a sale takes one from stock and waits for the money", (await left()).items[0].qty_remaining === q - 1 && (await left()).pending_minor === 32000, JSON.stringify((await left()).pending_minor));
    await p.click('.btn:has-text("Au venit")');
    await toast(); await p.waitForTimeout(300);
    ok("Au venit settles it", (await left()).pending_minor === 0);
  });

  await step("journal", async () => {
    await p.click('.tabbar .tab:has-text("Jurnal")');
    for (const d of "0000") await p.click(`.pad button:text-is("${d}")`);
    await p.fill(".writer textarea", "Am început să scriu ceva");
    await p.reload();
    await p.waitForSelector(".writer textarea");
    ok("a draft survives closing the app", (await p.inputValue(".writer textarea")) === "Am început să scriu ceva");
    await c.request.post(U + "/api/journal/lock");
    await p.click('.writer .btn.primary');
    await p.waitForSelector(".pad");
    ok("a lock that came meanwhile asks for the PIN", true);
    for (const d of "0000") await p.click(`.pad button:text-is("${d}")`);
    await p.waitForSelector(".writer textarea");
    ok("and the text is still there", (await p.inputValue(".writer textarea")) === "Am început să scriu ceva");
    await p.click('.writer .btn.primary');
    await p.waitForFunction(() => !document.querySelector(".writer textarea").value);
    const day = await get("/api/journal/day/2026-12-17");
    ok("Salvează keeps it", day.entries.some((e) => e.text === "Am început să scriu ceva"));
    await p.click('.days button:has-text("Am început")');
    await p.click('.entry .link');
    await p.fill("dialog textarea", "Am terminat de scris");
    await p.click('dialog .btn.primary');
    await p.waitForSelector("dialog", { state: "detached" });
    await p.waitForSelector('.entry:has-text("Am terminat")');
    ok("an entry can be changed", true);
    await p.click('.entry .link');
    await p.click('dialog .danger-text'); await p.click('dialog .danger-text');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("and deleted, after asking once", !(await get("/api/journal/day/2026-12-17")).entries.some((e) => /Am terminat/.test(e.text)));
    await p.goBack();
    await p.waitForSelector(".days");
    ok("Back returns to the list", true);
  });

  await step("habits and settings", async () => {
    await p.click('.tabbar .tab:has-text("Tu")');
    await p.click('.habits button:has-text("Sală")');
    await p.click('dialog .toggle');
    await p.waitForTimeout(400);
    ok("a habit becomes strict", (await get("/api/you")).habits.find((h) => h.title === "Sală").strict === 1);
    await p.fill('dialog input[type=time]', "19:15");
    await p.click('dialog .btn:has-text("Schimbă ora")');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("and gets another hour", (await get("/api/you")).habits.find((h) => h.title === "Sală").at === "19:15");
    await p.goto(U + "/tu/setari");
    await p.click('summary:has-text("Ritualuri")');
    await p.fill('.ritual input >> nth=0', "07:40"); await p.locator('.ritual input >> nth=0').blur();
    await p.waitForTimeout(400);
    ok("the morning briefing has its own hour", (await get("/api/settings")).rituals.morning === "07:40");
    await p.click('summary:has-text("Cât insistă")');
    await p.click('.stepper >> nth=0 >> button >> nth=1');
    await p.waitForTimeout(400);
    ok("steppers save", (await get("/api/settings")).prefs.find((x) => x.key === "postpone_tokens_per_day").value === 3);
    await p.click('.seg button:text-is("Luminos")');
    ok("the light theme applies", (await p.evaluate(() => document.documentElement.dataset.theme)) === "light");
    await p.reload(); await p.waitForSelector(".seg");
    ok("and stays", (await p.evaluate(() => document.documentElement.dataset.theme)) === "light");
  });

  await step("conversation", async () => {
    await p.goto(U + "/");
    await p.waitForSelector(".arc svg");
    await p.evaluate(() => window.dispatchEvent(new CustomEvent("kairo:talk", { detail: "text" })));
    await p.fill(".composer textarea", "am dat 45 pe filament");
    await p.click('.composer .round');
    await p.waitForSelector('.msg.mine:has-text("am dat 45 pe filament") >> nth=-1');
    await p.waitForFunction(() => !document.querySelector(".typing"));
    const mine = await p.locator('.msg.mine .msg-body:text-is("am dat 45 pe filament")').count();
    ok("a sentence is noted once and answered", mine === 1 && /45/.test(await p.locator(".msg:not(.mine)").last().innerText()), String(mine));
    await p.click('.talk-top .icon-btn');
    ok("the conversation closes", (await p.locator(".talk").count()) === 0);
  });

  await step("offline", async () => {
    await p.goto(U + "/bani"); await p.waitForSelector(".worth-n");
    await p.route("**/api/**", (r) => r.abort());
    await p.click('.page-head .btn');
    await p.fill(".amount-field input", "10");
    await p.click('dialog .btn.primary');
    await p.waitForSelector("dialog .err");
    ok("without a connection it says so and keeps what was typed", /Nu ajung/.test(await p.innerText("dialog .err")) && (await p.inputValue(".amount-field input")) === "10");
    await p.unroute("**/api/**");
  });

  await step("what Kairo noticed", async () => {
    await p.goto(U + "/"); await p.waitForSelector(".seen li");
    const first = await p.locator(".seen b").first().innerText();
    await p.locator(".seen .icon-btn").first().click();
    await p.waitForTimeout(500);
    ok("a hidden card leaves the page", (await p.locator(".seen b").first().innerText()) !== first);
    await p.waitForSelector('.seen .chip:text-is("Da, fă-o singur")');
    await p.click('.seen .chip:text-is("Da, fă-o singur")');
    await p.waitForTimeout(500);
    ok("one tap turns a gesture into a house rule", (await get("/api/home")).rules.some((r) => /22:/.test(r.when) && /film/.test(r.does)));
  });

  await step("lists", async () => {
    const list = async () => (await get("/api/lists")).lists[0];
    await p.goto(U + "/azi/liste");
    await p.locator(".list-add input").first().fill("mere, pere");
    await p.keyboard.press("Enter");
    await p.waitForSelector('.plan:has-text("pere")');
    ok("two things typed are two lines", (await list()).items.some((i) => i.text === "mere"));
    await p.click('[aria-label="Bifează: mere"]');
    await p.waitForSelector('[aria-label="Pune înapoi: mere"]');
    ok("a tap ticks it off", (await list()).items.find((i) => i.text === "mere").done);
  });

  await step("search", async () => {
    await p.goto(U + "/azi/cauta");
    await p.fill(".search input", "chirie");
    await p.waitForTimeout(500);
    await p.fill(".search input", "andrei");
    await p.click('.line:has-text("Ziua lui Andrei")');
    await p.waitForSelector('h1:text-is("Tu")');
    ok("a result opens its page", true);
  });

  await step("bills and orders", async () => {
    await p.goto(U + "/bani");
    await p.click('.line:has-text("Chirie")');
    await p.click('dialog .btn.primary');
    await p.waitForSelector("dialog", { state: "detached" });
    ok("a paid bill moves to next month", (await get("/api/finance/overview?period=month")).bills.find((x) => x.name === "Chirie").next_date === "2027-01-18");
    await p.goto(U + "/bani/print3d");
    await p.click('.line:has-text("Vlad") .btn');
    await p.waitForTimeout(500);
    const pr = await get("/api/finance/project/print3d");
    ok("a delivered order becomes a sale", pr.sales.some((x) => /organizator/i.test(x.name)) && !pr.orders.some((o) => /Vlad/.test(o.label)));
  });

  await step("house rules and the recap", async () => {
    await p.goto(U + "/tu/casa");
    await p.click('[role=switch][aria-label="Print gata"]');
    await p.waitForTimeout(400);
    ok("a rule switches off", (await get("/api/home")).rules.find((r) => r.title === "Print gata").active === false);
    await p.goto(U + "/tu/cifre"); await p.waitForSelector(".tally li");
    await p.click('.seg button:text-is("Anul")');
    await p.click('.year-bars button >> nth=10');
    await p.waitForSelector('h1:text-is("Noiembrie")');
    ok("a month of the year opens", true);
  });

  // laptop: keyboard
  await step("keyboard", async () => {
    const d = await c.newPage();
    await d.setViewportSize({ width: 1440, height: 900 });
    await d.goto(U + "/"); await d.waitForSelector(".talk.docked");
    await d.focus(".side-link >> nth=1"); await d.keyboard.press("Space");
    await d.waitForSelector(".worth-n");
    ok("Space on a focused button presses that button", (await d.locator(".voice-bar, .talk .err").count()) === 0);
    await d.evaluate(() => document.activeElement.blur()); await d.keyboard.press("Space");
    await d.waitForSelector(".voice-bar, .talk .err");
    ok("Space on nothing starts talking", true);
    await d.close();
  });

  for (const vp of [{ width: 320, height: 640 }, { width: 768, height: 1024 }, { width: 1100, height: 800 }]) {
    const d = await c.newPage(); await d.setViewportSize(vp);
    for (const u of ["/", "/bani", "/bani/pokemon", "/jurnal", "/tu", "/tu/setari", "/tu/casa", "/tu/cifre", "/azi/liste", "/azi/cauta", "/bani/print3d"]) {
      await d.goto(U + u); await d.waitForTimeout(250);
      const o = await d.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      if (o > 0) ok(`${u} fits ${vp.width}px`, false, `+${o}px`);
    }
    await d.close();
  }
  await b.close();
  console.log(bad ? `${bad} failed` : "all good");
  process.exit(bad ? 1 : 0);
})();
