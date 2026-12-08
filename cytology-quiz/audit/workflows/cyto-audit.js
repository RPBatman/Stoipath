export const meta = {
  name: 'cyto-audit',
  description: 'Audit the cytology quiz data: image sweep, per-case leak review, accuracy against saved source pages',
  phases: [
    { title: 'Images', detail: 'Sonnet: classify every atlas image on contact sheets' },
    { title: 'Cases', detail: 'Sonnet: which images and text may be shown before the answer' },
    { title: 'Accuracy', detail: 'Opus: records against saved source pages, medical review' },
    { title: 'Verify', detail: 'Opus: second reviewer on high and medium findings' },
    { title: 'Tables', detail: 'Opus: category mapping, atlas spot checks, code review' },
  ],
}

const ROOT = '/home/user/Stoipath/cytology-quiz'
const SH = `${ROOT}/.cache/audit/shards`
const RES = `${ROOT}/.cache/audit/results`
const CHECK = `python3 -I ${ROOT}/tools/audit_check_result.py`

const INTRO = `You are helping audit a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is your result file under ${RES}/.`

const IMG_FIELDS = `- kind: one of
    cytology: cells from a smear, liquid-based preparation, cytospin, touch preparation or wet mount (dispersed cells and cell groups on a slide).
    cell_block: H&E section of a cell block (cell clusters and fragments in a section, no organised tissue architecture).
    histology: section of tissue with architecture (biopsy, resection, autopsy).
    ihc_special: immunostain (brown or red chromogen on a pale counterstain), special stain (mucicarmine, PAS, GMS, Ziehl-Neelsen, Congo red, iron, oil red O and similar), in-situ hybridisation or FISH, on any preparation.
    radiology: X-ray, CT, MRI, ultrasound, PET, mammogram.
    gross_clinical: gross specimen, clinical or endoscopic photograph.
    diagram_text: drawing, chart, table, flow-cytometry plot, molecular result, slide of text, screenshot, logo.
    composite_mixed: a multi-panel figure whose panels are of different kinds from this list (for example cytology next to histology or next to an immunostain). A multi-panel figure whose panels are all the same kind takes that kind.
    other: none of the above.
- stain: pap (Papanicolaou: blue-green or orange cytoplasm, crisp blue nuclei, alcohol-fixed look), romanowsky (Diff-Quik, Giemsa, May-Gruenwald-Giemsa: purple-blue, air-dried look), he (pink and purple), ihc, special, other, or na (not a stained slide). For mixed panels give the stain of the first panel.
- overlay: what has been drawn or printed on the image itself: "none"; "marks" (only arrows, arrowheads, circles, panel letters, scale bars or a magnification); "text_label" (any words, abbreviations or meaningful numbers printed on the image: cell or structure names, diagnoses, stain or antibody names, case or slide numbers, watermarks, copyright lines).
- overlay_text: the printed words, transcribed (empty string if none).`

const RET = { type: 'object', properties: {
  shard: { type: 'string' }, validated: { type: 'boolean', description: 'true only if the check script printed OK' },
  n_items: { type: 'integer' }, n_flagged: { type: 'integer' }, summary: { type: 'string' } },
  required: ['shard', 'validated', 'n_items', 'n_flagged', 'summary'] }

const FINISH = name => `Then run:  ${CHECK} ${name}
Fix your result file and re-run until it prints OK. Finally return the structured result:`

const visAtlas = name => `${INTRO}

Task: classify every image on a set of contact sheets.

1. Read the work list ${SH}/${name}.json. "sheets" is a list of {sheet, images:[{key, full_size_file}]}.
2. Open every "sheet" with the Read tool (JPEG). A sheet is a 3x3 grid of up to 9 image tiles; the yellow text above a tile is that tile's key (we added it; it is not part of the image).
3. Classify every tile. When a tile is too small to judge, or has printed words you cannot read, open its full_size_file with the Read tool.
4. Write your result as JSON to ${RES}/${name}.json:
{"images":[{"key":"...","kind":"...","panels":1,"stain":"...","overlay":"...","overlay_text":"","issue":""}]}
Exactly one entry for every key in the work list.

Fields:
${IMG_FIELDS}
- panels: how many separate pictures the image is made of (1 for a single picture; an inset counts as a panel).
- issue: empty string, or a few words if the image is badly out of focus, very low resolution, mostly blank, not a medical image or otherwise unusable for a quiz.

${FINISH(name)} shard = "${name}", n_items = number of images, n_flagged = number of images that are not kind "cytology" or "cell_block" or that have overlay "text_label", summary = one or two sentences on anything notable.`

