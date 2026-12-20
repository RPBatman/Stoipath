// The weekly challenge and the stored results against second tabs, rebuilt collections, refused storage and sloppy leaderboard input.
// Usage: (cd cytology-quiz && python3 -m http.server 8765 --bind 127.0.0.1 &) ; node tests/integrity.js
const { chromium } = require('playwright');
const fs = require('fs');
const { loadCases, unseal } = require('./lib.js');
const ROOT = require('path').resolve(__dirname, '..'), URL = process.env.QUIZ_URL || 'http://127.0.0.1:8765/quiz.html';
const W = loadCases(ROOT + '/cases.js'), SRC = fs.readFileSync(ROOT + '/cases.js', 'utf8');
const byId = Object.fromEntries(W.CASES.map(c => [c.id, c]));
const LSC = 'cytoquiz.challenge.v2', LSA = 'cytoquiz.attempts.v1';
let n = 0, fails = 0;
const ok = (c, w) => { n++; if (!c) { fails++; console.log('  FAIL: ' + w); } };
const vis = (p, sel) => p.locator(sel).isVisible(), txt = (p, sel) => p.locator(sel).innerText();
const ch = p => p.evaluate(k => JSON.parse(localStorage.getItem(k) || '{}'), LSC), att = p => p.evaluate(k => JSON.parse(localStorage.getItem(k) || '[]'), LSA);
const week = st => Object.keys(st).sort().pop();
const nextId = st => { const w = week(st); return st[w].ids.find(id => !st[w].done[id]); };
const fnv = (t, salt) => { let h = 2166136261; for (const x of Buffer.from(salt + t, 'utf8')) h = Math.imul(h ^ x, 16777619) >>> 0; return h.toString(16).toUpperCase().padStart(8, '0').slice(0, 6); };
const sign = body => body + ' | #' + fnv(body, 'cq2:'), sign1 = body => body + ' | #' + fnv(body, 'cq1:');     // lines of this version, and of the earlier one
const errsOf = p => { const e = []; p.on('pageerror', x => e.push(x.message)); return e; };
// a tab that hears nothing from the others (asleep in the background, or a browser that does not tell it): call before the page loads
const deaf = p => p.addInitScript(() => { const add = window.addEventListener.bind(window); window.addEventListener = (t, ...a) => t === 'storage' ? undefined : add(t, ...a); });
const serve = (target, tail) => target.route('**/cases.js', r => r.fulfill({ contentType: 'application/javascript', body: SRC + '\n' + tail }));
async function type(p, s) { await p.fill('#txtDx', s); await p.press('#txtDx', 'Enter'); }
async function finish(p) {      // to the end of the open case, answering nothing right
  for (let g = 0; g < 12 && !(await p.locator('#revealBox').count()); g++) {
    if (await p.locator('#btnCat').count()) { await p.locator('#choices button').first().click(); await p.click('#btnCat'); continue; }
    if (await p.locator('#btnTyped').count()) { await p.click('#btnNoType'); continue; }
    if (await p.locator('#btnDx').count()) { await p.click('#btnDx'); if (await p.locator('#btnDx').count()) await p.click('#btnDx'); continue; }
    if (await p.locator('#btnFollow').count()) { await p.click('#btnNoFollow'); continue; }
  }
}
async function answer(p, typed = 'zzzz qqqq') {      // the first option as the category, where it is asked, and a typed answer, where one is asked
  if (await p.locator('#btnCat').count()) { await p.locator('#choices button').first().click(); await p.click('#btnCat'); }
  if (await p.locator('#btnTyped').count()) await type(p, typed);
}
const startCh = async p => { await p.click('#btnChallenge'); await p.waitForSelector('#vCase:not(.hidden)'); };

