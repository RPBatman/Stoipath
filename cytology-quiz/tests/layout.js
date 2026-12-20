// Layout checks for quiz.html: on a wide screen the case fills the window and the page does not scroll, the picture keeps most of it,
// the submit button of every step is in view, the picture is refitted or keeps its zoom when the viewer changes size, each case starts at the top
// of the answer column; on a tall tablet the picture stays in view while answering; the setup and results pages use the width in columns.
// Usage: (cd cytology-quiz && python3 -m http.server 8765 --bind 127.0.0.1 &) ; node tests/layout.js
const { chromium } = require('playwright');
const fs = require('fs');
const { loadCases, unseal } = require('./lib.js');
const ROOT = require('path').resolve(__dirname, '..'), URL = process.env.QUIZ_URL || 'http://127.0.0.1:8765/quiz.html';
const W = loadCases(ROOT + '/cases.js'), SRC = fs.readFileSync(ROOT + '/cases.js', 'utf8');
const all = W.CASES.filter(c => c.pre && c.pre.length).map(c => ({ c, h: unseal(c) }));
let fails = 0, checks = 0;
const ok = (cond, what) => { checks++; console.log((cond ? 'ok   ' : 'FAIL ') + what); if (!cond) fails++; };
const find = (f, what) => { const x = all.find(f); if (!x) throw new Error('no case for: ' + what); return x; };
const nq = o => (o.h.choices || []).length, post = o => (o.h.post || []).length;
// a case with every step: category, typed diagnosis, the source's diagnosis question, further questions after the reference
const STEPS = find(o => o.c.cat && !o.h.cat_is_dx && o.c.typed === 'key' && o.h.dx_q >= 0 && nq(o) > o.h.dx_q + 1 && o.c.pre.length === 1 && post(o) >= 1, 'every step, one picture, teaching pictures');
const ONE = find(o => o.c.pre.length === 1 && post(o) >= 1 && o.c.id !== STEPS.c.id && !nq(o), 'one picture with teaching pictures');
const MANY = find(o => o.c.pre.length >= 12 && post(o) >= 1, 'twelve pictures or more, with teaching pictures');   // the teaching thumbnails start below the end of the rail
const LONG = all.filter(o => !o.c.cat && o.c.typed === 'key').sort((a, b) => (b.c.history || '').length - (a.c.history || '').length)[0];   // starts at the typed step, history longer than the column
const LONGCAT = all.filter(o => o.c.cat && !o.h.cat_is_dx && o.c.typed === 'key').sort((a, b) => (b.c.history || '').length - (a.c.history || '').length)[0];   // a category case with the longest history
const OTHER = find(o => o.c.cat && o.c.id !== STEPS.c.id && o.c.id !== ONE.c.id, 'a second case');