const visCase = name => `${INTRO}

Task: for each case in a work list, decide which images and which text may be shown to a resident BEFORE they answer.

Background. The quiz shows a case in two steps. Before the answer the resident sees the fields under "shown_before_answer" (specimen, site, preparation, stain, clinical history, question), the multiple-choice options, and the images marked "pre". After committing an answer they see the diagnosis, the captions, the discussion and the images marked "post" (teaching images). At present every image is shown before the answer, and that gives answers away (follow-up histology, immunostains, labelled figures). You are deciding the phase of every image.

1. Read the work list ${SH}/${name}.json: "cases", each with "shown_before_answer", "choices" (the source's own multiple-choice questions with their answer key), "answer_category", "answer_diagnosis", "title", "discussion_start", "images" ({key, full_size_file, caption, sometimes image_type or section taken from the source) and "sheets" (contact sheets: 3x3 grids of that case's images in order; the yellow text above a tile is its key, added by us).
2. For every case open its sheets with the Read tool and look at every image. Open a full_size_file when a tile is too small to judge or has printed words you cannot read. Captions are supporting evidence only: they are sometimes missing, attached to the wrong image, or describe several panels. Trust what you see.
3. For every image report key, kind, stain, overlay, overlay_text, phase and reason:
${IMG_FIELDS}
- phase:
    "pre": an image the resident should interpret: cytology, or an H&E cell-block section, with nothing printed on it other than arrows, arrowheads, circles, panel letters, scale bars or a magnification.
    "post": everything that gives the answer away, narrows it, or belongs to the work-up or the explanation: histology of a biopsy or resection, immunostains and special stains, FISH/ISH, flow cytometry, molecular results, radiology, gross, clinical or endoscopic photographs, diagrams and tables, any image with printed words that name a diagnosis, entity, organism, cell type, antibody or diagnostic feature, and multi-panel figures that mix cytology with any of these (kind composite_mixed).
    "drop": no teaching value at all: logos, decorative pictures, blank or unreadable images, portraits, and exact repeats of an earlier image of the same case.
  Apply the rules even if a case then has no "pre" image; say so in that case's "notes" and name the least revealing image.
- reason: a few words.
4. For every case also report:
- history_leak: judge "clinical_history" together with specimen, preparation and stain.
    "none": only clinical context (age, sex, site, presentation, imaging findings, past history, the procedure).
    "narrows": it also describes the cytologic findings, gives ancillary results (immunostains, flow cytometry, molecular) or follow-up: things the resident should work out, or that belong to the work-up.
    "gives_answer": it states the diagnosis or all but states it.
  history_leak_quote: the offending words, quoted (empty string if none).
- question_leak and question_leak_quote: the same judgement for "question" and the option lists in "choices" (for example a question that names the entity, or a question that only makes sense once the diagnosis is known).
- dx_choice: the 0-based index of the question in "choices" whose correct option is essentially the final diagnosis; -1 if there is none (no choices, or the questions ask about something else such as the next test or a category).
- notes: anything else wrong that you noticed, else an empty string: images that seem to belong to a different case, an answer_diagnosis that does not fit the images or the discussion, a wrong site, text cut off, a repeat of another case.
5. Write your result as JSON to ${RES}/${name}.json:
{"cases":[{"id":"...","images":[{"key":"...","kind":"...","stain":"...","overlay":"...","overlay_text":"","phase":"pre","reason":"..."}],"history_leak":"none","history_leak_quote":"","question_leak":"none","question_leak_quote":"","dx_choice":-1,"notes":""}]}
One entry per case and, within it, one entry per image key of that case.

${FINISH(name)} shard = "${name}", n_items = number of images, n_flagged = number of images with phase "post" or "drop", summary = one or two sentences (cases left with no "pre" image, leaks in text, other problems).`

