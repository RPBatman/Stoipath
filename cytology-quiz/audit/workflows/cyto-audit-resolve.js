export const meta = {
  name: 'cyto-audit-resolve',
  description: 'Turn the upheld audit findings into structured corrections for each quiz record and atlas row',
  phases: [
    { title: 'Records', detail: 'Opus: one decision per reviewed record' },
    { title: 'Rows', detail: 'Opus: one decision per flagged atlas row' },
  ],
}
const ROOT = '/home/user/Stoipath/cytology-quiz'
const SH = `${ROOT}/.cache/audit/shards`
const RES = `${ROOT}/.cache/audit/results`
const CHECK = `python3 -I ${ROOT}/tools/audit_check_result.py`
const RET = { type: 'object', properties: {
  shard: { type: 'string' }, validated: { type: 'boolean', description: 'true only if the check script printed OK' },
  n_items: { type: 'integer' }, n_flagged: { type: 'integer' }, summary: { type: 'string' } },
  required: ['shard', 'validated', 'n_items', 'n_flagged', 'summary'] }

const SYSTEMS = `Reporting systems and their categories (use these exact strings):
- "Bethesda (cervical)": Unsatisfactory for evaluation | NILM | NILM: endometrial cells (age threshold) | ASC-US | ASC-H | LSIL | HSIL | Squamous cell carcinoma | Atypical glandular cells (AGC) | Adenocarcinoma in situ (AIS) | Adenocarcinoma | Other malignant neoplasm
- "Bethesda (anal)": Unsatisfactory for evaluation | NILM | ASC-US | ASC-H | LSIL | HSIL | Squamous cell carcinoma
- "Bethesda (thyroid)" (3rd ed., 2023): I. Nondiagnostic | II. Benign | III. Atypia of undetermined significance (AUS) | IV. Follicular neoplasm | V. Suspicious for malignancy | VI. Malignant
- "Milan" (salivary, 2nd ed., 2023): I. Non-diagnostic | II. Non-neoplastic | III. AUS | IVA. Benign neoplasm | IVB. SUMP | V. Suspicious for malignancy | VI. Malignant
- "Paris" (urine, 2nd ed., 2022; LGUN is no longer a category and is reported under NHGUC): Non-diagnostic | Negative for HGUC (NHGUC) | Atypical urothelial cells (AUC) | Suspicious for HGUC (SHGUC) | HGUC | Other malignancies
- "International System (serous fluid)": Nondiagnostic (ND) | Negative for malignancy (NFM) | Atypia of undetermined significance (AUS) | Suspicious for malignancy (SFM) | Malignant (MAL)
- "WHO pancreaticobiliary cytology" (2022): Insufficient/inadequate/non-diagnostic | Benign/negative for malignancy | Atypical | Pancreaticobiliary neoplasm, low risk/grade (PaN-low) | Pancreaticobiliary neoplasm, high risk/grade (PaN-high) | Suspicious for malignancy | Malignant
- "WHO lung cytology" (2022): Insufficient/inadequate/non-diagnostic | Benign | Atypical | Suspicious for malignancy | Malignant
- "IAC Yokohama" (breast): Insufficient/inadequate | Benign | Atypical | Suspicious of malignancy | Malignant
- "IAC Sydney" (lymph node): Inadequate/non-diagnostic | Benign | Atypical | Suspicious | Malignant
Site labels (organ_system), exact strings: Gynecologic | Thyroid | Salivary | Breast | Lymph node | Urine | Lung | Head and neck | Serous effusion | Pancreas / biliary | Paediatric (various sites) | Soft tissue / bone | Anal | Liver | Spleen | Skin | Gastrointestinal | CNS / CSF | Kidney / adrenal | Various (ROSE) | Genitourinary | Mediastinum | Eye / orbit`

const CAT_RULES = `Category rules.
- A category the source states (or that a reviewer showed follows from the source's own cytologic interpretation) is set with category_inferred = false.
- You may ADD a category the source does not state only when it follows by definition from the diagnosis under that system: a named malignancy is the malignant category, a named benign neoplasm is the benign-neoplasm (or benign) category, a named non-neoplastic or reactive condition is the benign or non-neoplastic category, an explicitly unsatisfactory specimen is the non-diagnostic category. Then set category_inferred = true. Never infer an indeterminate category (atypical, AUS, SUMP, follicular neoplasm, suspicious) from a diagnosis: those describe how the cytology was read, which the source must state. A category also needs the right specimen: a system applies only to cytology of that site (for example Yokohama to breast FNAB, not to nipple discharge or an axillary node; Sydney to lymph-node FNA; Paris to urine; the serous-fluid system to pleural, peritoneal and pericardial fluid, not CSF).
- If the reference category is wrong or indefensible and no replacement is clear, clear it: set answer_category to "" (the record then has no category question).
- "accept" lists further categories that must also be marked correct: for a combined interpretation (HSIL + AIS), or where two categories are equally defensible for this image.`

