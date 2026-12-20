export const meta = {
  name: 'cyto-quiz-tool-fixes',
  description: 'Fix the confirmed review findings in the build and packaging tools of cytology-quiz, each fix re-checked by an adversarial verifier',
  phases: [
    { title: 'Fix', detail: 'one agent per group of files' },
    { title: 'Verify', detail: 'reproduce the reported failures against the fixed code, look for regressions' },
  ],
}

const ROOT = '/home/user/Stoipath/cytology-quiz'
const SCRATCH = '/tmp/cytoquiz-scratch/'      // a folder outside the project for anything an agent builds or deletes in a test
const COMMON = `
Project: ${ROOT} (a static cytopathology self-assessment quiz: quiz.html + cases.js + img/, built by Python tools in tools/ from scraped records in data/, with audit rulings in audit/). Read README.md for the layout if you need it.

Rules for this job:
- Work only on the files named in your task. Other people are editing other files of this project at the same moment: quiz.html, tools/dxmatch.py, tools/audit_dxkeys.py and tools/audit_check_result.py are not yours; do not touch them.
- Edit with exact, targeted replacements. Never rewrite a whole file from memory, never run a formatter over a file.
- Never run a git command that changes anything (no add, commit, stash, checkout, reset, restore, push). Reading with git diff / git status / git log is fine. Someone else commits.
- Run Python as \`python3 -I\` from ${ROOT}.
- NEVER run \`tools/build_quiz_data.py\` as a script without --selftest: it rewrites ${ROOT}/cases.js and ${ROOT}/img/, which are in use. To look at built records use the module in memory:  \`import sys; sys.path.insert(0, 'tools'); import build_quiz_data as B; cases, links, dropped, held = B.build(audit=True)\`  (takes well under a minute; \`cases\` are the records after the audit, \`links\` the link-only rows; \`B.public_links(cases, links)\` are the rows that reach the page). \`python3 -I tools/build_quiz_data.py --selftest\` is safe and must stay green.
- Never write into or delete from ${ROOT}/demo, ${ROOT}/bundle, ${ROOT}/img, ${ROOT}/data or ${ROOT}/cases.js. Anything you build or delete for a test goes into a new folder of your own below ${SCRATCH} (make one with a name of your own).
- Code comments and messages: plain English, short, say what and why. No names of AI models or tools in any file.
- Do not create report or planning documents. Your final answer is the structured result.
`

const RESULT = {
  type: 'object',
  properties: {
    summary: { type: 'string', description: 'what you changed and why, by finding' },
    files_changed: { type: 'array', items: { type: 'string' } },
    checks_run: { type: 'array', items: { type: 'string' }, description: 'each check with its real outcome (command and the numbers it gave)' },
    data_effects: { type: 'string', description: 'which records or outputs change because of the fix, with counts and example ids' },
    open_issues: { type: 'array', items: { type: 'string' }, description: 'anything not fixed, uncertain, or that the page (quiz.html) has to do on its side' },
  },
  required: ['summary', 'files_changed', 'checks_run', 'open_issues'],
}

const VERDICT = {
  type: 'object',
  properties: {
    verdicts: { type: 'array', items: { type: 'object', properties: {
      finding: { type: 'string' },
      fixed: { type: 'boolean', description: 'true only if you reproduced the original failure scenario against the new code and it no longer fails' },
      evidence: { type: 'string', description: 'what you ran and what came out' },
      regressions: { type: 'array', items: { type: 'string' }, description: 'new faults the fix introduced, each with a concrete input and outcome' },
    }, required: ['finding', 'fixed', 'evidence', 'regressions'] } },
    repairs: { type: 'array', items: { type: 'string' }, description: 'changes you made yourself to repair a proven fault, with file and reason' },
    still_open: { type: 'array', items: { type: 'string' } },
  },
  required: ['verdicts', 'repairs', 'still_open'],
}