async function open(browser, ids, viewport, opts = {}) {
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: 1, hasTouch: !!opts.touch });
  const page = await ctx.newPage();
  page.errs = [];
  page.on('pageerror', e => page.errs.push(e.message));
  if (opts.recs) await page.addInitScript(r => { try { localStorage.setItem('cytoquiz.attempts.v1', JSON.stringify(r)); } catch (e) {} }, opts.recs);
  if (ids) await page.route('**/cases.js', r => r.fulfill({ contentType: 'application/javascript', body: SRC + `\n{ const I = ${JSON.stringify(ids)}; window.CASES = I.map(i => window.CASES.find(c => c.id === i)); }` }));
  await page.goto(URL);
  await page.waitForSelector('#vSetup:not(.hidden)');
  return page;
}
async function startAll(page) {
  await page.evaluate(() => { Math.random = () => 0.999; });             // keep the listed order
  await page.selectOption('#selN', '0'); await page.click('#btnStart'); await page.waitForSelector('#vCase:not(.hidden)');
  await page.waitForFunction(() => document.querySelector('#mainImg').naturalWidth > 0);
}
const rest = page => page.waitForTimeout(700);                         // smooth scrolling and the refit have come to rest
// the geometry of the case screen as it is now
const geo = (page, submit) => page.evaluate(sel => {
  const W = innerWidth, H = innerHeight, v = document.querySelector('#viewer').getBoundingClientRect();
  const vis = Math.max(0, Math.min(H, v.bottom) - Math.max(0, v.top)) * Math.max(0, Math.min(W, v.right) - Math.max(0, v.left));
  const b = sel && document.querySelector(sel), r = b && b.getBoundingClientRect();
  const wide = [...document.querySelectorAll('body *')].filter(e => { const q = e.getBoundingClientRect(); if (!q.width || (q.right <= W + 1 && q.left >= -1)) return false;
    for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) if (getComputedStyle(p).overflowX !== 'visible') return false; return true; }).map(e => e.id || e.tagName);
  return { scroll: document.documentElement.scrollHeight - H, share: vis / (W * H), inView: vis / (v.width * v.height || 1), submit: !!r && r.width > 0 && r.top >= -1 && r.bottom <= H + 1 && r.left >= -1 && r.right <= W + 1, wide };
}, submit);
// the point of the picture (in picture pixels) under the centre of the viewer, and how far the fitted picture's centre is from the viewer's
const centre = page => page.evaluate(() => {
  const v = document.querySelector('#viewer').getBoundingClientRect(), i = document.querySelector('#mainImg'), r = i.getBoundingClientRect(), s = r.width / i.naturalWidth;
  return { px: (v.left + v.width / 2 - r.left) / s, py: (v.top + v.height / 2 - r.top) / s, s, dx: (r.left + r.width / 2) - (v.left + v.width / 2), dy: (r.top + r.height / 2) - (v.top + v.height / 2),
           fits: Math.abs(r.width - v.width) <= 2 || Math.abs(r.height - v.height) <= 2, rail: document.querySelectorAll('#thumbs .th').length, vw: Math.round(v.width), vh: Math.round(v.height) };
});
async function walkSteps(page, label, cb) {                             // category, typed, options, further questions, reveal; cb(step, submit selector) at each
  await cb('category', '#btnCat');
  await page.locator('#choices button').first().click(); await page.click('#btnCat'); await rest(page);
  await cb('typed diagnosis', '#btnTyped');
  await page.fill('#txtDx', 'zzzz qqqq'); await page.click('#btnTyped'); await rest(page);
  await cb('options', '#btnDx');
  for (const el of await page.locator('#dxQs .choices').all()) await el.locator('button').first().click();
  await page.click('#btnDx'); await rest(page);
  await cb('further question', '#btnFollow');
  for (let g = 0; g < 12 && await page.locator('#btnFollow').count(); g++) { await page.locator('#followQs .choices:not(.locked) button').first().click(); await page.click('#btnFollow'); }
  await rest(page);
  await cb('reveal', '#btnNext');
}

