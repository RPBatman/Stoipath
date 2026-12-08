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

(async () => {
  const browser = await chromium.launch();
  let T;

  console.log('1. category is the diagnosis, typed right');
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
  await type(page, x.h.answer_diagnosis);
  ok(await vis(page, '#revealBox'), 'reveal shown straight after a full typed answer');
  ok(!(await vis(page, '#stepDx')), 'category question not asked again');
  ok((await pts(page)) === '3 / 3', 'points 3 / 3, got ' + await pts(page));
  ok((await txt(page, '#verdicts')).includes('Category follows'), 'category credited from the diagnosis');
  ok((await page.locator('#thumbs .th').count()) === x.c.pre.length + x.c.n_post, 'teaching thumbnails join after the answer');
  ok((await txt(page, '#credit')).length > 3, 'credit line shown after the answer');
  ok(!(await vis(page, '#selfBox')), 'no self-marking after a full match');
  await page.keyboard.press('ArrowRight');
  ok(await vis(page, '#vStats'), 'results page after the last case');
  ok((await txt(page, '#statsSummary')).includes('3 / 3'), 'results show 3 / 3');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('2. category is the diagnosis, typed wrong, category from the options');
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await type(page, 'zzzz qqqq');
  ok((await txt(page, '#typedVerdict')).includes('No match'), 'no-match verdict');
  ok(await vis(page, '#stepDx') && await vis(page, '#catBox'), 'category options shown');
  ok(!(await vis(page, '#refBox')), 'reference still hidden at the options');
  await page.keyboard.press('Enter');
  ok((await txt(page, '#caseMsg')).includes('Choose a category'), 'commit without a category is refused');
  const opts = W.QUIZ_META.options[x.c.reporting_system], kRight = opts.indexOf(x.h.answer_category);
  ok(kRight >= 0, 'reference category is an option');
  if (kRight < 9) await page.keyboard.press(String(kRight + 1)); else await page.locator('#choices button').nth(kRight).click();
  ok((await page.locator('#choices button.sel').count()) === 1, 'one category selected');
  await page.keyboard.press('Enter');
  ok(await vis(page, '#revealBox'), 'reveal after the options');
  ok((await pts(page)) === '1 / 3', 'points 1 / 3, got ' + await pts(page));
  ok(await vis(page, '#selfBox'), 'self-marking offered in practice after a miss');
  await page.click('#selfGrade button[data-g="2"]');
  ok((await pts(page)) === '3 / 3', 'self-marked to 3 / 3, got ' + await pts(page));
  const rec = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.attempts.v1'))[0]);
  ok(rec.self === 2 && rec.tRes === 'none' && rec.mcOk === true && rec.pts === 3 && rec.max === 3, 'stored record: ' + JSON.stringify(rec).slice(0, 200));
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('3. category separate from the diagnosis');
  x = find(o => o.c.cat && !o.h.cat_is_dx && !(o.h.choices || []).length, 'cat, not cat_is_dx');
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await type(page, x.h.answer_diagnosis);
  ok((await txt(page, '#typedVerdict')).includes('Matches'), 'full match verdict');
  ok(await vis(page, '#catBox') && !(await vis(page, '#revealBox')), 'category still asked');
  const o3 = W.QUIZ_META.options[x.c.reporting_system];
  await page.locator('#choices button').nth(o3.indexOf(x.h.answer_category)).click();
  await page.keyboard.press('Enter');
  ok((await pts(page)) === '4 / 4', 'points 4 / 4, got ' + await pts(page));
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // wrong category
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await page.click('#btnNoType');
  const acc = [x.h.answer_category].concat(x.h.accept || []);
  await page.locator('#choices button').nth(o3.findIndex(o => !acc.includes(o))).click();
  await page.click('#btnDx');
  ok((await pts(page)) === '0 / 4', 'points 0 / 4, got ' + await pts(page));
  ok((await page.locator('#choices button.wrong').count()) === 1 && (await page.locator('#choices button.right').count()) >= 1, 'right and wrong categories marked');
  ok(!(await vis(page, '#selfBox')), 'no self-marking when nothing was typed');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('4. typed diagnosis only');
  x = find(o => !o.c.cat && !(o.h.choices || []).length, 'key only');
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  ok((await txt(page, '#btnNoType')).includes('show the answer'), 'pass button says it shows the answer');
  await type(page, x.h.answer_diagnosis);
  ok(await vis(page, '#revealBox') && (await pts(page)) === '3 / 3', 'straight to the reveal with 3 / 3');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('5. diagnosis question and follow-up questions');
  x = find(o => !o.c.cat && o.h.dx_q === 0 && o.h.choices.length >= 3, 'dx_q 0 with follow-ups');
  const nq = x.h.choices.length;
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await type(page, 'zzzz qqqq');
  ok((await page.locator('#dxQs .srcq').count()) === 1, 'only the diagnosis question before the reference');
  await page.locator('#dxQs .choices button').nth(rightK(x.h.choices[0])).click();
  await page.keyboard.press('Enter');
  ok(await vis(page, '#refBox') && await vis(page, '#stepFollow') && !(await vis(page, '#revealBox')), 'reference shown, follow-ups asked, discussion still hidden');
  ok((await page.locator('#followQs .srcq').count()) === nq - 1, 'all follow-up questions listed');
  ok((await page.locator('#thumbs .th.post').count()) === 0, 'teaching images still hidden during follow-ups');
  ok((await pts(page)) === '1 / 3', 'points after the diagnosis stage (follow-ups count once they are committed): ' + await pts(page));
  for (let i = 1; i < nq; i++) await page.locator(`#followQs .choices[data-q="${i}"] button`).nth(i === 1 ? wrongK(x.h.choices[i]) : rightK(x.h.choices[i])).click();
  await page.keyboard.press('Enter');
  ok(await vis(page, '#revealBox'), 'reveal after the follow-ups');
  ok((await pts(page)) === `${1 + nq - 2} / ${3 + nq - 1}`, 'final points: ' + await pts(page));
  ok((await page.locator('#followQs button.wrong').count()) === 1, 'the wrong follow-up answer is marked');
  ok(T.errs.length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();
  // typed right: the diagnosis question is not asked again
  T = await open(browser, [x.c.id]); page = T.page; await startPractice(page);
  await type(page, x.h.answer_diagnosis);
  ok(!(await vis(page, '#stepDx')) && await vis(page, '#stepFollow'), 'diagnosis question skipped after a full typed answer');
  await page.keyboard.press('Enter');
  ok((await txt(page, '#caseMsg')).includes('unanswered'), 'warning about unanswered follow-ups');
  await page.click('#btnNoFollow');
  ok((await pts(page)) === `3 / ${3 + nq - 1}`, 'points with follow-ups left out: ' + await pts(page));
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
  const csv = await page.evaluate(() => document.querySelector('#csvArea').value || '');
  ok(/Copied|blocked/.test(await txt(page, '#csvMsg')), 'copy as CSV answers');
  ok(T.errs.filter(e => !/clipboard/i.test(e)).length === 0, 'no page errors: ' + T.errs.join(' | ')); await T.ctx.close();

  console.log('7. weekly challenge on the full set');
  T = await open(browser, null); page = T.page;
  ok(await vis(page, '#chCard'), 'challenge card shown');
  const total = (await txt(page, '#matchCount')).match(/^(\d+) matching cases \((\d+) total/);
  ok(total && +total[2] - +total[1] === 20, 'this week\'s 20 challenge cases are kept out of practice: ' + (total && total[0]));
  await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
  ok((await txt(page, '#caseNo')).includes('Weekly challenge · Case 1 of 20'), 'challenge case 1 of 20');
  ok(await vis(page, '#timer'), 'timer runs in the challenge');
  await type(page, 'zzzz qqqq');
  const st1 = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')));
  const wk = Object.keys(st1)[0], openIds = Object.keys(st1[wk].open);
  ok(openIds.length === 1 && st1[wk].open[openIds[0]].tRes === 'none', 'typed answer stored as soon as it is committed');
  const cid = openIds[0], cx = all.find(o => o.c.id === cid);
  await page.reload(); await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
  ok((await page.inputValue('#txtDx')) === 'zzzz qqqq' && await page.locator('#txtDx').isDisabled(), 'after a reload the typed answer is still locked in');
  ok(!(await vis(page, '#typeBtns')), 'no second typed attempt after a reload');
  // finish this case whatever its kind
  const finish = async () => {
    for (let guard = 0; guard < 6 && !(await vis(page, '#revealBox')); guard++) {
      if (await vis(page, '#typeBtns')) { await page.click('#btnNoType'); continue; }
      if (await vis(page, '#dxBtns')) { if (await vis(page, '#catBox')) await page.locator('#choices button').first().click(); await page.click('#btnDx'); if (await vis(page, '#dxBtns')) await page.click('#btnDx'); continue; }
      if (await vis(page, '#followBtns')) { await page.click('#btnNoFollow'); continue; }
    }
  };
  await finish();
  ok(await vis(page, '#revealBox'), 'challenge case finished');
  ok(!(await vis(page, '#selfBox')), 'no self-marking in the challenge');
  const st2 = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.challenge.v2')));
  ok(st2[wk].done[cid] && !st2[wk].open[cid], 'case recorded as done');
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
  ok(/^Cytology weekly challenge \d{4}-W\d\d \| Test Person \| \d+\/\d+ points \| 1\/20 cases \| \d+ named unaided \| \d+:\d\d \| set [0-9A-F]{4} \| #[0-9A-F]{6}$/.test(line), 'result line format: ' + line);
  await page.click('#btnHome');
  await page.locator('#chCard details summary').click();
  await page.fill('#lbIn', line + '\n' + line.replace('Test Person', 'Cheat').replace(/(\d+)\/(\d+) points/, (m, a, b) => `${b}/${b} points`) + '\nnot a line');
  await page.click('#btnBoard');
  const lb = await txt(page, '#lbOut');
  ok(lb.includes('Test Person') && lb.includes('ok') && lb.includes('line was altered'), 'leaderboard ranks lines and flags an altered one');
  ok((await txt(page, '#lbMsg')).includes('1 line not recognised'), 'unrecognised line counted');
  // a line about another set of cases (an older or newer copy of the collection) is flagged, not ranked as equal
  const fnv = t => { let h = 2166136261; for (const x of Buffer.from('cq1:' + t, 'utf8')) h = Math.imul(h ^ x, 16777619) >>> 0; return h.toString(16).toUpperCase().padStart(8, '0').slice(0, 6); };
  const body0 = line.slice(0, line.lastIndexOf(' | #'));
  ok(fnv(body0) === line.slice(-6), 'check code is the documented hash of the line');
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

  console.log('8. practice run over mixed cases');
  const kinds = [o => o.c.cat && o.h.dx_q >= 0 && o.h.choices.length > o.h.dx_q + 1, o => o.h.dx_q < 0 && (o.h.choices || []).length, o => o.c.cat && o.h.cat_is_dx && o.h.dx_q >= 0,
                 o => (o.h.accept || []).length, o => o.c.source === 'basel', o => o.c.source === 'peir', o => o.c.source === 'iarc_cervix', o => o.c.source === 'eurocytology'];
  const ids = [...new Set(kinds.map(f => (all.find(f) || {}).c).filter(Boolean).map(c => c.id))];
  T = await open(browser, ids); page = T.page; await startPractice(page);
  for (let i = 0; i < ids.length; i++) {
    await page.waitForFunction(() => document.querySelector('#mainImg').complete && document.querySelector('#mainImg').naturalWidth > 0);
    if (i % 2) await type(page, 'adenocarcinoma'); else await page.click('#btnNoType');
    await finish();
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
