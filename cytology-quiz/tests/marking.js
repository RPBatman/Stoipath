// How the page marks typed diagnoses: the rules of tools/dxmatch.py seen through the page, one case at a time, and the page's behaviour when the
// marking tables of cases.js are missing or damaged.
// Usage: (cd cytology-quiz && python3 -m http.server 8765 --bind 127.0.0.1 &) ; node tests/marking.js
const { chromium } = require('playwright');
const fs = require('fs');
const { loadCases, unseal } = require('./lib.js');
const ROOT = require('path').resolve(__dirname, '..'), URL = process.env.QUIZ_URL || 'http://127.0.0.1:8765/quiz.html';
const SRC = fs.readFileSync(ROOT + '/cases.js', 'utf8'), W = loadCases(ROOT + '/cases.js');
const HAVE = new Set(W.CASES.map(c => c.id));
let fails = 0, checks = 0;
const ok = (cond, what) => { checks++; if (!cond) { fails++; console.log('  FAIL: ' + what); } };

// one case, one typed answer: the verdict ('full', 'partial', 'none'), whether the "not first" note is shown, and the page's errors
// With `tail` (script appended to cases.js) the whole collection stays loaded, as it would be for a reader, and only the one case is offered.
async function mark(browser, id, answer, tail) {
  const ctx = await browser.newContext({ viewport: { width: 1300, height: 900 } }), page = await ctx.newPage(), errs = [];
  page.on('pageerror', e => errs.push(e.message));
  const only = tail == null ? `window.CASES = window.CASES.filter(c => c.id === ${JSON.stringify(id)});` : `for (const c of window.CASES) if (c.id !== ${JSON.stringify(id)}) c.typed = "other";`;
  await page.route('**/cases.js', r => r.fulfill({ contentType: 'application/javascript', body: SRC + `\n{ ${only} }\n` + (tail || '') }));
  await page.goto(URL);
  if (tail != null) await page.check('#ckKeyOnly');
  await page.selectOption('#selN', '0'); await page.click('#btnStart'); await page.waitForSelector('#txtDx:not([disabled])');
  await page.fill('#txtDx', answer); await page.press('#txtDx', 'Enter');
  await page.waitForTimeout(150);
  const cls = await page.evaluate(() => { const v = document.querySelector('#typedVerdict .verdict'); return v ? v.className : ''; });
  // the note stands with the reference answer: finish the case to see it
  for (let i = 0; i < 6 && !(await page.locator('#revealBox').isVisible()); i++) {
    if (await page.locator('#btnSkip').isVisible()) await page.click('#btnSkip'); else await page.keyboard.press('Enter');
    await page.waitForTimeout(80);
  }
  const yours = await page.locator('#yourDx').innerText().catch(() => '');
  await ctx.close();
  return { g: /v-ok/.test(cls) ? 'full' : /v-part/.test(cls) ? 'partial' : /v-bad/.test(cls) ? 'none' : 'nothing shown', note: /not first/.test(yours), errs };
}

