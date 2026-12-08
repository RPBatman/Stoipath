export const meta = {
  name: 'cyto-quiz-fix-review',
  description: 'Adversarial review of the review-fix commit of cytology-quiz (marking, page, build), every finding re-checked by a second agent',
  phases: [
    { title: 'Attack', detail: 'three reviewers, one per area, try to break the fixes' },
    { title: 'Refute', detail: 'a second agent tries to refute each finding by reproducing it' },
  ],
}

const ROOT = '/home/user/Stoipath/cytology-quiz'
const COMMON = `
Project: ${ROOT}. A static, offline cytopathology self-assessment quiz for pathology residents: quiz.html + cases.js + img/, built by tools/build_quiz_data.py from scraped records (data/) and audit rulings (audit/). README.md explains use, points, the weekly challenge, the marking rules and the tests.

The commit under review is HEAD (git show --stat HEAD; git diff HEAD~1 HEAD -- <file>). It fixes 36 findings of an earlier code review. Your job is to find what is still wrong or newly wrong: faults with a concrete input and a wrong outcome that a resident, the person who keeps the leaderboard, or whoever rebuilds the collection would meet. Style, naming and "could be cleaner" are not findings.

Ground rules:
- READ ONLY. Do not edit, create or delete any file under ${ROOT}. No git command that changes anything. Do not run tools/build_quiz_data.py as a script (it rewrites cases.js, which is in use; --selftest is fine), tools/audit_apply.py, tools/audit_report.py, tools/audit_dxkeys.py --collect or --prepare, tools/make_demo.py without an OUT_DIR of your own, or tools/package_bundle.py without an OUT_DIR of your own.
- Scratch work goes into a new folder of your own under /tmp/cytoquiz-scratch/ .
- The page is served at http://127.0.0.1:8765/quiz.html (the built collection: 3,066 cases). A small phone demo build is at http://127.0.0.1:8766/index.html. Drive them with Playwright from Node (require('playwright'), chromium.launch() with no options). tests/lib.js shows how to read cases.js and unseal a case's answer half from Node; tests/flow.js and tests/integrity.js show how the tests drive the page (the page's internals are block-scoped: observe the DOM and localStorage, do not call inner functions). To try a changed copy of the page, copy it to your scratch folder and serve it with page.route().
- Python: python3 -I, run from ${ROOT}. In memory: import sys; sys.path.insert(0, 'tools'); import build_quiz_data as B, dxmatch as M; cases = B.build(audit=True)[0]; M.set_vocab(B.MARK['vocab']); ctx = B.marking_ctx(c); M.grade(answer, c['dx_keys'], ctx).
- Report only what you reproduced. For each finding give the exact input (case id, typed text, clicks, command) and the exact outcome you saw, and what should have happened.
`

const FINDINGS = {
  type: 'object',
  properties: {
    findings: { type: 'array', items: { type: 'object', properties: {
      title: { type: 'string' },
      severity: { type: 'string', enum: ['high', 'medium', 'low'] },
      where: { type: 'string', description: 'file and function or line' },
      scenario: { type: 'string', description: 'exact input and exact outcome observed' },
      expected: { type: 'string' },
      fix: { type: 'string', description: 'smallest change that would fix it' },
    }, required: ['title', 'severity', 'where', 'scenario', 'expected', 'fix'] } },
    checked_ok: { type: 'array', items: { type: 'string' }, description: 'what you attacked and found sound, with the numbers' },
  },
  required: ['findings', 'checked_ok'],
}

const VERDICTS = {
  type: 'object',
  properties: {
    verdicts: { type: 'array', items: { type: 'object', properties: {
      title: { type: 'string' },
      real: { type: 'boolean', description: 'true only if you reproduced it yourself' },
      severity: { type: 'string', enum: ['high', 'medium', 'low'] },
      evidence: { type: 'string', description: 'what you ran and saw' },
      fix_ok: { type: 'string', description: 'is the proposed fix right and complete; what else it would break' },
    }, required: ['title', 'real', 'severity', 'evidence', 'fix_ok'] } },
  },
  required: ['verdicts'],
}