(async () => {
  const browser = await chromium.launch();
  const errs = [];
  console.log(`cases: ${STEPS.c.id} (every step), ${ONE.c.id} (one picture, teaching pictures), ${OTHER.c.id}`);

  // x. the wide case screen at common sizes, a short laptop window among them; hh. the reference is scrolled into the visible part of the answer column
  for (const vp of [{ width: 1366, height: 768 }, { width: 1920, height: 1080 }, { width: 1280, height: 600 }]) {
    const page = await open(browser, [STEPS.c.id], vp);
    await startAll(page); await rest(page);
    await walkSteps(page, '', async (step, sub) => {
      const g = await geo(page, sub);
      ok(g.scroll <= 1 && g.share >= 0.52 && g.submit && !g.wide.length,
        `${vp.width}x${vp.height}, ${step}: the page does not scroll (${g.scroll}), the viewer covers ${Math.round(100 * g.share)}% of the window, the submit button is in view (${g.submit}), nothing wider than the window (${g.wide.slice(0, 3)})`);
      if (step !== 'further question' || vp.width !== 1366) return;
      const r = await page.evaluate(() => { const a = document.querySelector('#acol').getBoundingClientRect(), b = document.querySelector('#refBox').getBoundingClientRect(); return { top: Math.round(b.top - a.top), h: Math.round(a.height) }; });
      ok(r.top >= -1 && r.top < r.h / 2, `1366x768: when the reference is shown its top is in the upper half of the answer column (${r.top} of ${r.h} px)`);
    });
    errs.push(...page.errs); await page.context().close();
  }

  // x2. tablets held sideways and a laptop window at 150 % zoom: one column, and at every step the picture is in view with the submit button
  for (const vp of [{ width: 1024, height: 768 }, { width: 911, height: 512 }]) {
    const page = await open(browser, [STEPS.c.id], vp);
    await startAll(page); await rest(page);
    await walkSteps(page, '', async (step, sub) => {
      await page.locator(sub).scrollIntoViewIfNeeded(); await rest(page);
      const g = await geo(page, sub);
      ok(g.inView >= 0.8 && g.submit && !g.wide.length, `${vp.width}x${vp.height}, ${step}: with its submit button in view, ${Math.round(100 * g.inView)}% of the viewer is in view; nothing wider than the window (${g.wide.slice(0, 3)})`);
    });
    errs.push(...page.errs); await page.context().close();
  }

  // ff. a laptop screen less the browser's bars: the category question and its first option are on the first screen, above the buttons, even after a long history
  {
    const page = await open(browser, [LONGCAT.c.id], { width: 1366, height: 657 });
    await startAll(page); await rest(page);
    const r = await page.evaluate(() => { const bar = document.querySelector('#actBar').getBoundingClientRect(), h = document.querySelector('#catH').getBoundingClientRect(), o = document.querySelector('#choices button').getBoundingClientRect();
      return { h: Math.round(h.top), o: Math.round(o.bottom), bar: Math.round(bar.top), more: !!document.querySelector('#histMore:not(.hidden)') }; });
    ok(r.h >= 0 && r.o <= r.bar && r.more, `1366x657, ${LONGCAT.c.id} (history of ${(LONGCAT.c.history || '').length} characters): the category heading (${r.h}) and its first option (bottom ${r.o}) are above the buttons (${r.bar}); "Show all" offered (${r.more})`);
    if (r.more) await page.click('#histMore');
    const open2 = await page.evaluate(() => { const d = document.querySelector('#meta .hist'); return d.scrollHeight <= d.clientHeight + 1 && document.querySelector('#histMore').textContent === 'Show less'; });
    ok(open2, '"Show all" shows the whole history');
    errs.push(...page.errs); await page.context().close();
  }

  // gg, jj. on a wide screen the thumbnails are a rail beside the viewer, not a row under it, and the history is a list of label and text on one line
  {
    const page = await open(browser, [MANY.c.id], { width: 1366, height: 768 });
    await startAll(page); await rest(page);
    const r = await page.evaluate(() => { const v = document.querySelector('#viewer').getBoundingClientRect(), t = document.querySelector('#thumbs').getBoundingClientRect();
      const dt = document.querySelector('#meta dt').getBoundingClientRect(), dd = document.querySelector('#meta dd').getBoundingClientRect();
      return { rail: t.right <= v.left + 1 && Math.abs(t.top - v.top) <= 1 && t.height >= v.height - 1, meta: Math.abs(dt.top - dd.top) <= 4 && dt.right <= dd.left }; });
    ok(r.rail, '1366x768: the thumbnails are a rail on the left of the viewer, as tall as it');
    ok(r.meta, '1366x768: the history list has its labels and texts side by side');
    errs.push(...page.errs); await page.context().close();
  }

  // kk. a double click on the last further question's submit button: the second click does not open the next case
  {
    const page = await open(browser, [STEPS.c.id, OTHER.c.id], { width: 1366, height: 768 });
    await startAll(page);
    await page.locator('#choices button').first().click(); await page.click('#btnCat');
    await page.fill('#txtDx', 'zzzz qqqq'); await page.click('#btnTyped');
    for (const el of await page.locator('#dxQs .choices').all()) await el.locator('button').first().click();
    await page.click('#btnDx');
    for (let g = 0; g < 12 && await page.locator('#btnFollow').count(); g++) {
      await page.locator('#followQs .choices:not(.locked) button').first().click();
      const last = await page.evaluate(() => /Question (\d+) of (\d+)/.exec(document.querySelector('#followN').textContent).slice(1).every((x, i, a) => x === a[1]));
      if (last) await page.dblclick('#btnFollow'); else await page.click('#btnFollow');
    }
    await rest(page);
    const no = await page.locator('#caseNo').innerText(), rv = await page.locator('#revealBox').count();
    ok(rv === 1 && no.includes('Case 1 of'), `a double click on the last further question shows the reveal and stays on the case (${no}, reveal ${rv})`);
    if (rv === 1) { await page.waitForTimeout(700); await page.click('#btnNext'); await page.waitForSelector('#stepCat, #stepType'); }
    ok((await page.locator('#caseNo').innerText()).includes('Case 2 of'), 'a single click on "Next case" then opens the next case');
    errs.push(...page.errs); await page.context().close();
  }

  // ii. text lines stay readable (at most 100 characters) on a tablet held sideways and on a large screen, notices included
  {
    const longest = page => page.evaluate(() => {
      const cv = document.createElement('canvas').getContext('2d'); let best = { chars: 0, where: '' };
      const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, { acceptNode: t => t.nodeValue.trim().length > 30 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT });
      for (let t; (t = tw.nextNode());) {
        const el = t.parentElement; if (!el.getClientRects().length || el.closest('textarea,script,style,table')) continue;
        const s = getComputedStyle(el), txt = t.nodeValue.replace(/\s+/g, ' '); cv.font = `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
        const avg = cv.measureText(txt).width / txt.length, rg = document.createRange(); rg.selectNodeContents(t);
        for (const r of rg.getClientRects()) { const ch = Math.round(r.width / avg); if (ch > best.chars) best = { chars: ch, where: (el.id || el.className || el.tagName) + ': ' + txt.trim().slice(0, 30) }; }
      }
      return best; });
    for (const vp of [{ width: 1024, height: 768 }, { width: 1099, height: 800 }, { width: 1920, height: 1080 }]) {
      const page = await open(browser, [STEPS.c.id], vp);
      await page.evaluate(() => { document.querySelector('#noStore').classList.remove('hidden'); document.querySelector('#noPics').textContent = 'Pictures are missing from the img folder beside this page (3 of 9 tried did not load). If the collection came as several zip files, unpack every one of them into the same folder. If the folder is synced from a shared drive, wait until the sync has finished. Then reload this page.'; document.querySelector('#noPics').classList.remove('hidden'); });
      const a = await longest(page);
      await startAll(page);
      await walkSteps(page, '', async () => {});
      await rest(page);
      const b = await longest(page);
      ok(a.chars <= 100 && b.chars <= 100, `${vp.width}x${vp.height}: the longest line is ${a.chars} characters on the setup page with both notices (${a.where}) and ${b.chars} at the reveal (${b.where})`);
      errs.push(...page.errs); await page.context().close();
    }
  }

  // ll. the ranking takes the width of the setup page: its table fits without scrolling sideways
  {
    const page = await open(browser, null, { width: 1366, height: 768 });
    if (await page.locator('#chCard:not(.hidden)').count()) {
      const line = n => `Cytology weekly challenge 2026-W40 v2 | ${n} | 40/64 points | 20/20 cases | 12/16 categories right | 9 diagnoses right | 15:00 | set 0000 | #000000`;
      await page.locator('#chCard details summary').click(); await page.fill('#lbIn', [line('Ana'), line('Ben')].join('\n')); await page.click('#btnBoard'); await rest(page);
      const r = await page.evaluate(() => { const o = document.querySelector('#lbOut'), t = o.querySelector('table'), row = t.querySelectorAll('tr')[1].getBoundingClientRect();
        return { box: Math.round(o.clientWidth), table: Math.round(t.scrollWidth), row: Math.round(row.height) }; });
      ok(r.table <= r.box + 1 && r.box >= 900 && r.row <= 60, `1366x768: the ranking is ${r.box} px wide, its table ${r.table} px, a row ${r.row} px tall`);
    } else ok(true, 'no weekly challenge in this collection: no ranking to lay out');
    errs.push(...page.errs); await page.context().close();
  }

  // mm. a very wide screen: the counts of the setup lists stay near their labels, and the practice card is not stretched below its content
  {
    const page = await open(browser, null, { width: 2560, height: 1440 });
    const r = await page.evaluate(() => { const far = Math.max(0, ...[...document.querySelectorAll('#vSetup fieldset label.ck')].map(l => { const n = l.querySelector('.n'); return n ? n.getBoundingClientRect().right - l.getBoundingClientRect().left : 0; }));
      const c = document.querySelector('#pracCard').getBoundingClientRect(), last = document.querySelector('#setupMsg').getBoundingClientRect();
      const l = document.querySelector('#linkCard').getBoundingClientRect();
      return { far: Math.round(far), gap: Math.round(c.bottom - last.bottom), link: Math.round(l.bottom - c.bottom), scroll: document.documentElement.scrollHeight - innerHeight }; });
    ok(r.far <= 560 && r.gap <= 40, `2560x1440: a count is at most ${r.far} px from the start of its label; the practice card ends ${r.gap} px below its last line`);
    ok(Math.abs(r.link) <= 2 && r.scroll <= 0, `2560x1440: the link-only list ends with the practice card (${r.link} px apart) and the setup page does not scroll (${r.scroll})`);
    errs.push(...page.errs); await page.context().close();
  }

  // y. a one-picture case: at the reveal the teaching pictures bring the thumbnail rail, and the fitted picture is refitted to the narrower viewer
  {
    const page = await open(browser, [ONE.c.id], { width: 1366, height: 768 });
    await startAll(page); await rest(page);
    const a = await centre(page);
    for (let g = 0; g < 12 && !(await page.locator('#revealBox').count()); g++) {
      if (await page.locator('#btnCat').count()) { await page.locator('#choices button').first().click(); await page.click('#btnCat'); }
      else if (await page.locator('#btnTyped').count()) { await page.fill('#txtDx', 'zzz'); await page.click('#btnTyped'); }
      else if (await page.locator('#btnDx').count()) { await page.click('#btnDx'); if (await page.locator('#btnDx').count()) await page.click('#btnDx'); }
    }
    await rest(page);
    const b = await centre(page);
    ok(a.rail === 0 && b.rail > 1 && b.vw < a.vw && b.fits && Math.abs(b.dx) <= 2 && Math.abs(b.dy) <= 2,
      `the rail appears at the reveal (${a.rail} -> ${b.rail} thumbnails, viewer ${a.vw} -> ${b.vw} px wide) and the fitted picture is refitted and centred (off by ${b.dx.toFixed(1)}, ${b.dy.toFixed(1)} px)`);
    errs.push(...page.errs); await page.context().close();
  }

  // z. zoomed in: the point under the centre of the viewer stays there when the window is resized, and when the rail appears at the reveal
  {
    const page = await open(browser, [ONE.c.id], { width: 1366, height: 768 });
    await startAll(page); await rest(page);
    await page.click('#zIn'); await page.click('#zIn'); await rest(page);
    const a = await centre(page);
    await page.setViewportSize({ width: 1200, height: 768 }); await rest(page);
    const b = await centre(page);
    const d = Math.hypot(b.px - a.px, b.py - a.py) * b.s;
    ok(b.vw < a.vw && Math.abs(b.s - a.s) < 1e-6 && d <= 2, `zoomed in, window 1366 -> 1200 wide: zoom kept (${a.s.toFixed(3)} -> ${b.s.toFixed(3)}), the centre point moved ${d.toFixed(1)} px`);
    for (let g = 0; g < 12 && !(await page.locator('#revealBox').count()); g++) {
      if (await page.locator('#btnCat').count()) { await page.locator('#choices button').first().click(); await page.click('#btnCat'); }
      else if (await page.locator('#btnTyped').count()) { await page.fill('#txtDx', 'zzz'); await page.click('#btnTyped'); }
      else if (await page.locator('#btnDx').count()) { await page.click('#btnDx'); if (await page.locator('#btnDx').count()) await page.click('#btnDx'); }
    }
    await rest(page);
    const c = await centre(page), e = Math.hypot(c.px - b.px, c.py - b.py) * c.s;
    ok(c.rail > 1 && c.vw < b.vw && Math.abs(c.s - b.s) < 1e-6 && e <= 2, `zoomed in, the rail appears at the reveal (viewer ${b.vw} -> ${c.vw} px): zoom kept, the centre point moved ${e.toFixed(1)} px`);
    errs.push(...page.errs); await page.context().close();
  }

  // aa. the next case opens at the top of the answer column
  {
    const page = await open(browser, [STEPS.c.id, OTHER.c.id], { width: 1366, height: 768 });
    await startAll(page);
    await walkSteps(page, '', async () => {});
    const end = await page.evaluate(() => { const a = document.querySelector('#acol'); a.scrollTop = a.scrollHeight; return a.scrollTop; });
    await page.click('#btnNext'); await page.waitForSelector('#stepCat, #stepType'); await rest(page);
    const top = await page.evaluate(() => document.querySelector('#acol').scrollTop);
    ok(end > 100 && top === 0, `the next case opens at the top of the answer column (scrolled to ${end}, then ${top})`);
    errs.push(...page.errs); await page.context().close();
  }

  // aa2. a case that starts at the typed step: the text box has the focus, and the column still shows the start of the history (a short window, as the history is cut to a few lines)
  {
    const page = await open(browser, [LONG.c.id], { width: 1366, height: 460 });
    await startAll(page); await rest(page);
    const s = await page.evaluate(() => ({ top: document.querySelector('#acol').scrollTop, focus: document.activeElement && document.activeElement.id, tall: document.querySelector('#acol').scrollHeight > document.querySelector('#acol').clientHeight }));
    ok(s.tall && s.top === 0 && s.focus === 'txtDx', `${LONG.c.id} (history of ${(LONG.c.history || '').length} characters): the column opens at the top (${s.top}) with the focus in the text box (${s.focus})`);
    errs.push(...page.errs); await page.context().close();
  }

  // bb. a tall tablet: the picture stays in view at the category and at the options
  {
    const page = await open(browser, [STEPS.c.id], { width: 820, height: 1180 }, { touch: true });
    await startAll(page); await rest(page);
    await walkSteps(page, '', async (step, sub) => {
      if (step !== 'category' && step !== 'options') return;
      await page.locator(sub).scrollIntoViewIfNeeded(); await rest(page);
      const g = await geo(page, sub);
      ok(g.inView >= 0.8 && g.submit && !g.wide.length, `820x1180, ${step}: with its submit button in view, ${Math.round(100 * g.inView)}% of the viewer is in view; nothing wider than the screen (${g.wide.slice(0, 3)})`);
    });
    errs.push(...page.errs); await page.context().close();
  }

  // ee. the link to the teaching pictures scrolls the rail down to the first of them
  {
    const page = await open(browser, [MANY.c.id], { width: 1366, height: 768 });
    await startAll(page);
    for (let g = 0; g < 12 && !(await page.locator('#revealBox').count()); g++) {
      if (await page.locator('#btnCat').count()) { await page.locator('#choices button').first().click(); await page.click('#btnCat'); }
      else if (await page.locator('#btnTyped').count()) { await page.click('#btnNoType'); }
      else if (await page.locator('#btnDx').count()) { await page.click('#btnDx'); if (await page.locator('#btnDx').count()) await page.click('#btnDx'); }
      else if (await page.locator('#btnFollow').count()) await page.click('#btnNoFollow');
    }
    const inRail = () => page.evaluate(n => { const s = document.querySelector('#thumbs').getBoundingClientRect(), t = document.querySelectorAll('#thumbs .th')[n].getBoundingClientRect();
      return t.top >= s.top - 1 && t.bottom <= s.bottom + 1 && t.left >= s.left - 1 && t.right <= s.right + 1; }, MANY.c.pre.length);
    const before = await inRail();
    await page.click('#toPost'); await rest(page);
    const after = await inRail(), on = await page.evaluate(() => [...document.querySelectorAll('#thumbs .th')].findIndex(t => t.classList.contains('on')));
    ok(!before && after && on === MANY.c.pre.length, `${MANY.c.id}: the first teaching thumbnail is below the end of the rail (${!before}), the link shows it and scrolls the rail to it (${after}, picture ${on + 1})`);
    errs.push(...page.errs); await page.context().close();
  }

  // cc, dd. setup and results on the whole collection: the start button on the first screen, columns, a results page of moderate length
  {
    const opts = W.QUIZ_META.options || {}, cat = all.filter(o => o.c.cat && (opts[o.c.reporting_system] || []).length).slice(0, 48);
    // records of the present order and weights: category 5 if right, 2 if one step away (catNear), else 0; typed 3, close 2; the maximum 8.
    // Every third record misses the category: one step away where the table of cases.js has a pair for it (every other such miss), further off otherwise.
    const stepPairs = W.QUIZ_META.steps || {}, oneStep = (s, a, b) => (stepPairs[s] || []).some(([i, j]) => { const L = opts[s]; return (L[i] === a && L[j] === b) || (L[i] === b && L[j] === a); });
    const recs = cat.map((o, i) => { const ref = o.h.answer_category, s = o.c.reporting_system, list = opts[s], acc = [ref].concat(o.h.accept || []);
      const nearV = list.find(v => !acc.includes(v) && acc.some(r => oneStep(s, v, r))), farV = list.find(v => !acc.includes(v) && !acc.some(r => oneStep(s, v, r)));
      const chose = i % 3 ? ref : (i % 6 === 0 && nearV) || farV || nearV, mcOk = chose === ref, catNear = !mcOk && acc.some(r => oneStep(s, chose, r));
      const tRes = ['full', 'partial', 'none'][i % 3], pts = (mcOk ? 5 : catNear ? 2 : 0) + (tRes === 'full' ? 3 : tRes === 'partial' ? 2 : 0);
      return { v: 4, order: 'cat', id: o.c.id, t: new Date(Date.UTC(2026, 10, 1, 0, i)).toISOString(), mode: 'practice', week: null, system: s, ref, organ: o.c.organ_system || null, source: o.c.source,
               self: null, secs: 60, chose, mcOk, catNear, catAuto: false, qOk: [], dxQ: -1, catIsDx: false, keyed: true, typedOffered: true, dx: 'reactive changes', tRes, skipped: false, pts, max: 8, score: pts / 8, catSecs: 10 }; });
    let page = await open(browser, null, { width: 1366, height: 768 });
    const btn = await page.evaluate(() => { const r = document.querySelector('#btnStart').getBoundingClientRect(); return { bottom: Math.round(r.bottom), h: innerHeight }; });
    ok(btn.bottom <= btn.h, `1366x768: "Start practice" is on the first screen (bottom ${btn.bottom} of ${btn.h})`);
    errs.push(...page.errs); await page.context().close();
    page = await open(browser, null, { width: 1920, height: 1080 }, { recs });
    const side = (a, b) => page.evaluate(([a, b]) => { const A = document.querySelector(a), B = document.querySelector(b); if (!A || !B) return false; const r = A.getBoundingClientRect(), q = B.getBoundingClientRect();
      return r.width > 0 && q.width > 0 && Math.abs(r.top - q.top) < 2 && (q.left >= r.right || r.left >= q.right); }, [a, b]);
    const s1 = await side('#pracCard', '#chCard');
    await page.click('#btnStats'); await page.waitForSelector('#vStats:not(.hidden)'); await rest(page);
    const s2 = await side('#catCard', '#orgCard');
    // the fixture carries the weights the page states on this results page, and the page counts its one-step misses as such
    const sum = await page.locator('#statsSummary').innerText();
    const wt = (sum.match(/Points per case: (\d+) for the reporting-system category, (\d+) if it is one step away.*?; (\d+) for a typed diagnosis that matches the reference, (\d+) if close/) || []).slice(1).map(Number);
    const by = r => wt.length !== 4 ? NaN : (r.mcOk ? wt[0] : r.catNear ? wt[1] : 0) + (r.tRes === 'full' ? wt[2] : r.tRes === 'partial' ? wt[3] : 0);
    const off = recs.filter(r => r.pts !== by(r) || r.max !== wt[0] + wt[2]), nNear = recs.filter(r => r.catNear).length;
    const P = recs.reduce((a, r) => a + r.pts, 0), M = recs.reduce((a, r) => a + r.max, 0);
    ok(wt.length === 4 && !off.length && nNear > 0 && sum.includes(`Points ${P} / ${M}`) && sum.includes(`; ${nNear} more one step away`),
      `results fixture: points and maximum by the weights the page states (${wt.join(', ')}): ${off.length} of ${recs.length} records differ${off.length ? ', e.g. ' + JSON.stringify([off[0].mcOk, off[0].catNear, off[0].tRes, off[0].pts, off[0].max]) : ''}; ${nNear} one-step misses; ` + (sum.match(/Points [^(]*|Categories:[^.]*\./g) || []).join(' '));
    const gap = await page.evaluate(() => Math.round(document.querySelector('#orgCard').getBoundingClientRect().bottom - document.querySelector('#statsOrgan').getBoundingClientRect().bottom));
    ok(gap <= 40, `1920x1080: the card by organ ends ${gap} px below its table (not stretched to the height of its neighbour)`);
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    ok(s1 && s2, `1920x1080: the setup and the results pages have columns (practice set beside the weekly challenge: ${s1}; by category beside by organ: ${s2})`);
    ok(h <= 3000, `1920x1080: the results page of ${recs.length} attempts is ${h} px tall (at most 3000)`);
    errs.push(...page.errs); await page.context().close();
  }

  ok(!errs.length, 'no page errors' + (errs.length ? ': ' + errs.slice(0, 3).join(' | ') : ''));
  await browser.close();
  console.log(`${checks} checks, ${fails} failed`);
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
