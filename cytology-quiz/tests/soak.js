// Random walk through many cases, checking invariants at every step (nothing marked, recorded or shown before the reference) and at every reveal (points, thumbnails).
// Usage: node tests/soak.js [n] [seed]     (same server as tests/flow.js)
const { chromium } = require('playwright');
const { loadCases, unseal } = require('./lib.js');
const ROOT = require('path').resolve(__dirname, '..'), URL = process.env.QUIZ_URL || 'http://127.0.0.1:8765/quiz.html';
const W = loadCases(ROOT + '/cases.js');
const OPT = s => W.QUIZ_META.options[s], STEPS = W.QUIZ_META.steps || {};
const pairOf = (s, a, b) => (STEPS[s] || []).some(([i, j]) => (OPT(s)[i] === a && OPT(s)[j] === b) || (OPT(s)[i] === b && OPT(s)[j] === a));
const H = Object.fromEntries(W.CASES.map(c => [c.id, { c, h: unseal(c) }]));
const N = +process.argv[2] || 150;
let seed = +process.argv[3] || 12345;
const rnd = () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; };
(async () => {
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ viewport: { width: 1300, height: 900 } })).newPage();
  const errs = []; let fails = 0;
  page.on('pageerror', e => errs.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  await page.route('**/img/**', r => r.fulfill({ contentType: 'image/gif', body: Buffer.from('R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==', 'base64') }));   // pictures are not what is tested here
  await page.goto(URL);
  await page.selectOption('#selN', '0'); await page.click('#btnStart'); await page.waitForSelector('#vCase:not(.hidden)');
  const vis = s => page.locator(s).isVisible();
  for (let n = 0; n < N; n++) {
    const info = await page.evaluate(() => ({ no: document.querySelector('#caseNo').textContent, meta: document.querySelector('#meta').innerText, thumbs: document.querySelectorAll('#thumbs .th').length,
      src: document.querySelector('#mainImg').getAttribute('src') }));
    const o = Object.values(H).find(x => x.c.pre[0] === info.src && info.meta.includes((x.c.specimen || '').slice(0, 30)));
    const act = [], bad = m => { fails++; console.log(`FAIL case ${n + 1} (${o ? o.c.id : '?'}) [${act.join(', ')}]: ${m}`); };
    if (!o) { bad('case not identified'); break; }
    const { c, h } = o;
    if (info.thumbs !== (c.pre.length > 1 ? c.pre.length : 0)) bad(`thumbnails before the answer: ${info.thumbs} for ${c.pre.length} pictures`);
    const text0 = await page.locator('#vCase').innerText();
    if (h.credit && h.credit.length > 12 && text0.includes(h.credit)) bad('credit visible before the answer');
    // before the reference: no reference, no right or wrong on the categories, no record and no change of the points in the header
    const hdr0 = await page.locator('#hdrProgress').innerText();
    const early = async where => {
      const e = await page.evaluate(() => ({ ref: !!document.querySelector('#refBox'), marks: document.querySelectorAll('#choices .right, #choices .wrong, #choices .near, #choices .mk, #verdicts, #ptsChip').length,
        hdr: document.querySelector('#hdrProgress').textContent, recs: (JSON.parse(localStorage.getItem('cytoquiz.attempts.v1') || '[]')).length, typed: !!document.querySelector('#txtDx'), cat: !!document.querySelector('#btnCat') }));
      if (e.ref) bad(`reference in the page at ${where}`);
      if (e.marks) bad(`category marked right or wrong at ${where}`);
      if (e.hdr !== hdr0) bad(`header points moved at ${where}: ${hdr0} -> ${e.hdr}`);
      if (e.recs !== n) bad(`attempt recorded at ${where}`);
      if (e.cat && e.typed) bad(`typed step in the page during the category step`);
    };
    const r = rnd(), mode = r < 0.1 ? 'skip' : r < 0.45 ? 'typed right' : r < 0.75 ? 'typed other' : 'pass';
    act.push(mode);
    if (mode === 'skip') await page.click('#btnSkip');
    else {
      let skipped = false;
      if (await page.locator('#btnCat').count()) {
        await early('the category step');
        const opts = W.QUIZ_META.options[c.reporting_system], k = mode === 'typed right' ? opts.indexOf(h.answer_category) : Math.floor(rnd() * opts.length);
        if (rnd() < 0.3 && k < 9) await page.keyboard.press(String(k + 1)); else await page.locator('#choices button').nth(k).click();
        act.push('category ' + k);
        if (rnd() < 0.5) await page.keyboard.press('Enter'); else await page.click('#btnCat');
        if (!(await page.locator('#revealBox').count())) await early('the category lock');
        if (!(await page.locator('#refBox').count()) && rnd() < 0.05) { act.push('skip the rest'); skipped = true; await page.click('#btnSkip'); }
      }
      if (!skipped && await page.locator('#btnTyped').count()) {
        if (mode === 'typed right') { await page.fill('#txtDx', h.answer_diagnosis || h.answer_category); await page.press('#txtDx', 'Enter'); }
        else if (mode === 'typed other') { await page.fill('#txtDx', ['carcinoma', 'benign', 'lymphoma', 'no malignant cells', 'HSIL'][Math.floor(rnd() * 5)]); await page.click('#btnTyped'); }
        else await page.click('#btnNoType');
        if (!(await page.locator('#refBox').count())) await early('the typed answer');
      }
      for (let g = 0; g < 16 && !(await page.locator('#revealBox').count()); g++) {
        if (await page.locator('#btnDx').count()) {
          act.push('dx');
          for (const box of await page.locator('#dxQs .choices').all()) if (rnd() < 0.8) { const k = await box.locator('button').count(); await box.locator('button').nth(Math.floor(rnd() * k)).click(); }
          await early('the diagnosis step');
          if (rnd() < 0.5) await page.keyboard.press('Enter'); else await page.click('#btnDx');
          if (await page.locator('#btnDx').count()) { act.push('dx again'); await page.click('#btnDx'); }
        } else if (await page.locator('#btnFollow').count()) {
          if (!act.includes('follow')) act.push('follow');
          if (await page.locator('#revealBox').count()) bad('reveal in the page during the further questions');
          if ((await page.locator('#thumbs .th.post').count()) > 0) bad('teaching thumbnails during the further questions');
          if ((await page.locator('#followQs .choices:not(.locked)').count()) !== 1) bad('not exactly one open further question');
          const box = page.locator('#followQs .choices:not(.locked)');
          if (rnd() < 0.85) { const k = await box.locator('button').count(); await box.locator('button').nth(Math.floor(rnd() * k)).click(); await page.click('#btnFollow'); }
          else { act.push('leave the rest'); await page.click('#btnNoFollow'); }
        }
      }
    }
    if (!(await vis('#revealBox'))) { bad('reveal not reached'); break; }
    const st = await page.evaluate(() => { const a = JSON.parse(localStorage.getItem('cytoquiz.attempts.v1')); return { rec: a[a.length - 1], n: a.length, chip: document.querySelector('#ptsChip .pts').textContent,
      thumbs: document.querySelectorAll('#thumbs .th').length, ref: document.querySelector('#refBox').innerText, credit: document.querySelector('#credit').innerText }; });
    const rec = st.rec, nq = (h.choices || []).length, catDx = !!(c.cat && h.cat_is_dx), byCat = catDx && !(h.dx_q >= 0);
    // further questions count only once their stage ran: those after the diagnosis question, or all of them when there is none
    const nFollow = (h.choices || []).filter((q, i) => h.dx_q >= 0 ? i > h.dx_q : true).length;
    // the category 5 where there is one; the diagnosis 3 unless the category is it; the source's diagnosis question is in neither maximum
    const max = (c.cat ? 5 : 0) + (catDx ? 0 : 3) + nq - (h.dx_q >= 0 ? 1 : 0) - (act.includes('follow') ? 0 : nFollow);
    const acc = [h.answer_category].concat(h.accept || []), chose = rec.chose, isNear = !!c.cat && rec.mcOk === false && acc.some(r => pairOf(c.reporting_system, chose, r));
    if (st.n !== n + 1) bad(`attempts stored: ${st.n}`);
    if (rec.id !== c.id) bad('record id');
    if (rec.max !== max) bad(`max ${rec.max}, expected ${max}`);
    if (rec.pts > rec.max || rec.pts < 0) bad(`points ${rec.pts} / ${rec.max}`);
    if (st.chip !== `${rec.pts} / ${rec.max}`) bad(`chip ${st.chip} against record ${rec.pts} / ${rec.max}`);
    if (rec.v !== 4 || rec.order !== 'cat') bad(`record of version ${rec.v}, order ${rec.order}`);
    if (act[0] === 'skip' && rec.pts !== 0) bad('skip scored');
    if (c.cat ? rec.catNear !== isNear : rec.catNear !== null) bad(`catNear ${rec.catNear}, expected ${c.cat ? isNear : null} (chose ${chose})`);
    if (c.cat && !act.includes('skip the rest') && act[0] !== 'skip') {     // the category's share of the points, the rest from the diagnosis and the questions
      const catPts = rec.mcOk ? 5 : isNear ? 2 : 0, rest = rec.pts - catPts;
      if (rest < 0 || rest > rec.max - 5) bad(`category ${catPts} of ${rec.pts} / ${rec.max}`);
      if (catDx && rec.pts !== catPts + rec.qOk.filter((v, i) => i !== h.dx_q && v === true).length) bad(`category that is the diagnosis: ${rec.pts}, category ${catPts}`);
    }
    if (act[0] === 'typed right' && !act.includes('skip the rest')) {
      if (catDx) { if (rec.mcOk !== true || rec.tRes !== null || rec.pts < 5) bad(`reference category chosen where it is the diagnosis: ${rec.mcOk} ${rec.tRes} ${rec.pts}`); }
      else if (h.answer_diagnosis && rec.tRes !== 'full') bad(`reference diagnosis typed, marked ${rec.tRes}`);
      else if (h.answer_diagnosis && rec.pts < 3) bad(`full typed answer scored ${rec.pts}`);
    }
    if (st.thumbs !== (c.pre.length + (c.n_post || 0) > 1 ? c.pre.length + (c.n_post || 0) : 0)) bad(`thumbnails after the answer: ${st.thumbs}`);
    if (h.answer_diagnosis && !st.ref.includes(h.answer_diagnosis)) bad('reference diagnosis not shown');
    if (!st.credit) bad('no credit line');
    await page.click('#btnNext');
    if (n < N - 1 && !(await vis('#vCase'))) { console.log('session ended early at', n + 1); break; }
  }
  if (errs.length) { fails++; console.log('page errors:', errs.slice(0, 5)); }
  console.log(`soak: ${N} cases, ${fails} failures`);
  await browser.close(); process.exit(fails ? 1 : 0);
})().catch(e => { console.error(String(e).split('\n').slice(0, 6).join('\n')); process.exit(2); });
