// The quiz opened from a folder (file://), as someone who received the collection as a download has it:
// a folder that holds only part of the pictures says so on the first screen, a complete one does not;
// after the answer the teaching pictures are pointed to; the results tables stay inside a phone screen.
// Usage: node tests/folder.js        (needs cases.js and img/ of the full build; no server)
const { chromium } = require('playwright');
const fs = require('fs'), os = require('os'), path = require('path');
const { loadCases, unseal } = require('./lib.js');
const HERE = path.resolve(__dirname, '..');
const W = loadCases(HERE + '/cases.js');
let fails = 0, checks = 0;
const ok = (c, w) => { checks++; if (!c) fails++; console.log((c ? 'ok   ' : 'FAIL ') + w); };
const fileUrl = p => 'file://' + p.split(path.sep).map(encodeURIComponent).join('/');

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cytoquiz-folder-'));
  const browser = await chromium.launch();
  try {
    // 1. a folder with the page, the data and the first third of the pictures (what one of three zip parts leaves)
    const part = path.join(tmp, 'part one (of 3)');                       // a name with spaces and brackets, as downloads have
    fs.mkdirSync(path.join(part, 'img'), { recursive: true });
    for (const f of ['quiz.html', 'cases.js']) fs.copyFileSync(path.join(HERE, f), path.join(part, f));
    const pics = fs.readdirSync(path.join(HERE, 'img')).sort(), kept = pics.slice(0, Math.floor(pics.length / 3));
    for (const f of kept) { try { fs.linkSync(path.join(HERE, 'img', f), path.join(part, 'img', f)); } catch (e) { fs.copyFileSync(path.join(HERE, 'img', f), path.join(part, 'img', f)); } }
    const have = new Set(kept.map(f => 'img/' + f));
    const page = await browser.newPage({ viewport: { width: 1280, height: 860 } });
    const errs = [];
    page.on('pageerror', e => errs.push(e.message));
    await page.goto(fileUrl(path.join(part, 'quiz.html')));
    await page.waitForSelector('#noPics:not(.hidden)', { timeout: 15000 }).catch(() => {});
    const note = await page.locator('#noPics').innerText();
    ok(await page.locator('#noPics').isVisible() && /Pictures are missing/.test(note) && /every one of them into the same folder/.test(note), 'a folder with a third of the pictures: the first screen says pictures are missing (' + note.slice(0, 80) + '...)');
    const m = /\((\d+) of (\d+) tried/.exec(note) || [];
    ok(+m[2] === 12 && +m[1] >= 6 && +m[1] <= 10, 'about two thirds of the pictures tried are reported lost: ' + m[1] + ' of ' + m[2]);
    // a practice set over all cases: skip along until a case whose first picture is missing and one whose first picture is there were seen
    const first = Object.fromEntries(W.CASES.filter(c => c.pre.length).map(c => [c.pre[0], c]));
    await page.selectOption('#selN', '0'); await page.click('#btnStart'); await page.waitForSelector('#vCase:not(.hidden)');
    const seen = { gone: null, there: null };
    for (let i = 0; i < 40 && !(seen.gone !== null && seen.there !== null); i++) {
      const src = await page.getAttribute('#mainImg', 'src');
      await page.waitForFunction(() => document.querySelector('#mainImg').naturalWidth > 0 || !document.querySelector('#vErr').classList.contains('hidden'));
      const shown = await page.evaluate(() => ({ err: !document.querySelector('#vErr').classList.contains('hidden'), text: document.querySelector('#vErr').innerText }));
      if (have.has(src)) seen.there = seen.there === null ? !shown.err : seen.there && !shown.err;
      else seen.gone = seen.gone === null ? shown.err && /did not load\. Its file is not in the img folder/.test(shown.text) : seen.gone;
      if (!first[src]) { seen.gone = false; break; }
      await page.click('#btnSkip'); await page.waitForSelector('#revealBox:not(.hidden)'); await page.click('#btnNext'); await page.waitForTimeout(40);
    }
    ok(seen.gone === true, 'a missing picture: the viewer names the cause');
    ok(seen.there === true, 'a picture that is there shows without the message');
    ok(!errs.length, 'no script error in the partial folder' + (errs.length ? ': ' + errs[0] : ''));
    await page.close();

    // 2. the complete folder: no such note
    const full = await browser.newPage({ viewport: { width: 1280, height: 860 } });
    const errs2 = [], asked = [];
    full.on('pageerror', e => errs2.push(e.message));
    full.on('request', r => { if (!r.url().startsWith('file:') && !r.url().startsWith('data:') && !r.url().startsWith('blob:')) asked.push(r.url()); });
    await full.goto(fileUrl(path.join(HERE, 'quiz.html')));
    await full.waitForTimeout(2500);
    ok(!(await full.locator('#noPics').isVisible()), 'the complete folder: no note about missing pictures');
    ok(!asked.length && !errs2.length, 'opened from disk: nothing asked of the network, no script error' + (asked[0] || errs2[0] ? ': ' + (asked[0] || errs2[0]) : ''));
    await full.close();

    // 3. a phone screen: the teaching pictures are pointed to after the answer, and the results tables stay inside the screen
    const phone = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true });
    await phone.goto(fileUrl(path.join(HERE, 'quiz.html')));
    const first3 = Object.fromEntries(W.CASES.filter(c => c.pre.length).map(c => [c.pre[0], c]));
    await phone.selectOption('#selN', '0'); await phone.click('#btnStart'); await phone.waitForSelector('#vCase:not(.hidden)');
    let c3 = null;
    for (let i = 0; i < 200 && !c3; i++) {                                  // skip along to a case with several teaching pictures
      const c = first3[await phone.getAttribute('#mainImg', 'src')];
      if (c && c.n_post >= 2) c3 = c; else { await phone.click('#btnSkip'); await phone.waitForSelector('#revealBox:not(.hidden)'); await phone.click('#btnNext'); await phone.waitForTimeout(30); }
    }
    ok(!!c3, 'phone: a case with several teaching pictures came up' + (c3 ? ' (' + c3.id + ')' : ''));
    const vis = sel => phone.locator(sel).isVisible();
    const answerWrong = async () => {
      if (await vis('#txtDx')) { await phone.fill('#txtDx', 'zzz'); await phone.click('#btnTyped'); }
      for (let g = 0; g < 8 && !(await vis('#revealBox')); g++) {
        if (await vis('#dxBtns')) {
          if (await vis('#catBox')) await phone.locator('#choices button').first().click();
          await phone.click('#btnDx');
          if (await vis('#dxBtns')) await phone.click('#btnDx');
        } else if (await vis('#followBtns')) {
          await phone.click('#btnFollow');
          if (await vis('#followBtns')) await phone.click('#btnFollow');
        }
      }
      return vis('#revealBox');
    };
    ok(await answerWrong(), 'phone: the case answered through to the reveal');
    const n = unseal(c3).post.length, text = await phone.locator('#postNote').innerText();
    ok(await vis('#postNote') && text.startsWith(n + ' teaching pictures were added'), 'phone: the reveal says ' + n + ' teaching pictures were added');
    const before = await phone.evaluate(() => document.querySelector('#viewer').getBoundingClientRect().top);
    await phone.click('#toPost'); await phone.waitForTimeout(1200);
    const st = await phone.evaluate(() => { const r = document.querySelector('#viewer').getBoundingClientRect(), on = document.querySelector('#thumbs .th.on');
      return { top: Math.round(r.top), on: [...document.querySelectorAll('#thumbs .th')].indexOf(on), post: !!on && on.classList.contains('post') }; });
    ok(before < -200 && st.top > -5 && st.top < 300 && st.post && st.on === c3.pre.length, `phone: the link brings the viewer back into view (from ${Math.round(before)} px) on the first teaching picture ` + JSON.stringify(st));
    for (let i = 0; i < 2; i++) { await phone.click('#btnNext'); await phone.waitForSelector('#vCase:not(.hidden)'); await answerWrong(); }
    await phone.click('#btnEnd'); await phone.click('#btnStats');
    await phone.waitForSelector('#statsMissed table');
    const wide = await phone.evaluate(() => {
      const cell = document.querySelector('#statsMissed td'), cat = document.querySelector('#statsCat td');
      if (cell) cell.textContent = 'Insufficient/inadequate/non-diagnostic/or-otherwise-unbreakable-category-name';   // the longest names in the collection do not wrap
      if (cat) cat.textContent = 'Insufficient/inadequate/non-diagnostic/or-otherwise-unbreakable-category-name';
      const m = document.querySelector('#statsMissed');
      return { page: document.documentElement.scrollWidth, screen: window.innerWidth, tableScrollsInside: m.scrollWidth > m.clientWidth };
    });
    ok(wide.page <= wide.screen + 1 && wide.tableScrollsInside, 'phone: a wide results table scrolls inside its card, not the page ' + JSON.stringify(wide));
    await phone.close();
  } finally {
    await browser.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`${checks} checks, ${fails} failed`);
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