const RULES = [
  // [case, answer, verdict, note that only the first diagnosis was marked]
  // a term of its own does not stand for a longer word that names another thing (thyroid / thyroiditis)
  ['euroc-1664-03', 'anaplastic thyroid carcinoma', 'none', false], ['euroc-1664-03', 'papillary thyroid carcinoma', 'none', false], ['psatlas-0310', 'thyroid lymphoma', 'none', false],
  ['euroc-1664-03', 'Hashimoto thyroiditis', 'full', false], ['euroc-1664-03', 'thyroiditis', 'partial', false], ['psatlas-0310', 'thyroidit', 'partial', false],
  // ... whether or not the typed word is in any key (lipoblast / lipoblastoma), nor the English adjective for the Latin name, nor the "o" of a compound
  ['euroc-2374-01', 'liposarcoma (lipoblasts present)', 'none', false], ['cj-15-20', 'reactive osteoblasts', 'none', false], ['euroc-1695-01', 'papillary cystadenoma lymphoma', 'none', false],
  ['bwisc-0263', 'carcinoma and sarcoma', 'partial', false], ['basel-urine-51', 'follicular lymphoma', 'none', false], ['basel-urine-51', 'follicular cystitis', 'full', false],
  ['pscotm-2026-04', 'intestinal metaplasia', 'none', false], ['pscotm-2026-04', 'G. duodenalis', 'full', false], ['basel-urine-08', 'adenoid cystic carcinoma', 'none', false],
  ['cj-19-26', 'solid pseudo-papillary neoplasm', 'none', false], ['psatlas-0271', 'benign lympho-epithelial cyst', 'none', false], ['jhu-43', 'hepato-blastoma', 'none', false], ['jhu-43', 'hepatom', 'full', false],
  // a compound typed in two parts is read as one word
  ['jhu-43', 'hepato-cellular carcinoma', 'full', false], ['cj-19-26', 'pseudo cyst', 'full', false], ['bcc-ng15', 'low-grade muco-epidermoid carcinoma', 'full', false],
  ['bwisc-0301', 'High-grade squamous intra-epithelial lesion', 'full', false], ['bwisc-0238', 'endocervical adeno-carcinoma', 'full', false],
  // a word of its own is no misspelling of a key word (injection / infection)
  ['cj-20-13', 'injection site reaction', 'none', false], ['jhu-52', 'osteoblastic giant cell tumor', 'none', false], ['lpath-0044', 'Torulopsis glabrata', 'none', false],
  // the diagnosis in other words, where the key lists them
  ['bcc-ng14', 'Schwann cell tumour', 'full', false], ['lpath-0108', 'leishmaniosis', 'full', false], ['bwisc-0263', 'sarcoma-like carcinoma', 'full', false],
  ['pscotm-2024-12', 'Schwann cell tumour', 'full', false], ['euroc-2396-01', 'Schwann cell tumour', 'full', false], ['iac-cq11', 'Schwann cell tumour', 'full', false],
  ['euroc-1707-07', 'Schwann cell tumour', 'full', false], ['euroc-1707-04', 'Schwann cell tumour', 'full', false], ['wmilan-01595', 'Schwann cell tumour', 'full', false],
  ['pscotm-2011-06', 'Schwann cell tumour', 'partial', false], ['iac-cq11', 'malignant schwannoma', 'none', false], ['pscotm-2024-12', 'malignant Schwann cell tumour', 'none', false],
  ['bcc-ng14', 'granular cell tumor (Schwann cell origin)', 'none', false], ['bcc-ng14', 'schwannoma, no malignant features', 'full', false],
  ['iarcbr-case-AFH', 'sarcoma-like carcinoma', 'full', false], ['euroc-1957-06', 'Actinomyces-like organisms', 'full', false],
  // thyroiditis described without its name is close, on the thyroiditis cases only: no tumour with such words, and no rival diagnosis on other thyroid cases
  ['psatlas-0062', 'lymphocytic inflammation of the thyroid', 'partial', false], ['euroc-1670-02', 'lymphocytic inflammation of the thyroid', 'partial', false],
  ['euroc-1664-03', 'chronic lymphocytic inflammation', 'partial', false], ['cj-16-20', 'autoimmune thyroid disease', 'partial', false],
  ['psatlas-0003', 'granulomatous inflammation of the thyroid', 'partial', false], ['euroc-1663-01', 'granulomatous inflammation', 'partial', false], ['wmc-0112', 'subacute thyroid inflammation', 'partial', false],
  ['psatlas-0003', 'thyroid inflammation', 'partial', false], ['psatlas-0003', 'giant cell granulomatous thyroiditis', 'full', false],
  ['psatlas-0062', 'papillary thyroid carcinoma with lymphocytic inflammation', 'none', false], ['psatlas-0062', 'papillary thyroid cancer with lymphocytic inflammation', 'none', false],
  ['psatlas-0062', 'thyroid: Graves disease with lymphocytic infiltrate', 'none', false], ['psatlas-0062', 'lymphocytic thyroid inflammation, no carcinoma', 'partial', false],
  ['psatlas-0003', 'giant cell thyroid cancer, inflammatory background', 'none', false], ['psatlas-0177', 'Autoimmune thyroid disease (Graves disease)', 'full', false],
  ['bcc-ng06', 'lymphocytic inflammation of the thyroid, papillary thyroid carcinoma', 'full', false], ['bcc-ng06', 'Thyroid, inflammatory background with lymphocytic infiltrate: papillary thyroid carcinoma', 'full', false],
  ['euroc-s-thyroid-lp2contentbconth2img3', 'multinucleated giant cells', 'full', false], ['euroc-s-thyroid-lp2contentbconth2img3', 'giant cell carcinoma', 'none', false],
  // a compound in two parts is marked as its one-word spelling is, not as its second half
  ['cj-05-05', 'ganglioneuro-blastoma', 'none', false], ['cj-05-05', 'ganglio-neuroma', 'full', false], ['cj-14-14', 'myo-epithelioma', 'full', false],
  ['bcc-ng05', 'adeno-squamous carcinoma', 'partial', false], ['bcc-ng05', 'adenosquamous carcinoma', 'partial', false], ['bcc-ng05', 'squamous cell carcinoma', 'full', false],
  ['euroc-1703-09', 'myo-epithelial carcinoma', 'full', false], ['euroc-1703-02', 'myo-epithelial carcinoma', 'partial', false], ['euroc-1703-02', 'epithelial-myo-epithelial carcinoma', 'full', false],
  ['cj-17-14', 'un-differentiated carcinoma', 'full', false], ['cj-19-26', 'solid pseudo-papillary neoplasm with cyst formation', 'none', false], ['cj-19-26', 'pseudo, cyst', 'none', false],
  ['bcc-ng06', 'papillary microcarcinoma', 'full', false], ['bcc-ng06', 'papillary micro-carcinoma', 'full', false], ['bcc-ng06', 'micro-papillary carcinoma', 'partial', false],
  // ... but only where the collection knows the compound: a combining form in front of another word is left alone
  ['bwisc-0309', 'endo adenocarcinoma', 'full', false], ['bwisc-0146', 'endo adenocarcinoma, HSIL', 'none', true], ['bwisc-0095', 'foamy histios', 'full', false],
  ['bwisc-0059', 'Tricho. vaginalis', 'full', false], ['euroc-1675-01', 'micro-follicular neoplasm', 'full', false], ['euroc-1675-01', 'microfollicular neoplasm', 'full', false],
  ['euroc-1853-01', 'endo-cervicitis', 'full', false], ['psatlas-0271', 'pseudo-lymphoma', 'none', false], ['euroc-1695-01', 'cystadeno-lymphoma', 'full', false],
  ['psatlas-0271', 'Warthin tumor (cystadeno-lymphoma)', 'none', false], ['basel-lung-04', 'adeno-carc.', 'full', false], ['jhu-02', 'neuro endo tumour', 'full', false],
  // short forms people type; a real word beside the key word; English names against Latin exclusions
  ['basel-lung-04', 'adenocarc', 'full', false], ['basel-lung-04', 'Adenocarc.', 'full', false], ['jhu-02', 'neuroendo tumour', 'full', false], ['cj-19-46', 'peritoneal carcinosis', 'none', false],
  ['basel-urine-24', 'follicular cystitis', 'partial', false], ['basel-urine-24', 'chronic cystitis', 'full', false], ['wparis-st07', 'glandular cystitis', 'full', false],
  ['usc-2856', 'metastatic squamous cell carcinoma, cystic', 'partial', false], ['usc-2856', 'squamous-lined cyst', 'full', false],
  // a denial that follows what it denies
  ['bwisc-0146', 'HSIL', 'full', false], ['bwisc-0146', 'HSIL unlikely', 'none', false], ['bwisc-0146', 'HSIL not identified', 'none', false], ['bwisc-0146', 'HSIL cannot be excluded', 'none', false],
  ['euroc-1917-02', 'small cell carcinoma ruled out', 'none', false], ['cj-03-13', 'T-cell lymphoma not identified', 'none', false], ['euroc-1751-01', 'Atypical cells, malignancy cannot be excluded', 'none', false],
  // ... within its part of the answer: a remark set off by a dash or a sentence stop leaves the diagnosis standing
  ['bwisc-0146', 'HSIL - invasion not identified', 'full', false], ['bcc-ng14', 'Schwannoma. Malignancy not identified.', 'full', false], ['cj-03-13', 'T-cell lymphoma (CD3+). Primary site not identified', 'full', false],
  ['euroc-1917-02', 'small cell carcinoma - necrosis not seen', 'full', false], ['bwisc-0146', 'HSIL - not identified', 'none', false], ['bwisc-0146', 'No dysplasia. HSIL.', 'full', false],
  ['bwisc-0118', 'ASC-H. Invasion not identified.', 'full', false], ['bwisc-0146', 'CIN 3. Invasion not identified.', 'full', false],
  // a statement of adequacy in front is no diagnosis
  ['bwisc-0146', 'Satisfactory for evaluation. HSIL', 'full', false], ['bwisc-st04', 'Satisfactory for evaluation. High-grade squamous intraepithelial lesion (HSIL)', 'full', false],
  ['bwisc-0146', 'HSIL less likely than LSIL', 'none', false], ['bwisc-0146', 'LSIL less likely than HSIL', 'full', false],
  // "negative" denies as "negative for" and as the first word
  ['bwisc-0238', 'HPV-negative adenocarcinoma', 'full', false], ['cj-03-13', 'ALK-negative T-cell lymphoma', 'full', false], ['euroc-1751-01', 'Negative (for malignancy)', 'none', false],
  ['bwisc-0146', 'Negative or HSIL', 'none', false], ['bwisc-0146', 'Negative HSIL', 'none', false], ['cj-19-26', 'Benign/negative for malignancy - Pseudocyst', 'full', false],
  // several diagnoses: the first counts, and the page says so
  ['bwisc-0146', 'LSIL, HSIL', 'none', true], ['bwisc-0146', 'LSIL/HSIL', 'none', true], ['bwisc-0146', 'LSIL or HSIL', 'none', true], ['bwisc-0146', 'HSIL, LSIL', 'full', false],
  ['bwisc-0146', 'low- and high-grade squamous intraepithelial lesion', 'none', true], ['bwisc-0134', 'low- and high-grade squamous intraepithelial lesion', 'full', false],
  ['bwisc-0146', 'CIN 1-3', 'none', true], ['bwisc-0134', 'CIN 1-3', 'full', false], ['bwisc-0146', 'CIN 2-3', 'full', false], ['bwisc-0146', 'mild to severe dysplasia', 'partial', true],
  ['basel-lung-11', 'small and non-small cell carcinoma', 'partial', true], ['euroc-1917-02', 'small and non-small cell carcinoma', 'full', false],
  ['bwisc-0146', 'CIN 1 thru 3', 'none', true], ['jhu-39', 'low/high grade urothelial carcinoma', 'partial', true], ['bwisc-0146', 'NILM, HSIL', 'none', true],
  ['bcc-ng09', 'V. Suspicious for malignancy and Acinic cell carcinoma', 'partial', true],
  // the wording a source itself uses for the case is marked on the key alone; a rival in front of the reference is not
  ['euroc-1754-05', 'Non-Hodgkin lymphoma \u2014 Leukemic infiltration in CML', 'full', false], ['cj-14-28', 'Adenocarcinoma, large cell neuroendocrine carcinoma', 'none', true],
  // ... but one mixed finding, or a finding in front of the diagnosis, is not two answers
  ['bwisc-0092', 'mucus and Endometrial cells in a woman 45 years of age or older (NILM)', 'full', false],
  ['euroc-1688-04', 'acute and chronic sialadenitis', 'full', false], ['euroc-1710-18', 'suppurative and granulomatous inflammation', 'full', false], ['iarcbr-case-AGK', 'necrosis and suspicious for malignancy', 'full', false],
  // a category in front: the record's own is skipped, another one is a different answer
  ['pscotm-2002-02', 'V. Suspicious for malignancy: Papillary thyroid carcinoma', 'full', false], ['pscotm-2002-02', 'VI. Malignant: Papillary thyroid carcinoma', 'full', false],
  ['pscotm-2002-02', 'II. Benign: Papillary thyroid carcinoma', 'none', true], ['bcc-ng14', 'IVA. Benign neoplasm: Schwannoma', 'full', false], ['bcc-ng14', 'VI. Malignant: Schwannoma', 'none', true],
  ['bcc-ng14', 'benign schwannoma', 'full', false], ['euroc-1861-01', 'Squamous cell carcinoma: Well differentiated invasive squamous carcinoma', 'full', false],
  ['cj-03-13', 'Suspicious for malignancy (SFM): T-cell lymphoma', 'none', true], ['cj-03-13', 'Malignant (MAL): T-cell lymphoma', 'full', false],
  ['pscotm-2002-02', 'II. Benign - Papillary thyroid carcinoma', 'none', true], ['euroc-1675-01', 'II. Benign / VI. Malignant / IV. Follicular neoplasm', 'none', true],
  ['bcc-ng13', 'Benign: epithelioid mesothelioma', 'none', true], ['wparis-00464', 'Negative for malignancy: high-grade urothelial carcinoma', 'none', true],
  // a record without a category question has no reporting system: a category word in front is not held against it
  ['pscotm-2009-10', 'Benign: Adenomyoepithelioma', 'full', false],
  // a record that asks for its category: another category's wording, or the whole list of options, earns nothing
  ['euroc-1751-01', 'Malignant', 'full', false], ['euroc-1751-01', 'Suspicious for malignancy', 'none', false], ['euroc-1751-01', 'Benign, malignant', 'none', true],
  // ... and neither does the diagnosis under a hedge; a hedge about something else does no harm
  ['euroc-1751-01', 'suspicious for adenocarcinoma', 'none', true], ['euroc-1751-01', 'Suspected malignancy', 'none', true], ['euroc-1751-01', 'Suspicious: adenocarcinoma', 'none', true],
  ['iarcbr-case-AEQ', 'Favor suspicious for malignancy', 'full', false], ['euroc-1751-01', 'Metastatic adenocarcinoma, suspicious for lung primary', 'full', false],
  ['iarc-cyt19004', 'Adenocarcinoma, suspicious for endometrial primary', 'full', false],
  ['euroc-1751-01', 'Nondiagnostic (ND), Negative for malignancy (NFM), Atypia of undetermined significance (AUS), Suspicious for malignancy (SFM), Malignant (MAL)', 'none', true],
  ['euroc-1718-05', 'Insufficient/inadequate, Benign, Atypical, Suspicious of malignancy, Malignant', 'none', true],
  // an anal Pap is marked against the cervical diagnoses too
  ['bwisc-0301', 'AGC, HSIL', 'none', true], ['bwisc-0301', 'HSIL', 'full', false], ['bwisc-0301', 'Trichomonas, HSIL', 'none', true], ['bwisc-0306', 'Trichomonas, squamous cell carcinoma', 'none', true],
  // letters as an input method writes them; words of the collection are not misspellings of each other
  ['bwisc-0146', '\uff28\uff33\uff29\uff2c', 'full', false], ['bwisc-0146', '\uff2c\uff33\uff29\uff2c\uff0c HSIL', 'none', true], ['bwisc-0238', 'adenoma', 'none', false], ['bwisc-0146', 'LGSIL', 'none', false],
  ['bwisc-0146', 'L\u200bSIL, HSIL', 'none', true], ['bwisc-0238', 'endocervical adeno\u00adcarcinoma', 'full', false],
];
// cases.js without usable marking tables: the page still marks, keeps the spelling guard, and never throws
const TABLES = [
  ['no tables (an older build)', 'delete window.QUIZ_MARK;'], ['a number', 'window.QUIZ_MARK = 42;'], ['a string that does not unseal', 'window.QUIZ_MARK = "not sealed at all";'], ['null', 'window.QUIZ_MARK = null;'],
  ['rows that are no keys', 'window.QUIZ_MARK = { vocab: ["adenoma"], rows: { Gynecologic: [{ f: ["lsil"] }, { f: [null] }, { f: [[1, 2]] }, 7, null, { d: "x" }] }, sys: { "Bethesda (cervical)": "Gynecologic" }, labels: { "Bethesda (cervical)": [{ f: [null] }, 3] } };'],
  ['tables of the wrong shape', 'window.QUIZ_MARK = { vocab: "adenoma", rows: [1, 2], sys: 5, labels: "x" };'],
];
// one damaged row among good ones, and a site named like a method of every object: the good rows must still be used
const HALF = 'window.QUIZ_MARK = { vocab: ["adenoma"], rows: { Gynecologic: [{ f: [["lsil"]], d: "LSIL", cat: "LSIL", x: true }, { f: [null] }, { f: "x" }] }, sys: { "Bethesda (cervical)": ["toString", "constructor", "Gynecologic"] }, labels: {} };';