const res = name => `You are helping correct the data of a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is your result file under ${RES}/.

How the quiz works. For each case a resident sees specimen, site (organ_system), preparation, stain, the clinical history and the images that may be shown before the answer. Step 1: they type a diagnosis, which is compared with answer_diagnosis. Step 2: they choose a category of the reporting system (when the record has one) and answer the source's multiple-choice question that asks for the diagnosis (when there is one). Then the reference diagnosis is shown, and they answer the source's remaining multiple-choice questions (follow-up questions: these can no longer give the diagnosis away). Last comes the reveal: teaching images, captions, discussion, source.

The records were audited. A first reviewer compared each record with its saved source and judged its accuracy; a second reviewer re-checked every high- and medium-severity finding and rejected the unfounded ones. Image reviewers separately noted where the history or the question gives the answer away. Your job is the last step: for each record in your work list, turn what was upheld into ONE structured decision that a script will apply. You decide the exact final values, so re-open the source whenever a value is not already settled word for word.

1. Read the work list ${SH}/${name}.json: "cases", each with
   - record: the quiz record as built (choices are numbered from 0 in the order shown; each has question, options, answer letters);
   - saved_source_files / saved_source_folder: the local copy of the source;
   - confirmed_findings: findings upheld by the second reviewer, with the first reviewer's suggested value, the second reviewer's verdict ("confirmed" or "modified"), value and note. Where the second reviewer gave a value, it supersedes the first reviewer's;
   - unverified_minor_findings: low-severity findings nobody re-checked. Apply one only if it is plainly right from the record itself or you confirm it in the source;
   - image_review: an image reviewer's reading of leaks (history_leak / question_leak: none, narrows, gives_answer, with the quoted words), the position of the diagnosis question, and free-text notes. Treat the notes as hints to check, not as findings;
   - rekey_to: if set, the record uses a superseded reporting scheme and must be moved to this system.
2. For each case write one decision object:
{
 "id": "...",
 "exclude": "",            // non-empty reason = remove the record from the quiz. Use for: no single answer (a series of several patients merged into one record, images of several entities), no answer in the source, the answer cannot be made from cytology and nothing else is asked, the image is not what the record says, an exact repeat of another record. Do not exclude for problems you can fix with the fields below.
 "set": {},                // only the fields that change, with their final text. Allowed keys: answer_diagnosis, answer_category, reporting_system, organ_system, specimen, preparation, stain, clinical_history, question. "" clears a field.
 "accept": [],             // further categories also marked correct (see category rules)
 "category_inferred": false,
 "hide_history": false,    // true = withhold the whole clinical history until the answer (only when it cannot be repaired by cut_history or a rewrite in set.clinical_history)
 "cut_history": [],        // phrases copied word for word from the clinical history (after your own set.clinical_history, if any); every sentence containing one is withheld until the answer. Use for sentences that state or all but state the diagnosis, give immunostain, flow or molecular results, or describe the follow-up histology. Keep age, sex, site, presentation, imaging and relevant past history: that is fair clinical context, even when it narrows the differential.
 "hide_question": false,   // true = withhold record.question until the answer (when it names or all but names the diagnosis)
 "choices": [],            // fixes to existing questions, each {"q": position, ...}: {"q":1,"drop":true} removes a question (wrong or indefensible key with no clear fix, garbled options, a question the record cannot support); {"q":0,"answer":["B"]} corrects the key; {"q":2,"question":"...","options":["..."],"answer":["C"]} replaces text (for merged or garbled options; give all options). Follow the source's key unless a reviewer showed it is wrong by current standards; if two options are both correct, list both letters.
 "add_choices": [],        // questions the source asks that are missing from the record: {"question":"...","options":["..."],"answer":["B"]}, taken from the source word for word. They are appended after the existing ones.
 "diagnosis_question": -1, // position (counting existing questions, then added ones; before any drops) of the multiple-choice question whose correct option is essentially the final diagnosis; -1 if none. Start from image_review.diagnosis_question_index and correct it if needed.
 "note": "",               // one line for the audit log: what you changed and why
 "reader_note": ""         // at most two sentences shown to residents after the discussion, for teaching that a reviewer upheld as wrong or out of date (a wrong threshold, an obsolete entity name or grading scheme, a marker stated the wrong way round). State the correct current fact plainly, e.g. "The WHO threshold for adenosquamous carcinoma of the pancreas is 30% squamous component, not 40%." Leave "" if nothing in the upheld findings needs it. Do not use it for matters of style or for anything you are not sure of.
}
   Guidance for the set fields:
   - answer_diagnosis is what a typed answer is compared with and what the resident reads as the reference: the final diagnosis in a short, standard form using current terminology (WHO 5th edition and the current reporting systems). Where a reviewer upheld that it is a title fragment, a description, a differential or an outdated term, give the corrected diagnosis; keep a well-known older name in brackets, e.g. "Oncocytic adenoma (Hürthle cell adenoma)". Do not add qualifiers the source does not support.
   - clinical_history: the history the source presents before the answer, complete and unedited in meaning, without the answer. Give the full replacement text when it was truncated, missing or wrong.
   - organ_system: the site the specimen was taken from, from the list below.
   - specimen, preparation, stain: short factual values from the source (e.g. "FNA, parotid", "Smear; cell block", "Papanicolaou; Diff-Quik").
   - If rekey_to is set: set reporting_system to it and answer_category to the right category of that system for this case (or "" if none is clear).
${CAT_RULES}

${SYSTEMS}

3. Write JSON to ${RES}/${name}.json: {"cases":[ ...one decision per case, in the work list's order... ]}. A record that needs no change gets empty values ("", {}, [], false, -1 or the reviewer's diagnosis-question position).
Then run:  ${CHECK} ${name}
Fix your result file and re-run until it prints OK. Finally return the structured result: shard = "${name}", n_items = number of records, n_flagged = number of records you changed or excluded, summary = one or two sentences.`

