// The quiz opened from a folder (file://), as someone who received the collection as a download has it:
// a folder that lacks pictures says so, on the first screen or when the first picture of a case fails, and a complete one does not;
// served over a local port the page tries no picture and blames no folder; a folder without cases.js says what to do;
// a picture that failed is tried again at the next start; after the answer the teaching pictures are pointed to; the results tables stay inside
// a phone screen.
// Usage: node tests/folder.js        (needs cases.js and img/ of the full build; starts its own server on a free port and stops it)
//        QUIZ_PAGE=/path/to/quiz.html node tests/folder.js        (another copy of the page, with the data and pictures of this folder)
const { chromium } = require('playwright');
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http');
const { loadCases, unseal } = require('./lib.js');
const HERE = path.resolve(__dirname, '..'), PAGE = process.env.QUIZ_PAGE || path.join(HERE, 'quiz.html');
const W = loadCases(HERE + '/cases.js');
const CASES = W.CASES.filter(c => c.pre && c.pre.length).map(c => ({ c, post: unseal(c).post || [] }));
let fails = 0, checks = 0;
const ok = (c, w) => { checks++; if (!c) fails++; console.log((c ? 'ok   ' : 'FAIL ') + w); };
const fileUrl = p => 'file://' + p.split(path.sep).map(encodeURIComponent).join('/');
const DESK = { width: 1440, height: 900 }, PHONE = { width: 390, height: 844 }, NARROW = { width: 700, height: 560 };   // NARROW: one column below tablet width, the viewer scrolls with the page
const LONG = 'Insufficient/inadequate/non-diagnostic/or-otherwise-unbreakable-category-name';   // the longest names in the collection do not wrap

// A folder as a download leaves it: the page, the data (unless left out) and the pictures named; pics null = all of them.
function folder(tmp, name, pics, data = true, tail = '') {
  const dir = path.join(tmp, name);
  fs.mkdirSync(dir);
  fs.copyFileSync(PAGE, path.join(dir, 'quiz.html'));
  if (data) fs.copyFileSync(path.join(HERE, 'cases.js'), path.join(dir, 'cases.js'));
  if (data && tail) fs.appendFileSync(path.join(dir, 'cases.js'), '\n' + tail + '\n');   // a smaller collection, cut down after the data is read
  if (!pics) { fs.symlinkSync(path.join(HERE, 'img'), path.join(dir, 'img'), 'junction'); return dir; }
  fs.mkdirSync(path.join(dir, 'img'));
  for (const f of pics) { const from = path.join(HERE, 'img', f), to = path.join(dir, 'img', f); try { fs.linkSync(from, to); } catch (e) { fs.copyFileSync(from, to); } }
  return dir;
}
// The same folder not opened from disk: a plain file server on a free local port.
function serve(root) {
  const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.gif': 'image/gif' };
  const srv = http.createServer((q, s) => {
    const f = path.join(root, decodeURIComponent(q.url.split('?')[0]));
    if (!f.startsWith(root + path.sep) || !fs.existsSync(f) || !fs.statSync(f).isFile()) { s.writeHead(404); return s.end(); }
    s.writeHead(200, { 'Content-Type': types[path.extname(f).toLowerCase()] || 'application/octet-stream' });
    fs.createReadStream(f).pipe(s);
  });
  return new Promise(done => srv.listen(0, '127.0.0.1', () => done(srv)));
}
// Stored attempts with dropped points: "try again" on the results page then opens exactly the case that is wanted.
const attempts = list => list.map((x, i) => ({ v: 3, id: x.c.id, t: new Date(Date.UTC(2026, 0, 1, 0, 0, i)).toISOString(), mode: 'practice', week: null, system: 'A reporting system', ref: LONG,
  organ: 'x', source: 's', self: null, secs: 5, chose: LONG, mcOk: false, catAuto: false, qOk: [], dxQ: -1, catIsDx: false, keyed: true, typedOffered: true, dx: 'zzz', tRes: 'none', skipped: false, pts: 0, max: 4, score: 0 }));
