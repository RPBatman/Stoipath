// Phone checks on the demo build (tools/make_demo.py), with screenshots written to a temporary folder.
// Usage: (cd cytology-quiz/demo && python3 -m http.server 8766 --bind 127.0.0.1 &) ; node tests/phone.js
const { chromium, devices } = require('playwright');
const { loadCases, unseal } = require('./lib.js');
const DEMO = require('path').resolve(__dirname, '..', 'demo'), URL = process.env.DEMO_URL || 'http://127.0.0.1:8766/index.html';
const SHOT = require('fs').mkdtempSync(require('path').join(require('os').tmpdir(), 'cytoquiz-')) + '/';
const W = loadCases(DEMO + '/cases.js');
let fails = 0, checks = 0;
const ok = (c, w) => { checks++; if (!c) { fails++; console.log('  FAIL: ' + w); } };
(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices['iPhone 13'] });
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', e => errs.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  page.on('requestfailed', r => errs.push('requestfailed: ' + r.url()));
  await page.goto(URL);
  const noOverflow = async what => ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'no sideways scrolling: ' + what);
  ok(await page.locator('#chCard').isVisible(), 'challenge card on the demo');
  console.log('  ' + (await page.locator('#chText').innerText()).slice(0, 90));
  await noOverflow('setup'); await page.screenshot({ path: SHOT + 'p1-setup.png' });
  const hdr = async what => { const h = await page.evaluate(() => document.querySelector('header').getBoundingClientRect().height); ok(h <= 70, `header at most 70 px high (${what}): ${h}`); };
  await hdr('setup');
  // practice: the first case with a typed step, by its own reference category and diagnosis
  await page.selectOption('#selN', '0');
  await page.evaluate(() => { Math.random = () => 0.999; });      // keep the listed order
  await page.click('#btnStart'); await page.waitForSelector('#vCase:not(.hidden)');
  const caseNow = async () => { await page.waitForFunction(() => document.querySelector('#mainImg').naturalWidth > 0); const src = await page.getAttribute('#mainImg', 'src'); return W.CASES.find(c => c.pre[0] === src); };
  let c = await caseNow();
  while (c.cat && unseal(c).cat_is_dx) { await page.locator('#btnSkip').tap(); await page.locator('#btnNext').tap(); c = await caseNow(); }   // a case where the category is the diagnosis has nothing to type
  const h = unseal(c);
  await noOverflow('case'); await page.screenshot({ path: SHOT + 'p2-case.png' });
  const box = await page.locator('#viewer').boundingBox();
  ok(box.width > 300 && box.height > 250, 'viewer is usable on a phone: ' + JSON.stringify(box));
  const z0 = await page.evaluate(() => document.querySelector('#vinfo').textContent);
  await page.locator('#zIn').tap();
  const z1 = await page.evaluate(() => document.querySelector('#vinfo').textContent);
  ok(z0 !== z1, 'zoom button works: ' + z0 + ' -> ' + z1);
  await page.setViewportSize({ width: 390, height: 500 });       // the keyboard opening must not reset the zoom
  const z2 = await page.evaluate(() => document.querySelector('#vinfo').textContent);
  ok(z1 === z2, 'zoom kept when the window shrinks: ' + z2);
  await page.setViewportSize({ width: 390, height: 664 });
  if (await page.locator('#btnCat').count()) {
    ok(!(await page.locator('#txtDx').count()), 'the category comes first on the phone');
    await page.locator('#choices button').nth(W.QUIZ_META.options[c.reporting_system].indexOf(h.answer_category)).tap(); await page.locator('#btnCat').tap();
    await page.screenshot({ path: SHOT + 'p2b-locked.png', fullPage: true });
  }
  ok(await page.evaluate(() => { const i = document.querySelector('#txtDx'); return !!i && parseFloat(getComputedStyle(i).fontSize) >= 16; }), 'text box font is 16 px or more (no zoom on focus)');
  await page.fill('#txtDx', h.answer_diagnosis); await page.locator('#btnTyped').tap();
  ok((await page.locator('#typedVerdict').innerText()).includes('Matches'), 'reference diagnosis typed on the phone is marked a match');
  for (let g = 0; g < 8 && !(await page.locator('#revealBox').count()); g++) {
    if (await page.locator('#btnDx').count()) { await page.locator('#btnDx').tap(); if (await page.locator('#btnDx').count()) await page.locator('#btnDx').tap(); }
    else if (await page.locator('#btnFollow').count()) { await page.screenshot({ path: SHOT + 'p3-follow.png', fullPage: true }); await page.locator('#btnNoFollow').tap(); }
  }
  ok(await page.locator('#revealBox').isVisible(), 'reveal reached on the phone');
  await hdr('with the points of the session');
  await noOverflow('reveal'); await page.screenshot({ path: SHOT + 'p4-reveal.png', fullPage: true });
  await page.locator('#btnEnd').tap();
  ok(await page.locator('#vStats').isVisible(), 'results page'); await noOverflow('results');
  await page.screenshot({ path: SHOT + 'p5-stats.png', fullPage: true });
  // challenge
  // challenge: case 1 is driven through its steps in the order of the page (the category, locked; then the typed diagnosis, or the reference where the category is the diagnosis).
  // Where the week's case 1 has no category, the cases after it are driven too, until one with a category has been: the category step on the phone is shown on every run.
  await page.locator('#btnHome').tap(); await page.locator('#btnChallenge').tap(); await page.waitForSelector('#vCase:not(.hidden)');
  const chSt = () => page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')));
  const has = sel => page.locator(sel).count().then(n => n > 0), shown = sel => page.locator(sel).isVisible();
  const st0 = await chSt(), wk = Object.keys(st0)[0], chIds = st0[wk].ids;
  let drovecat = false;
  for (let i = 0; i < chIds.length && !drovecat; i++) {
    const cc = W.CASES.find(x => x.id === chIds[i]), hh = unseal(cc), opts = cc.cat ? W.QUIZ_META.options[cc.reporting_system] : null, typedAsked = !(cc.cat && hh.cat_is_dx);
    const rec = async () => { const s = (await chSt())[wk]; return s.done[cc.id] || s.open[cc.id] || {}; };
    const tag = `challenge case ${i + 1} (${cc.id})`;
    ok((await page.locator('#caseNo').innerText()).includes(`Case ${i + 1} of ${chIds.length}`), `${tag}: on the screen`);
    const later = async () => (await Promise.all(['#txtDx', '#stepDx', '#refBox', '#verdicts', '#revealBox'].map(has))).some(Boolean);
    if (cc.cat) {
      ok(await shown('#stepCat') && await shown('#btnCat') && (await page.locator('#catH').innerText()).startsWith('Step 1 · Reporting category') && !(await later()),
        `${tag}: the category comes first on the phone, and nothing of a later step is in the page`);
      await page.locator('#choices button').first().tap(); await page.locator('#btnCat').tap();
      ok((await page.locator('#catH').innerText()).endsWith('· locked') && (await page.locator('#choices button.sel').getAttribute('data-v')) === opts[0] && !(await has('#btnCat')),
        `${tag}: the category is locked with the choice tapped`);
      ok((await rec()).cat === opts[0] || (await rec()).chose === opts[0], `${tag}: the category is stored at once: ` + JSON.stringify(await rec()));
      if (typedAsked) ok(!(await has('#verdicts')) && !(await has('#choices .mk')) && !(await has('#refBox')), `${tag}: no mark of the category before the reference`);
      await page.screenshot({ path: SHOT + `p6-challenge-${i + 1}-cat.png`, fullPage: true });
      drovecat = true;
    }
    if (typedAsked) {
      ok(await shown('#txtDx') && !(await page.locator('#txtDx').isDisabled()) && (await page.locator('#typeH').innerText()).includes('Name the diagnosis') && !(await has('#refBox')),
        `${tag}: then the typed diagnosis, with no reference yet`);
      ok(await page.evaluate(() => parseFloat(getComputedStyle(document.querySelector('#txtDx')).fontSize) >= 16), `${tag}: text box font is 16 px or more`);
      await page.fill('#txtDx', 'zzzz qqqq'); await page.locator('#btnTyped').tap();
      ok((await page.inputValue('#txtDx')) === 'zzzz qqqq' && await page.locator('#txtDx').isDisabled() && (await page.locator('#typedVerdict').innerText()).includes('No match') && (await rec()).tRes === 'none',
        `${tag}: the typed answer is locked, marked and stored: ` + JSON.stringify(await rec()));
      if (hh.dx_q >= 0) ok(await shown('#stepDx') && !(await has('#refBox')), `${tag}: the source's diagnosis question comes next, before the reference`);
      else ok(await shown('#refBox') && (await page.locator('#verdicts').innerText()).includes('Diagnosis not matched'), `${tag}: the reference comes next, with the verdict on the diagnosis`);
    } else ok(await shown('#refBox') && !(await has('#txtDx')) && (await page.locator('#verdicts').innerText()).includes('Category'), `${tag}: the category is the diagnosis: the reference straight after it, nothing typed`);
    if (await has('#refBox')) ok(!cc.cat || ((await page.locator('#refCat').innerText()).includes(hh.answer_category) && /Category/.test(await page.locator('#verdicts').innerText())),
      `${tag}: the reference gives the category with its verdict: ` + (await page.locator('#verdicts').innerText()).replace(/\n/g, ' '));
    await page.screenshot({ path: SHOT + `p6-challenge-${i + 1}.png`, fullPage: true });
    await noOverflow(tag);
    for (let g = 0; g < 12 && !(await has('#revealBox')); g++) {
      if (await has('#btnDx')) { await page.locator('#btnDx').tap(); if (await has('#btnDx')) await page.locator('#btnDx').tap(); }
      else if (await has('#btnFollow')) await page.locator('#btnNoFollow').tap();
    }
    ok(await shown('#revealBox'), `${tag}: reaches the reveal`);
    if (!drovecat) {      // a second tap on the same spot within 600 ms is the rest of a double tap, which the page ignores on a new row of buttons: wait as a resident would
      await page.waitForTimeout(700); await page.locator('#btnNext').tap();
      await page.waitForFunction(n => document.querySelector('#caseNo').textContent.includes(`Case ${n} of`), i + 2, { timeout: 5000 }).catch(() => {});
    }
  }
  ok(drovecat, 'a challenge case with a category was driven on the phone (none in the week\'s set otherwise)');
  // every picture of the demo loads
  const files = new Set(); for (const c of W.CASES) { c.pre.forEach(f => files.add(f)); (unseal(c).post || []).forEach(p => files.add(p.file)); }
  const bad = await page.evaluate(async fs => { const out = []; for (const f of fs) { const r = await fetch(f, { method: 'HEAD' }); if (!r.ok) out.push(f); } return out; }, [...files]);
  ok(bad.length === 0, `all ${files.size} demo pictures are served: ${bad.slice(0, 3)}`);
  ok(errs.length === 0, 'no page errors: ' + errs.slice(0, 4).join(' | '));
  await browser.close();
  console.log(`${checks} checks, ${fails} failed; screenshots in ${SHOT}`); process.exit(fails ? 1 : 0);
})().catch(e => { console.error(String(e).split('\n').slice(0, 8).join('\n')); process.exit(2); });