const row = name => `You are helping correct the data of a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is your result file under ${RES}/.

How the quiz works. Atlas images are shown one record at a time with specimen, site, preparation and stain. The resident types a diagnosis (compared with the record's answer_diagnosis), chooses a category of the reporting system (when the record has one), and then sees the reference answer, the caption and the source.

A first reviewer went through the atlas sources row by row (a row is every record of one source that shares reporting system, category and diagnosis text) and flagged rows whose category or diagnosis looks wrong, missing, outdated or unusable. You are the second reviewer and you also decide the fix: for each flagged row, check the claim and write ONE structured decision that a script will apply to every record of the row.

1. Read the work list ${SH}/${name}.json: "rows", each with row (its number), source, reporting_system, category_as_in_source, category_now (the option currently keyed), also_accepted_now, diagnosis, n_records, organ_system, specimen, first_review {severity, problem, suggested_category, suggested_diagnosis} and examples (up to two records of the row: id, image_files, captions, discussion, clinical_history, source_url).
2. For each row: read the examples' captions and discussion, and open an example image with the Read tool whenever the question is what the picture actually shows (a suggestion marked "[verify]", a caption that seems to belong to another panel, a diagnosis that is only a description). Then decide:
{
 "row": 12,
 "verdict": "confirmed" | "modified" | "rejected",   // rejected = the row is fine as it is (then leave the other fields empty)
 "exclude": "",       // non-empty reason = remove these records from the quiz: not a gradable item (a normal-anatomy diagram, a technique photo, an adequacy-only illustration), a figure whose panels show different entities so that no single answer exists, a caption that plainly belongs to a different image, a diagnosis that cannot be established
 "set": {},           // only fields that change: answer_diagnosis, answer_category, reporting_system, organ_system, specimen, stain, preparation. "" clears a field.
 "accept": [],        // further categories also marked correct
 "category_inferred": false,
 "note": ""           // one line: what and why
}
   - answer_diagnosis: the diagnosis in a short, standard form with current terminology (WHO 5th edition and the current reporting systems). Clean up fragments, headings joined to captions, figure numbers and truncations; keep a well-known older name in brackets. If the text is a description of a normal or benign finding rather than a diagnosis, name the finding (e.g. "Normal superficial and intermediate squamous cells", "Reactive mesothelial cells"). Do not add specifics the caption does not support.
${CAT_RULES}
   - Take care that the row applies to n_records records: decide only what holds for all of them. If the examples show that the records of the row differ in a way that matters, say so in the note and make the conservative change.

${SYSTEMS}

3. Write JSON to ${RES}/${name}.json: {"rows":[ ...one decision per row... ]}.
Then run:  ${CHECK} ${name}
Fix your result file and re-run until it prints OK. Finally return the structured result: shard = "${name}", n_items = number of rows, n_flagged = number of rows confirmed or modified, summary = one or two sentences.`

const A = args || {}
const items = [
  ...(A.res || []).map(n => ({ name: n, phase: 'Records', prompt: res(n) })),
  ...(A.row || []).map(n => ({ name: n, phase: 'Rows', prompt: row(n) })),
]
log(`${items.length} work lists`)
const out = await pipeline(items, it => agent(it.prompt, { label: it.name, phase: it.phase, model: 'opus', schema: RET }))
return { tasks: items.length, failed: out.map((r, i) => (!r || !r.validated) ? items[i].name : null).filter(Boolean), results: out.filter(Boolean) }
