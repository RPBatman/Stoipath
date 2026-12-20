// Desktop flow tests for quiz.html: every kind of case, the weekly challenge, the leaderboard box.
// Usage: (cd cytology-quiz && python3 -m http.server 8765 --bind 127.0.0.1 &) ; node tests/flow.js
const { chromium } = require('playwright');
const fs = require('fs');
const { loadCases, unseal } = require('./lib.js');
const ROOT = require('path').resolve(__dirname, '..'), URL = process.env.QUIZ_URL || 'http://127.0.0.1:8765/quiz.html';
const W = loadCases(ROOT + '/cases.js'), SRC = fs.readFileSync(ROOT + '/cases.js', 'utf8');
const all = W.CASES.map(c => ({ c, h: unseal(c) }));
const LET = 'ABCDEFGHIJKLMNOP';
let fails = 0, checks = 0;
const ok = (cond, what) => { checks++; if (!cond) { fails++; console.log('  FAIL: ' + what); } };
const byId = id => all.find(o => o.c.id === id);
const find = (f, what) => { const x = all.find(f); if (!x) throw new Error('no case for: ' + what); return x; };
const rightK = q => LET.indexOf(String([].concat(q.answer)[0]).trim().toUpperCase()[0]);
const wrongK = q => q.options.findIndex((_, k) => ![].concat(q.answer).some(a => LET[k] === String(a).trim().toUpperCase()[0]));

async function open(browser, ids, opts = {}) {
  const ctx = await browser.newContext({ viewport: opts.viewport || { width: 1300, height: 900 }, hasTouch: !!opts.touch, storageState: opts.state });
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', e => errs.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  page.on('requestfailed', r => errs.push('requestfailed: ' + r.url()));
  if (ids) await page.route('**/cases.js', r => r.fulfill({ contentType: 'application/javascript', body: SRC + `\n{ const I = ${JSON.stringify(ids)}; window.CASES = I.map(i => window.CASES.find(c => c.id === i)); }` }));
  await page.goto(URL);
  return { ctx, page, errs };
}
const vis = (page, sel) => page.locator(sel).isVisible();
const txt = (page, sel) => page.locator(sel).innerText();
async function startPractice(page) { await page.selectOption('#selN', '0'); await page.click('#btnStart'); await page.waitForSelector('#vCase:not(.hidden)'); await page.waitForFunction(() => document.querySelector('#mainImg').naturalWidth > 0); }
async function type(page, s) { await page.fill('#txtDx', s); await page.press('#txtDx', 'Enter'); }
const pts = page => txt(page, '#ptsChip .pts');
// what belongs to a later step must not be in the page at all before the category is submitted (not merely hidden)
const LATER = ['#txtDx', '#stepType', '#stepDx', '#refBox', '#stepFollow', '#revealBox', '#btnTyped', '#verdicts'];
const present = (page, sels) => page.evaluate(s => s.filter(x => document.querySelector(x)), sels);
// the table of categories one step apart, as cases.js carries it (positions in the option list of each system)
const OPT = s => W.QUIZ_META.options[s], STEPS = W.QUIZ_META.steps || {};
const pairOf = (s, a, b) => (STEPS[s] || []).some(([i, j]) => (OPT(s)[i] === a && OPT(s)[j] === b) || (OPT(s)[i] === b && OPT(s)[j] === a));
const accOf = x => [x.h.answer_category].concat(x.h.accept || []);
const nearOf = (x, v) => !accOf(x).includes(v) && accOf(x).some(r => pairOf(x.c.reporting_system, v, r));
async function lockCat(page, x, right) {        // choose the reference category, or a wrong one that is not one step away, and submit it
  const o = W.QUIZ_META.options[x.c.reporting_system], acc = [x.h.answer_category].concat(x.h.accept || []);
  const k = right ? o.indexOf(x.h.answer_category) : o.findIndex(v => !acc.includes(v) && !nearOf(x, v));
  await page.locator('#choices button').nth(k).click(); await page.click('#btnCat');
  return o[k];
}
// to the end of the open case, whatever its kind, answering nothing right on purpose
async function finish(page) {
  for (let g = 0; g < 12 && !(await page.locator('#revealBox').count()); g++) {
    if (await page.locator('#btnCat').count()) { await page.locator('#choices button').first().click(); await page.click('#btnCat'); continue; }
    if (await page.locator('#btnTyped').count()) { await page.click('#btnNoType'); continue; }
    if (await page.locator('#btnDx').count()) { await page.click('#btnDx'); if (await page.locator('#btnDx').count()) await page.click('#btnDx'); continue; }
    if (await page.locator('#btnFollow').count()) { await page.click('#btnNoFollow'); continue; }
  }
}

