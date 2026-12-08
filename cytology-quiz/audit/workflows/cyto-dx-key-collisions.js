export const meta = {
  name: 'cyto-dx-key-collisions',
  description: 'Review answer keys that give full credit to a different diagnosis at the same site, and tighten the wrong ones',
  phases: [{ title: 'Collisions', detail: 'Opus: same entity or a different one? tighten the key where different', model: 'opus' }],
}
const ROOT = '/home/user/Stoipath/cytology-quiz'
const CHECK = `python3 -I ${ROOT}/tools/audit_check_result.py`
const RET = { type: 'object', properties: {
  shard: { type: 'string' }, validated: { type: 'boolean', description: 'true only if the check script printed OK' },
  n_items: { type: 'integer' }, n_changed: { type: 'integer' }, summary: { type: 'string' } }, required: ['shard', 'validated', 'n_items', 'n_changed', 'summary'] }
const prompt = name => `You are a cytopathologist reviewing answer keys for the typed-diagnosis step of a self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is ${ROOT}/.cache/audit/results/${name}.json.

Background. A resident looks at cytology images and types a diagnosis in free text. A program compares the typed answer with the key of that case: full credit (3 points), partial credit (2 points) or nothing. A test found that each key in your work list ALSO gives full credit when the resident types the reference diagnosis of a DIFFERENT case from the same body site (listed under "also_gets_full_credit"), while that other case's key does not give full credit the other way round. Some of these are fine and some are mistakes. You decide, row by row, and repair the mistakes.

Fine, leave the key as it is:
  - the other diagnosis is the same entity under another name, spelling, abbreviation or older terminology;
  - the other diagnosis is this diagnosis plus detail (a subtype, a grade that does not change the entity, a site, "metastatic", an added incidental finding), so a resident who typed it has named this diagnosis correctly;
  - this row's reference is itself only a reporting category ("HSIL", "Atypical", "Malignant", "Negative for high-grade urothelial carcinoma") and the other diagnosis falls squarely inside that category and names it.
A mistake, tighten the key:
  - the other diagnosis is a different entity that a marker at sign-out would not accept for this case: a different tumour type, a different grade where the grade is the diagnosis (LSIL against HSIL, low-grade against high-grade), in situ against invasive, benign against malignant counterpart (adenoma against carcinoma), a different organism, atypical or suspicious against outright malignant, a different lymphoma type;
  - the key is so loose that one shared word carries it ("atypical", "follicular", "papillary", "squamous", "inflammation", "cyst", "lymphoma", "carcinoma" on their own).
When you tighten: require the words that make the diagnosis (add a second term to the alternative), or add an excluded term (starts with "!") for the words that mark the other entity, or move the loose alternative from "f" to "p" when it names only the family. Do not over-tighten: every wording an attending would accept for THIS diagnosis, including its usual abbreviations and current and former names, must still earn full credit, and the reference diagnosis itself must still earn full credit. If the other diagnosis deserves partial credit (same family or lineage), make sure "p" gives it.

Key format:
  "f": alternatives that earn FULL credit; "p": alternatives that earn PARTIAL credit. An alternative is a list of terms; ALL must be found in the answer.
  A term is one or more synonyms separated by "|"; ONE must be found. A synonym of several words needs every one of its words (any order, anywhere in the answer).
  A term that starts with "!" must NOT be found, e.g. "!in situ|ais". An alternative cannot consist of "!" terms only.
How the program reads an answer:
  - Case, accents, punctuation, hyphens and a plural s do not matter. "non-small", "non small" and "nonsmall" are read as the single word "nonsmall" (the same for non-Hodgkin, non-keratinizing and so on, in answers and in terms alike).
  - One wrong letter is forgiven in words of 5 to 10 letters, two in longer words, none in shorter ones; a clearly truncated word is accepted. Because of this, short look-alike words can collide ("adenoma" does not match "adenocarcinoma", but "carcinoma" within "adenocarcinoma" is a different word and does not match either; "papilloma" and "papillary" differ by more than one letter).
  - Of several diagnoses joined by "vs", "versus", "or", ";" only the first is read.
  - Words that follow no / not / without / negative / absent / exclude / rule out / unlikely, up to the next comma, bracket, slash, "and", "with" or "but", are read as denied and cannot satisfy a term, unless the synonym itself contains one of those words ("negative for malignancy", "cannot exclude hsil"). An excluded "!" term is tested against asserted words only, in the same way.

You can try a key against typed answers with the real grading program:
  python3 -I ${ROOT}/tools/dxmatch.py '{"f": [["small cell", "carcinoma"]], "p": [["carcinoma"]]}' "small cell carcinoma" "non-small cell carcinoma"
It prints full, partial or none for each answer. Use it on the rows you change: the reference diagnosis, two or three other wordings an attending would accept, and the diagnoses that must no longer earn full credit.

1. Read the work list ${ROOT}/.cache/audit/shards/${name}.json: "rows", each with sig (its id), site, reporting_system, category, diagnosis (the reference diagnosis of this key), key {f, p}, also_gets_full_credit [{diagnosis, category}].
2. Write JSON to ${ROOT}/.cache/audit/results/${name}.json:
{"rows":[{"sig":"...", "f":[["term","term"]], "p":[["term"]], "changed":true, "why":"one short sentence: what was wrong, or why it is fine"}, ...one per row, in the work list's order; for a row you leave alone, repeat its f and p unchanged with "changed": false...]}
3. Run:  ${CHECK} ${name}
It checks the format and that each key still gives full credit to its own reference diagnosis; fix what it reports and re-run until it prints OK. Below OK it lists, for information, the other diagnoses each key still gives full credit to: read that list and make sure every entry left on it is one you judged fine.
Finally return the structured result: shard = "${name}", n_items = number of rows, n_changed = rows you changed, summary = one sentence.`
const names = args.shards
log(`${names.length} work lists`)
const out = await pipeline(names, n => agent(prompt(n), { label: n, phase: 'Collisions', model: 'opus', schema: RET }))
return { failed: out.map((r, i) => (!r || !r.validated) ? names[i] : null).filter(Boolean), n: out.filter(Boolean).length, changed: out.filter(Boolean).reduce((s, r) => s + (r.n_changed || 0), 0) }
