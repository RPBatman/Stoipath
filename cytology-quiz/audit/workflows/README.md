# Review workflows

The scripts the audit ran, kept so that a stage can be read or run again. Each is a Claude Code workflow script
(plain JavaScript run by the Workflow tool): it hands work lists to review agents and collects their result files.
The prompts in them are the instructions the reviewers worked from.

| Script | Stage | Model tier |
|---|---|---|
| `cyto-audit.js` | picture review of every picture; accuracy review of every record with text | fast (pictures), strongest (accuracy) |
| `cyto-audit-verify.js` | independent second review of high and medium findings | strongest |
| `cyto-panels.js`, `cyto-crop-check.js` | boxes for the cytology panels of composite figures; check of each cut | fast |
| `cyto-audit-resolve.js` | one ruling per record and per atlas group | strongest |
| `cyto-audit-duplicates.js` | pictures used by several records with different diagnoses | strongest |
| `cyto-audit-factcheck.js` | fact check, with PubMed, of what the audit added or changed | strongest |
| `cyto-dx-keys.js` | answer keys for typed diagnoses | fast |
| `cyto-dx-key-collisions.js` | keys that also accept another diagnosis at the same site | strongest |
| `cyto-quiz-code-review.js` | review of the quiz page and build tools, each finding re-checked by a second agent | session default |
| `cyto-quiz-tool-fixes.js` | fixes to the build and packaging tools for the review's findings, each fix re-checked by a second agent | fast and strongest (fixes), strongest (checks) |
| `cyto-quiz-fix-review.js` | review of those fixes (marking of typed answers, page, build), each finding re-checked by a second agent | strongest |
| `cyto-quiz-fix-round2.js` | fixes to the page and the build for that review's findings, each fix checked by a second agent and repaired | strongest |

Work lists come from `tools/audit_prepass.py`, `audit_shards.py`, `audit_stage2.py`, `audit_panels.py`, `audit_factcheck.py`
and `audit_dxkeys.py`; agents validate their own result files with `tools/audit_check_result.py`; `tools/audit_apply.py`
turns the results into `audit/overlay.json`. Work lists and result files live in `.cache/audit/` (not in git: they quote source text).
The scripts name the folder `/home/user/Stoipath/cytology-quiz`; change `ROOT` when the project lives elsewhere. The two
fix scripts of the last round read their findings from files under `/tmp/cytoquiz-scratch/ver/` (the result of the review before them).
