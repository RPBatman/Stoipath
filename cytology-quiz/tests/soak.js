// Random walk through many cases, checking invariants at every reveal (points, thumbnails, nothing shown early).
// Usage: node tests/soak.js [n] [seed]     (same server as tests/flow.js)
const { chromium } = require('playwright');
const { loadCases, unseal } = require('./lib.js');
const ROOT = require('path').resolve(__dirname, '..'), URL = process.env.QUIZ_URL || 'http://127.0.0.1:8765/quiz.html';
const W = loadCases(ROOT + '/cases.js');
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
    const r = rnd();
    if (r < 0.1) { act.push('skip'); await page.click('#btnSkip'); }
    else {
      if (r < 0.45) { act.push('typed right'); await page.fill('#txtDx', h.answer_diagnosis || h.answer_category); await page.press('#txtDx', 'Enter'); }
      else if (r < 0.75) { act.push('typed other'); await page.fill('#txtDx', ['carcinoma', 'benign', 'lymphoma', 'no malignant cells', 'HSIL'][Math.floor(rnd() * 5)]); await page.click('#btnTyped'); }
      else { act.push('pass'); await page.click('#btnNoType'); }
      for (let g = 0; g < 8 && !(await vis('#revealBox')); g++) {
        if (await vis('#dxBtns')) {
          act.push('dx');
          if (await vis('#catBox')) { const k = await page.locator('#choices button').count(); await page.locator('#choices button').nth(Math.floor(rnd() * k)).click(); }
          for (const box of await page.locator('#dxQs .choices').all()) if (rnd() < 0.8) { const k = await box.locator('button').count(); await box.locator('button').nth(Math.floor(rnd() * k)).click(); }
          if (rnd() < 0.5) await page.keyboard.press('Enter'); else await page.click('#btnDx');
          if (await vis('#dxBtns')) { act.push('dx again'); await page.click('#btnDx'); }
        } else if (await vis('#followBtns')) {
          act.push('follow');
          if (await vis('#revealBox')) bad('reveal visible during the follow-up stage');
          if ((await page.locator('#thumbs .th.post').count()) > 0) bad('teaching thumbnails during the follow-up stage');
          for (const box of await page.locator('#followQs .choices').all()) if (rnd() < 0.8) { const k = await box.locator('button').count(); await box.locator('button').nth(Math.floor(rnd() * k)).click(); }
          await page.click('#btnFollow');
          if (await vis('#followBtns')) { act.push('follow again'); await page.click('#btnFollow'); }
        }
      }
    }
    if (!(await vis('#revealBox'))) { bad('reveal not reached'); break; }
    const st = await page.evaluate(() => { const a = JSON.parse(localStorage.getItem('cytoquiz.attempts.v1')); return { rec: a[a.length - 1], n: a.length, chip: document.querySelector('#ptsChip .pts').textContent,
      thumbs: document.querySelectorAll('#thumbs .th').length, ref: document.querySelector('#refBox').innerText, credit: document.querySelector('#credit').innerText }; });
    const rec = st.rec, nq = (h.choices || []).length, byCat = !!(c.cat && h.cat_is_dx) && !(h.dx_q >= 0);
    // follow-up questions count only once they were put: those after the diagnosis question, or all of them when a category question comes first
    const nFollow = (h.choices || []).filter((q, i) => h.dx_q >= 0 ? i > h.dx_q : !!c.cat).length;
    const max = 3 + (c.cat && !byCat ? 1 : 0) + nq - (h.dx_q >= 0 ? 1 : 0) - (act.includes('follow') ? 0 : nFollow);
    if (st.n !== n + 1) bad(`attempts stored: ${st.n}`);
    if (rec.id !== c.id) bad('record id');
    if (rec.max !== max) bad(`max ${rec.max}, expected ${max}`);
    if (rec.pts > rec.max || rec.pts < 0) bad(`points ${rec.pts} / ${rec.max}`);
    if (st.chip !== `${rec.pts} / ${rec.max}`) bad(`chip ${st.chip} against record ${rec.pts} / ${rec.max}`);
    if (act[0] === 'skip' && rec.pts !== 0) bad('skip scored');
    if (act[0] === 'typed right' && h.answer_diagnosis && rec.tRes !== 'full') bad(`reference diagnosis typed, marked ${rec.tRes}`);
    if (act[0] === 'typed right' && h.answer_diagnosis && rec.pts < 3) bad(`full typed answer scored ${rec.pts}`);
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
