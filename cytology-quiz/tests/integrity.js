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
const fnv = t => { let h = 2166136261; for (const x of Buffer.from('cq1:' + t, 'utf8')) h = Math.imul(h ^ x, 16777619) >>> 0; return h.toString(16).toUpperCase().padStart(8, '0').slice(0, 6); };
const sign = body => body + ' | #' + fnv(body);
const errsOf = p => { const e = []; p.on('pageerror', x => e.push(x.message)); return e; };
// a tab that hears nothing from the others (asleep in the background, or a browser that does not tell it): call before the page loads
const deaf = p => p.addInitScript(() => { const add = window.addEventListener.bind(window); window.addEventListener = (t, ...a) => t === 'storage' ? undefined : add(t, ...a); });
const serve = (target, tail) => target.route('**/cases.js', r => r.fulfill({ contentType: 'application/javascript', body: SRC + '\n' + tail }));
async function type(p, s) { await p.fill('#txtDx', s); await p.press('#txtDx', 'Enter'); }
async function finish(p) {      // to the end of the open case, answering nothing right
  for (let g = 0; g < 8 && !(await vis(p, '#revealBox')); g++) {
    if (await vis(p, '#typeBtns')) { await p.click('#btnNoType'); continue; }
    if (await vis(p, '#dxBtns')) { if (await vis(p, '#catBox')) await p.locator('#choices button').first().click(); await p.click('#btnDx'); if (await vis(p, '#dxBtns')) await p.click('#btnDx'); continue; }
    if (await vis(p, '#followBtns')) { await p.click('#btnNoFollow'); continue; }
  }
}
const startCh = async p => { await p.click('#btnChallenge'); await p.waitForSelector('#vCase:not(.hidden)'); };

