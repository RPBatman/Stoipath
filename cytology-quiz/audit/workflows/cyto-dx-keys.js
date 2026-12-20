export const meta = {
  name: 'cyto-dx-keys',
  description: 'Write answer keys for typed diagnoses, one per unique reference diagnosis',
  phases: [{ title: 'Keys', detail: 'Sonnet: accepted wordings for each reference diagnosis', model: 'sonnet' }],
}
const ROOT = '/home/user/Stoipath/cytology-quiz'
const CHECK = `python3 -I ${ROOT}/tools/audit_check_result.py`
const RET = { type: 'object', properties: {
  shard: { type: 'string' }, validated: { type: 'boolean', description: 'true only if the check script printed OK' },
  n_items: { type: 'integer' }, summary: { type: 'string' } }, required: ['shard', 'validated', 'n_items', 'summary'] }
const prompt = name => `You write answer keys for the typed-diagnosis step of a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is ${ROOT}/.cache/audit/results/${name}.json.

How the quiz uses a key. A resident looks at microscopic images (with site, specimen, stain and a short history) and types a diagnosis in free text. A program compares the typed answer with the key of that case and awards full credit, partial credit or nothing. Typed answers earn more points than choosing from a list, so a key must accept every wording a cytopathologist would accept as the same diagnosis, and must not accept a different diagnosis that merely shares words.

Key format:
  "f": alternatives that earn FULL credit; "p": alternatives that earn PARTIAL credit.
  An alternative is a list of terms; ALL of them must be found in the answer.
  A term is one or more synonyms separated by "|"; ONE of them must be found. A synonym of several words needs every one of its words (in any order, anywhere in the answer).
  A term that starts with "!" must NOT be found, e.g. "!in situ|ais".
  Example for "Small cell carcinoma": "f": [["small cell|sclc|oat cell", "carcinoma|cancer|ca|sclc"]], "p": [["neuroendocrine carcinoma|neuroendocrine tumor|neuroendocrine neoplasm"], ["carcinoma"]]
     ("sclc" is listed in both terms, so typing just "SCLC" satisfies the whole alternative.)
How the program reads an answer:
  - Case, accents, punctuation, hyphens and a plural s do not matter. "non-small", "non small" and "nonsmall" are read as the single word "nonsmall" (so "non-small cell carcinoma" does not contain the word "small"; the same holds for non-Hodgkin, non-keratinizing, non-invasive and so on, in answers and in your terms alike).
  - One wrong, missing or extra letter is forgiven in words of 5 to 10 letters, two in longer words, none in shorter words; a clearly truncated word is accepted. Spellings that differ by more than that need both forms as synonyms (goitre|goiter, hyalinising|hyalinizing are within tolerance; haematopoiesis|hematopoiesis is within tolerance; "tumour" and "tumor" are within tolerance).
  - Of several diagnoses joined by "vs", "versus", "or", ";" only the first is read.
  - Words that follow no / not / without / negative / absent / exclude / rule out / unlikely, up to the next comma, bracket, slash, "and", "with" or "but", are read as denied and cannot satisfy a term, unless the synonym itself contains one of those words ("negative for malignancy", "no malignant cells", "cannot exclude hsil").
  - Abbreviations are words like any other: "asc-us" is read as the two words "asc us"; list "ascus" as well if you want it accepted.

What earns full credit ("f"): what an attending cytopathologist would accept at sign-out as this diagnosis.
  - The entity's name, its standard abbreviations, and both current (WHO 5th edition, current reporting systems) and former names.
  - Do not require details that cannot be read from the images or are incidental: the site ("of the parotid"), "metastatic" or "primary", laterality, the stain or preparation, molecular or immunophenotypic qualifiers, "consistent with", text in brackets that reports follow-up histology, a grade or subtype (unless the grade IS the diagnosis, as in LSIL against HSIL or low-grade against high-grade urothelial carcinoma: then the grade words belong in the alternative).
  - When the reference is a subtype ("Papillary thyroid carcinoma, tall cell subtype"), naming the entity is enough.
  - When the reference is a normal or benign finding, an organism, a crystal, a contaminant or a non-neoplastic process, that finding itself is required ("Trichomonas", "atrophy", "reactive mesothelial cells", "granulomatous inflammation").
  - When the reference is only a category of the reporting system, in words or as an abbreviation ("HSIL", "ASC-US", "Negative for high-grade urothelial carcinoma", "Salivary gland neoplasm of uncertain malignant potential (SUMP)", "Benign", "Malignant"), full credit is that category by name or abbreviation, and you set "cat_is_dx": true.
  - When the reference gives a hedge or a differential ("ASC-H vs HSIL", "Suspicious for papillary carcinoma", "Pleomorphic adenoma or basal cell adenoma"), accept each reading the reference itself allows. Because only the part before "vs"/"or" of a typed answer is read, give each reading its own alternative.
What earns partial credit ("p"): the right lineage or family without the entity.
  - "carcinoma" for a specific carcinoma; "lymphoma" or "non-Hodgkin lymphoma" for a specific lymphoma; "sarcoma" for a specific sarcoma; "neuroendocrine tumour" for a specific neuroendocrine entity; "benign salivary neoplasm" for a named benign tumour; "thyroiditis" for a specific thyroiditis; "NILM", "negative", "benign", "normal" or "reactive" for a specific benign finding; the category alone when the diagnosis is more specific than the category.
  - Never give credit, full or partial, for "malignant", "positive", "atypical", "tumour", "neoplasm", "cells" or "lesion" on their own. "p" may be [] when no sensible partial answer exists.
Think about the wrong answers that share words with the right one and close the gaps: "adenocarcinoma" alone also accepts "adenocarcinoma in situ" (exclude it where that is a different answer at this site); "follicular" alone accepts follicular adenoma, carcinoma, neoplasm and lymphoma; "papillary" alone accepts papilloma-free answers such as papillary hyperplasia; "squamous" alone accepts squamous metaplasia; a key for "low-grade" must not accept "high-grade". Prefer one alternative with synonym-rich terms over many near-identical alternatives.

"cat_is_dx": true only when the reference diagnosis says nothing more than the row's category (so picking the category from a list and typing the diagnosis are the same act); false when the diagnosis is more specific than the category or the row has no category.
"d": a clean display name, only when the reference text carries noise: a category prefix ("Malignant: ", "Neoplasm: Benign: "), an album or figure fragment, a stain or preparation name ("... - Classic, Romanowsky Stain"), a "Biopsy:" prefix. You may only drop words and punctuation and reorder what is left: never add or change a word. Use "" when the reference reads fine as it is, which is the usual case.

1. Read the work list ${ROOT}/.cache/audit/shards/${name}.json: "rows", each with sig (its id), site, specimen, reporting_system and category (null when the case has none), diagnosis (the reference diagnosis), n_records.
2. Write JSON to ${ROOT}/.cache/audit/results/${name}.json:
{"rows":[{"sig":"...", "f":[["term","term"]], "p":[["term"]], "cat_is_dx":false, "d":""}, ...one per row, in the work list's order...]}
3. Run:  ${CHECK} ${name}
It checks the format and, with the real grading program, that typing the reference diagnosis word for word earns full credit with your key and that one-word generic answers do not. Fix what it reports and re-run until it prints OK. If a reference diagnosis cannot pass because of how it is worded (for example it starts with a negation), add the wording it needs as a further synonym rather than loosening the key.
Finally return the structured result: shard = "${name}", n_items = number of rows, summary = one sentence.`
const names = args.shards
log(`${names.length} work lists`)
const out = await pipeline(names, n => agent(prompt(n), { label: n, phase: 'Keys', model: 'sonnet', schema: RET }))
return { failed: out.map((r, i) => (!r || !r.validated) ? names[i] : null).filter(Boolean), n: out.filter(Boolean).length }
