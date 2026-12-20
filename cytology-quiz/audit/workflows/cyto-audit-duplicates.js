export const meta = {
  name: 'cyto-audit-duplicates',
  description: 'Decide which record keeps a picture that two quiz records share with different diagnoses',
  phases: [{ title: 'Duplicates', detail: 'Opus: one ruling per shared picture' }],
}
const ROOT = '/home/user/Stoipath/cytology-quiz'
const RET = { type: 'object', properties: { validated: { type: 'boolean' }, n_groups: { type: 'integer' }, n_conflicts: { type: 'integer' }, summary: { type: 'string' } },
  required: ['validated', 'n_groups', 'n_conflicts', 'summary'] }
const prompt = half => `You are helping clean the data of a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is ${ROOT}/.cache/audit/results/dup_${half}.json.

Background. The quiz shows a resident one record at a time: a microscopic image, then they type a diagnosis and pick a reporting category, then they see the reference diagnosis, caption and discussion. A check of file contents found pictures that are byte-for-byte identical in two different records whose reference diagnoses differ. Showing the same picture twice is pointless, and where the diagnoses really conflict one record is wrong. For each such picture you decide which ONE record keeps it; the other record loses the picture (and is left out of the quiz if it has no other picture).

1. Read the work list ${ROOT}/.cache/audit/shards/dup.json: "groups", each with "keys" (the image keys that share one picture), "image_file" (open it with the Read tool) and "records" (for each key: id, source, site, specimen, stain, reporting system, category, reference diagnosis, the caption of this image, the start of the discussion, how many images the record has, whether the record carries the source's own multiple-choice question). Work on the groups at positions ${half === 'a' ? '0 to 19' : '20 onward'} of the list (counting from 0) and ignore the others.
2. For each of your groups:
   - Decide whether the diagnoses are really in conflict or are the same finding worded differently (a category-level answer such as "Negative for high-grade urothelial carcinoma" against a specific one such as "Umbrella cells"; a section heading against a caption).
   - When they are the same finding: keep the record that makes the better quiz item. Prefer a record that carries the source's own multiple-choice question and explanation; otherwise the one whose diagnosis and caption are more specific and complete. A record whose diagnosis is only a section heading ("Evaluation of the specimen", "Specific infections of the cervix") is the worse one.
   - When they conflict: open the image and decide which diagnosis the picture actually shows, using the captions too (a caption that describes what is visible is strong evidence; one that does not fit the picture means that record was given the wrong image). Keep the record that is right. If neither diagnosis fits the picture, or you cannot tell, keep neither.
3. Write JSON to ${ROOT}/.cache/audit/results/dup_${half}.json:
{"groups":[{"keys":["...","..."],      // exactly as in the work list
            "keep":"<one of the keys, or \\"\\" for neither>",
            "wrong":["<record id>"],    // ids of records in this group whose diagnosis does not match this picture (they were given the wrong image); [] when it is only a matter of wording
            "note":"one line: why"}]}
Then return the structured result: validated = true once the file is written and holds one entry for each of your groups, n_groups = how many you ruled on, n_conflicts = how many had a real conflict, summary = two sentences.`
const out = await parallel(['a', 'b'].map(h => () => agent(prompt(h), { label: 'dup_' + h, phase: 'Duplicates', model: 'opus', schema: RET })))
return out
