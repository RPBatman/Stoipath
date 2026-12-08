export const meta = {
  name: 'cyto-quiz-fix-round2',
  description: 'Fix the verified page and build findings of cytology-quiz, each fix checked by a second agent and repaired if needed',
  phases: [
    { title: 'Fix', detail: 'one agent per area (page, build) makes the changes and adds tests' },
    { title: 'Check', detail: 'a second agent tries to break each fix, read-only' },
    { title: 'Repair', detail: 'the open points of the check are fixed' },
  ],
}

const ROOT = '/home/user/Stoipath/cytology-quiz'
const SCR = '/tmp/cytoquiz-scratch'
const COMMON = `
Project: ${ROOT}. A static, offline cytopathology self-assessment quiz for pathology residents: quiz.html + cases.js + img/, built by tools/build_quiz_data.py from scraped records (data/) and audit rulings (audit/). README.md explains use, points, the weekly challenge, the marking rules, the build and the tests.

A review of the last commit found faults, and a second agent reproduced every one. Yours are in the JSON file named below: "findings" (title, where, scenario, expected, fix) and "second_agent_verdicts" (evidence, and fix_ok = what is right or incomplete about the proposed fix; take fix_ok seriously, it often corrects the proposal).

Rules for everyone working on this now (other agents work in the same checkout at the same time):
- Change only the files and functions listed for your area. In particular leave alone: tools/dxmatch.py; in quiz.html the block between "dxmatch:start" and "dxmatch:end", markCtx() and commitTyped(); in tools/build_quiz_data.py marking_tables(), marking_ctx() and write_js(). They are being changed separately.
- Do NOT run tools/build_quiz_data.py as a script: it rewrites ${ROOT}/cases.js, which the tests of the other agents are using (--selftest is fine). To see a changed build on the page, make a scratch site: in Python (python3 -I, cwd ${ROOT}, sys.path.insert(0,'tools'); import build_quiz_data as B) do cases, links, dropped, held = B.build(audit=True); links = B.public_links(cases, links); pub, n = B.finalize(cases, put=lambda *a, **k: None, root=SITE) if finalize accepts that (read finalize() and tests/build_noaudit.py first; picture files have the same opaque names as in ${ROOT}/img, so SITE/img can be a symlink to ${ROOT}/img); B.write_js(SITE + '/cases.js', pub, links, cases, n); copy quiz.html into SITE; serve SITE on a port of your own (python3 -m http.server PORT --bind 127.0.0.1 from SITE; ports 8765, 8766, 8768 are taken).
- No git command that changes anything (no add, commit, stash, checkout, reset). git diff, git show and git log are fine.
- Scratch files go under your scratch folder only. Never delete anything outside it.
- The page at http://127.0.0.1:8765/quiz.html serves ${ROOT} (3,066 cases). Playwright: require('playwright') from Node, chromium.launch() with no options. tests/lib.js reads cases.js; tests/flow.js and tests/integrity.js show how the page is driven.
- Keep the style of the code you find: short, comments say why, no new dependencies. Plain wording in every text a resident or the organiser reads.
- Every fix needs a test that fails without it and passes with it, placed in the existing test files named for your area. Prove "fails without it" once (e.g. on a copy of the old code in your scratch folder, or with git show HEAD:path into scratch) and say how in your report.
- Finish by running the tests named for your area and report the exact numbers.

Your final message is the report, raw text: for each finding: fixed / partly / not fixed, what you changed (file, function), the test that covers it and how you proved it fails without the fix; then the test results; then anything you saw that is wrong but outside your area (do not fix it, describe it with a concrete input).
`