const STANDARDS = `the 2014 Bethesda System for cervical cytology; the Bethesda System for thyroid cytopathology, 3rd edition (2023: single AUS category, "follicular neoplasm", oncocytic terminology, NIFTP); the Milan System for salivary gland cytopathology, 2nd edition (2023); the Paris System for urinary cytology, 2nd edition (2022: LGUN folded into NHGUC); the International System for Serous Fluid Cytopathology (2020); the WHO Reporting Systems for lung and for pancreaticobiliary cytopathology (2022); the IAC Yokohama System for breast FNAB (2019); the Sydney System for lymph-node cytopathology (2020); and the WHO Classification of Tumours, 5th edition`

const FINDING_FORMAT = `Each finding: {"field": the record field concerned, "type": one of "answer_key", "diagnosis", "category", "history", "leak", "site_or_specimen", "discussion", "terminology", "other", "severity": "high" (a resident would be marked wrong for a right answer, or be taught something wrong) | "medium" (misleading, incomplete, or gives the answer away) | "low" (cosmetic), "problem": what is wrong, "evidence": a short quote from the source or your reasoning, "suggested_value": the exact replacement text for the field when one is clear, else ""}.`

const acc = name => `${INTRO}

Task: check quiz records against their source and judge their medical accuracy. You are the careful second pair of eyes of an experienced cytopathologist.

1. Read the work list ${SH}/${name}.json: "cases", each with "record" and "saved_source_files" (local copies of the source page or article). "record" is what the quiz uses: before answering the resident sees specimen, organ_system, preparation, stain, clinical_history, question and the options in "choices"; after answering they see answer_category (within reporting_system), answer_diagnosis and discussion. "image_captions" are shown after the answer.
2. Open the saved source of every case. If "saved_source_files" is empty, search "saved_source_folder" (grep for the URL slug, the title or a distinctive phrase of the history). If nothing local matches you may fetch record.source_url once with: curl -sL --max-time 40 URL . If that also fails set source_found to false and review internal consistency only.
3. For each case check:
   a. Fidelity to the source. In particular: the multiple-choice answer key (choices[].answer letters against the options and the answer the source gives); answer_diagnosis (must be the source's final diagnosis, not a title fragment, a differential or a question); answer_category and reporting_system (must follow from the source's wording, or be a defensible application of that reporting system to the source's cytologic interpretation); clinical_history (must be the history the source presents before the answer: flag text the source reveals only with the answer, text that was invented or changed in meaning, and truncation); organ_system, specimen, preparation, stain; discussion (flag if it belongs to another case, is cut off, or omits the source's explanation).
   b. Answer leakage: do clinical_history, question or the options state or all but state the diagnosis?
   c. Medical accuracy and currency, against ${STANDARDS}. Is the reference answer right for the findings described? Is the answer key defensible, with no second option that is equally correct? Is terminology outdated (give the current term)? Has the entity been reclassified so that the keyed answer or category would differ today? Raise real problems only, not matters of style.
4. ${FINDING_FORMAT}
   Also list under "verify_externally" any specific clinical question that you could not settle with confidence and that deserves a check against the literature, each phrased as a standalone question.
5. Write your result as JSON to ${RES}/${name}.json:
{"cases":[{"id":"...","source_found":true,"findings":[...],"verify_externally":["..."]}]}
One entry per case, with an empty findings list when the record is sound.

${FINISH(name)} shard = "${name}", n_items = number of cases, n_flagged = number of findings with severity high or medium, summary = one or two sentences.`

const spot = name => `${INTRO}

Task: check atlas records of the quiz against their saved source pages and judge their accuracy.

1. Read the work list ${SH}/${name}.json: "source", "saved_source_folder" and "cases" (quiz records; those with "choices" are the atlas's self-test questions, the rest are a random sample of atlas figures). Before answering the resident sees specimen, organ_system, preparation, stain, clinical_history, question and the options; after answering, answer_category (within reporting_system), answer_diagnosis, the image caption and discussion.
2. Find each record's source page in saved_source_folder (list the folder first; file names follow the site's URLs or item numbers; grep for the image file name in images[0].original_url, the figure number or a phrase of the caption). If you cannot find a page for a record, set source_found to false and review internal consistency only.
3. For each record check: that caption, diagnosis, category, specimen, preparation, stain and history agree with the page and belong to this image; for self-test records that the keyed answer is the one the site gives; that answer_category is the right category of the reporting system for what the page says; that nothing shown before the answer gives the answer away; and that the content is accurate and current against ${STANDARDS}.
4. ${FINDING_FORMAT}
   Also list under "verify_externally" any specific question that deserves a check against the literature.
5. Write your result as JSON to ${RES}/${name}.json:
{"cases":[{"id":"...","source_found":true,"findings":[...],"verify_externally":[]}]}
One entry per record, with an empty findings list when it is sound. If the same systematic problem affects many records, report it on each affected record you checked and say in the summary that it is systematic.

${FINISH(name)} shard = "${name}", n_items = number of records, n_flagged = number of findings with severity high or medium, summary = one or two sentences.`

