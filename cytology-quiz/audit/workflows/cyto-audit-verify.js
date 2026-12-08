export const meta = {
  name: 'cyto-audit-verify',
  description: 'Second reviewer for accuracy findings of the cytology quiz audit (runs in parallel with the main audit)',
  phases: [ { title: 'Verify', detail: 'Opus: independent check of high and medium findings' } ],
}
const ROOT = '/home/user/Stoipath/cytology-quiz'
const SH = `${ROOT}/.cache/audit/shards`
const RES = `${ROOT}/.cache/audit/results`
const CHECK = `python3 -I ${ROOT}/tools/audit_check_result.py`
const STANDARDS = `the 2014 Bethesda System for cervical cytology; the Bethesda System for thyroid cytopathology, 3rd edition (2023: single AUS category, "follicular neoplasm", oncocytic terminology, NIFTP); the Milan System for salivary gland cytopathology, 2nd edition (2023); the Paris System for urinary cytology, 2nd edition (2022: LGUN folded into NHGUC); the International System for Serous Fluid Cytopathology (2020); the WHO Reporting Systems for lung and for pancreaticobiliary cytopathology (2022); the IAC Yokohama System for breast FNAB (2019); the Sydney System for lymph-node cytopathology (2020); and the WHO Classification of Tumours, 5th edition`
const RET = { type: 'object', properties: {
  shard: { type: 'string' }, validated: { type: 'boolean', description: 'true only if the check script printed OK' },
  n_items: { type: 'integer' }, n_flagged: { type: 'integer' }, summary: { type: 'string' } },
  required: ['shard', 'validated', 'n_items', 'n_flagged', 'summary'] }
const verify = name => `You are helping audit a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is your result file under ${RES}/.

First run:  ${CHECK} ${name} --verify
If it prints OK, another reviewer has already finished this shard: do nothing more and return validated = true with n_items and n_flagged counted from ${RES}/${name}.verify.json (n_flagged = verdicts "confirmed" or "modified") and summary = "already verified".

Otherwise, task: you are the independent second reviewer of audit findings. A first reviewer compared quiz records with their sources and wrote findings to ${RES}/${name}.json (work list: ${SH}/${name}.json, which names the saved source files). Decide, for every finding of severity "high" or "medium", whether it is real.

For each such finding (identified by the case id and n = its 0-based position in that case's findings list):
- Re-open the source yourself and check the claim. Do not take the first reviewer's quote on trust.
- Be sceptical. "confirmed" only if the source (or, for medical claims, the current standard, which you must be confident of: ${STANDARDS}) clearly supports the finding. "rejected" if it does not, or if the record is in fact acceptable. "modified" if there is a real problem but the first reviewer's description or suggested value is wrong.
- final_value: the exact replacement text for the field if the finding is confirmed or modified and a replacement is clear, else "".
- note: one sentence of justification.

Write JSON to ${RES}/${name}.verify.json: {"verdicts":[{"id":"...","n":0,"verdict":"confirmed","final_value":"","note":"..."}]} with one verdict for every high or medium finding.
Then run:  ${CHECK} ${name} --verify
Fix and re-run until it prints OK. Finally return the structured result: shard = "${name}", n_items = number of verdicts, n_flagged = number confirmed or modified, summary = one or two sentences.`

const names = args || []
log(`${names.length} shards to verify`)
const out = await pipeline(names, n => agent(verify(n), { label: 'verify ' + n, phase: 'Verify', model: 'opus', schema: RET }))
return { tasks: names.length, failed: out.map((r, i) => (!r || !r.validated) ? names[i] : null).filter(Boolean), results: out.filter(Boolean) }