async function open(browser, url, viewport, list = [], lost = null) {       // lost: names of pictures the page is to remember as failed
  const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 600 });
  const page = await ctx.newPage();
  page.errs = []; page.asked = [];
  page.on('pageerror', e => page.errs.push(e.message));
  page.on('request', r => page.asked.push(r.url()));
  await page.addInitScript(([recs, lost]) => { try { localStorage.setItem('cytoquiz.attempts.v1', JSON.stringify(recs)); if (lost) localStorage.setItem('cytoquiz.lostpics.v1', JSON.stringify(lost)); } catch (e) {} }, [attempts(list), lost]);
  await page.goto(url);
  return page;
}
const vis = (page, sel) => page.locator(sel).isVisible();
const noteOf = async page => (await vis(page, '#noPics')) ? page.locator('#noPics').innerText() : '';        // the note about missing pictures, '' while it is not shown
const pictures = page => page.asked.filter(u => /\/img\/[^/]+$/.test(u)).map(u => decodeURIComponent(u.slice(u.lastIndexOf('/') + 1)));
// The first of these cases that the results page offers (a case of this week's challenge is held back there), opened through "try again".
async function openCase(page, list) {
  await page.click('#btnStats'); await page.waitForSelector('#statsMissed table');
  const offered = new Set(await page.$$eval('#statsMissed a[data-review]', as => as.map(a => a.dataset.review)));
  const x = list.find(x => offered.has(x.c.id));
  if (!x) return null;
  await page.evaluate(id => [...document.querySelectorAll('#statsMissed a[data-review]')].find(a => a.dataset.review === id).click(), x.c.id);
  await page.waitForSelector('#vCase:not(.hidden)');
  await page.waitForFunction(() => document.querySelector('#mainImg').naturalWidth > 0 || !document.querySelector('#vErr').classList.contains('hidden'));
  return x;
}
const viewerOf = page => page.evaluate(() => ({ err: !document.querySelector('#vErr').classList.contains('hidden'), text: document.querySelector('#vErr').innerText.replace(/\s+/g, ' ').trim() }));
async function answerWrong(page) {
  if (await page.locator('#btnCat').count()) { await page.locator('#choices button').first().click(); await page.click('#btnCat'); }
  if (await page.locator('#btnTyped').count()) { await page.fill('#txtDx', 'zzz'); await page.click('#btnTyped'); }
  for (let g = 0; g < 12 && !(await page.locator('#revealBox').count()); g++) {
    if (await page.locator('#btnDx').count()) {
      await page.click('#btnDx');
      if (await page.locator('#btnDx').count()) await page.click('#btnDx');
    } else if (await page.locator('#btnFollow').count()) await page.click('#btnNoFollow');
  }
  await page.waitForTimeout(700);                                         // the page has come to rest on the reveal
  return vis(page, '#revealBox');
}
const noteAfter = async page => (await vis(page, '#postNote')) ? (await page.locator('#postNote').innerText()).replace(/\s+/g, ' ').trim() : '';
const layout = page => page.evaluate(() => {
  const strip = document.querySelector('#thumbs'), all = [...strip.querySelectorAll('.th')], on = strip.querySelector('.th.on'), s = strip.getBoundingClientRect();
  const inside = t => { const r = t.getBoundingClientRect(); return r.left >= s.left - 1 && r.right <= s.right + 1 && r.top >= s.top - 1 && r.bottom <= s.bottom + 1; };   // a strip or a rail
  const v = document.querySelector('#viewer').getBoundingClientRect(), col = document.querySelector('#acol');
  return { href: location.href, y: Math.round(scrollY), room: Math.round(document.documentElement.scrollHeight - innerHeight - scrollY), top: Math.round(v.top), whole: v.top >= -1 && v.bottom <= innerHeight + 1 && v.left >= -1 && v.right <= innerWidth + 1,
           col: col ? Math.round(col.scrollTop) : null,
           on: all.indexOf(on), teaching: !!on && on.classList.contains('post'), onInStrip: !!on && inside(on), firstTeachingInStrip: all.some(t => t.classList.contains('post')) && inside(all.find(t => t.classList.contains('post'))) };
});

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cytoquiz-folder-'));
  process.on('exit', () => { try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (e) {} });   // also after Ctrl-C, which skips the "finally" below
  const browser = await chromium.launch();
  let srv = null;
  const errs = [];
  try {
    // 1. a folder with the page, the data and the first third of the pictures (what one of three zip parts leaves)
    const pics = fs.readdirSync(path.join(HERE, 'img')).sort(), kept = pics.slice(0, Math.floor(pics.length / 3)), have = new Set(kept.map(f => 'img/' + f));
    const part = folder(tmp, 'part one (of 3)', kept);                     // a name with spaces and brackets, as downloads have
    const gone = CASES.filter(x => !have.has(x.c.pre[0])).slice(0, 6), there = CASES.filter(x => x.c.pre.every(f => have.has(f))).slice(0, 6);
    let page = await open(browser, fileUrl(path.join(part, 'quiz.html')), DESK, gone.concat(there));
    await page.waitForSelector('#noPics:not(.hidden)', { timeout: 15000 }).catch(() => {});
    const note = await noteOf(page);
    ok(/^Pictures are missing/.test(note) && /every one of them into the same folder/.test(note) && /synced from a shared drive, wait until the sync has finished/.test(note), 'a folder with a third of the pictures: the first screen says pictures are missing (' + note.slice(0, 80) + '...)');
    const m = /\((\d+) of (\d+) tried/.exec(note) || [];
    ok(+m[2] === 12 && +m[1] >= 6 && +m[1] <= 10, 'about two thirds of the pictures tried are reported lost: ' + m[1] + ' of ' + m[2]);
    ok(/Do not start or continue the weekly challenge until the folder is complete\./.test(note), 'the note says to leave the weekly challenge until the folder is complete');
    let shown = (await openCase(page, there)) && await viewerOf(page);
    ok(shown && !shown.err, 'a picture that is there shows without the message');
    shown = (await openCase(page, gone)) && await viewerOf(page);
    ok(shown && shown.err && /did not load\. Its file is missing from the img folder beside this page, or is damaged\./.test(shown.text), 'a missing picture: the viewer names the cause' + (shown ? ' (' + shown.text + ')' : ''));
    ok(note && await noteOf(page) === note, 'the note keeps the count of the first screen after a picture failed in the viewer');
    errs.push(...page.errs); await page.context().close();

    // 2. the same folder over a local port: there the page cannot know why a picture fails
    srv = await serve(part);
    page = await open(browser, `http://127.0.0.1:${srv.address().port}/quiz.html`, DESK, gone);
    await page.waitForSelector('#vSetup:not(.hidden)'); await page.waitForTimeout(1500);
    ok(pictures(page).length === 0 && !(await noteOf(page)), 'over a local port: no picture is asked for before a case is opened (' + pictures(page).length + '), no note about missing pictures');
    shown = (await openCase(page, gone)) && await viewerOf(page);
    ok(shown && shown.err && shown.text === 'This picture did not load. Try again' && !(await noteOf(page)), 'over a local port: a picture that fails is not blamed on a folder, in the viewer or in a note' + (shown ? ' (' + shown.text + ')' : ''));
    errs.push(...page.errs); await page.context().close();

    // 3. the complete folder: no note, nothing asked of the network; on a wide screen the link to the teaching pictures leaves the page and the answer column where they are
    const whole = folder(tmp, 'whole', null);
    const calm = CASES.filter(x => x.post.length && x.c.pre.length + x.post.length <= 4).slice(0, 6);     // few pictures: the viewer stays in view beside the answer
    page = await open(browser, fileUrl(path.join(whole, 'quiz.html')), DESK, calm);
    await page.waitForSelector('#vSetup:not(.hidden)'); await page.waitForTimeout(2500);
    const tried = pictures(page), net = page.asked.filter(u => !/^(file|data|blob):/.test(u));
    ok(tried.length > 0 && !(await noteOf(page)), 'the complete folder: no note about missing pictures (' + tried.length + ' pictures tried)');
    ok(!net.length && !page.errs.length, 'opened from disk: nothing asked of the network, no script error' + (net[0] || page.errs[0] ? ': ' + (net[0] || page.errs[0]) : ''));
    let at = null, wide = null;
    const used = new Set();
    for (let i = 0; i < 4 && !at; i++) {
      wide = await openCase(page, calm.filter(x => !used.has(x))); used.add(wide);
      at = wide && await answerWrong(page) && await vis(page, '#toPost') ? (await page.locator('#toPost').scrollIntoViewIfNeeded(), await page.waitForTimeout(300), await layout(page)) : null;
    }
    const seen = [];
    for (let i = 0; at && i < 3; i++) { await page.click('#toPost'); await page.waitForTimeout(500); seen.push(await layout(page)); }
    const end = seen[seen.length - 1];
    ok(at && end && seen.every(l => l.y === 0 && l.col === at.col && l.whole) && end.teaching && end.on === wide.c.pre.length && end.onInStrip,
      'wide screen: the link shows the first teaching picture, its thumbnail inside the rail; the page does not scroll, the answer column stays where it is, the viewer stays whole in view' + (wide ? ' (' + wide.c.id + ')' : '') + ': ' +
      JSON.stringify({ y: [at && at.y].concat(seen.map(l => l.y)), col: [at && at.col].concat(seen.map(l => l.col)), whole: end && end.whole, on: end && end.on, inRail: end && end.onInStrip }));
    // the viewer no longer scrolls away on a wide screen: at the end of a long answer column it is still whole in view
    await page.evaluate(() => { const a = document.querySelector('#acol'); a.scrollTop = a.scrollHeight; });
    await page.mouse.move(DESK.width - 100, DESK.height / 2); await page.mouse.wheel(0, 4000); await page.waitForTimeout(500);
    const bottom = await layout(page), colEnd = await page.evaluate(() => { const a = document.querySelector('#acol'); return a ? a.scrollHeight - a.clientHeight - a.scrollTop : -1; });
    ok(bottom.whole && bottom.y === 0 && colEnd >= 0 && colEnd <= 1, 'wide screen: with the answer column scrolled to its end the viewer is still whole in view ' + JSON.stringify({ top: bottom.top, y: bottom.y, colLeft: colEnd }));
    const tall = CASES.filter(x => x.post.length && x.c.pre.length + x.post.length >= 9).sort((a, b) => b.c.pre.length + b.post.length - a.c.pre.length - a.post.length).slice(0, 8);   // a long reveal pushes the viewer out of sight
    errs.push(...page.errs); await page.context().close();
    page = await open(browser, fileUrl(path.join(whole, 'quiz.html')), NARROW, tall);
    await page.waitForSelector('#vSetup:not(.hidden)');
    let far = null, back = null;
    for (let i = 0; i < 6 && !(far && far.top < 0); i++) {
      const x = await openCase(page, tall.filter(x => !used.has(x))); used.add(x);
      far = x && await answerWrong(page) && await vis(page, '#toPost') ? (await page.locator('#toPost').scrollIntoViewIfNeeded(), await layout(page)) : null;
    }
    if (far && far.top < 0) { await page.click('#toPost'); await page.waitForTimeout(1200); back = await layout(page); }
    ok(back && back.top >= 0 && back.top < 100 && back.teaching && back.onInStrip, 'one-column window: the link brings back a viewer that had scrolled out of sight, on the teaching picture ' + JSON.stringify({ from: far && far.top, to: back && back.top, inStrip: back && back.onInStrip }));
    errs.push(...page.errs); await page.context().close();

    // 4. a folder that lacks only pictures the first screen does not try: the note comes with the first picture that fails, and stays
    const spare = CASES.filter(x => x.c.pre.length <= 3).slice(0, 3), inD = new Set(tried.concat(spare.flatMap(x => x.c.pre.map(f => path.basename(f)))));
    const lacking = CASES.filter(x => !inD.has(path.basename(x.c.pre[0]))).slice(0, 6);
    page = await open(browser, fileUrl(path.join(folder(tmp, 'one part short', [...inD]), 'quiz.html')), DESK, spare.concat(lacking));
    await page.waitForSelector('#vSetup:not(.hidden)'); await page.waitForTimeout(2000);
    shown = !(await noteOf(page)) && await openCase(page, spare) && await viewerOf(page);
    ok(shown && !shown.err && !(await noteOf(page)), 'a folder that has every picture the first screen tries: no note there, none on a picture that loads');
    shown = (await openCase(page, lacking)) && await viewerOf(page);
    const late = await noteOf(page);
    ok(shown && shown.err && /^A picture of a case did not load: pictures are missing from the img folder beside this page, or a file is damaged\. /.test(late) && /unpack every one of them into the same folder/.test(late) && /Then reload this page\./.test(late),
      'the first picture that fails in the viewer brings the note (' + late.slice(0, 80) + '...)');
    ok(/Do not start or continue the weekly challenge until the folder is complete\./.test(late), 'that note too says to leave the weekly challenge until the folder is complete');
    await page.click('#btnHome');
    ok(late && await noteOf(page) === late, 'the note stays when the case is left');
    await page.click('#btnStats');
    ok(late && await noteOf(page) === late, 'and on the results page');
    // the picture that failed is remembered, the next start tries it again, and it is forgotten once it loads
    // (the store is seeded for each start: one written by a page that has just closed is not always on disk for the next one in this harness)
    const short = path.join(tmp, 'one part short'), lostFile = await page.evaluate(() => JSON.parse(localStorage.getItem('cytoquiz.lostpics.v1') || 'null'));
    ok(Array.isArray(lostFile) && lostFile.length === 1 && lostFile[0] === lacking.find(x => x.c.pre[0] === lostFile[0])?.c.pre[0], 'the picture that failed is remembered by its name ' + JSON.stringify(lostFile));
    errs.push(...page.errs); await page.context().close();
    const strangers = ['http://127.0.0.1:9/x.png', '../quiz.html', 'img/../../x.jpg', 7];              // what another page opened from disk could have put there
    page = await open(browser, fileUrl(path.join(short, 'quiz.html')), DESK, [], (lostFile || []).concat(strangers));
    await page.waitForSelector('#noPics:not(.hidden)', { timeout: 8000 }).catch(() => {});
    const again = await noteOf(page);
    ok(/^Pictures are missing from the img folder beside this page \(1 of 13 tried did not load\)\./.test(again) && !page.asked.some(u => /127\.0\.0\.1:9|x\.jpg|quiz\.html\?/.test(u)),
      'opened again with the folder unchanged: that picture is tried again and the note is back; names of another kind are not asked for (' + again.slice(0, 90) + '...)');
    errs.push(...page.errs); await page.context().close();
    if (Array.isArray(lostFile) && lostFile[0]) fs.linkSync(path.join(HERE, lostFile[0]), path.join(short, lostFile[0]));
    page = await open(browser, fileUrl(path.join(short, 'quiz.html')), DESK, [], lostFile);
    await page.waitForSelector('#vSetup:not(.hidden)'); await page.waitForTimeout(2000);
    ok(!(await noteOf(page)) && await page.evaluate(() => localStorage.getItem('cytoquiz.lostpics.v1')) === null, 'opened again with that picture in place: no note, and nothing is remembered any more');
    errs.push(...page.errs); await page.context().close();

    // 4b. in the same kind of folder a teaching picture that fails brings the note too, and so does a case of the weekly challenge
    const taught = CASES.filter(x => x.post.length && x.c.pre.length <= 3 && !x.post.some(f => inD.has(path.basename(f.file)))).slice(0, 6);
    const inT = new Set([...tried, ...taught.flatMap(x => x.c.pre.map(f => path.basename(f)))]);
    const teachDir = folder(tmp, 'teaching pictures short', [...inT]);
    page = await open(browser, fileUrl(path.join(teachDir, 'quiz.html')), DESK, taught);
    await page.waitForSelector('#vSetup:not(.hidden)'); await page.waitForTimeout(1500);
    const quiet = !(await noteOf(page)) && await openCase(page, taught) && await answerWrong(page) && !(await noteOf(page)) && await vis(page, '#toPost');
    if (quiet) { await page.click('#toPost'); await page.waitForFunction(() => !document.querySelector('#vErr').classList.contains('hidden'), null, { timeout: 5000 }).catch(() => {}); }
    ok(quiet && /^A picture of a case did not load/.test(await noteOf(page)), 'a teaching picture that fails after the link brings the note');
    errs.push(...page.errs); await page.context().close();
    page = await open(browser, fileUrl(path.join(teachDir, 'quiz.html')), DESK);
    await page.waitForSelector('#vSetup:not(.hidden)'); await page.waitForTimeout(1500);
    const calmStart = !(await noteOf(page));
    await page.click('#btnChallenge'); await page.waitForSelector('#vCase:not(.hidden)');
    await page.waitForFunction(() => document.querySelector('#mainImg').naturalWidth > 0 || !document.querySelector('#vErr').classList.contains('hidden'));
    const first = await viewerOf(page);
    ok(calmStart && (!first.err || /^A picture of a case did not load/.test(await noteOf(page))), 'a case of the weekly challenge whose picture fails brings the note' + (first.err ? '' : ' (its first case happens to have its picture: not tested)'));
    errs.push(...page.errs); await page.context().close();

    // 4c. exactly one of the tried pictures missing is reported; a collection too small for a weekly challenge is not told about one
    page = await open(browser, fileUrl(path.join(folder(tmp, 'one tried short', tried.slice(1)), 'quiz.html')), DESK);
    await page.waitForSelector('#noPics:not(.hidden)', { timeout: 8000 }).catch(() => {});
    ok(/\(1 of 12 tried did not load\)/.test(await noteOf(page)), 'one of the twelve tried pictures missing: the first screen says so (' + (await noteOf(page)).slice(0, 80) + '...)');
    errs.push(...page.errs); await page.context().close();
    page = await open(browser, fileUrl(path.join(folder(tmp, 'small', [], true, 'window.CASES = window.CASES.slice(0, 12);'), 'quiz.html')), DESK);
    await page.waitForSelector('#noPics:not(.hidden)', { timeout: 8000 }).catch(() => {});
    const small = await noteOf(page);
    ok(/^Pictures are missing/.test(small) && /Then reload this page\.$/.test(small.trim()) && !/weekly challenge/.test(small) && !(await vis(page, '#btnChallenge')), 'a collection of 12 cases: the note ends without the sentence on the weekly challenge (...' + small.slice(-60) + ')');
    errs.push(...page.errs); await page.context().close();

    // 5. a phone screen: the teaching pictures are pointed to after the answer, and the results tables stay inside the screen
    const many = CASES.filter(x => x.post.length >= 4 && x.c.pre.length >= 4).slice(0, 6);                 // the teaching thumbnails start outside the strip and can fill it
    const zero = CASES.filter(x => !x.post.length).slice(0, 6), single = CASES.filter(x => x.post.length === 1).slice(0, 6);
    page = await open(browser, fileUrl(path.join(whole, 'quiz.html')), PHONE, many.concat(zero, single));
    await page.waitForSelector('#vSetup:not(.hidden)');
    let x = await openCase(page, many);
    ok(x && await answerWrong(page), 'phone: a case with several teaching pictures answered through to the reveal' + (x ? ' (' + x.c.id + ', ' + x.c.pre.length + ' pictures before)' : ''));
    const n = x ? x.post.length : 0;
    let text = await noteAfter(page);
    ok(text === n + ' teaching pictures were added to the pictures of this case. Show them', 'phone: the reveal says that ' + n + ' teaching pictures were added: "' + text + '"');
    const before = await layout(page);
    if (await vis(page, '#toPost')) { await page.click('#toPost'); await page.waitForTimeout(1200); }
    const st = await layout(page);
    ok(before.top < -200 && Math.abs(st.top) <= 2 && st.teaching && x && st.on === x.c.pre.length, `phone: the link brings the viewer back to the top of the screen (from ${before.top} px) on the first teaching picture ` + JSON.stringify({ top: st.top, on: st.on }));
    ok(st.href === before.href && st.y > 0, 'phone: the link leaves the address alone and the page does not jump to its top ' + JSON.stringify({ same: st.href === before.href, y: st.y }));
    ok(!before.firstTeachingInStrip && st.teaching && st.onInStrip, 'phone: the strip of thumbnails is moved to the teaching picture that is shown ' + JSON.stringify({ before: before.firstTeachingInStrip, after: st.onInStrip }));
    const picked = [];
    const sb = await page.locator('#thumbs').boundingBox();
    for (let i = 0; sb && i < 3; i++) { await page.mouse.click(sb.x + sb.width / 2, sb.y + sb.height / 2); await page.waitForTimeout(300); picked.push((await layout(page)).on); }
    ok(picked.length === 3 && picked.every(k => k === picked[0]), 'phone: three clicks on one spot of the strip select the same picture (' + picked.join(', ') + ')');
    x = await openCase(page, zero);
    ok(x && await answerWrong(page) && !(await vis(page, '#postNote')), 'phone: a case without teaching pictures after one with some: no note' + (x ? ' (' + x.c.id + ')' : '') + ' "' + await noteAfter(page) + '"');
    x = await openCase(page, single);
    text = x && await answerWrong(page) ? await noteAfter(page) : '';
    ok(text === '1 teaching picture was added to the pictures of this case. Show it', 'phone: one teaching picture is announced in the singular' + (x ? ' (' + x.c.id + ')' : '') + ': "' + text + '"');
    await page.click('#btnStats'); await page.waitForSelector('#statsMissed table');
    const res = await page.evaluate(() => {
      const box = id => { const b = document.querySelector(id), t = b.querySelector('table'); return { scroll: getComputedStyle(b).overflowX, table: t ? t.offsetWidth : 0, box: b.clientWidth }; };
      return { page: document.documentElement.scrollWidth, screen: window.innerWidth, byCategory: box('#statsCat'), dropped: box('#statsMissed') };
    });
    ok(res.page <= res.screen + 1 && [res.byCategory, res.dropped].every(b => b.table > b.box && b.scroll === 'auto'), 'phone: results tables wider than the screen scroll inside their cards, not the page ' + JSON.stringify(res));
    errs.push(...page.errs); await page.context().close();

    // 6. a folder without cases.js: the page says which file is missing and what to do
    page = await open(browser, fileUrl(path.join(folder(tmp, 'no data', [], false), 'quiz.html')), DESK);
    await page.waitForSelector('#noData:not(.hidden)', { timeout: 5000 }).catch(() => {});
    text = (await vis(page, '#noData')) ? (await page.locator('#noData').innerText()).replace(/\s+/g, ' ') : '';
    ok(/No case data found/.test(text) && /The file cases\.js belongs in the same folder as this page and is missing or empty\./.test(text) && /unpack it again, every part into the same folder, and reload/.test(text)
      && !(await vis(page, '#vSetup')) && !(await noteOf(page)), 'a folder without cases.js: the page names the file and says to unpack again; no setup screen, no note about pictures');
    errs.push(...page.errs); await page.context().close();
    ok(!errs.length, 'no script error on any of the pages' + (errs.length ? ': ' + errs[0] : ''));
  } finally {
    await browser.close();
    if (srv) { srv.close(); if (srv.closeAllConnections) srv.closeAllConnections(); }
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`${checks} checks, ${fails} failed`);
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