const AREAS = [
  {
    key: 'page',
    file: `${SCR}/ver/page.json`,
    scratch: `${SCR}/fix2/page`,
    prompt: `Your area: quiz.html outside the marking code, tests/integrity.js, tests/flow.js, and the "Weekly challenge and leaderboard" section of README.md if the behaviour a reader is told about changes.

Three findings (file below). Notes:
1. Set not pinned when the browser already holds challenge state (startChallenge: s is detached by the second chGet). Fix as the verdict says, and make tests/integrity.js start its pinning check from a storage that already holds an earlier week, so the test would have caught it. Then look at every other place that holds an object from chGet() across a call that may reload CH, and at the storage listener, for the same mistake.
2. A background tab that is moved on by chTaken() stamps the next case's clock. The verdict prefers: the tab does not render the next case by itself; it shows a short notice in place of the case ("This case was answered in another tab." with a Continue button), and the next case (and its clock) starts when the resident clicks. Make sure this cannot be used to stop the clock of a case the tab itself has open (the case in front is done elsewhere, so it has no clock any more), that Enter/→ work on the notice, that the notice also behaves when the challenge was FINISHED in the other tab (go to the result), in the phone layout (390 px), and that practice mode is not affected. The reviewer's script is ${SCR}/rv/clock.js.
3. Leaderboard "not recognised" count when a name contains "weekly challenge": count as the verdict recommends (occurrences of the phrase outside matched spans, so that a garbled second result on a line is still reported).

Tests to run at the end, from ${ROOT}: node tests/flow.js ; node tests/integrity.js ; node tests/soak.js 200 7 ; node tests/phone.js (uses the demo on port 8766, which has an older copy of quiz.html: if it fails only for that reason say so). All must pass with 0 failures apart from that.`,
  },
  {
    key: 'build',
    file: `${SCR}/ver/build.json`,
    scratch: `${SCR}/fix2/build`,
    prompt: `Your area: tools/build_quiz_data.py (category_option, CAT_WORDS, category_repeats, fix_choices, TITLE_HINTS, link_row, scraped, selftest: not the marking functions), tools/audit_apply.py, tools/audit_stage2.py, tools/_outdir.py, audit/overlay.json, audit/manual.json, tests/tools_safety.py. Do not edit README.md: say in your report which sentences of it need to change.

Seven findings (file below). Notes:
1. Category-repeat question kept (pscotm-2025-06: add the missing category words; pscotm-2026-10, WHO lung: either a safe general rule for systems without canonical options or a ruling in the audit data). Whatever you choose, diff EVERY record's choices and dx_q before and after in memory and read each changed record: only repeats of the category question may go.
2. Six Basel urine records got "dx_q": -1 from audit_apply although the review never ruled on the question, so siblings score differently. audit/overlay.json is generated by tools/audit_apply.py from the review results in .cache/audit/results/ (git-ignored, present on this machine) plus audit/manual.json; a hand edit of overlay.json alone would be undone by the next run. Find the rule in audit_apply.case_decisions() that turns a default -1 into a ruling, fix it so that only a review that actually addressed the question rules on it, run tools/audit_apply.py (it rewrites audit/overlay.json and audit/REPORT.md inputs; read its main() first to see what it writes), and show with git diff that overlay.json changed only where intended. Then check the other 36 records that got an explicit -1 in the last commit (git diff HEAD~1 HEAD -- audit/overlay.json): for each, is -1 a real ruling, and does the page now treat it like its siblings of the same source and question type? List any others that are wrong.
3. _outdir.clear(): an interrupted clear must leave a folder the same tool accepts again (marker removed last, or rewritten first).
4. audit_stage2 shows reviewers 220 categories the page never asks: report the tidied category as the current one in the work lists (do not change what scraped() returns; audit_apply and audit_report diff against it).
5. Link-only titles that point at the answer: add the three ids to TITLE_HINTS, then read ALL shown titles of link rows that have an answer (213) against their answers once more and add every one that a resident could use as a hint (puns, "showing a common malignancy", organ-specific give-aways). List what you added and why.
6. bwisc-st09 lost a question finer than the category question. Keep a question when the keyed option is one of several options that map to the same category, unless that also brings back plain repeats; the verdict saw bcc-g04 change too: read both and every other record the rule changes, and decide for each.
7. tests/tools_safety.py does not notice when four folder guards are removed. Add one refusal case per guard, and prove each against its own mutant (a copy of tools/_outdir.py in your scratch folder with exactly that guard removed must make exactly that case fail).

Tests to run at the end, from ${ROOT}: python3 -I tools/build_quiz_data.py --selftest ; python3 -I tests/tools_safety.py ; python3 -I tests/build_noaudit.py ${SCR}/fix2/build/na && node tests/noaudit.js ${SCR}/fix2/build/na ; and on your scratch site built from the changed code: the page plays pscotm-2025-06, pscotm-2026-10, basel-urine-49, basel-urine-47 and bwisc-st09 as intended (drive it with Playwright and report what was asked at each step and the points). Also report the build's summary numbers in memory (cases, records with source questions, records with dx_q >= 0) before and after.`,
  },
]