const JOBS = [
  {
    key: 'packaging',
    model: 'sonnet',
    files: 'tools/make_demo.py, tools/package_bundle.py, tests/build_noaudit.py, and a new test tests/tools_safety.py',
    task: `
A code review confirmed these faults (each was reproduced by a second reviewer). Fix them.

H0. tools/make_demo.py line ~52 deletes the whole output folder with shutil.rmtree(out) before writing, whatever that folder is. \`make_demo.py site\` where site/ held .git/, docs/ and img/logo.png wiped all of it; \`make_demo.py .\` run from the project folder emptied the project (in the real project that would include data/ with about 3 GB of scraped pictures that are not in git). tests/build_noaudit.py has the same unconditional rmtree of its OUT_DIR.
   Wanted: never remove a folder the tool did not make. Resolve OUT_DIR to an absolute real path; refuse the project folder (B.HERE), any ancestor of it, and any folder inside it other than a plain output folder (it must never be data/, img/, tools/, audit/, tests/); clear only what the tool owns, and only when the folder is recognisably an earlier output of the same tool (for example it carries a small marker file the tool writes, or it is empty or absent). If the folder holds anything else, stop with a clear one-line message and exit code 2, having changed nothing. All checks must run BEFORE the slow build (B.build) so a wrong argument fails at once.

H5. tools/package_bundle.py --zip archives everything found under OUT_DIR, not what this run wrote, and only OUT_DIR/img is cleared beforehand. Leftovers of earlier runs or unrelated files go into the zip that is handed out. (In this checkout ${ROOT}/bundle still holds data/ from an old layout, 2.9 GB of pictures named by case id: do not delete it, it is evidence for the verifier; the fixed tool should refuse that folder or leave those files out, and say which.)
   Wanted: the zip is written from the list of files this run produced (quiz.html, cases.js, SOURCES.md, AUDIT.md if present, and the img/ files that B.finalize linked). 

H7. tools/package_bundle.py uses OUT_DIR as given: \`package_bundle.py site\` deleted site/img/logo.png of an unrelated folder; \`package_bundle.py . --sources basel\` from the project folder removed the main img/, overwrote the main cases.js, then died with shutil.SameFileError; \`package_bundle.py out/ --zip\` (trailing slash) wrote zip entries with no top folder; \`package_bundle.py . --zip\` wrote "..zip" inside the folder with itself as an entry.
   Wanted: the same ownership rule as H0 (shared helper code is fine: put it where both tools can import it without a new dependency, for example a small function in tools/_outdir.py; build_quiz_data.py is NOT yours to edit); os.path.abspath on the argument; the zip sits beside the folder and every entry starts with the folder's own name.

Also write tests/tools_safety.py (run as \`python3 -I tests/tools_safety.py\`): it makes stub folders in a temporary directory and checks, by running the tools as subprocesses, that each of the scenarios above is now refused with nothing deleted or overwritten (compare a listing with file sizes before and after), and that a normal run still works: \`package_bundle.py TMP/b --sources wikimedia,librepath --zip\` twice in a row (second run must succeed on the tool's own earlier output), with zip entries all starting with "b/" and equal to the set of files the tool reports, and no stray file from the stub in it; and tests/build_noaudit.py TMP/n twice. make_demo.py takes a few minutes (it resizes pictures); test its refusals always, and its normal run only if it finishes in under five minutes on a second run into an existing demo output. The test prints one line per check and exits 1 on any failure. Add one line about it to the "Tests" section of README.md (find the section; add only that line).

Note: tools/build_quiz_data.py is being edited by someone else right now. If an import of it fails with a syntax error, wait half a minute and try again; do not edit it. B.finalize(cases, put=None, root=OUT) returns (public_records, number_of_images) and links pictures to OUT/img/<hash>.<ext>; the public records list their pictures in "pre" and (inside the sealed part) "post", so the reliable way to know which img/ files a run wrote is to list OUT/img after finalize when the tool has emptied its own img/ first, or to wrap the put callback.
`,
    verify: `
Reproduce each scenario of H0, H5 and H7 exactly as described against the tools as they are now, in stub folders of your own in the scratchpad (make a stub with .git/, docs/notes.md, img/logo.png; a folder with a trailing slash; "." from inside a COPY of a small stub project, never from ${ROOT} itself). For "." scenarios copy tools/ and the few files the tool needs into a stub project of your own and run it there, so that a failure of the guard cannot hurt the real project. Then attack the guard: symlink as OUT_DIR pointing at the project or at data/; OUT_DIR given as a relative path with "..", as an existing FILE, as "/" or the home folder; an OUT_DIR that is the tool's own earlier output plus one foreign file; a marker file planted by hand in a folder full of foreign files (what is deleted then? only tool-owned names may go); a parent folder that does not exist; names with spaces. Check the zip: entries, top folder, no leftovers, no self-inclusion, written beside the folder. Run tests/tools_safety.py and read it critically: does each check really fail when the guard is removed? (Prove at least one by temporarily using a copy of the old tool from \`git show HEAD:cytology-quiz/tools/package_bundle.py\` in your stub.) Check the documented normal calls in README.md still work as written.`,
  },
  {
    key: 'build',
    model: 'opus',
    files: 'tools/build_quiz_data.py only (plus its --selftest inside that file)',
    task: `
A code review confirmed these faults in the build (each reproduced by a second reviewer). Fix them in tools/build_quiz_data.py. Do NOT touch the parts of that file added today for the marking tables (MARK, MARK_ID, marking_tables, marking_ctx, the QUIZ_MARK lines in write_js, the key_dx line in finalize, the dxmatch import).

How the page uses the fields (so you know what a fix must produce): a case is answered in steps. Step 1: the reader types the diagnosis (cases with "dx_keys"). Step 2: the page's own category question (when the record has answer_category, an option of its reporting system) together with the source's questions up to and including index dx_q ("the diagnosis question": a source question whose answer is the diagnosis; a full typed answer settles it automatically). Then the reference answer is shown, then the source questions after dx_q follow as follow-up questions, one point each. dx_q = -1 means no source question is the diagnosis question.

F5. dx_q defaults to -1 (fix_choices: \`o.get("dx_q", -1)\`), also for a record whose single source question was built by norm_choices() from a flat list of option strings, where the correct option is found from correct_choice / answer_diagnosis / answer_category. Such a question IS the diagnosis question or the category question by construction. Seen on the page: jhu-29 after a full typed "Seminoma" still asks "Interpretation?" and counts it as a further point; the same for jhu-31/42/49/52/53/58, bcc-g03/05/06, cj-15-30, basel-lung-13/18/23/26 (15 cases named by the reviewer; find the complete set yourself). All 42 wmilan-st*/wparis-st* cases that have a question, and 20 bwisc-st* cases, show the category question twice: once as the page's own category question and once as the source's flat-list question whose options are the same categories in the source's wording. cj-12-27 shows and counts one and the same question twice.
   Wanted: (a) when the audit overlay gives no dx_q for a record, a flat-list question whose key was found through correct_choice or answer_diagnosis becomes the diagnosis question (dx_q = its position among the questions that are kept); check first whether the overlay ever states dx_q = -1 explicitly and what that means there, and respect an explicit ruling. (b) a flat-list question that merely repeats the category question (its options are categories of the record's reporting system, its key was found through answer_category, and the record gets the page's own category question) is left out; if the record does NOT get a category question, keep it and make it the diagnosis-stage question. Decide (b) per question by looking at the options, not by source name, and report which records change and how. (c) the same question twice in one record (same wording and same options after normalising) is kept once; keep overlay positions valid: the docstring of fix_choices says positions count the scraped questions, then the restored ones, before any are dropped. Look at the real data to see how each group arises before you choose where to fix it.

F6. match_options(options, groups, system) tries its looser fallbacks on an earlier group (the diagnosis text) before the exact abbreviation-in-brackets match on a later group (answer_category). match_options(options, [["Suspicous for High Grade Urothelial Carcinoma"], ["SHGUC"]], "Paris") returns [4] (the HGUC option) though the category is SHGUC; wparis-st08 and wparis-st18 are keyed E instead of D.
   Wanted: a stricter kind of match on ANY group wins over a looser kind on an earlier group (exact text, then abbreviation in brackets / text without its bracket, then same canonical category, then unique containment), and containment must not let "high grade urothelial carcinoma" win inside "suspicious for high grade urothelial carcinoma" when another option fits better. Then list EVERY record whose flat-list key changes between the old and the new function (run both over all records: keep a copy of the old function in your test script, not in the tool) and judge each change against the record's answer fields; none may get worse. Report the list.

H11. 228 options in 54 cases (bccancer 27 cases, jhu_unknowns 27) carry the source's own letter ("A) Endometrial cells"), and the page prefixes its own letter, so they read "A. A) Endometrial cells".
   Wanted: at build time strip a leading option marker ("A) ", "A. ", "(A) ", "a) ", "1) " ...) from the options of a question only when EVERY option of that question carries one and the markers run in order from the first position (A, B, C ... or 1, 2, 3 ...), so that an option like "A. fumigatus" or "B cell lymphoma" in a list without markers is never cut. Apply it to scraped questions (both forms norm_choices accepts), to questions restored by the audit (add_choices) and to option wording repaired by the audit (the texts in fix_choices), and to "answer_text" if it carries the marker. Keys given as letters keep pointing at the same positions.

H10. Link-only rows (base_records: \`"link_title": r.get("title")\`) are listed on the setup page with their title in a "Case" column while the answer sits behind a "show" click. For many rows the title IS the diagnosis ("Asbestosis", "Acinic cell carcinoma with high grade transformation", "File:Adenocarcinoma in Hilar Lymph Node, FNA (4706650000).jpg"): by strict containment 194 of 518 rows (wikimedia 111, librepath 79, bac 3, cytojournal 1).
   Wanted: when a row's title gives its answer away, publish the row WITHOUT "link_title" (the page then prints "Open case") and put the original title into a new field "title_after", which the page will show only inside the "show" details (the page side is done by someone else; just produce the fields). "Gives away" must be more than strict containment: compare after lower-casing and stripping punctuation, file extensions, "File:" prefixes and bracketed numbers; treat the title as revealing when it contains the diagnosis or the category (or its usual abbreviation), when the diagnosis contains the whole title, or when most of the distinctive words of the diagnosis (say two thirds, ignoring stop words and generic words such as cell, cells, cytology, smear, fna, the organ name) appear in the title. Titles that only name the organ, the specimen or a case number stay. Report counts per source before and after and ten examples of each kind (hidden, kept), and look through the kept ones for remaining give-aways.

Extend selftest() in the same file with cases for F5, F6 and H11 (pure function calls, no data needed), keep it green, and run the in-memory build before and after to report: number of cases, how many records changed in "choices"/"dx_q", warnings (B.WARN) before and after. The number of cases that reach the page (3066 today) should not change; if it does, explain every one.
`,
    verify: `
Check the diff of tools/build_quiz_data.py (git diff HEAD -- tools/build_quiz_data.py; ignore the hunks about MARK / marking_tables / marking_ctx / QUIZ_MARK / key_dx / the dxmatch import, they belong to another change). For each finding F5, F6, H11, H10 reproduce the reported example on the in-memory build and confirm it is gone: jhu-29, jhu-31, bcc-g03, cj-15-30, basel-lung-13 (dx_q and choices), three wmilan-st*, three wparis-st* and three bwisc-st* cases (no second category question; what happens to those without a category question?), cj-12-27 (no duplicate), wparis-st08 and wparis-st18 (key D, the SHGUC option), bcc-g01 (no doubled letters; keys still point at the right option: compare with the source record in data/bccancer/cases.jsonl), the three link-only titles named in H10.
Then hunt regressions with the old code as reference: load the old module from \`git show HEAD:cytology-quiz/tools/build_quiz_data.py\` into a scratch file OUTSIDE the project (it needs HERE to point at the project: set the module's HERE, DATA and AUDIT variables after import or patch the copy; it must also find dxmatch, which the old file did not import) and compare old and new builds record by record: every record whose choices, option texts, answer letters or dx_q differ must be explained by one of the four findings; list any that is not. In particular: (1) a question dropped as "category question again" whose options were NOT the record's reporting categories, or dropped although the record has no category question of its own; (2) a dx_q set on a question that is not about the diagnosis (read a sample of 25 changed records with their question text and options); (3) an explicit overlay ruling overridden; (4) overlay positions (fix_choices "q" indexes, add_choices) shifted by the new dropping or de-duplication: check records that have BOTH an overlay "choices" entry and a changed question list; (5) option-marker stripping that cut real text or left a mix, or an answer letter now pointing at another option: compare, for every stripped question, the option the key pointed at before and after; (6) link-only rows: a title hidden that tells nothing, or still shown though it names the diagnosis (read through all kept titles of wikimedia, librepath and bac). Number of cases reaching the page must be unchanged (3066) unless explained. Run \`python3 -I tools/build_quiz_data.py --selftest\`.`,
  },
]

const results = await pipeline(
  JOBS,
  job => agent(`${COMMON}\nYour files: ${job.files}.\n${job.task}`, { label: `fix:${job.key}`, phase: 'Fix', model: job.model, schema: RESULT }),
  (fix, job) => agent(`${COMMON}\nYou are the second pair of eyes on a fix another engineer just made in: ${job.files}. Assume it is wrong until you have seen it work. Their own account of it:\n${JSON.stringify(fix, null, 1)}\n\nYour job:\n${job.verify}\n\nIf you PROVE a fault in the fix (a concrete input with a wrong outcome), repair it in the same files with a targeted edit, re-run the checks, and list the repair. Do not restyle or refactor what works. Report what is still open.`,
    { label: `verify:${job.key}`, phase: 'Verify', model: 'opus', schema: VERDICT }).then(v => ({ key: job.key, fix, verify: v })),
)
return results.filter(Boolean)
