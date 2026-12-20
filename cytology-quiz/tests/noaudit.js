// The page on a build without the audit: no answer keys, so typed diagnoses are self-marked and there is no weekly challenge.
// Usage: python3 -I tests/build_noaudit.py /tmp/noaudit && node tests/noaudit.js /tmp/noaudit      (needs no web server)
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const { loadCases, unseal } = require('./lib.js');
const ROOT = path.resolve(process.argv[2] || ''), ORIGIN = 'http://noaudit.test';
if (!process.argv[2] || !fs.existsSync(path.join(ROOT, 'cases.js'))) { console.error('usage: node tests/noaudit.js DIR   (DIR made by tests/build_noaudit.py)'); process.exit(2); }
const W = loadCases(path.join(ROOT, 'cases.js')), SRC = fs.readFileSync(path.join(ROOT, 'cases.js'), 'utf8');
(async () => {
  const b = await chromium.launch(); let fails = 0, n = 0;
  const ok = (c, w) => { n++; if (!c) { fails++; console.log('FAIL ' + w); } };
  const open = async only => {
    const ctx = await b.newContext(), p = await ctx.newPage(), errs = []; p.on('pageerror', e => errs.push(e.message));
    await p.route(ORIGIN + '/**', r => {
      const f = path.join(ROOT, decodeURIComponent(new URL(r.request().url()).pathname));
      if (f.endsWith('cases.js')) return r.fulfill({ contentType: 'application/javascript', body: SRC + (only ? `\nwindow.CASES = window.CASES.filter(c => c.id === ${JSON.stringify(only.id)});` : '') });
      return f.startsWith(ROOT) && fs.existsSync(f) ? r.fulfill({ path: f }) : r.fulfill({ status: 404, body: '' });
    });
    await p.goto(ORIGIN + '/quiz.html');
    return { ctx, p, errs };
  };
  const run = async (c, f) => {
    const { ctx, p, errs } = await open(c);
    await p.selectOption('#selN', '0'); await p.click('#btnStart'); await p.waitForSelector('#vCase:not(.hidden)');
    await f(p); ok(!errs.length, c.id + ': page errors ' + errs); await ctx.close();
  };
  const pts = p => p.locator('#ptsChip .pts').innerText();
  const right = q => Math.max(0, q.options.findIndex(o => (o.letter || o) === q.answer));
  const self = W.CASES.find(c => c.typed === 'self' && !c.mcq), selfQ = W.CASES.find(c => c.typed === 'self' && c.mcq);
  const catOnly = W.CASES.find(c => !c.typed && c.cat && !c.mcq), catQ = W.CASES.find(c => !c.typed && c.cat && c.mcq);
  ok(self && selfQ && catOnly && catQ, 'the build holds every kind of case');
  ok(!W.CASES.some(c => c.typed === 'key'), 'no answer keys in a build without the audit');

  await run(self, async p => {
    ok((await p.locator('#typeHint').innerText()).includes('no answer key'), 'self-marked case says so');
    await p.fill('#txtDx', 'something'); await p.press('#txtDx', 'Enter');
    ok(await p.locator('#revealBox').isVisible(), 'self-marked case: answer shown after typing');
    ok((await pts(p)) === '0 / 0', 'self-marked case: nothing counted before marking, got ' + await pts(p));
    await p.click('#selfGrade button[data-g="1"]');
    ok((await pts(p)) === '2 / 3', 'self-marked case: 2 / 3 after marking it close, got ' + await pts(p));
  });
  await run(selfQ, async p => {
    ok(!(await p.locator('#followQs').count()) && !(await p.locator('#refBox').count()), 'typed + questions: neither the questions nor the answer before the typed answer');
    await p.fill('#txtDx', 'something'); await p.press('#txtDx', 'Enter');
    ok(await p.locator('#refBox').isVisible() && !(await p.locator('#revealBox').count()) && !(await p.locator('#dxQs').count()), 'typed + questions: the reference, then the questions, before the discussion');
    ok((await p.locator('#followQs .srcq').count()) === 1, `typed + questions: the source's questions are put one at a time after the reference, got ${await p.locator('#followQs .srcq').count()}`);
  });
  await run(catOnly, async p => {
    ok(!(await p.locator('#stepType').count()), 'category only: no typed step');
    ok(await p.locator('#stepCat').isVisible() && (await p.locator('#catH').innerText()).startsWith('Step 1 · Reporting category'), 'category only: the category step at once');
    const k = W.QUIZ_META.options[catOnly.reporting_system].indexOf(unseal(catOnly).answer_category);
    await p.locator('#choices button').nth(k).click(); await p.keyboard.press('Enter'); await p.waitForSelector('#revealBox:not(.hidden)');
    ok((await pts(p)) === '5 / 5', 'category only: 5 / 5, got ' + await pts(p));
  });
  // the table of categories one step apart is in a build without the audit too
  const steps = W.QUIZ_META.steps || {}, sysOf = c => W.QUIZ_META.options[c.reporting_system];
  ok(Object.keys(W.QUIZ_META.options).every(s => !['Bethesda (thyroid)', 'Milan', 'Paris', 'Bethesda (cervical)'].includes(s) || (steps[s] || []).length), 'the table of category steps is in cases.js: ' + Object.keys(steps).join(', '));
  const nearOf = c => { const h = unseal(c), o = sysOf(c), acc = [h.answer_category].concat(h.accept || []);
    return o.find(v => !acc.includes(v) && acc.some(r => (steps[c.reporting_system] || []).some(([i, j]) => (o[i] === v && o[j] === r) || (o[j] === v && o[i] === r)))); };
  const catNear = W.CASES.find(c => !c.typed && c.cat && !c.mcq && nearOf(c));
  ok(!!catNear, 'a category-only case with a category one step from its reference');
  if (catNear) await run(catNear, async p => {
    await p.locator('#choices button').nth(sysOf(catNear).indexOf(nearOf(catNear))).click(); await p.keyboard.press('Enter'); await p.waitForSelector('#revealBox:not(.hidden)');
    ok((await pts(p)) === '2 / 5' && (await p.locator('#verdicts').innerText()).includes('one step'), 'category only, one step away: 2 / 5, got ' + await pts(p));
  });
  await run(catQ, async p => {
    ok(!(await p.locator('#stepType').count()), 'category + questions: no typed step');
    ok(await p.locator('#stepCat').isVisible(), 'category + questions: category asked');
    ok(!(await p.locator('#followQs').count()), 'category + questions: no question in the page before the category is submitted');
    await p.locator('#choices button').first().click(); await p.keyboard.press('Enter');
    ok(await p.locator('#refBox').isVisible() && (await p.locator('#followQs .srcq').count()) === 1, 'category + questions: the reference, then the first question');
  });
  { const { ctx, p, errs } = await open(null); await p.waitForSelector('#btnStart');
    ok(!(await p.locator('#chCard').isVisible()), 'no weekly challenge without answer keys'); ok(!errs.length, 'home: page errors ' + errs); await ctx.close(); }
  console.log(`${n} checks, ${fails} failed`); await b.close(); process.exit(fails ? 1 : 0);
})().catch(e => { console.error(String(e).slice(0, 900)); process.exit(2); });