(async () => {
  const browser = await chromium.launch();

  console.log('1. a second tab cannot answer a finished challenge case again');
  let ctx = await browser.newContext(), A = await ctx.newPage(), B = await ctx.newPage(); const eA = errsOf(A), eB = errsOf(B);
  await deaf(B); await A.goto(URL); await B.goto(URL); await startCh(A); await startCh(B);
  let st = await ch(A); const wk = week(st), id1 = nextId(st), ref1 = unseal(byId[id1]).answer_diagnosis;
  ok((await txt(B, '#caseNo')).includes('Case 1 of 20'), 'both tabs on case 1');
  await type(A, 'zzzz qqqq'); await finish(A);
  const rec1 = (await ch(A))[wk].done[id1];
  ok(rec1 && rec1.tRes === 'none', 'tab A: case 1 stored with the wrong typed answer');
  await type(B, ref1);                                                    // B now knows the reference from A's screen
  ok((await txt(B, '#caseNo')).includes('Case 2 of 20') && (await txt(B, '#caseMsg')).includes('another tab'), 'tab B is moved on instead of marking case 1 again: ' + await txt(B, '#caseNo'));
  st = await ch(B);
  ok(st[wk].done[id1].t === rec1.t && st[wk].done[id1].pts === rec1.pts, 'the stored result of case 1 is untouched');
  // a typed answer recorded in one tab stands in the other
  const id2 = nextId(st), ref2 = unseal(byId[id2]).answer_diagnosis;
  await A.click('#btnNext'); await A.waitForFunction(() => document.querySelector('#caseNo').textContent.includes('Case 2 of 20'));
  await A.fill('#txtDx', 'zzzz qqqq'); await A.click('#btnTyped');
  ok((await ch(A))[wk].open[id2].tRes === 'none', 'tab A: first answer to case 2 recorded');
  await B.fill('#txtDx', ref2); await B.click('#btnTyped');
  ok((await B.inputValue('#txtDx')) === 'zzzz qqqq' && (await txt(B, '#typedVerdict')).includes('No match'), 'tab B shows the answer already recorded, not a second marking');
  ok((await ch(B))[wk].open[id2] ? (await ch(B))[wk].open[id2].tRes === 'none' : (await ch(B))[wk].done[id2].tRes === 'none', 'the first typed answer stands');
  // skipping in a stale tab does not wipe a result either
  await finish(A); const rec2 = (await ch(A))[wk].done[id2];
  if (await vis(B, '#leaveBtns')) await B.click('#btnSkip'); else await B.click('#btnNext');
  ok((await ch(B))[wk].done[id2].t === rec2.t && (await ch(B))[wk].done[id2].pts === rec2.pts, 'a skip in the other tab leaves the stored result alone');
  // a tab that does hear the others leaves the case by itself
  const C = await ctx.newPage(); await C.goto(URL); await startCh(C);
  ok((await txt(C, '#caseNo')).includes('Case 3 of 20'), 'a new tab resumes at case 3');
  await A.click('#btnNext').catch(() => {}); await A.waitForFunction(() => document.querySelector('#caseNo').textContent.includes('Case 3 of 20'));
  await type(A, 'zzzz qqqq'); await finish(A);
  await C.waitForFunction(() => document.querySelector('#caseNo').textContent.includes('Case 4 of 20'), null, { timeout: 5000 }).catch(() => {});
  ok((await txt(C, '#caseNo')).includes('Case 4 of 20') && (await txt(C, '#caseMsg')).includes('another tab'), 'a listening tab moves to case 4 when case 3 is finished elsewhere');
  ok(!eA.length && !eB.length, 'no page errors: ' + eA.concat(eB).join(' | '));

  console.log('2. attempts of two tabs are merged, and an erased history stays erased');
  const before = (await att(A)).length;
  const P1 = await ctx.newPage(), P2 = await ctx.newPage(); await deaf(P2); await P1.goto(URL); await P2.goto(URL);
  const practise = async (p, k) => { await p.selectOption('#selN', '10'); await p.click('#btnStart'); await p.waitForSelector('#vCase:not(.hidden)');
    for (let i = 0; i < k; i++) { await finish(p); if (i < k - 1) await p.click('#btnNext'); } };
  await practise(P1, 2); await practise(P2, 1);
  ok((await att(P1)).length === before + 3, `three more attempts stored, none lost: ${(await att(P1)).length} (was ${before})`);
  await P1.click('#btnStats'); await P1.click('#btnReset'); await P1.click('#btnReset');
  ok((await att(P1)).length === 0, 'erased');
  await P2.click('#btnNext'); await finish(P2);
  ok((await att(P2)).length === 1, 'a tab that was open during the erase adds its new attempt only: ' + (await att(P2)).length);
  ok(Object.keys((await ch(P2))[wk].done).length === 3, 'the challenge results survive the erase');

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
  ok((await txt(P1, '#matchCount')).startsWith(`${W.CASES.length - 17} matching`), 'the 17 unanswered challenge cases are out of the practice pool: ' + await txt(P1, '#matchCount'));

  console.log('4. skipping the rest keeps the points of the typed diagnosis');
  await ctx.close(); ctx = await browser.newContext();
  const sep = W.CASES.map(c => ({ c, h: unseal(c) })).find(o => o.c.typed === 'key' && o.c.cat && !o.h.cat_is_dx && !(o.h.choices || []).length);
  let p = await ctx.newPage(); await serve(p, `window.CASES = window.CASES.filter(c => c.id === ${JSON.stringify(sep.c.id)});`); await p.goto(URL);
  await p.selectOption('#selN', '0'); await p.click('#btnStart'); await p.waitForSelector('#vCase:not(.hidden)');
  await type(p, sep.h.answer_diagnosis);
  ok((await txt(p, '#btnSkip')) === 'Skip the rest', 'the skip button says what it does after a typed answer');
  await p.click('#btnSkip');
  ok((await txt(p, '#ptsChip .pts')) === '3 / 4' && (await txt(p, '#verdicts')).includes('Rest skipped'), 'typed credit kept: ' + await txt(p, '#ptsChip .pts'));
  // a follow-up stage that is left open counts for nothing
  const fol = W.CASES.map(c => ({ c, h: unseal(c) })).find(o => o.c.typed === 'key' && !o.c.cat && o.h.dx_q === 0 && o.h.choices.length >= 3);
  p = await ctx.newPage(); await serve(p, `window.CASES = window.CASES.filter(c => c.id === ${JSON.stringify(fol.c.id)});`); await p.goto(URL);
  await p.selectOption('#selN', '0'); await p.click('#btnStart'); await p.waitForSelector('#vCase:not(.hidden)');
  await type(p, fol.h.answer_diagnosis);
  ok(await vis(p, '#stepFollow'), 'follow-up questions on screen');
  await p.reload();
  const left = (await att(p)).filter(a => a.id === fol.c.id).pop();
  ok(left && left.pts === 3 && left.max === 3 && left.qOk.slice(1).every(v => v === null), 'follow-ups left on screen are neither right nor wrong: ' + JSON.stringify(left && [left.pts, left.max, left.qOk]));
  await ctx.close();

  console.log('5. leaderboard input');
  ctx = await browser.newContext(); p = await ctx.newPage(); await p.goto(URL); await startCh(p); await finish(p); await p.click('#btnEnd');
  const mine = await p.inputValue('#chResultArea'), set = mine.match(/set ([0-9A-F]{4})/)[1], w = mine.match(/\d{4}-W\d\d/)[0];
  const L = (name, pts, cases, time, extra = '', s = set) => sign(`Cytology weekly challenge ${w} | ${name} | ${pts}/64 points | ${cases}/20 cases | 9 named unaided | ${time} | set ${s}${extra}`);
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
  const row = name => T.find(r => r[2] === name) || [];
  ok(row('Ana')[3] === '52 / 64' && row('Ana')[7].includes('2 lines sent'), 'the most complete line of a name is kept: ' + row('Ana').join(' | '));
  ok(T.filter(r => r[2] === 'anonymous').length === 2, 'lines without a name are not merged');
  ok(row('Ben')[3] === '40 / 64' && row('Ben')[7].startsWith('ok'), 'a valid line is not replaced by an edited copy: ' + row('Ben').join(' | '));
  ok(row('Cy')[1] === row('Di')[1] && row('Cy')[1] === '3', 'equal results share a rank: ' + row('Cy')[1] + ', ' + row('Di')[1]);
  ok(row('Gus')[1] === '1' && row('Flo')[1] === '5', 'both results on one line are read: Gus ' + row('Gus')[1] + ', Flo ' + row('Flo')[1]);
  ok(row('Eve')[1] === '–' && row('Eve')[7].includes('line was altered'), 'an altered line is shown without a rank');
  ok(row('Old Copy')[1] === '–' && row('Old Copy')[7].includes('other case set'), 'a line about other cases is shown without a rank');
  ok(row('Hal')[7].includes('not saved') && row('Hal')[1] === '6', 'a line from a browser that kept nothing is ranked and marked: ' + row('Hal').join(' | '));
  ok((await txt(p, '#lbMsg')).includes('1 line not recognised') && (await txt(p, '#lbMsg')).includes('2 repeated lines'), 'the note counts what was left out: ' + await txt(p, '#lbMsg'));

  console.log('6. earlier weeks');
  st = await ch(p); const cur = week(st), d1 = Object.values(st[cur].done)[0];
  st['2026-W01'] = { ids: st[cur].ids, open: {}, done: { [d1.id]: Object.assign({}, d1, { week: '2026-W01' }) } };
  await p.evaluate(([k, v]) => localStorage.setItem(k, JSON.stringify(v)), [LSC, st]); await p.reload();
  ok((await txt(p, '#chOld')).includes('Result of 2026-W01'), 'the result of an earlier stored week is offered');
  await p.locator('#chOld button').first().click();
  ok((await txt(p, '#statsTitle')).includes('2026-W01') && (await p.inputValue('#chResultArea')).includes('challenge 2026-W01 |'), 'and gives that week\'s result line');
  await ctx.close();

  console.log('7. a browser that keeps nothing');
  ctx = await browser.newContext(); await ctx.addInitScript(() => { Storage.prototype.setItem = function () { throw new DOMException('denied', 'SecurityError'); }; });
  p = await ctx.newPage(); const e7 = errsOf(p); await p.goto(URL);
  ok(await vis(p, '#noStore') && await vis(p, '#chNoStore'), 'the page and the challenge card say that nothing is kept');
  await startCh(p); ok(await vis(p, '#noStore'), 'the notice is also on the case page'); await finish(p); await p.click('#btnEnd');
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
  // someone who has begun keeps the set even then
  ctx = await browser.newContext(); p = await ctx.newPage(); await p.goto(URL); await startCh(p); await finish(p);
  await serve(p, `window.CASES = window.CASES.filter(c => c.id !== ${JSON.stringify(base[7])});`); await p.reload();
  ok((await txt(p, '#chText')).includes('done 1 of 19'), 'a begun set shrinks by a removed case and takes no new one: ' + (await txt(p, '#chText')).slice(-30));
  await ctx.close();

  console.log(`${n} checks, ${fails} failed`);
  await browser.close(); process.exit(fails ? 1 : 0);
})().catch(e => { console.error(String(e.stack || e).slice(0, 1200)); process.exit(2); });
