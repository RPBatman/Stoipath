export const meta = {
  name: 'cyto-audit-factcheck',
  description: 'Fact-check the correction notes, changed answer keys and changed categories the audit adds to the quiz',
  phases: [{ title: 'Fact check', detail: 'Opus with PubMed: one verdict per added claim' }],
}
const ROOT = '/home/user/Stoipath/cytology-quiz'
const CHECK = `python3 -I ${ROOT}/tools/audit_check_result.py`
const RET = { type: 'object', properties: {
  shard: { type: 'string' }, validated: { type: 'boolean', description: 'true only if the check script printed OK' },
  n_items: { type: 'integer' }, n_changed: { type: 'integer' }, used_pubmed: { type: 'boolean' }, summary: { type: 'string' } },
  required: ['shard', 'validated', 'n_items', 'n_changed', 'used_pubmed', 'summary'] }
const prompt = name => `You are the fact checker for a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is ${ROOT}/.cache/audit/results/${name}.json.

Background. The quiz was built from published teaching cases and atlases and then audited. The audit changed three kinds of things that residents will now read as fact, and each needs an independent check before it ships:
- "note": a short correction shown to residents after a case's discussion, written because reviewers judged the source's teaching wrong or out of date (a threshold, an entity name, a grading scheme, a marker).
- "key": the correct option(s) of one of the source's multiple-choice questions were changed, so the quiz now disagrees with the source's own answer key.
- "category": a reporting-system category the source stated was replaced by another.
A wrong correction is worse than none: it would teach residents an error under the label of a correction. So hold each item to this standard: it stays only if it is right by current standards (WHO Classification of Tumours 5th edition; Bethesda cervical 2014 and thyroid 3rd edition 2023; Milan 2nd edition 2023; Paris 2nd edition 2022; International System for Serous Fluid Cytopathology; WHO Reporting Systems for lung and pancreaticobiliary cytopathology 2022; IAC Yokohama; Sydney) and you are confident of it.

1. Read the work list ${ROOT}/.cache/audit/shards/${name}.json: "items". Every item has "item" (its id), "kind", and context about the case: site, specimen, reference_diagnosis, the source's own wording of the diagnosis, reporting system and category, the start of the source's discussion, the review findings that were upheld for the case, and the audit log line. A note has "claim" (the note text). A key has "question", "options", "key_in_source" and "key_now" (letters). A category has "category_in_source" and "category_now".
2. Check each item on its own merits. Do not take the reviewers' findings as proof: they are the claim under test. Work out what the correct current fact is, then compare.
   - Use the PubMed tools when a claim can be checked against the literature (numbers, thresholds, frequencies, marker expression, classification changes). Find them with ToolSearch (query "PubMed"), search with specific terms, and read the abstract of what you cite. Send only medical search terms to PubMed, nothing about this project. If the tools are not available, say so in your returned summary and rely on what you know, lowering your confidence where you would have wanted a reference.
   - For a note, check every statement in it, not only the main one. Check also that it is about the right entity and site for this case and that it does not contradict the reference diagnosis or category shown for the case.
   - For a key, decide which option(s) a well-informed cytopathologist would accept today. The source's key should stand unless it is clearly wrong or a second option is clearly also correct.
   - For a category, decide which category the cytology shown and described supports under the named system.
3. Give one verdict per item:
{"item": "<id from the work list>",
 "verdict": "keep" | "revise" | "drop",
     // note: keep = accurate as written; revise = the point is right but the wording, number or name needs fixing; drop = wrong, unsupported, misleading, trivial, or not worth a resident's attention
     // key: keep = the changed key is right; revise = a different key is right; drop = go back to the source's key
     // category: keep = the new category is right; drop = go back to the source's category; revise = neither, explain in basis
 "text": "",          // note + revise: the corrected note, at most two sentences, plain and specific, written for a resident (no reference to reviewers or to this audit). key + revise: the correct letters, e.g. "B" or "A,C". Otherwise "".
 "confidence": "high" | "medium" | "low",   // in your verdict. Use high only when you would sign it out.
 "basis": "what you checked it against: the classification or guideline and edition, or a paper with its PMID, in one or two sentences",
 "ask": ""            // if confidence is not high: one self-contained question that an evidence-search tool for clinicians could answer to settle it (name the entity, the specimen and the exact point in doubt; do not mention this quiz). "" when confidence is high.
}
   Prefer "drop" to a hedged note. A note that only restates a name change everyone knows is still worth keeping if residents meet the old name in the source text.
4. Write JSON to ${ROOT}/.cache/audit/results/${name}.json: {"items":[ ...one verdict per item, in the work list's order... ]}.
Then run:  ${CHECK} ${name}
Fix your result file and re-run until it prints OK. Finally return the structured result: shard = "${name}", n_items, n_changed = number of items with verdict revise or drop, used_pubmed, summary = two sentences.`
const names = args.shards
log(`${names.length} work lists`)
const out = await pipeline(names, n => agent(prompt(n), { label: n, phase: 'Fact check', model: 'opus', schema: RET }))
return { failed: out.map((r, i) => (!r || !r.validated) ? names[i] : null).filter(Boolean), results: out.filter(Boolean) }
