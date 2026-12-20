export const meta = {
  name: 'cyto-crop-check',
  description: 'Second look at the cropped cytology panels before they are shown as pre-answer images',
  phases: [ { title: 'Crops', detail: 'Sonnet: classify every crop on contact sheets' } ],
}
const ROOT = '/home/user/Stoipath/cytology-quiz'
const SH = `${ROOT}/.cache/audit/shards`
const RES = `${ROOT}/.cache/audit/results`
const CHECK = `python3 -I ${ROOT}/tools/audit_check_result.py`
const RET = { type: 'object', properties: {
  shard: { type: 'string' }, validated: { type: 'boolean', description: 'true only if the check script printed OK' },
  n_items: { type: 'integer' }, n_flagged: { type: 'integer' }, summary: { type: 'string' } },
  required: ['shard', 'validated', 'n_items', 'n_flagged', 'summary'] }
const prompt = name => `You are helping audit a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is your result file under ${RES}/.

Background. The tiles you will see were cut out of larger multi-panel figures by a script, from boxes another reviewer drew. Each crop is meant to be ONE plain cytology picture (cells on a smear, liquid-based preparation, cytospin or touch preparation) or ONE H&E cell-block section, which a resident will be shown BEFORE answering. A crop must not give the answer away. You are the independent check: judge only what you see in each crop.

1. Read the work list ${SH}/${name}.json: "sheets", a list of {sheet, images:[{key, full_size_file}]}.
2. Open every "sheet" with the Read tool (JPEG). A sheet is a 3x3 grid of up to 9 crops; the yellow text above a tile is that crop's key (we added it; it is not part of the crop). Open a crop's full_size_file whenever the tile is too small to judge, you suspect printed words, or you are unsure whether an inset or a strip along an edge belongs to another panel.
3. For every crop report:
- kind: one of
    cytology: dispersed cells and cell groups on a slide, routine stain.
    cell_block: H&E section of a cell block (fragments and clusters of cells in a section, no organised tissue architecture).
    histology: tissue section with architecture (biopsy, resection).
    ihc_special: immunostain (brown or red chromogen on a pale counterstain), special stain (mucicarmine, PAS, GMS, Ziehl-Neelsen, Congo red, iron and similar), FISH or in-situ hybridisation, on any preparation.
    radiology, gross_clinical, diagram_text, other: as named.
    composite_mixed: the crop contains more than one kind from this list: for example a cytology picture with an immunostain or histology inset, or a strip of a neighbouring histology or immunostain panel along one edge.
- panels: how many separate pictures the crop contains (1 for a single picture; an inset counts as a panel; a strip of a neighbouring panel counts).
- stain: pap | romanowsky | he | ihc | special | other | na.
- overlay: "none"; "marks" (only arrows, arrowheads, circles, a panel letter or number, a scale bar or a magnification); "text_label" (any other printed words, abbreviations or numbers inside the crop: caption text, stain or antibody names, diagnoses, cell or structure names, slide or case numbers, watermarks).
- overlay_text: the printed words, transcribed (empty string if none).
- issue: empty string if the crop is a fair picture to interpret. Otherwise a few words: "cut off" (the box clearly misses most of the picture or slices through it), "strip of neighbouring panel", "caption text included", "very low resolution", "badly out of focus", "mostly blank", "not cytology".
4. Write JSON to ${RES}/${name}.json:
{"images":[{"key":"...","kind":"...","panels":1,"stain":"...","overlay":"...","overlay_text":"","issue":""}]}
Exactly one entry for every key in the work list.

Then run:  ${CHECK} ${name}
Fix your result file and re-run until it prints OK. Finally return the structured result: shard = "${name}", n_items = number of crops, n_flagged = number of crops that are not kind cytology or cell_block, or have overlay text_label, or have a non-empty issue, summary = one or two sentences.`
const names = args || []
const out = await pipeline(names, n => agent(prompt(n), { label: n, phase: 'Crops', model: 'sonnet', schema: RET }))
return { tasks: names.length, failed: out.map((r, i) => (!r || !r.validated) ? names[i] : null).filter(Boolean), results: out.filter(Boolean) }