const CHECK = {
  type: 'object',
  properties: {
    open: { type: 'array', items: { type: 'object', properties: {
      title: { type: 'string' },
      severity: { type: 'string', enum: ['high', 'medium', 'low'] },
      scenario: { type: 'string', description: 'exact input and what you saw' },
      expected: { type: 'string' },
      fix: { type: 'string' },
    }, required: ['title', 'severity', 'scenario', 'expected', 'fix'] } },
    confirmed: { type: 'array', items: { type: 'string' }, description: 'fixes you tried to break and found sound, with what you ran' },
    tests: { type: 'string', description: 'the test commands you ran and their numbers' },
  },
  required: ['open', 'confirmed', 'tests'],
}

const out = await pipeline(
  AREAS,
  area => agent(`${COMMON}\nFindings file: ${area.file}\nYour scratch folder: ${area.scratch}\n\n${area.prompt}`, { label: `fix:${area.key}`, phase: 'Fix', model: 'opus' }),
  (report, area) => agent(`${COMMON}\nYou are the CHECKER for the area "${area.key}": another agent has just changed the code to fix the findings in ${area.file}. You are READ-ONLY for the project: change nothing under ${ROOT} (scratch copies under ${area.scratch}/check are fine; for a changed build use a scratch site as described above, on a port of your own). The uncommitted changes are visible with: git -C ${ROOT} diff HEAD -- . (other areas are changing too: look only at the files of this area).

Area and intent:
${area.prompt}

The fixer's report:
${report}

Do three things. (1) For each finding, reproduce the original scenario from the findings file and confirm it is gone; then attack the fix: inputs next to the fixed one, the states the fix did not think of, and regressions in what the changed lines also serve. (2) Check that each new test really fails without its fix (apply the reverse change to a scratch copy and run the test there). (3) Run the tests of the area yourself. Report as "open" only what you reproduced, with the exact input; a fix that is sound goes under "confirmed" with what you ran.`,
    { label: `check:${area.key}`, phase: 'Check', model: 'opus', schema: CHECK })
    .then(c => ({ report, check: c })),
  (prev, area) => {
    const open = (prev.check && prev.check.open) || []
    if (!open.length) return { key: area.key, report: prev.report, check: prev.check, repair: null }
    return agent(`${COMMON}\nFindings file (the original ones): ${area.file}\nYour scratch folder: ${area.scratch}/repair\n\nArea and intent:\n${area.prompt}\n\nAn agent fixed the findings and a checker then found the open points below. First reproduce each open point; one you cannot reproduce is not real, say so. Fix the real ones within the same area and rules, add or correct the tests, and run the area's tests again.\n\nOpen points:\n${JSON.stringify(open, null, 1)}\n\nThe first fixer's report, for context:\n${prev.report}`,
      { label: `repair:${area.key}`, phase: 'Repair', model: 'opus' })
      .then(r => ({ key: area.key, report: prev.report, check: prev.check, repair: r }))
  },
)
return out.filter(Boolean)