const verify = name => `${INTRO}

Task: you are the independent second reviewer of audit findings. A first reviewer compared quiz records with their sources and wrote findings to ${RES}/${name}.json (work list: ${SH}/${name}.json, which names the saved source files). Decide, for every finding of severity "high" or "medium", whether it is real.

For each such finding (identified by the case id and n = its 0-based position in that case's findings list):
- Re-open the source yourself and check the claim. Do not take the first reviewer's quote on trust.
- Be sceptical. "confirmed" only if the source (or, for medical claims, the current standard, which you must be confident of: ${STANDARDS}) clearly supports the finding. "rejected" if it does not, or if the record is in fact acceptable. "modified" if there is a real problem but the first reviewer's description or suggested value is wrong.
- final_value: the exact replacement text for the field if the finding is confirmed or modified and a replacement is clear, else "".
- note: one sentence of justification.

Write JSON to ${RES}/${name}.verify.json: {"verdicts":[{"id":"...","n":0,"verdict":"confirmed","final_value":"","note":"..."}]} with one verdict for every high or medium finding.
Then run:  ${CHECK} ${name} --verify
Fix and re-run until it prints OK. Finally return the structured result: shard = "${name}", n_items = number of verdicts, n_flagged = number confirmed or modified, summary = one or two sentences.`

const mapTable = name => `${INTRO}

Task: review how the atlas sources' categories were normalised for the quiz.

1. Read ${SH}/${name}.json: "rows". Each row is one distinct combination found in the atlas records: source, reporting_system, category_as_in_source, category_in_quiz (our normalised label: it is the option the resident must pick among that system's categories), diagnosis (shown after the answer), n (records), example_ids and example_caption.
   The option lists are: Bethesda (cervical): Unsatisfactory for evaluation; NILM; NILM: endometrial cells (age threshold); ASC-US; ASC-H; LSIL; HSIL; Squamous cell carcinoma; Atypical glandular cells (AGC); Adenocarcinoma in situ (AIS); Adenocarcinoma; Other malignant neoplasm. Bethesda (thyroid): I. Nondiagnostic; II. Benign; III. AUS; IV. Follicular neoplasm; V. Suspicious for malignancy; VI. Malignant. Milan: I. Non-diagnostic; II. Non-neoplastic; III. AUS; IVA. Benign neoplasm; IVB. SUMP; V. Suspicious for malignancy; VI. Malignant. Paris: Non-diagnostic; Negative for HGUC (NHGUC); Atypical urothelial cells (AUC); Suspicious for HGUC (SHGUC); HGUC; Low-grade urothelial neoplasm (LGUN); Other malignancies. Other systems appear as written.
2. Report only rows with a problem:
   - category_in_quiz is not the right category of that reporting system for this source category and diagnosis (the normalisation was done with keyword rules, so look for mis-bucketing: glandular atypia against adenocarcinoma, endometrial cells, organisms and reactive changes, benign neoplasm against SUMP, suspicious against malignant, negative against low-grade neoplasm, and so on);
   - the row has no reporting_system or category although the diagnosis clearly belongs to one of the systems above (say which category), or has a category that the system does not use any more under ${STANDARDS};
   - the diagnosis is unusable as a reference answer (a figure number, a fragment, only a description of a normal finding, truncated) or uses outdated or wrong terminology;
   - anything medically wrong.
3. Write JSON to ${RES}/${name}.json: {"problems":[{"example_ids":["..."],"source":"...","reporting_system":"...","category_as_in_source":"...","category_in_quiz":"...","diagnosis":"...","severity":"high|medium|low","problem":"...","suggested_category":"","suggested_diagnosis":""}]}
   Copy example_ids, source, reporting_system, category_as_in_source, category_in_quiz and diagnosis from the row unchanged (null stays null). severity high = the resident would be marked wrong for a right answer.

${FINISH(name)} shard = "${name}", n_items = number of rows reviewed, n_flagged = number of problem rows, summary = one or two sentences.`