const AREAS = [
  {
    key: 'marking',
    prompt: `Area: the marking of typed diagnoses. Files: tools/dxmatch.py (reference implementation, with a docstring of the rules), the block between "dxmatch:start" and "dxmatch:end" in quiz.html (the same in JavaScript), markCtx() and commitTyped() in quiz.html, marking_tables()/marking_ctx()/write_js() in tools/build_quiz_data.py, parity() and collect() in tools/audit_dxkeys.py.

Attack it from both sides, on the real collection (all sites, not only cervical):
1. Credit that should not be given. The earlier review's examples must now fail on the page in Chromium: "LGSIL" on an HSIL case (bwisc-0301), "adenoma" on a carcinoma case, "satisfactory" on an unsatisfactory case, "SCLC" on a non-small-cell case (basel-lung-11), "B-cell lymphoma" on a T-cell case (cj-03-13), "nephroblastoma" on euroc-2412-01, hedges "LSIL/HSIL", "LSIL, HSIL", "HSIL and LSIL", "LSIL (HSIL)", "LSIL HSIL" on bwisc-0146 (HSIL) and bwisc-0134 (LSIL), "negative for malignancy and dysplasia" on basel-urine-11, "no lymphoma and carcinoma" on euroc-1917-02. Then invent new ways to get full credit without knowing the diagnosis: lists of diagnoses with other separators (new lines, dashes, "+", "&", "plus", "with", "then", "possibly", "DDx", "differential includes", numbered lists "1. x 2. y"), the risk-tier rule as a loophole ("benign malignant X", "suspicious for A favor B"), brackets, quotes, a rival written with a typo, a rival of ANOTHER site in front, very long answers, pasting the whole option list of step 2. For each trick that earns full credit on a sample of at least 200 cases across sites, report how often.
2. Credit that should be given and is not. Take 300 cases across all sites and sources and grade natural, correct ways of writing the reference diagnosis: the reference itself, with its category in front ("Malignant: ...", "Positive for malignancy, ...", "Category IVA, ..."), with a harmless addition ("..., see comment", "... with necrosis", "... (favor)", "consistent with ..."), with British/American spelling changed, with one typo in a long word, abbreviations that the key lists, and word order changed. Report the rate at which each form loses full credit and the ten worst concrete examples. Check the note shown after the reference when only the first diagnosis was marked: is it shown when and only when that rule lowered the mark.
3. Agreement of the two implementations beyond what --parity samples: fuzz at least 20,000 (key, ctx, answer) triples with answers built from tokens of the collection plus punctuation, unicode (accents, full-width letters, ligatures, non-breaking spaces, Turkish dotless i, German sharp s, Greek final sigma), digits and empty strings; compare tools/dxmatch.py with the JS block extracted from quiz.html and run in Node (see parity() for how). Report any disagreement with the minimal input.
4. The data path: a build with --plain style data (window.QUIZ_MARK as an object), a cases.js without QUIZ_MARK (old build), with a malformed QUIZ_MARK (a number, a string that does not unseal, rows that are not arrays, a row without f): the page must still mark (without the first-diagnosis rule) and never throw. Time of one marking on the largest site (Gynecologic, 347 rows) for a 12-word answer in Chromium with 4x CPU throttling: report milliseconds.`,
  },
  {
    key: 'page',
    prompt: `Area: quiz.html as changed by HEAD (git diff HEAD~1 HEAD -- quiz.html), apart from the dxmatch block. What changed, by intent:
- weekly challenge integrity: a case finished or typed in another tab is not offered or marked again (chTaken, storage listener, record()); the week's set is pinned once begun (chSet/chBuilt, s.ids); result line with "set XXXX" and "| not saved"; earlier weeks' results; leaderboard parsing (board(), RE_LINE): one line per name, ties share a rank, only intact lines of this build's set are ranked, several results on one line;
- scoring: "Skip the rest" keeps typed points; follow-up questions are null (not counted) until committed; attempts of several tabs merged (saveRec); pending challenge cases cannot be opened from the results page;
- staging: source questions are shown before the reference only up to the diagnosis question; without one they wait until the category is answered when the case has a category question (S.before);
- confusion matrix counts an accepted alternative category on the diagonal; CSV does not prefix plain numbers;
- phone layout (minmax(0,1fr)); Enter after a click on a thumbnail or zoom button; a picture that fails to load shows a message with "Try again" (#vErr); outside links get a "copy link" button when the page is inside a frame (FRAMED, outLink); selected and marked options carry aria-pressed and words ("✓ correct", "✗ your answer"); link-only rows show title_after only inside "show".

Try to break each of these in Chromium, and look for regressions in what was not meant to change. Ideas, not a complete list: three tabs; a tab left on step 2 or on the follow-up stage while another finishes the challenge; the storage listener firing in the middle of a step; the same case in practice in one tab and in the challenge in another; reload at each step of each kind of case (typed only, category only, category+diagnosis question, follow-ups); week rollover with an open case; a pinned set whose ids are no longer all eligible; result lines with odd names (pipes, 40+ characters, unicode, leading "=", HTML), lower-case check codes, Windows line ends, lines quoted in an e-mail reply ("> "), two weeks mixed; marks added twice to option buttons (commit, then follow-up commit, then next case: do "✓ correct" labels pile up or survive into the next case?); aria-pressed left on buttons of the next case; keyboard: number keys, Enter, arrow keys with focus in each place; the picture-error overlay: does it block the zoom buttons, does it clear on the next case and on a successful retry, does a single-picture case recover; the copy-link button inside a sandboxed iframe (sandbox="allow-scripts" with and without allow-same-origin): works or degrades to a selectable address, and never appears outside a frame; the phone demo at 390 px wide: no sideways scroll at any stage for cases with 1, 4 and 6+ pictures; print view; a build without the audit (python3 -I tests/build_noaudit.py SCRATCH/na && node tests/noaudit.js SCRATCH/na shows how) still plays every kind of case; XSS: any place where text from cases.js, a pasted result line or the typed answer reaches innerHTML unescaped (title_after, link titles, names on the board, captions, options). Also read the diff for plain logic slips (wrong variable, stale closure, a state field not reset in renderCase).`,
  },
  {
    key: 'build',
    prompt: `Area: the build and its tools as changed by HEAD: tools/build_quiz_data.py (strip_markers, match_options_how, title_reveals/link_row/TITLE_HINTS, fix_choices incl. the dx_q rule and duplicate removal, category_repeats, marking_tables, marking_ctx, scraped(), write_js with QUIZ_MARK), audit/overlay.json (42 records gained an explicit "dx_q": -1), tools/audit_apply.py / audit_factcheck.py / audit_report.py / audit_stage2.py (now read B.scraped()), tools/audit_check_result.py (sets the vocabulary), tools/_outdir.py, tools/make_demo.py, tools/package_bundle.py, tests/build_noaudit.py, tests/tools_safety.py.

Check, with the old code as reference (git show HEAD~1:cytology-quiz/tools/build_quiz_data.py into your scratch folder; set its HERE, DATA, AUDIT to the project and stub ensure_crop so it cannot write; it also needs audit/overlay.json as of HEAD~1: git show HEAD~1:cytology-quiz/audit/overlay.json):
1. Old build vs new build in memory, record by record: every difference in the public fields and in the hidden answer half (use B.finalize with a stub put() and a scratch root, plain=True) must be explained by an intended change: question removed as a repeat of the category question, dx_q from -1 to 0 for a flat-list diagnosis question, option letters stripped, a duplicate question removed, two Paris keys (wparis-st08, wparis-st18), key_dx added, link rows (link_title / title_after). List anything else. For each record that lost a question or changed dx_q, decide from the question text, options and reference whether the change is RIGHT for a resident (read at least 40 of them, all sources): a diagnosis question that is not one, a removed question that was not a repeat of the category question, a record that now has nothing left to answer, a category-repeat question kept though the page asks the category, a follow-up question that is now asked before the reference although it names the diagnosis (the page shows questions with index <= dx_q before the reference).
2. Records with questions whose dx_q is -1 and that have a category question: the page now asks all their questions after the reference. Are any of them really the diagnosis question (so that the reference gives the answer away and the point is free)? Records with dx_q >= 1: do the questions before the diagnosis question give the diagnosis or category away?
3. Link-only rows: every row with an answer whose shown title still gives the answer away or strongly hints at it; every hidden title that said nothing. Count both.
4. The audit tools: with B.scraped(), does tools/audit_apply.py's logic still index the right question for every overlay "choices" entry and add_choices (positions count scraped questions)? Do NOT run it; trace it against the data: for every record with an overlay "choices" entry compare len(scraped choices) with the indexes used, and check that strip_markers and the stricter match_options did not change which scraped question an index refers to or make a stored "answer" letter point at another option. Does B.scraped() equal what B.build(audit=False) returned at HEAD~1 for the fields the audit tools read (choices, answer_category, answer_category_raw, reporting_system, images, question, clinical_history)? Diff them.
5. tools/_outdir.py, make_demo.py, package_bundle.py: attack the folder guard in stub projects in your scratch folder only (copy tools/ into a stub project with a tiny data folder, as tests/tools_safety.py does; never point a destructive scenario at ${ROOT}): symlinks, "..", trailing slashes, a marker of another tool, a hand-made folder that looks like an output, an output folder that is a mount point or the scratch root, OUT_DIR inside img/ of an earlier output, running two tools into the same folder, interruption between clear() and the first write (what is left, and can the tool run again?), read-only folders, the zip beside a folder whose name ends in ".zip" or contains spaces or unicode. Run tests/tools_safety.py and say whether its checks would catch a guard that was removed.
6. python3 -I tools/build_quiz_data.py --selftest and python3 -I tools/dxmatch.py pass; python3 -I tools/audit_dxkeys.py --parity passes (takes about 40 s).`,
  },
]

const out = await pipeline(
  AREAS,
  area => agent(`${COMMON}\n${area.prompt}`, { label: `attack:${area.key}`, phase: 'Attack', model: 'opus', schema: FINDINGS }),
  (rev, area) => {
    const fs = (rev && rev.findings) || []
    if (!fs.length) return { key: area.key, findings: [], verdicts: [], checked_ok: (rev && rev.checked_ok) || [] }
    return agent(`${COMMON}\nA reviewer attacked this area and reported the findings below. Assume each is WRONG until you have reproduced it yourself with the exact input; a finding you cannot reproduce is not real. For a real one, judge the severity for the people who use the quiz and say whether the proposed fix is right and complete.\n\nFindings:\n${JSON.stringify(fs, null, 1)}`,
      { label: `refute:${area.key}`, phase: 'Refute', model: 'opus', schema: VERDICTS })
      .then(v => ({ key: area.key, findings: fs, verdicts: (v && v.verdicts) || [], checked_ok: rev.checked_ok || [] }))
  },
)
return out.filter(Boolean)