(async () => {
  const browser = await chromium.launch();
  console.log('1. the marking rules on the page');
  for (const [id, a, want, note] of RULES) {
    if (!HAVE.has(id)) { ok(false, `case ${id} is not in this build`); continue; }
    const r = await mark(browser, id, a);
    ok(r.g === want, `${id} "${a.slice(0, 70)}": ${r.g}, expected ${want}`);
    ok(r.note === note, `${id} "${a.slice(0, 70)}": the note that only the first diagnosis was marked is ${r.note ? 'shown' : 'not shown'}`);
    ok(!r.errs.length, `${id} "${a.slice(0, 40)}": page errors ${r.errs.join(' | ')}`);
  }
  console.log('2. cases.js without usable marking tables');
  for (const [what, tail] of TABLES) {
    let r = await mark(browser, 'bwisc-0238', 'adenoma', tail);
    ok(r.g === 'none' && !r.errs.length, `${what}: "adenoma" on an adenocarcinoma is ${r.g} ${r.errs.join(' | ')}`);
    r = await mark(browser, 'bwisc-0238', 'endocervical adenocarcinoma', tail);
    ok(r.g === 'full' && !r.errs.length, `${what}: the right diagnosis is ${r.g} ${r.errs.join(' | ')}`);
    r = await mark(browser, 'bwisc-0146', 'LSIL, HSIL', tail);
    ok(r.g !== 'nothing shown' && !r.errs.length, `${what}: "LSIL, HSIL" is marked (${r.g}) without a page error ${r.errs.join(' | ')}`);
  }
  let r = await mark(browser, 'bwisc-0146', 'LSIL, HSIL', HALF);
  ok(r.g === 'none' && r.note && !r.errs.length, `one damaged row among good ones: "LSIL, HSIL" on an HSIL case is ${r.g} (the good rows are used) ${r.errs.join(' | ')}`);
  r = await mark(browser, 'bwisc-0146', 'HSIL', HALF);
  ok(r.g === 'full' && !r.errs.length, `one damaged row among good ones: "HSIL" is ${r.g} ${r.errs.join(' | ')}`);
  await browser.close();
  console.log(`${checks} checks, ${fails} failed`);
  process.exit(fails ? 1 : 0);
})();