(async () => {
  const browser = await chromium.launch();
  let T;

  console.log('1. category is the diagnosis: chosen right, nothing typed');
  let x = find(o => o.c.cat && o.h.cat_is_dx && !(o.h.choices || []).length && o.c.pre.length > 1 && o.c.n_post > 0, 'cat_is_dx with teaching images');
  T = await open(browser, [x.c.id]); let page = T.page;
  ok(!(await vis(page, '#chCard')), 'challenge card hidden with one case');
  ok((await txt(page, '#matchCount')).startsWith('1 matching'), 'one matching case: ' + await txt(page, '#matchCount'));
  await startPractice(page);
  ok((await page.locator('#thumbs .th').count()) === x.c.pre.length, 'only pre-answer thumbnails before the answer');
  ok((await page.locator('#thumbs .th.post').count()) === 0, 'no teaching thumbnails before the answer');
  const before = await txt(page, 'main');
  ok(!before.includes(x.h.answer_diagnosis) || x.h.answer_diagnosis.length < 4, 'reference diagnosis not on the page before the answer');
  ok(!/original page/.test(before) && !(x.h.credit && before.includes(x.h.credit)), 'source not on the page before the answer');
  ok(await page.evaluate(() => { const e = new MouseEvent('contextmenu', { bubbles: true, cancelable: true }); document.querySelector('#viewer').dispatchEvent(e); return e.defaultPrevented; }), 'context menu blocked on the viewer');
  ok(await page.evaluate(() => { const e = new Event('dragstart', { bubbles: true, cancelable: true }); document.querySelector('#thumbs').dispatchEvent(e); return e.defaultPrevented; }), 'drag blocked on thumbnails');
  ok(await page.evaluate(() => getComputedStyle(document.querySelector('#mainImg')).pointerEvents === 'none'), 'picture takes no pointer events');
  ok((await txt(page, '#catH')).startsWith('Step 1 · Reporting category') && await vis(page, '#btnCat'), 'the case starts at the category step');
  ok((await present(page, LATER)).length === 0, 'nothing of a later step is in the page before the category is submitted: ' + await present(page, LATER));
  await lockCat(page, x, true);
  ok(await vis(page, '#revealBox'), 'reveal shown straight after the right category');
  ok(!(await page.locator('#txtDx').count()) && !(await page.locator('#dxQs').count()), 'no typed step where the category is the diagnosis');
  ok((await pts(page)) === '5 / 5', 'points 5 / 5, got ' + await pts(page));
  ok((await txt(page, '#verdicts')).includes('Category correct · it is the diagnosis · +5') && !(await txt(page, '#verdicts')).includes('Category follows'), 'category credited as the diagnosis: ' + await txt(page, '#verdicts'));
  ok((await page.locator('#thumbs .th').count()) === x.c.pre.length + x.c.n_post, 'teaching thumbnails join after the answer');
  ok((await txt(page, '#credit')).length > 3, 'credit line shown after the answer');
  ok(!(await vis(page, '#selfBox')), 'no self-marking after a full match');
  await page.keyboard.press('ArrowRight');
  ok(await vis(page, '#vStats'), 'results page after the last case');
  ok((await txt(page, '#statsSummary')).includes('5 / 5') && (await txt(page, '#statsSummary')).includes('Category as the diagnosis: 1 of 1 right'), 'results show 5 / 5 and the category as the diagnosis');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('2. category is the diagnosis, chosen wrong; keys');
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await page.keyboard.press('Enter');
  ok((await txt(page, '#caseMsg')).includes('Choose a category'), 'submit without a category is refused');
  const selIx = () => page.evaluate(() => [...document.querySelectorAll('#choices button')].findIndex(b => b.classList.contains('sel')));
  await page.keyboard.press('1'); const k1 = await selIx();
  await page.keyboard.press('ArrowDown'); const k2 = await selIx();
  await page.keyboard.press('ArrowUp'); const k3 = await selIx();
  ok(k1 === 0 && k2 === 1 && k3 === 0, `number key picks, arrow keys move the choice: ${k1} ${k2} ${k3}`);
  const opts = W.QUIZ_META.options[x.c.reporting_system], acc2 = [x.h.answer_category].concat(x.h.accept || []), kWrong = opts.findIndex(o => !acc2.includes(o) && !nearOf(x, o));
  if (kWrong < 9) await page.keyboard.press(String(kWrong + 1)); else await page.locator('#choices button').nth(kWrong).click();
  ok((await page.locator('#choices button.sel').count()) === 1 && (await selIx()) === kWrong, 'one category selected');
  await page.keyboard.press('Enter');
  ok(await vis(page, '#revealBox'), 'reveal after the category');
  ok((await pts(page)) === '0 / 5', 'points 0 / 5, got ' + await pts(page));
  ok(!(await vis(page, '#selfBox')), 'no self-marking when nothing was typed');
  ok((await page.locator('#choices button.wrong').count()) === 1 && (await page.locator('#choices button.right').count()) >= 1, 'right and wrong categories marked at the reveal');
  const rec = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.attempts.v1'))[0]);
  ok(rec.v === 4 && rec.order === 'cat' && rec.tRes === null && rec.mcOk === false && rec.pts === 0 && rec.max === 5 && rec.typedOffered === false && rec.catNear === false && Number.isFinite(rec.catSecs), 'stored record: ' + JSON.stringify(rec).slice(0, 260));
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // ArrowDown then Enter submits the second option
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await page.keyboard.press('ArrowDown'); await page.keyboard.press('ArrowDown'); await page.keyboard.press('Enter');
  const rec2b = await page.evaluate(() => (JSON.parse(localStorage.getItem('cytoquiz.attempts.v1')) || [])[0]);
  ok(rec2b && rec2b.chose === opts[1], 'arrow keys and Enter submit the second option: ' + (rec2b && rec2b.chose));
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('3. category separate from the diagnosis');
  x = find(o => o.c.cat && !o.h.cat_is_dx && !(o.h.choices || []).length, 'cat, not cat_is_dx');
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  ok((await present(page, LATER)).length === 0, 'before the lock no later step is in the page: ' + await present(page, LATER));
  const hdr0 = await txt(page, '#hdrProgress');
  const chosen3 = await lockCat(page, x, true);
  ok((await txt(page, '#catH')).endsWith('· locked') && await vis(page, '#txtDx'), 'category locked, typed step entered');
  ok((await page.locator('#choices .right, #choices .wrong, #choices .mk').count()) === 0 && !(await page.locator('#verdicts').count()), 'no right or wrong shown for the category before the reveal');
  ok((await txt(page, '#hdrProgress')) === hdr0 && (await page.evaluate(() => localStorage.getItem('cytoquiz.attempts.v1'))) === null, 'nothing recorded at the lock, header unchanged');
  ok((await page.locator('#choices button:visible').count()) === 1, 'only the chosen category shows once locked');
  await page.evaluate(() => [...document.querySelectorAll('#choices button')].find(b => !b.classList.contains('sel')).click());
  await page.locator('#txtDx').blur(); await page.keyboard.press('2'); await page.keyboard.press('ArrowDown');
  ok((await page.locator('#choices button.sel').count()) === 1 && (await page.locator('#choices button.sel').getAttribute('data-v')) === chosen3, 'a click or a key after the lock does not change the category');
  await type(page, x.h.answer_diagnosis);
  ok(await vis(page, '#revealBox'), 'reveal after the typed diagnosis');
  ok((await pts(page)) === '8 / 8', 'points 8 / 8 (category 5, typed diagnosis 3), got ' + await pts(page));
  const v3 = await txt(page, '#verdicts');
  ok(v3.indexOf('Category correct') >= 0 && v3.indexOf('Category correct') < v3.indexOf('Diagnosis matches'), 'category verdict before the diagnosis verdict: ' + v3);
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // wrong category, nothing typed
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await lockCat(page, x, false);
  await page.click('#btnNoType');
  ok((await pts(page)) === '0 / 8', 'points 0 / 8, got ' + await pts(page));
  ok((await page.locator('#choices button.wrong').count()) === 1 && (await page.locator('#choices button.right').count()) >= 1, 'right and wrong categories marked');
  ok(!(await vis(page, '#selfBox')), 'no self-marking when nothing was typed');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // "Skip the rest" after the lock keeps the category
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  ok((await txt(page, '#btnSkip')) === 'Skip case', 'skip button before the lock');
  await lockCat(page, x, true);
  ok((await txt(page, '#btnSkip')) === 'Skip the rest', 'skip button after the lock');
  await page.click('#btnSkip');
  const rec3 = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.attempts.v1'))[0]);
  ok(rec3.mcOk === true && rec3.chose === x.h.answer_category && (await pts(page)) === '5 / 8' && (await txt(page, '#verdicts')).includes('Rest skipped'), 'a locked category counts after "Skip the rest": ' + JSON.stringify([rec3.mcOk, rec3.chose, await pts(page)]));
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('3b. the category: 5 right or accepted, 2 one step away (both ways, also from an accepted alternative), 0 further off; nothing of it before the reference');
  {
    const TH = 'Bethesda (thyroid)', B2 = 'II. Benign', A3 = 'III. Atypia of undetermined significance (AUS)', F4 = 'IV. Follicular neoplasm', S5 = 'V. Suspicious for malignancy', M6 = 'VI. Malignant';
    const plain = o => !(o.h.choices || []).length && !(o.h.accept || []).length;
    const benign = find(o => o.c.reporting_system === TH && o.h.answer_category === B2 && !o.h.cat_is_dx && o.c.typed === 'key' && plain(o), 'thyroid benign, typed');
    const aus = find(o => o.c.reporting_system === TH && o.h.answer_category === A3 && o.h.cat_is_dx && plain(o), 'thyroid AUS as the diagnosis');
    const benAcc = find(o => o.c.reporting_system === TH && o.h.answer_category === B2 && !o.h.cat_is_dx && o.c.typed === 'key' && !(o.h.choices || []).length && (o.h.accept || []).join() === F4, 'thyroid benign accepting a follicular neoplasm');
    ok(pairOf(TH, B2, A3) && pairOf(TH, A3, F4) && pairOf(TH, F4, S5) && !pairOf(TH, B2, F4) && !pairOf(TH, B2, S5) && !pairOf(TH, A3, M6), 'the thyroid ladder as cases.js carries it');
    const one = async (x, v, typedRight) => {
      T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
      const hint = await txt(page, '#catHint'), hdr = await txt(page, '#hdrProgress');
      await page.locator('#choices button').nth(OPT(x.c.reporting_system).indexOf(v)).click(); await page.click('#btnCat');
      let early = null;
      if (await page.locator('#txtDx').count()) {      // between the lock and the reference: no mark of any kind, "one step" included
        early = await page.evaluate(() => ({ marks: document.querySelectorAll('#choices .right, #choices .wrong, #choices .near, #choices .mk, #verdicts, #ptsChip').length,
          text: document.querySelector('#steps').innerText, recs: localStorage.getItem('cytoquiz.attempts.v1') }));
        early.hdr = await txt(page, '#hdrProgress');
        await type(page, typedRight ? x.h.answer_diagnosis : 'zzzz qqqq');
      }
      await finish(page);
      const r = { hint, hdr, early, pts: await pts(page), v: await txt(page, '#verdicts'), near: await page.locator('#choices button.near').count(), chip: await page.locator('#choices button.near .mk').allInnerTexts(),
        rec: await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.attempts.v1'))[0]) };
      ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
      return r;
    };
    let r = await one(benign, B2, true);
    ok(r.pts === '8 / 8' && r.v.includes('Category correct · +5') && r.rec.mcOk === true && r.rec.catNear === false, 'exact category 5 and typed 3: 8 / 8: ' + [r.pts, r.v]);
    const hintBen = r.hint;
    ok(r.hint.includes('5 points, 2 if one step away'), 'the category step states its points: ' + r.hint);
    r = await one(benign, A3, false);
    ok(r.pts === '2 / 8' && r.v.includes(`Category one step from the reference: you chose “${A3}” · +2`) && r.near === 1 && r.rec.mcOk === false && r.rec.catNear === true, 'one step up (II to III): 2 / 8, said so: ' + [r.pts, r.v, r.near, r.rec.catNear]);
    ok(r.chip.length === 1 && r.chip[0] === '≈ one step away · your answer', 'the chosen option is marked one step away: ' + JSON.stringify(r.chip));
    ok(r.early && r.early.marks === 0 && !/one step from|≈|\+2|\+5/.test(r.early.text) && r.early.recs === null && r.early.hdr === r.hdr, 'nothing of the category\'s mark between the lock and the reference: ' + JSON.stringify(r.early));
    r = await one(benign, F4, false);
    ok(r.pts === '0 / 8' && !r.v.includes('one step') && r.near === 0 && !r.chip.length && r.rec.catNear === false, 'two steps away (II to IV): 0 / 8: ' + [r.pts, r.v]);
    const hintDx = (r = await one(aus, A3)).hint;
    ok(r.pts === '5 / 5' && r.v.includes('Category correct · it is the diagnosis · +5') && r.rec.tRes === null && r.rec.max === 5, 'the category that is the diagnosis, right: 5 / 5: ' + [r.pts, r.v]);
    ok(hintDx === hintBen, 'the category step says the same where the category is the diagnosis: ' + hintDx);
    r = await one(aus, B2);
    ok(r.pts === '2 / 5' && r.rec.catNear === true && r.v.includes('+2'), 'the category that is the diagnosis, one step down (III to II, the pair taken the other way): 2 / 5: ' + [r.pts, r.v]);
    r = await one(aus, F4);
    ok(r.pts === '2 / 5' && r.rec.catNear === true, 'the category that is the diagnosis, one step up (III to IV): 2 / 5: ' + r.pts);
    r = await one(aus, M6);
    ok(r.pts === '0 / 5' && r.rec.catNear === false && !r.v.includes('one step'), 'the category that is the diagnosis, far off (III to VI): 0 / 5: ' + [r.pts, r.v]);
    r = await one(benAcc, F4, false);
    ok(r.pts === '5 / 8' && r.v.includes('Category accepted · +5') && r.rec.mcOk === true, 'an alternative the source accepts: 5: ' + [r.pts, r.v]);
    r = await one(benAcc, S5, false);
    ok(r.pts === '2 / 8' && r.rec.catNear === true && r.v.includes(`Category one step from “${F4}”, which the source accepts: you chose “${S5}” · +2`) && !r.v.includes('from the reference'),
      'one step from the accepted alternative (IV to V), far from the reference: 2, and the verdict names the alternative, not the reference: ' + [r.pts, r.v]);
    ok(r.chip.length === 1 && r.chip[0] === '≈ one step away · your answer', 'and the chosen option is marked one step away: ' + JSON.stringify(r.chip));
  }

  console.log('4. typed diagnosis only');
  x = find(o => !o.c.cat && !(o.h.choices || []).length, 'key only');
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  ok((await txt(page, '#typeH')).startsWith('Step 1 · Name the diagnosis') && !(await page.locator('#stepCat').count()), 'a case without a category starts at the diagnosis');
  ok((await txt(page, '#btnNoType')).includes('show the answer'), 'pass button says it shows the answer');
  await type(page, x.h.answer_diagnosis);
  ok(await vis(page, '#revealBox') && (await pts(page)) === '3 / 3', 'straight to the reveal with 3 / 3');
  {
    const r4 = (await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.attempts.v1') || '[]'))).pop();
    ok(r4 && r4.id === x.c.id && r4.catNear === null && r4.mcOk === null && r4.chose === null && r4.order === 'cat' && r4.pts === 3 && r4.max === 3,
      'the record of a case without a category says nothing of one: catNear and mcOk null, not false: ' + JSON.stringify(r4 && [r4.catNear, r4.mcOk, r4.chose, r4.pts, r4.max]));
  }
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('5. diagnosis question and further questions, one at a time');
  x = find(o => !o.c.cat && o.h.dx_q === 0 && o.h.choices.length >= 3, 'dx_q 0 with follow-ups');
  const nq = x.h.choices.length;
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await type(page, 'zzzz qqqq');
  ok((await page.locator('#dxQs .srcq').count()) === 1, 'only the diagnosis question before the reference');
  ok(!(await page.locator('#refBox').count()) && !(await page.locator('#followQs').count()), 'no reference and no further question in the page before the diagnosis step is submitted');
  await page.locator('#dxQs .choices button').nth(rightK(x.h.choices[0])).click();
  await page.keyboard.press('Enter');
  ok(await vis(page, '#refBox') && await vis(page, '#stepFollow') && !(await page.locator('#revealBox').count()), 'reference shown, further questions asked, discussion not in the page');
  ok((await page.locator('#thumbs .th.post').count()) === 0, 'teaching images still hidden during the further questions');
  ok((await pts(page)) === '1 / 3', 'points after the diagnosis stage (further questions count once they are submitted): ' + await pts(page));
  let oneAtATime = true, lockedBefore = true, shownAll = true;
  for (let i = 1; i < nq; i++) {
    const open1 = await page.locator('#followQs .choices:not(.locked)').count(), all1 = await page.locator('#followQs .srcq').count();
    if (open1 !== 1 || all1 !== i) oneAtATime = false;
    if (i === 1) {
      await page.keyboard.press('Enter');
      ok((await txt(page, '#caseMsg')).includes('Choose an answer first') && (await page.locator('#followQs .srcq').count()) === 1, 'Enter without an answer keeps the question and says so');
    }
    const k = i === 1 ? wrongK(x.h.choices[i]) : rightK(x.h.choices[i]);
    if (i === 2) await page.keyboard.press(LET[k].toLowerCase()); else await page.locator(`#followQs .choices[data-q="${i}"] button`).nth(k).click();
    if (i === 2) {
      const kSel = await page.evaluate(i => { const b = document.querySelector(`#followQs .choices[data-q="${i}"] button.sel`); return b ? b.dataset.k : null; }, i);
      ok(kSel === String(k), 'a letter key picks that option of the question in front: ' + kSel);
      if (kSel !== String(k)) await page.locator(`#followQs .choices[data-q="${i}"] button`).nth(k).click();
    }
    await page.keyboard.press('Enter');
    if (!(await page.locator(`#followQs .choices[data-q="${i}"]`).evaluate(el => el.classList.contains('locked') && !!el.querySelector('.right .mk')))) lockedBefore = false;
    if ((await page.locator(`#followQs .choices[data-q="${i}"] button:visible`).count()) !== x.h.choices[i].options.length) shownAll = false;
  }
  ok(oneAtATime, 'exactly one open further question at a time');
  ok(lockedBefore, 'each further question is locked and marked when submitted');
  ok(shownAll && (await page.locator('#dxQs .choices button:visible').count()) === x.h.choices[0].options.length, 'a marked question keeps all its options in view, the right one marked');
  ok(await vis(page, '#revealBox'), 'reveal after the further questions');
  ok((await pts(page)) === `${1 + nq - 2} / ${3 + nq - 1}`, 'final points: ' + await pts(page));
  ok((await page.locator('#followQs button.wrong').count()) === 1, 'the wrong further answer is marked');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // typed right: the diagnosis question is not asked again
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await type(page, x.h.answer_diagnosis);
  ok(!(await page.locator('#stepDx').count()) && await vis(page, '#stepFollow'), 'diagnosis question skipped after a full typed answer');
  await page.keyboard.press('Enter');
  ok((await txt(page, '#caseMsg')).includes('Choose an answer first'), 'a further question needs an answer or "leave the rest out"');
  await page.click('#btnNoFollow');
  ok((await pts(page)) === `3 / ${3 + nq - 1}`, 'points with further questions left out: ' + await pts(page));
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // the category is the diagnosis and the source has a diagnosis question: that question is not asked and adds nothing, the case is worth the category's 5
  x = find(o => o.c.id === 'jhu-39', 'jhu-39');
  for (const right of [true, false]) {
    T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
    ok(!(await page.locator('#txtDx').count()), 'jhu-39: no typed step');
    await lockCat(page, x, right);
    ok(await vis(page, '#revealBox') && !(await page.locator('#dxQs').count()), `jhu-39 ${right ? 'right' : 'wrong'}: no diagnosis question after the category`);
    ok((await pts(page)) === (right ? '5 / 5' : '0 / 5'), `jhu-39 ${right ? 'right' : 'wrong'} category: ${await pts(page)}`);
    const rj = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.attempts.v1'))[0]);
    ok(rj.qOk[rj.dxQ] === null && rj.max === 5, 'jhu-39: the diagnosis question is not in the record and not in the maximum: ' + JSON.stringify([rj.qOk, rj.dxQ, rj.max]));
    ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  }
  // no category, no diagnosis question: the source's questions come after the reference
  x = find(o => o.c.id === 'cj-12-27', 'cj-12-27');
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await type(page, 'zzzz qqqq');
  ok(!(await page.locator('#dxQs').count()) && await vis(page, '#refBox') && (await page.locator('#followQs .srcq').count()) === 1, 'cj-12-27: no question before the reference, then one further question');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('6. skip, withheld history, audit note');
  x = find(o => o.c.history_cut && o.h.history, 'history cut');
  const y = find(o => o.h.audit_note, 'audit note'), z = find(o => o.h.category_inferred && o.h.answer_category, 'category inferred');
  T = await open(browser, [x.c.id, y.c.id, z.c.id]); page = T.page;
  await page.selectOption('#selN', '0');
  await page.evaluate(() => { Math.random = () => 0.999; });      // keep the listed order
  await page.click('#btnStart'); await page.waitForSelector('#vCase:not(.hidden)');
  const seen = [];
  for (let i = 0; i < 3; i++) {
    const meta = await txt(page, '#meta');
    await page.click('#btnSkip');
    ok(await vis(page, '#revealBox'), 'reveal after a skip');
    ok((await txt(page, '#verdicts')).includes('Skipped') && (await pts(page)).startsWith('0 /'), 'skip scores nothing');
    seen.push({ meta, reveal: await txt(page, '#revealBox') });
    await page.click('#btnNext');
  }
  ok(seen.some(s => /withheld/i.test(s.meta) && s.reveal.includes('Clinical history in full')), 'withheld history flagged before and shown after');
  ok(seen.some(s => s.reveal.includes('Audit note')), 'audit note shown at the reveal');
  ok(seen.some(s => s.reveal.includes('does not state a reporting category')), 'inferred category flagged at the reveal');
  ok(await vis(page, '#vStats'), 'results page');
  await page.click('#btnCopyCSV'); await page.waitForFunction(() => document.querySelector('#csvMsg').textContent.length > 0);
  ok(/Copied|blocked/.test(await txt(page, '#csvMsg')), 'copy as CSV answers');
  ok(T.errs.filter(e => !/clipboard/i.test(e)).length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // the CSV names the order of each attempt; an attempt of the earlier version reads "dx"
  T = await open(browser, [x.c.id]); page = T.page;
  await page.evaluate(id => { const r = { v: 3, id, t: '2026-01-05T10:00:00.000Z', mode: 'practice', week: null, self: null, mcOk: null, qOk: [], dxQ: -1, keyed: true,
    typedOffered: true, dx: 'zzzz', tRes: 'none', skipped: false, pts: 0, max: 3, score: 0, secs: 5 };
    localStorage.setItem('cytoquiz.attempts.v1', JSON.stringify([r, { ...r, t: '2026-01-05T10:01:00.000Z', mcOk: false, chose: 'x', max: 4 },      // earlier version: no catNear (reads as false)
      { ...r, v: 4, order: 'cat', t: '2026-01-05T10:02:00.000Z', mcOk: false, chose: 'x', catNear: true, catIsDx: false, catSecs: 2, pts: 2, max: 8 }])); }, x.c.id);
  await page.addInitScript(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no clipboard here')); });
  await page.reload(); await page.click('#btnStats'); await page.click('#btnCopyCSV');
  await page.waitForFunction(() => document.querySelector('#csvArea').value.length > 0);
  const csv = (await page.inputValue('#csvArea')).split('\n');
  ok(csv[0].endsWith(',secs,order,catIsDx,catSecs,catNear'), 'CSV header ends with order, catIsDx, catSecs, catNear: ' + csv[0].slice(-60));
  ok(csv.length === 4 && csv[1].includes(',"dx",'), 'an attempt of the earlier version is of order "dx": ' + (csv[1] || '').slice(-50));
  ok(csv[1].endsWith(',""') && csv[2].endsWith(',"false"') && csv[3].endsWith(',"true"'), 'catNear in the CSV: empty without a category, false where an earlier record lacks it, true for a one-step miss: ' + csv.slice(1).map(l => l.slice(-12)).join(' / '));
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // My performance: categories split by the order they were asked in, and what always choosing the commonest category would give
  {
    const sysOf = all.filter(o => o.c.cat && o.h.answer_category && (W.QUIZ_META.options[o.c.reporting_system] || []).length >= 3), sys = sysOf[0].c.reporting_system;
    const P = sysOf.filter(o => o.c.reporting_system === sys).slice(0, 5), list = W.QUIZ_META.options[sys];
    // category first: 3 of 4 right; earlier order (v3, no "order"): 1 of 1 right; reference categories: the first option four times, the second once
    const recs = [0, 1, 2, 3, 4].map(i => { const ref = list[i === 4 ? 1 : 0], right = i !== 2;
      const r = { v: i === 4 ? 3 : 4, id: P[i].c.id, t: new Date(Date.UTC(2026, 0, 5, 10, i)).toISOString(), mode: 'practice', week: null, system: sys, ref, organ: null, source: P[i].c.source, self: null, secs: 5,
        chose: right ? ref : list[2], mcOk: right, qOk: [], dxQ: -1, keyed: true, typedOffered: true, dx: 'zzzz', tRes: 'none', skipped: false, pts: right ? 1 : 0, max: 4, score: 0 };
      if (i !== 4) Object.assign(r, { order: 'cat', catIsDx: false, catSecs: 3, catNear: i === 2 }); return r; });     // the one miss is one step away (stored as such: nothing is marked again)
    T = await open(browser, [x.c.id]); page = T.page;
    await page.evaluate(r => localStorage.setItem('cytoquiz.attempts.v1', JSON.stringify(r)), recs);
    await page.reload(); await page.click('#btnStats'); await page.waitForSelector('#vStats:not(.hidden)');
    const sum = await txt(page, '#statsSummary'), cm = await txt(page, '#statsCM');
    ok(sum.includes('Category first: 75% on 4 cases; category after the diagnosis (earlier attempts): 100% on 1.'), 'the results split the categories by the order they were asked in: ' + (sum.match(/Category first[^.]*\.[^.]*\./) || [''])[0]);
    ok(cm.includes('Choosing the most common reference category of these cases every time would give 80%.'), 'each system says what always choosing its commonest reference category would give: ' + (cm.match(/Choosing[^.]*\./) || [''])[0]);
    ok(sum.includes('Points 4 / 20') && sum.includes('Categories: 4 of 5 right (80%); 1 more one step away.'), 'stored points are not marked again, and the one-step miss is counted apart: ' + sum.slice(0, 120));
    ok(cm.includes('4 of 5 right (80%), 1 one step away (marked °), 0 further off or skipped') && (await page.locator('#statsCM td.near').count()) === 1 && (await txt(page, '#statsCM td.near')) === '1°',
      'the confusion table tells the one-step miss apart: ' + (cm.match(/\d+ of \d+ right[^.]*\./) || [''])[0]);
    const catRows = await page.locator('#statsCat tr').allInnerTexts();
    ok(catRows[0].includes('One step away') && catRows.some(t => /\t4\t3\t1\t75%/.test(t)), 'the table by category has a column for one-step misses: ' + catRows.join(' / '));
    const how = await page.evaluate(() => { const d = document.querySelector('#catHow'); return d && { open: d.open, sum: d.querySelector('summary').textContent, items: [...d.querySelectorAll('li')].map(l => l.textContent) }; });
    const want = Object.entries(STEPS).flatMap(([s2, P]) => P.map(([i, j]) => `${OPT(s2)[i]} — ${OPT(s2)[j]}`));
    ok(how && !how.open && how.sum === 'How categories are marked' && how.items.length === want.length && want.every(w => how.items.includes(w)), 'a closed "How categories are marked" lists every pair of cases.js: ' + JSON.stringify(how && [how.open, how.items.length, want.length]));
    ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  }

  // one-step misses of the earlier order (none: it gave no partial credit) and cells that mix one-step and other misses
  {
    const CV = 'Bethesda (cervical)', ids = all.filter(o => o.c.reporting_system === CV).slice(0, 5).map(o => o.c.id);
    const base = (i, more) => Object.assign({ v: 4, id: ids[i], t: new Date(Date.UTC(2026, 0, 6, 10, i)).toISOString(), mode: 'practice', week: null, system: CV, ref: 'NILM', organ: null, source: 'x', self: null, secs: 5,
      qOk: [], dxQ: -1, keyed: true, typedOffered: true, dx: 'zzzz', tRes: 'none', skipped: false, score: 0 }, more);
    const recs = [base(0, { v: 3, chose: 'ASC-US', mcOk: false, pts: 0, max: 4 }),                                   // earlier version: no order, no catNear
      base(1, { order: 'dx', chose: 'ASC-US', mcOk: false, catNear: true, pts: 0, max: 4 }),                            // earlier order, finished on the build that stored catNear for it
      base(2, { order: 'cat', chose: 'ASC-US', mcOk: false, catNear: true, catIsDx: false, pts: 2, max: 8 }),           // a one-step miss
      base(3, { order: 'cat', chose: 'NILM', mcOk: true, catNear: false, catIsDx: false, pts: 5, max: 8 }),
      base(4, { order: 'cat', chose: 'HSIL', mcOk: false, catNear: false, catIsDx: false, pts: 0, max: 8 })];
    T = await open(browser, [x.c.id]); page = T.page;
    await page.evaluate(r => localStorage.setItem('cytoquiz.attempts.v1', JSON.stringify(r)), recs);
    await page.addInitScript(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no clipboard here')); });
    await page.reload(); await page.click('#btnStats'); await page.waitForSelector('#vStats:not(.hidden)');
    const sum = await txt(page, '#statsSummary'), cm = await txt(page, '#statsCM'), cells = await page.locator('#statsCM td.near').allInnerTexts();
    ok(sum.includes('Categories: 1 of 5 right (20%); 1 more one step away.'), 'only a one-step miss of the category-first order counts as one step away: ' + (sum.match(/Categories:[^.]*\./) || [''])[0]);
    ok(sum.includes('keep their earlier points (1 for the category, and nothing for one step away)'), 'the points sentence gives the earlier order\'s points: ' + (sum.match(/Attempts made[^.]*\./) || [''])[0]);
    ok(cm.includes('1 of 5 right (20%), 1 one step away (marked °), 3 further off or skipped') && cells.length === 1 && cells[0] === '3 (1°)',
      'the confusion table counts and marks the same misses: ' + JSON.stringify([(cm.match(/\d+ of \d+ right[^.]*\./) || [''])[0], cells]));
    const catRows = await page.locator('#statsCat tr').allInnerTexts();
    ok(catRows.some(t => /NILM\t5\t1\t1\t20%/.test(t)), 'the table by category agrees: ' + catRows.join(' / '));
    await page.click('#btnCopyCSV'); await page.waitForFunction(() => document.querySelector('#csvArea').value.length > 0);
    const csv = (await page.inputValue('#csvArea')).split('\n').slice(1).map(l => l.split(',').pop());
    ok(JSON.stringify(csv) === JSON.stringify(['"false"', '"false"', '"true"', '"false"', '"false"']), 'the CSV says the same of each attempt: ' + csv.join(' '));
    ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  }

  console.log('7. weekly challenge on the full set');
  T = await open(browser, null); page = T.page;
  ok(await vis(page, '#chCard'), 'challenge card shown');
  ok((await txt(page, '#chText')).includes('The category comes first (5 points, 2 if one step away), then the diagnosis'), 'challenge card says the category comes first, and its points: ' + await txt(page, '#chText'));
  ok((await txt(page, '#stepsCatLi')).includes('submit it: 5 points, 2 if it is one step away from the reference category or from an alternative the source accepts'), 'the steps on the first screen give the category\'s points: ' + await txt(page, '#stepsCatLi'));
  const total = (await txt(page, '#matchCount')).match(/^(\d+) matching cases \((\d+) total/);
  ok(total && +total[2] - +total[1] === 20, 'this week\'s 20 challenge cases are kept out of practice: ' + (total && total[0]));
  await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
  ok((await txt(page, '#caseNo')).includes('Weekly challenge · Case 1 of 20'), 'challenge case 1 of 20');
  ok(await vis(page, '#timer'), 'timer runs in the challenge');
  const chState = () => page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')));
  let s0 = await chState(); const wk = Object.keys(s0)[0], cid = s0[wk].ids[0];
  if (await page.locator('#btnCat').count()) {
    await page.locator('#choices button').first().click(); await page.click('#btnCat');
    s0 = await chState();
    if (!(await page.locator('#revealBox').count())) ok(s0[wk].open[cid] && typeof s0[wk].open[cid].cat === 'string' && !('mcOk' in s0[wk].open[cid]), 'the category is stored as soon as it is submitted, with no verdict: ' + JSON.stringify(s0[wk].open));
  }
  if (await page.locator('#btnTyped').count()) await type(page, 'zzzz qqqq');     // the typed answer kept at once and across a reload: section 7a, on cases chosen for it
  await finish(page);
  ok(await vis(page, '#revealBox'), 'challenge case finished');
  ok(!(await vis(page, '#selfBox')), 'no self-marking in the challenge');
  const st2 = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')));
  ok(st2[wk].done[cid] && !st2[wk].open[cid] && st2[wk].done[cid].order === 'cat', 'case recorded as done, in the new order');
  await page.reload();
  ok((await txt(page, '#btnChallenge')) === 'Resume' && (await txt(page, '#chText')).includes('done 1 of 20'), 'resume offered with 1 of 20 done');
  const t2 = (await txt(page, '#matchCount')).match(/^(\d+) matching/);
  ok(+t2[1] === +total[1] + 1, 'the finished challenge case returns to the practice pool');
  await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
  ok((await txt(page, '#caseNo')).includes('Case 2 of 20'), 'resumes at case 2');
  await page.click('#btnEnd2');
  ok(await vis(page, '#chResultCard'), 'result line card');
  await page.fill('#chName', 'Test | Person');
  const line = await page.inputValue('#chResultArea');
  const dn = (await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2'))))[wk].done[cid];
  ok(line.includes(` | ${dn.pts}/${dn.max} points | `) && dn.max === (dn.mcOk != null ? 5 : 0) + (dn.catIsDx ? 0 : 3) + dn.qOk.filter((v, i) => i !== dn.dxQ && v != null).length,
    'the result line carries the points of the new weights: ' + JSON.stringify([dn.pts, dn.max, dn.mcOk, dn.catIsDx]) + ' ' + line.slice(0, 80));
  ok(/^Cytology weekly challenge \d{4}-W\d\d v2 \| Test Person \| \d+\/\d+ points \| 1\/20 cases \| \d+\/\d+ categories right \| \d+ diagnoses right \| \d+:\d\d \| set [0-9A-F]{4} \| #[0-9A-F]{6}$/.test(line), 'result line format: ' + line);
  await page.click('#btnHome');
  await page.locator('#chCard details summary').click();
  await page.fill('#lbIn', line + '\n' + line.replace('Test Person', 'Cheat').replace(/(\d+)\/(\d+) points/, (m, a, b) => `${b}/${b} points`) + '\nnot a line');
  await page.click('#btnBoard');
  const lb = await txt(page, '#lbOut');
  ok(lb.includes('Test Person') && lb.includes('ok') && lb.includes('line was altered'), 'leaderboard ranks lines and flags an altered one');
  ok((await txt(page, '#lbMsg')).includes('1 line not recognised'), 'unrecognised line counted');
  // a line about another set of cases (an older or newer copy of the collection) is flagged, not ranked as equal
  const fnv = (t, salt = 'cq2:') => { let h = 2166136261; for (const x of Buffer.from(salt + t, 'utf8')) h = Math.imul(h ^ x, 16777619) >>> 0; return h.toString(16).toUpperCase().padStart(8, '0').slice(0, 6); };
  const body0 = line.slice(0, line.lastIndexOf(' | #'));
  ok(fnv(body0) === line.slice(-6), 'check code is the documented hash of the line, with the salt of this version');
  ok(fnv(body0, 'cq1:') !== line.slice(-6), 'the salt of the earlier version does not sign a line of this one');
  const other = body0.replace('Test Person', 'Old Copy').replace(/set [0-9A-F]{4}/, m => 'set ' + (m.slice(4) === '0000' ? '0001' : '0000'));
  await page.fill('#lbIn', line + '\n' + other + ' | #' + fnv(other)); await page.click('#btnBoard');
  const lb2 = await page.locator('#lbOut tr').allInnerTexts();
  ok(lb2.some(r => r.includes('Old Copy') && r.includes('other case set')) && lb2.some(r => r.includes('Test Person') && /\bok$/.test(r.trim())), 'a line from another case set is flagged: ' + lb2.join(' / '));
  // the week's set is kept once opened
  const pinned = (await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2'))))[wk].ids;
  ok(Array.isArray(pinned) && pinned.length === 20 && pinned.includes(cid), 'the opened set is stored for the week');
  // erasing the history keeps the challenge
  await page.click('#btnStats'); await page.click('#btnReset'); await page.click('#btnReset');
  const st3 = await page.evaluate(() => [JSON.parse(localStorage.getItem('cytoquiz.attempts.v1')).length, Object.keys(JSON.parse(localStorage.getItem('cytoquiz.challenge.v2'))[Object.keys(JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')))[0]].done).length]);
  ok(st3[0] === 0 && st3[1] === 1, 'erase clears attempts and keeps the challenge result: ' + st3);
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('7a. weekly challenge: the typed answer is stored as soon as it is submitted, and stays locked across a reload');
  {
    // cases with a category, a typed step and the source's diagnosis question: whatever the week draws, its case 1 has a typed step, and a typed answer that misses leaves it open
    const ids = all.filter(o => o.c.cat && o.c.typed === 'key' && !o.h.cat_is_dx && o.h.dx_q >= 0).map(o => o.c.id);
    T = await open(browser, ids); page = T.page;
    await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
    let s = await chState(); const w = Object.keys(s)[0], id = s[w].ids[0];
    ok(s[w].ids.length === 20 && s[w].ids.every(i => ids.includes(i)), 'a challenge of 20 cases, all with a typed step: ' + s[w].ids.length);
    await lockCat(page, byId(id), false);
    ok(await vis(page, '#btnTyped'), 'case 1 goes on at the typed diagnosis after the category');
    await type(page, 'zzzz qqqq');
    s = await chState();
    ok(!(await page.locator('#revealBox').count()) && await vis(page, '#stepDx'), 'a typed answer that misses leaves the case open, at the source\'s diagnosis question');
    ok(Object.keys(s[w].open).length === 1 && s[w].open[id] && s[w].open[id].tRes === 'none' && s[w].open[id].dx === 'zzzz qqqq' && !s[w].done[id], 'typed answer stored as soon as it is submitted: ' + JSON.stringify(s[w].open[id]));
    await page.reload(); await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
    ok((await txt(page, '#caseNo')).includes('Case 1 of 20') && (await page.inputValue('#txtDx')) === 'zzzz qqqq' && await page.locator('#txtDx').isDisabled() && (await txt(page, '#typedVerdict')).includes('No match'),
      'after a reload the typed answer is still locked in: ' + JSON.stringify([await page.inputValue('#txtDx'), await txt(page, '#typedVerdict')]));
    ok(!(await page.locator('#btnTyped').count()) && await vis(page, '#stepDx'), 'no second typed attempt after a reload: the case goes on at the diagnosis question');
    await finish(page);
    const d = (await chState())[w].done[id];
    ok(d && d.tRes === 'none' && d.dx === 'zzzz qqqq', 'the record keeps the typed answer of before the reload: ' + JSON.stringify(d && [d.dx, d.tRes]));
    ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  }

  console.log('7b. weekly challenge: the category lock across a reload; a case begun on the earlier version');
  const catIds = all.filter(o => o.c.cat && o.c.typed === 'key' && !o.h.cat_is_dx && OPT(o.c.reporting_system).some(v => nearOf(o, v))).map(o => o.c.id);
  T = await open(browser, catIds); page = T.page;
  await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
  let s7 = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2'))); const w7 = Object.keys(s7)[0], ids7 = s7[w7].ids;
  const x70 = byId(ids7[0]), chosen7 = OPT(x70.c.reporting_system).find(v => nearOf(x70, v)), hdr7 = await txt(page, '#hdrProgress');      // a category one step away
  await page.locator('#choices button').nth(OPT(x70.c.reporting_system).indexOf(chosen7)).click(); await page.click('#btnCat');
  s7 = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')));
  const o7 = s7[w7].open[ids7[0]];
  ok(o7 && o7.cat === chosen7 && !/mcOk|catNear|near|pts|max/.test(JSON.stringify(o7)) && Number.isFinite(o7.catSecs), 'the locked category is stored, with no verdict and nothing of "one step": ' + JSON.stringify(o7));
  ok((await txt(page, '#hdrProgress')) === hdr7 && !(await page.locator('#choices .near, #choices .mk, #verdicts').count()), 'the challenge shows nothing of the category\'s mark before the reference');
  await page.reload(); await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
  ok((await txt(page, '#catH')).endsWith('· locked') && (await page.locator('#choices button.sel').getAttribute('data-v')) === chosen7 && !(await page.locator('#btnCat').count())
    && (await page.locator('#choices button:visible').count()) === 1, 'after a reload the category is still locked, with the same choice');
  ok(await vis(page, '#txtDx') && !(await page.locator('#txtDx').isDisabled()), 'and the case goes on at the typed diagnosis');
  await finish(page);
  const d7 = (await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2'))))[w7].done[ids7[0]];
  ok(d7 && Number.isFinite(d7.catSecs) && d7.catSecs === o7.catSecs, 'the record made after the reload keeps the time to the category lock: ' + (d7 && d7.catSecs) + ' = ' + o7.catSecs);
  ok(d7 && d7.catNear === true && d7.pts === 2, 'a one-step miss in the challenge: 2 points, recorded as such: ' + JSON.stringify(d7 && [d7.catNear, d7.pts, d7.max]));
  await page.click('#btnNext');
  // the earlier version stored a typed answer and no category for case 3: it is finished in that order
  await page.evaluate(([w, id]) => { const s = JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')); s[w].open[id] = { t0: Date.now() - 5000, dx: 'x', tRes: 'none' }; localStorage.setItem('cytoquiz.challenge.v2', JSON.stringify(s)); }, [w7, ids7[2]]);
  await page.reload(); await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
  await finish(page); await page.click('#btnNext');           // case 2 in the new order
  const order7 = await page.evaluate(() => [...document.querySelector('#steps').children].map(e => e.id));
  ok(order7[0] === 'stepType' && order7[1] === 'stepCat' && (await page.inputValue('#txtDx')) === 'x' && await page.locator('#txtDx').isDisabled(), 'a case begun on the earlier version shows its typed answer locked, then the category: ' + order7);
  const x72 = byId(ids7[2]), near72 = OPT(x72.c.reporting_system).find(v => nearOf(x72, v));
  ok(!(await txt(page, '#catHint')).includes('points'), 'the earlier order states no category points: ' + await txt(page, '#catHint'));
  await page.locator('#choices button').nth(OPT(x72.c.reporting_system).indexOf(near72)).click(); await page.click('#btnCat');
  await finish(page);
  ok(!(await txt(page, '#verdicts')).includes('+2') && (await page.locator('#choices button.near').count()) === 0, 'no partial credit shown in the earlier order: ' + await txt(page, '#verdicts'));
  s7 = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')));
  const r7 = s7[w7].done[ids7[2]];
  ok(r7 && r7.order === 'dx' && r7.v === 4 && r7.tRes === 'none', 'its record says it was made in the earlier order: ' + JSON.stringify(r7 && [r7.order, r7.v, r7.tRes, r7.pts, r7.max]));
  ok(r7 && r7.mcOk === false && r7.catNear === false && r7.pts === 0 && r7.max === 4 + r7.qOk.filter((v, i) => i !== r7.dxQ && v != null).length,
    'the earlier order keeps its points: category 1 in the maximum, nothing for a choice one step away, and no one-step miss recorded: ' + JSON.stringify(r7 && [r7.pts, r7.max, r7.catNear, r7.qOk, r7.dxQ]));
  await page.click('#btnEnd');
  const line7 = await page.inputValue('#chResultArea'), done7 = Object.values((await chState())[w7].done), mc7 = done7.filter(r => r.mcOk != null);
  ok(done7.some(r => r.mcOk === false && r.catNear === true) && line7.includes(` | ${mc7.filter(r => r.mcOk === true).length}/${mc7.length} categories right | `),
    'the result line counts only right categories, not one-step misses, as right: ' + JSON.stringify([line7.match(/\d+\/\d+ categories right/), done7.map(r => [r.mcOk, r.catNear])]));
  ok(/ \| mixed order \| #[0-9A-F]{6}$/.test(line7), 'the result line of a week begun on the earlier version says "mixed order": ' + line7.slice(-40));
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('8. practice run over mixed cases');
  const kinds = [o => o.c.cat && o.h.dx_q >= 0 && o.h.choices.length > o.h.dx_q + 1, o => o.h.dx_q < 0 && (o.h.choices || []).length, o => o.c.cat && o.h.cat_is_dx && o.h.dx_q >= 0,
                 o => (o.h.accept || []).length, o => o.c.source === 'basel', o => o.c.source === 'peir', o => o.c.source === 'iarc_cervix', o => o.c.source === 'eurocytology'];
  const ids = [...new Set(kinds.map(f => (all.find(f) || {}).c).filter(Boolean).map(c => c.id))];
  T = await open(browser, ids); page = T.page; await startPractice(page);
  for (let i = 0; i < ids.length; i++) {
    await page.waitForFunction(() => document.querySelector('#mainImg').complete && document.querySelector('#mainImg').naturalWidth > 0);
    if (await page.locator('#btnCat').count()) { await page.locator('#choices button').nth(i % 2).click(); await page.click('#btnCat'); }
    if (await page.locator('#btnTyped').count()) { if (i % 2) await type(page, 'adenocarcinoma'); else await page.click('#btnNoType'); }
    await finish(page);
    ok(await vis(page, '#revealBox'), `mixed case ${i + 1} reaches the reveal`);
    const p = (await pts(page)).split(' / ').map(Number);
    ok(p[0] <= p[1] && p[1] > 0, `mixed case ${i + 1} points sane: ${p}`);
    ok((await txt(page, '#refBox')).length > 20, `mixed case ${i + 1} shows a reference`);
    await page.click('#btnNext');
  }
  ok(await vis(page, '#vStats'), 'results page after the mixed run');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  await browser.close();
  console.log(`${checks} checks, ${fails} failed`);
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