(async () => {
  console.log('0. the table of category steps in cases.js is the one in audit/category_steps.json');
  {
    const file = JSON.parse(fs.readFileSync(ROOT + '/audit/category_steps.json', 'utf8')).systems, M = W.QUIZ_META, inUse = Object.keys(M.options);
    const key = (a, b) => [a, b].sort().join(' | ');
    const fromJs = s => (M.steps[s] || []).map(([i, j]) => key(M.options[s][i], M.options[s][j])).sort(), fromFile = s => ((file[s] || {}).pairs || []).map(([a, b]) => key(a, b)).sort();
    ok(inUse.every(s => JSON.stringify(fromJs(s)) === JSON.stringify(fromFile(s))), 'every pair of every system in use, as in the file: ' + inUse.filter(s => JSON.stringify(fromJs(s)) !== JSON.stringify(fromFile(s))).join(', '));
    ok(Object.keys(M.steps).every(s => inUse.includes(s)) && Object.keys(file).filter(s => inUse.includes(s)).every(s => M.steps[s]), 'cases.js carries the table for the systems it uses, and no other: ' + Object.keys(M.steps).join(', '));
    ok(Object.values(M.steps).flat().every(p => p.length === 2 && p[0] !== p[1]), 'each pair names two different categories');
    const fileOrder = Object.keys(file).filter(s => M.steps[s]);      // "How categories are marked" lists the systems in this order
    ok(JSON.stringify(Object.keys(M.steps)) === JSON.stringify(fileOrder), 'the systems of the table are in the order of the file: ' + Object.keys(M.steps).join(', '));
    // A decision of the programme director, not a consequence of the table: in Bethesda (cervical) NILM and AGC are not one step apart.
    // This check is to be changed together with audit/category_steps.json if that decision is ever changed; not otherwise.
    const CV = 'Bethesda (cervical)', NA = key('NILM', 'Atypical glandular cells (AGC)');
    ok(!fromFile(CV).includes(NA) && !fromJs(CV).includes(NA),
      'Bethesda (cervical): NILM and "Atypical glandular cells (AGC)" are not one step apart, as the programme director decided (change this check together with the table only if that decision changes): in the file ' + fromFile(CV).includes(NA) + ', in cases.js ' + fromJs(CV).includes(NA));
  }
  const browser = await chromium.launch();

  console.log('1. a second tab cannot answer a finished challenge case again');
  let ctx = await browser.newContext(), A = await ctx.newPage(), B = await ctx.newPage(); const eA = errsOf(A), eB = errsOf(B);
  await deaf(B); await A.goto(URL); await B.goto(URL); await startCh(A); await startCh(B);
  let st = await ch(A); const wk = week(st), id1 = nextId(st), ref1 = unseal(byId[id1]).answer_diagnosis;
  ok((await txt(B, '#caseNo')).includes('Case 1 of 20'), 'both tabs on case 1');
  await answer(A); await finish(A);
  const rec1 = (await ch(A))[wk].done[id1];
  // what tab A answered: the first option as the category, where one is asked; "zzzz qqqq" as the typed diagnosis, where one is asked (not where the category is the diagnosis)
  {
    const c1 = byId[id1], h1 = unseal(c1), o1 = c1.cat ? W.QUIZ_META.options[c1.reporting_system] : null, typedAsked = !(c1.cat && h1.cat_is_dx);
    const want = { order: 'cat', v: 4, chose: o1 ? o1[0] : null, mcOk: o1 ? [h1.answer_category].concat(h1.accept || []).includes(o1[0]) : null,
                   catIsDx: !!(c1.cat && h1.cat_is_dx), typedOffered: typedAsked, dx: typedAsked ? 'zzzz qqqq' : '', tRes: typedAsked ? 'none' : null };
    const got = rec1 && Object.fromEntries(Object.keys(want).map(k => [k, rec1[k]]));
    ok(rec1 && JSON.stringify(got) === JSON.stringify(want), 'tab A: case 1 stored as answered: ' + JSON.stringify(got) + ' expected ' + JSON.stringify(want));
  }
  // B now knows the reference from A's screen: its first submission, category or typed diagnosis, meets the notice
  if (await B.locator('#btnCat').count()) { const h1 = unseal(byId[id1]); await B.locator('#choices button').nth(Math.max(0, W.QUIZ_META.options[byId[id1].reporting_system].indexOf(h1.answer_category))).click(); await B.click('#btnCat'); }
  else await type(B, ref1);
  ok(await vis(B, '#takenBox') && !(await vis(B, '#caseBody')) && (await txt(B, '#takenMsg')).includes('answered in another tab'), 'tab B says case 1 was answered elsewhere instead of marking it again');
  st = await ch(B);
  ok(st[wk].done[id1].t === rec1.t && st[wk].done[id1].pts === rec1.pts, 'the stored result of case 1 is untouched');
  ok(!Object.keys(st[wk].open).length, 'the notice opens no case: ' + Object.keys(st[wk].open));
  // a resident who types on the notice without reading it: the letters do nothing, Enter opens case 2 with an empty box and nothing answered
  await B.keyboard.type('adenocarcinoma');
  st = await ch(B);
  ok(await vis(B, '#takenBox') && !Object.keys(st[wk].open).length, 'typing on the notice does not go on: ' + Object.keys(st[wk].open));
  await B.keyboard.press('Enter');
  st = await ch(B); const idB2 = st[wk].ids[1];
  const boxB = (await B.locator('#txtDx').count()) ? await B.inputValue('#txtDx') : '';
  ok((await txt(B, '#caseNo')).includes('Case 2 of 20') && boxB === '' && st[wk].open[idB2] && !st[wk].open[idB2].tRes && !('cat' in st[wk].open[idB2]),
     'Enter on the notice opens case 2 with nothing chosen or typed and nothing stored: ' + JSON.stringify(st[wk].open[idB2]) + ' box ' + JSON.stringify(boxB));
  // a category and a typed answer recorded in one tab stand in the other (which branch runs here depends on the week's case 2; section 4b holds both on every run)
  const id2 = nextId(st), ref2 = unseal(byId[id2]).answer_diagnosis;
  await A.click('#btnNext'); await A.waitForFunction(() => document.querySelector('#caseNo').textContent.includes('Case 2 of 20'));
  if (await A.locator('#btnCat').count()) {
    await A.locator('#choices button').nth(0).click(); await A.click('#btnCat');
    const catA = W.QUIZ_META.options[byId[id2].reporting_system][0];
    if (!(await A.locator('#revealBox').count())) {
      await B.locator('#choices button').nth(1).click(); await B.click('#btnCat');
      ok((await B.locator('#choices button.sel').getAttribute('data-v')) === catA && (await txt(B, '#caseMsg')).includes('already recorded') && (await ch(B))[wk].open[id2].cat === catA,
        'tab B shows the category already locked in tab A, not its own choice');
    }
  }
  if (await A.locator('#btnTyped').count()) {
    await A.fill('#txtDx', 'zzzz qqqq'); await A.click('#btnTyped');
    ok((await ch(A))[wk].open[id2] ? (await ch(A))[wk].open[id2].tRes === 'none' : (await ch(A))[wk].done[id2].tRes === 'none', 'tab A: first answer to case 2 recorded');
    if (await B.locator('#btnTyped').count()) {
      const finishedInA = !!(await ch(A))[wk].done[id2];
      await B.fill('#txtDx', ref2); await B.click('#btnTyped');
      if (finishedInA) ok(await vis(B, '#takenBox') && (await ch(B))[wk].done[id2].tRes === 'none', 'case 2 was finished in tab A by its typed answer: tab B says so instead of marking it');
      else {
        ok((await B.inputValue('#txtDx')) === 'zzzz qqqq' && (await txt(B, '#typedVerdict')).includes('No match'), 'tab B shows the answer already recorded, not a second marking');
        ok((await ch(B))[wk].open[id2] ? (await ch(B))[wk].open[id2].tRes === 'none' : (await ch(B))[wk].done[id2].tRes === 'none', 'the first typed answer stands');
      }
    }
  }
  // skipping in a stale tab does not wipe a result either
  await finish(A); const rec2 = (await ch(A))[wk].done[id2];
  if (await vis(B, '#leaveBtns')) await B.click('#btnSkip'); else if (await B.locator('#btnNext').count()) await B.click('#btnNext'); else if (await vis(B, '#btnTaken')) await B.click('#btnTaken');
  ok((await ch(B))[wk].done[id2].t === rec2.t && (await ch(B))[wk].done[id2].pts === rec2.pts, 'a skip in the other tab leaves the stored result alone');
  // a tab that does hear the others leaves the case by itself
  const C = await ctx.newPage(); await C.goto(URL); await startCh(C);
  ok((await txt(C, '#caseNo')).includes('Case 3 of 20'), 'a new tab resumes at case 3');
  await A.click('#btnNext').catch(() => {}); await A.waitForFunction(() => document.querySelector('#caseNo').textContent.includes('Case 3 of 20'));
  await answer(A); await finish(A);
  // a listening tab shows a notice and opens nothing by itself: the next case's clock starts when the resident goes on
  await C.waitForSelector('#takenBox:not(.hidden)', { timeout: 5000 }).catch(() => {});
  ok(await vis(C, '#takenBox') && (await txt(C, '#caseNo')).includes('Case 3 of 20'), 'a listening tab says so when case 3 is finished elsewhere, and stays put');
  await C.waitForTimeout(1500);
  st = await ch(C); const id4 = nextId(st);
  ok(!st[wk].open[id4], 'case 4 has no clock while the notice is up');
  const t4 = Date.now(); await C.keyboard.press('ArrowRight');
  st = await ch(C);
  ok((await txt(C, '#caseNo')).includes('Case 4 of 20') && st[wk].open[id4] && st[wk].open[id4].t0 >= t4, 'the arrow key goes on, and case 4\'s clock starts then');
  // a write from another tab that does not finish the case in front leaves it, and its clock, alone
  await C.waitForTimeout(1200);
  await A.click('#btnNext'); await A.waitForFunction(() => document.querySelector('#caseNo').textContent.includes('Case 4 of 20'));
  await C.waitForTimeout(300);
  ok(!(await vis(C, '#takenBox')) && (await txt(C, '#caseNo')).includes('Case 4 of 20') && (await ch(C))[wk].open[id4].t0 >= t4, 'tab C stays on case 4 while A only opens it');
  await finish(A); await C.waitForSelector('#takenBox:not(.hidden)', { timeout: 5000 }).catch(() => {});
  st = await ch(C);
  ok(await vis(C, '#takenBox') && st[wk].done[id4].secs >= 1, 'case 4 finished in A is timed from its first opening in C, notice up in C: ' + st[wk].done[id4].secs + ' s');
  await C.click('#btnTaken');
  ok((await txt(C, '#caseNo')).includes('Case 5 of 20') && await vis(C, '#caseBody') && !(await vis(C, '#takenBox')), 'the Continue button goes on from the notice too: ' + await txt(C, '#caseNo'));
  ok(!eA.length && !eB.length, 'no page errors: ' + eA.concat(eB).join(' | '));

  console.log('2. attempts of two tabs are merged, and an erased history stays erased');
  const before = (await att(A)).length;
  const P1 = await ctx.newPage(), P2 = await ctx.newPage(); await deaf(P2); await P1.goto(URL); await P2.goto(URL);
  const practise = async (p, k) => { await p.selectOption('#selN', '10'); await p.click('#btnStart'); await p.waitForSelector('#vCase:not(.hidden)');
    for (let i = 0; i < k; i++) { await finish(p); if (i < k - 1) await p.click('#btnNext'); } };
  await practise(P1, 2); await practise(P2, 1);
  ok((await att(P1)).length === before + 3, `three more attempts stored, none lost: ${(await att(P1)).length} (was ${before})`);
  ok(!(await vis(P1, '#takenBox')) && await vis(P1, '#revealBox'), 'practice in a listening tab is not interrupted by another tab\'s answers');
  await P1.click('#btnStats'); await P1.click('#btnReset'); await P1.click('#btnReset');
  ok((await att(P1)).length === 0, 'erased');
  await P2.click('#btnNext'); await finish(P2);
  ok((await att(P2)).length === 1, 'a tab that was open during the erase adds its new attempt only: ' + (await att(P2)).length);
  ok(Object.keys((await ch(P2))[wk].done).length === 4, 'the challenge results survive the erase');

  console.log('3. this week\'s unanswered challenge cases cannot be opened from the results page');
  st = await ch(P1); const idP = nextId(st), free = W.CASES.find(c => c.typed === 'key' && !st[wk].ids.includes(c.id));
  const old = id => ({ v: 3, id, t: '2026-01-05T10:00:00.000Z', mode: 'practice', week: null, organ: byId[id].organ_system, source: byId[id].source, self: null, mcOk: null, qOk: [], dxQ: -1, keyed: true, typedOffered: true, dx: 'zzzz', tRes: 'none', skipped: false, pts: 0, max: 3, score: 0, secs: 5 });
  await P1.evaluate(([k, v]) => localStorage.setItem(k, JSON.stringify(v)), [LSA, [old(idP), old(free.id)]]);
  await P1.reload(); await P1.click('#btnStats');
  const rows = await P1.locator('#statsMissed tr').allInnerTexts();
  ok(rows.length === 3 && rows.filter(r => r.includes('try again')).length === 1, 'one of the two dropped cases can be retried: ' + rows.slice(1).map(r => r.slice(0, 50)).join(' / '));
  ok(rows.some(r => r.includes('this week\'s challenge')) && !rows.join(' ').includes(unseal(byId[idP]).answer_diagnosis), 'the reference of the pending challenge case is not shown');
  ok((await txt(P1, '#btnRetryMissed')) === 'Retry this case', 'the retry button leaves it out');
  await P1.click('#btnRetryMissed'); await P1.waitForSelector('#vCase:not(.hidden)'); await finish(P1);
  ok((await att(P1)).filter(a => a.id === idP).length === 1, 'the pending case was not opened in practice');
  await P1.click('#btnHome');
  ok((await txt(P1, '#matchCount')).startsWith(`${W.CASES.length - 16} matching`), 'the 16 unanswered challenge cases are out of the practice pool: ' + await txt(P1, '#matchCount'));

  console.log('4. skipping the rest keeps the points of the category and the typed diagnosis');
  await ctx.close(); ctx = await browser.newContext();
  const sep = W.CASES.map(c => ({ c, h: unseal(c) })).find(o => o.c.typed === 'key' && o.c.cat && !o.h.cat_is_dx && o.h.dx_q > 0);    // a question before the diagnosis question is asked after a full typed answer
  let p = await ctx.newPage(); await serve(p, `window.CASES = window.CASES.filter(c => c.id === ${JSON.stringify(sep.c.id)});`); await p.goto(URL);
  await p.selectOption('#selN', '0'); await p.click('#btnStart'); await p.waitForSelector('#vCase:not(.hidden)');
  await p.locator('#choices button').nth(W.QUIZ_META.options[sep.c.reporting_system].indexOf(sep.h.answer_category)).click(); await p.click('#btnCat');
  await type(p, sep.h.answer_diagnosis);
  ok((await txt(p, '#btnSkip')) === 'Skip the rest' && await vis(p, '#stepDx'), 'the skip button says what it does after the category and the typed answer');
  await p.click('#btnSkip');
  ok((await txt(p, '#ptsChip .pts')) === `8 / ${8 + sep.h.dx_q}` && (await txt(p, '#verdicts')).includes('Rest skipped'), 'category and typed credit kept, the questions left count as wrong: ' + await txt(p, '#ptsChip .pts'));
  // further questions are put one at a time: those submitted count, the ones left on screen are neither right nor wrong
  const fol = W.CASES.map(c => ({ c, h: unseal(c) })).find(o => o.c.typed === 'key' && !o.c.cat && o.h.dx_q === 0 && o.h.choices.length >= 3);
  p = await ctx.newPage(); await serve(p, `window.CASES = window.CASES.filter(c => c.id === ${JSON.stringify(fol.c.id)});`); await p.goto(URL);
  await p.selectOption('#selN', '0'); await p.click('#btnStart'); await p.waitForSelector('#vCase:not(.hidden)');
  await type(p, fol.h.answer_diagnosis);
  ok(await vis(p, '#stepFollow'), 'further questions on screen');
  await p.reload();
  let left = (await att(p)).filter(a => a.id === fol.c.id).pop();
  ok(left && left.pts === 3 && left.max === 3 && left.qOk.slice(1).every(v => v === null), 'further questions left on screen are neither right nor wrong: ' + JSON.stringify(left && [left.pts, left.max, left.qOk]));
  await p.selectOption('#selN', '0'); await p.click('#btnStart'); await p.waitForSelector('#vCase:not(.hidden)');
  await type(p, fol.h.answer_diagnosis);
  const k1 = 'ABCDEFGHIJKLMNOP'.indexOf(String([].concat(fol.h.choices[1].answer)[0]).trim().toUpperCase()[0]);
  await p.locator('#followQs .choices[data-q="1"] button').nth(k1).click(); await p.click('#btnFollow');
  await p.reload();
  left = (await att(p)).filter(a => a.id === fol.c.id).pop();
  ok(left && left.pts === 4 && left.max === 4 && left.qOk[1] === true && left.qOk.slice(2).every(v => v === null), 'a further question submitted before the reload counts, the rest do not: ' + JSON.stringify(left && [left.pts, left.max, left.qOk]));
  await ctx.close();

  console.log('4b. a category and then a typed answer recorded in one tab stand in the other');
  ctx = await browser.newContext();
  // cases with a category, a typed step and the source's diagnosis question: a typed answer that misses leaves the case open (at that question), whatever the week draws
  const catOnly = W.CASES.filter(c => c.cat && c.typed === 'key' && !unseal(c).cat_is_dx && unseal(c).dx_q >= 0).map(c => c.id);
  A = await ctx.newPage(); B = await ctx.newPage(); const e4 = [errsOf(A), errsOf(B)];
  await deaf(B); for (const q of [A, B]) await serve(q, `{ const I = new Set(${JSON.stringify(catOnly)}); window.CASES = window.CASES.filter(c => I.has(c.id)); }`);
  await A.goto(URL); await B.goto(URL); await startCh(A); await startCh(B);
  st = await ch(A); const w4 = week(st), c4 = st[w4].ids[0], o4 = W.QUIZ_META.options[byId[c4].reporting_system];
  await A.locator('#choices button').nth(0).click(); await A.click('#btnCat');
  await B.locator('#choices button').nth(1).click(); await B.click('#btnCat');
  st = await ch(B);
  ok((await B.locator('#choices button.sel').getAttribute('data-v')) === o4[0] && (await txt(B, '#catH')).endsWith('· locked') && (await txt(B, '#caseMsg')).includes('already recorded in another tab'),
    'tab B shows the category of tab A, locked, and says so: ' + await txt(B, '#caseMsg'));
  ok(st[w4].open[c4].cat === o4[0], 'one category stored for the case: ' + st[w4].open[c4].cat);
  // the typed answer of tab A is stored at once and the case stays open; tab B's own typed answer then meets it and does not replace it
  ok(await A.locator('#btnTyped').count() > 0 && await B.locator('#btnTyped').count() > 0, 'both tabs go on at the typed diagnosis');
  await A.fill('#txtDx', 'zzzz qqqq'); await A.click('#btnTyped');
  st = await ch(A); const oA = st[w4].open[c4] || {};
  ok(!st[w4].done[c4] && oA.tRes === 'none' && oA.dx === 'zzzz qqqq' && await vis(A, '#stepDx'), 'tab A: the typed answer is stored as soon as it is submitted, and the case stays open: ' + JSON.stringify([oA, !!st[w4].done[c4]]));
  await B.fill('#txtDx', unseal(byId[c4]).answer_diagnosis); await B.click('#btnTyped');
  ok((await B.inputValue('#txtDx')) === 'zzzz qqqq' && await B.locator('#txtDx').isDisabled() && (await txt(B, '#typedVerdict')).includes('No match') && (await txt(B, '#caseMsg')).includes('already recorded in another tab'),
    'tab B shows the typed answer already recorded in tab A, locked, not a second marking: ' + JSON.stringify([await B.inputValue('#txtDx'), await txt(B, '#typedVerdict'), await txt(B, '#caseMsg')]));
  st = await ch(B); const oB = st[w4].open[c4] || {};
  ok(!st[w4].done[c4] && oB.tRes === 'none' && oB.dx === 'zzzz qqqq' && oB.cat === o4[0], 'the first typed answer stands in the stored state: ' + JSON.stringify(oB));
  ok(!e4.flat().length, 'no page errors: ' + e4.flat().join(' | '));
  await ctx.close();

  console.log('5. leaderboard input');
  ctx = await browser.newContext(); p = await ctx.newPage(); await p.goto(URL); await startCh(p); await finish(p); await p.click('#btnEnd');
  const mine = await p.inputValue('#chResultArea'), set = mine.match(/set ([0-9A-F]{4})/)[1], w = mine.match(/\d{4}-W\d\d/)[0];
  const L = (name, pts, cases, time, extra = '', s = set) => sign(`Cytology weekly challenge ${w} v2 | ${name} | ${pts}/64 points | ${cases}/20 cases | 12/16 categories right | 9 diagnoses right | ${time} | set ${s}${extra}`);
  const L1 = (name, pts, time) => sign1(`Cytology weekly challenge ${w} | ${name} | ${pts}/64 points | 20/20 cases | 9 named unaided | ${time} | set ${set}`);    // a line of the earlier version
  const ben = L('Ben', 40, 20, '15:00');
  const box = [L('Ana', 52, 20, '14:00'), L('Ana', 20, 9, '6:00'),                         // her earlier, partial line pasted after the full one
    L('anonymous', 30, 20, '12:00'), L('anonymous', 31, 20, '12:30'),                      // two people who gave no name
    ben, ben.replace('40/64', '64/64'),                                                    // an edited copy of a good line
    L('Cy', 50, 20, '16:40'), L('Di', 50, 20, '16:40'),                                    // a tie
    L('Flo', 45, 20, '13:00') + ' ' + L('Gus', 60, 20, '11:00'),                           // two messages pasted without the line break
    L('Eve', 64, 20, '9:00').replace('64/64', '63/64'),                                    // altered, nothing else from Eve
    L('Old Copy', 58, 20, '10:00', '', set === '0000' ? '0001' : '0000'),                  // another copy of the collection
    L('Hal', 44, 20, '12:00', ' | not saved'), 'some other text'].join('\n');
  await p.click('#btnHome'); await p.locator('#chCard details summary').click(); await p.fill('#lbIn', box); await p.click('#btnBoard');
  const T = (await p.locator('#lbOut tr').allInnerTexts()).slice(1).map(r => r.split('\t').map(x => x.trim()));
  const row = name => T.find(r => r[3] === name) || [];     // Week, Order, #, Name, Points, Cases, Categories right, Diagnoses right, Time, Check
  ok(row('Ana')[4] === '52 / 64' && row('Ana')[9].includes('2 lines sent'), 'the most complete line of a name is kept: ' + row('Ana').join(' | '));
  ok(T.filter(r => r[3] === 'anonymous').length === 2, 'lines without a name are not merged');
  ok(row('Ben')[4] === '40 / 64' && row('Ben')[9].startsWith('ok'), 'a valid line is not replaced by an edited copy: ' + row('Ben').join(' | '));
  ok(row('Cy')[2] === row('Di')[2] && row('Cy')[2] === '3', 'equal results share a rank: ' + row('Cy')[2] + ', ' + row('Di')[2]);
  ok(row('Gus')[2] === '1' && row('Flo')[2] === '5', 'both results on one line are read: Gus ' + row('Gus')[2] + ', Flo ' + row('Flo')[2]);
  ok(row('Eve')[2] === '–' && row('Eve')[9].includes('line was altered'), 'an altered line is shown without a rank');
  ok(row('Old Copy')[2] === '–' && row('Old Copy')[9].includes('other case set'), 'a line about other cases is shown without a rank');
  ok(row('Hal')[9].includes('not saved') && row('Hal')[2] === '6', 'a line from a browser that kept nothing is ranked and marked: ' + row('Hal').join(' | '));
  ok((await txt(p, '#lbMsg')).includes('1 line not recognised') && (await txt(p, '#lbMsg')).includes('2 repeated lines'), 'the note counts what was left out: ' + await txt(p, '#lbMsg'));
  // lines of the earlier version are ranked apart from lines of this one, never merged with them, and their check code is not that of this version
  const v2body = L('Wen', 45, 20, '15:00').slice(0, -10);
  await p.fill('#lbIn', [L1('Vic', 60, '10:00'), L('Wen', 45, 20, '15:00'), L('Mia', 50, 20, '12:00', ' | mixed order'), L1('Zed', 50, '11:00'), L('Zed', 40, 20, '11:00'), sign1(v2body.replace('Wen', 'Una'))].join('\n')); await p.click('#btnBoard');
  const T2 = (await p.locator('#lbOut tr').allInnerTexts()).slice(1).map(r => r.split('\t').map(x => x.trim())), r2 = name => T2.filter(r => r[3] === name);
  ok(r2('Vic')[0] && r2('Vic')[0][2] === '1' && r2('Wen')[0] && r2('Wen')[0][2] === '1', 'a line of each version is ranked first in its own group: Vic ' + (r2('Vic')[0] || [])[2] + ', Wen ' + (r2('Wen')[0] || [])[2]);
  ok(r2('Mia')[0] && r2('Mia')[0][2] === '1' && r2('Mia')[0][1] === 'mixed' && r2('Mia')[0][9].startsWith('ok'), 'a line of a week begun on the earlier version is ranked first in its own group, not with the lines of this version: Mia ' + (r2('Mia')[0] || []).slice(1, 3) + ', Wen ' + (r2('Wen')[0] || [])[2]);
  ok(r2('Vic')[0][1] === 'earlier version' && r2('Wen')[0][1] === 'category first' && r2('Vic')[0][6] === '–', 'the order column names the version: ' + r2('Vic')[0][1] + ' / ' + r2('Wen')[0][1]);
  ok(r2('Zed').length === 2 && r2('Zed').every(r => r[9].startsWith('ok')), 'lines of the two versions with the same name are not merged: ' + r2('Zed').length);
  ok(r2('Una')[0] && r2('Una')[0][9].includes('line was altered'), 'a line of this version signed as the earlier version is flagged as altered');
  // a name may contain the words "weekly challenge"; a garbled second result on a line is still reported
  const fan = L('weekly challenge fan', 40, 20, '10:00');
  await p.fill('#lbIn', fan); await p.click('#btnBoard');
  ok((await txt(p, '#lbMsg')) === '1 result', 'a name with "weekly challenge" in it is not a lost line: ' + await txt(p, '#lbMsg'));
  await p.fill('#lbIn', fan + ' ' + `Cytology weekly challenge ${w} | Jo | 4O/64 points`); await p.click('#btnBoard');
  ok((await txt(p, '#lbMsg')) === '1 result, 1 line not recognised', 'a garbled second result after it is still reported: ' + await txt(p, '#lbMsg'));

  console.log('6. earlier weeks');
  st = await ch(p); const cur = week(st), d1 = Object.values(st[cur].done)[0];
  st['2026-W01'] = { ids: st[cur].ids, open: {}, done: { [d1.id]: Object.assign({}, d1, { week: '2026-W01' }) } };
  await p.evaluate(([k, v]) => localStorage.setItem(k, JSON.stringify(v)), [LSC, st]); await p.reload();
  ok((await txt(p, '#chOld')).includes('Result of 2026-W01'), 'the result of an earlier stored week is offered');
  await p.locator('#chOld button').first().click();
  ok((await txt(p, '#statsTitle')).includes('2026-W01') && (await p.inputValue('#chResultArea')).includes('challenge 2026-W01 v2 |'), 'and gives that week\'s result line');
  await ctx.close();

  console.log('7. a browser that keeps nothing');
  ctx = await browser.newContext(); await ctx.addInitScript(() => { Storage.prototype.setItem = function () { throw new DOMException('denied', 'SecurityError'); }; });
  p = await ctx.newPage(); const e7 = errsOf(p); await p.goto(URL);
  ok(await vis(p, '#noStore') && await vis(p, '#chNoStore'), 'the page and the challenge card say that nothing is kept');
  await startCh(p); ok(await vis(p, '#noStore'), 'the notice is also on the case page');
  const hadCat = !!(await p.locator('#btnCat').count()); await answer(p);
  ok(!hadCat || (await txt(p, '#catH')).endsWith('· locked'), 'the category locks without storage');
  await finish(p); ok(await vis(p, '#revealBox') && (await p.locator('#ptsChip').count()) === 1, 'and the case reaches the reference and the reveal'); await p.click('#btnEnd');
  const ns = await p.inputValue('#chResultArea');
  ok(/ \| set [0-9A-F]{4} \| not saved \| #[0-9A-F]{6}$/.test(ns), 'the result line says "not saved": ' + ns.slice(-40));
  ok(sign(ns.slice(0, ns.lastIndexOf(' | #'))) === ns, 'and the mark is covered by the check code');
  ok(!e7.length, 'no page errors: ' + e7.join(' | ')); await ctx.close();

  console.log('8. the week\'s set under a changed collection');
  const setOf = async tail => { const c = await browser.newContext(), q = await c.newPage(); if (tail) await serve(q, tail); await q.goto(URL); await startCh(q); const s = await ch(q); await c.close(); return s[week(s)].ids; };
  const base = await setOf(''), outsider = W.CASES.find(c => c.typed === 'key' && !base.includes(c.id));
  const minusOther = await setOf(`window.CASES = window.CASES.filter(c => c.id !== ${JSON.stringify(outsider.id)});`);
  ok(minusOther.join() === base.join(), 'removing a case outside the set leaves the set as it is');
  const minusOne = await setOf(`window.CASES = window.CASES.filter(c => c.id !== ${JSON.stringify(base[7])});`);
  ok(minusOne.length === 20 && base.filter(id => minusOne.includes(id)).length === 19, 'removing a case of the set replaces that one case only');
  // someone who has begun keeps the set even then, also with an earlier week stored (the usual state from the second week on)
  for (const earlier of [null, { '2000-W01': { done: {}, open: {} } }]) {
    ctx = await browser.newContext(); p = await ctx.newPage(); await p.goto(URL);
    if (earlier) { await p.evaluate(([k, v]) => localStorage.setItem(k, JSON.stringify(v)), [LSC, earlier]); await p.reload(); }
    await startCh(p);
    const pin = await ch(p);
    ok(Array.isArray(pin[week(pin)].ids) && pin[week(pin)].ids.join() === base.join(), `the set is stored on the first start (${earlier ? 'earlier week stored' : 'empty storage'})`);
    await finish(p);
    await serve(p, `window.CASES = window.CASES.filter(c => c.id !== ${JSON.stringify(base[7])});`); await p.reload();
    ok((await txt(p, '#chText')).includes('done 1 of 19'), `a begun set shrinks by a removed case and takes no new one (${earlier ? 'earlier week stored' : 'empty storage'}): ` + (await txt(p, '#chText')).slice(-30));
    await ctx.close();
  }

  console.log('9. the last case answered in another tab, on a phone');
  ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const small = `window.CASES = window.CASES.filter(c => c.typed === 'key').slice(0, 20);`;      // 20 cases make a set of 5
  A = await ctx.newPage(); B = await ctx.newPage(); const e9 = [errsOf(A), errsOf(B)];
  await serve(A, small); await serve(B, small); await A.goto(URL); await B.goto(URL);
  await startCh(A); for (let i = 0; i < 4; i++) { await finish(A); await A.click('#btnNext'); }
  await startCh(B);
  ok((await txt(B, '#caseNo')).includes('Case 5 of 5') && (await txt(A, '#caseNo')).includes('Case 5 of 5'), 'both tabs on the last case');
  await finish(A); await B.waitForSelector('#takenBox:not(.hidden)', { timeout: 5000 }).catch(() => {});
  ok(await vis(B, '#takenBox') && (await txt(B, '#takenMsg')).includes('last case') && (await txt(B, '#btnTaken')).startsWith('See the result'), 'the notice says the challenge is complete: ' + await txt(B, '#takenMsg'));
  const box9 = await B.locator('#takenBox').boundingBox(), wide = await B.evaluate(() => document.documentElement.scrollWidth);
  ok(box9 && box9.x >= 0 && box9.x + box9.width <= 390 && box9.y < 844 && wide <= 390, 'the notice fits the phone screen: ' + JSON.stringify(box9) + ' scroll width ' + wide);
  await B.locator('#btnTaken').tap();
  ok(await vis(B, '#vStats') && (await txt(B, '#statsTitle')).includes('Weekly challenge') && (await txt(B, '#statsTitle')).includes('5 cases'), 'and goes to the result: ' + await txt(B, '#statsTitle'));
  ok(!e9.flat().length, 'no page errors: ' + e9.flat().join(' | '));
  await ctx.close();

  console.log(`${n} checks, ${fails} failed`);
  await browser.close(); process.exit(fails ? 1 : 0);
})().catch(e => { console.error(String(e.stack || e).slice(0, 1200)); process.exit(2); });