const CODE = {
  logic: `correctness bugs. Read ${ROOT}/quiz.html, ${ROOT}/tools/build_quiz_data.py, ${ROOT}/tools/package_bundle.py and ${ROOT}/tools/make_demo.py in full. Look for: scoring and state errors (multiple-answer questions, cases with no category, skip, retry, resume), statistics and confusion-matrix errors, CSV export, keyboard shortcuts firing while typing, pan/zoom faults on touch devices, storage failures, and above all errors in build_quiz_data.py that would key the wrong answer: norm_choices() matching the wrong option, and CANON keyword rules that put a category string in the wrong bucket (prove each with a concrete input by running a short Python snippet that imports the functions; ${ROOT}/cases.js has the built data to test against).`,
  integrity: `ways a resident could see or infer the answer before committing, and what stands between this page and a fair leaderboard. Read ${ROOT}/quiz.html and ${ROOT}/tools/build_quiz_data.py in full and inspect ${ROOT}/cases.js (first line is window.CASES = [...]). Consider: what is in the DOM, alt text, titles or link targets before the answer; image file names and the "open original" link; captions; the source name; the order of images and of options; thumbnails; right-click, long-press, drag and save of images; the answer key sitting in cases.js; retries and self-grading; timing. For each, say how it leaks and the smallest fix.`,
}
const code = lens => `${INTRO}

Task: code review of the quiz page and its build scripts, for ${CODE[lens]}
You may run read-only experiments (python3 -I, node, the pre-installed Playwright with chromium) but write scratch files only in a scratch folder outside the project.
Write JSON to ${RES}/code_${lens}.json: {"findings":[{"file":"quiz.html","line":123,"severity":"high|medium|low","summary":"...","failure_scenario":"concrete input or steps -> wrong result","fix":"..."}]}
Report only problems you have confirmed by reading the code or running it.
Then run:  ${CHECK} code_${lens}
Fix and re-run until it prints OK. Finally return the structured result: shard = "code_${lens}", n_items = number of findings, n_flagged = number of high or medium findings, summary = one or two sentences.`

const A = args || {}
const items = [
  ...(A.vis_atlas || []).map(n => ({ kind: 'vis_atlas', name: n, phase: 'Images', model: 'sonnet', prompt: visAtlas(n) })),
  ...(A.vis_case || []).map(n => ({ kind: 'vis_case', name: n, phase: 'Cases', model: 'sonnet', prompt: visCase(n) })),
  ...(A.acc || []).map(n => ({ kind: 'acc', name: n, phase: 'Accuracy', model: 'opus', prompt: acc(n) })),
  ...(A.spot || []).map(n => ({ kind: 'spot', name: n, phase: 'Tables', model: 'opus', prompt: spot(n) })),
  ...(A.map || []).map(n => ({ kind: 'map', name: n, phase: 'Tables', model: 'opus', prompt: mapTable(n) })),
  ...(A.code || []).map(n => ({ kind: 'code', name: 'code_' + n, phase: 'Tables', model: 'opus', prompt: code(n) })),
]
log(`${items.length} review tasks`)

const out = await pipeline(items,
  it => agent(it.prompt, { label: it.name, phase: it.phase, model: it.model, schema: RET }),
  async (r, it) => {
    if (!r) return { shard: it.name, failed: true }
    if ((it.kind === 'acc' || it.kind === 'spot') && r.n_flagged > 0) {
      const v = await agent(verify(it.name), { label: 'verify ' + it.name, phase: 'Verify', model: 'opus', schema: RET })
      return { ...r, verify: v ? { validated: v.validated, confirmed: v.n_flagged, of: v.n_items, summary: v.summary } : { failed: true } }
    }
    return r
  })

const done = out.filter(Boolean)
return { tasks: items.length, failed: out.map((r, i) => (!r || r.failed || !r.validated) ? items[i].name : null).filter(Boolean), results: done }
