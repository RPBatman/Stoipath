export const meta = {
  name: 'cyto-panels',
  description: 'Locate the cytology panels inside mixed multi-panel figures so they can be cropped out',
  phases: [ { title: 'Panels', detail: 'Sonnet: panel boxes for each mixed figure' } ],
}
const ROOT = '/home/user/Stoipath/cytology-quiz'
const SH = `${ROOT}/.cache/audit/shards`
const RES = `${ROOT}/.cache/audit/results`
const CHECK = `python3 -I ${ROOT}/tools/audit_check_result.py`
const RET = { type: 'object', properties: {
  shard: { type: 'string' }, validated: { type: 'boolean', description: 'true only if the check script printed OK' },
  n_items: { type: 'integer' }, n_flagged: { type: 'integer' }, summary: { type: 'string' } },
  required: ['shard', 'validated', 'n_items', 'n_flagged', 'summary'] }

const prompt = name => `You are helping prepare a cytopathology self-assessment quiz for pathology residents. Project folder: ${ROOT}.
Do not modify, create or delete any project file. The only file you write is your result file under ${RES}/.

Background. Before answering, a resident may only see plain cytology: cells on a smear, liquid-based preparation, cytospin or touch preparation, or an H&E section of a cell block. Many figures in our data are multi-panel plates that put cytology next to histology, immunostains or imaging, and some are slide screenshots with a caption printed under the picture. We hold those figures back until the answer. Your job is to say exactly where the usable cytology panels are, so that we can cut them out and show them before the answer.

1. Read the work list ${SH}/${name}.json: "images", each with key, preview, full_size_file, width, height and caption (the source's caption for the whole figure; it may be missing or belong to a different figure).
2. Open every "preview" with the Read tool. The preview is the figure with a yellow ruler added along the top and the left edge: the ruler runs from 0 to 100 and gives positions as a percentage of the figure's width (top ruler) and height (left ruler). The yellow margins are not part of the figure.
3. For each figure list EVERY panel (a figure that is a single picture with a printed caption has one panel: the picture without the caption). For each panel give:
   - label: the panel's printed letter or number if it has one, else its position ("top left").
   - kind: cytology | cell_block | histology | ihc_special | radiology | gross_clinical | diagram_text | other.
       cytology: dispersed cells and cell groups on a slide (smear, liquid-based, cytospin, touch preparation), any routine stain (Papanicolaou, Diff-Quik/Giemsa/MGG, H&E-stained smear).
       cell_block: H&E section of a cell block (fragments and clusters of cells in a section, no organised tissue architecture).
       histology: tissue section with architecture (biopsy, resection). ihc_special: immunostain (brown or red chromogen), special stain (mucicarmine, PAS, GMS, Ziehl-Neelsen, Congo red and so on), FISH or in-situ hybridisation, on any preparation, including on a smear or cell block.
       If you cannot tell whether a panel is cytology or histology, call it histology.
   - box: [x0, y0, x1, y1], the panel's left, top, right and bottom edges read off the rulers, as numbers from 0 to 100 (one decimal is enough). Put the edges on the panel's own borders. A panel with an inset: if the inset is the same kind of preparation (a higher-power view of the same smear) keep the whole panel as one box; if the inset is something else (an immunostain, histology, a diagram), shrink the box so that it leaves the inset out, even if that loses part of the panel. Leave out any caption, title or legend printed beside or under the picture.
   - use: true only if this box, cut out on its own, would be a fair pre-answer image: kind cytology or cell_block; nothing printed inside the box except a panel letter, arrows, circles or a scale bar (no words, no stain or antibody names, no diagnosis); reasonably large and in focus; and the caption does not say the panel comes from a different patient or shows a comparison entity. Otherwise false.
   - note: a few words when use is false or the box is uncertain, else "".
   Look at the full_size_file when the preview is too small to judge a panel.
4. Write JSON to ${RES}/${name}.json:
{"images":[{"key":"...","panels":[{"label":"A","kind":"cytology","box":[0.5,0.5,49.6,49.7],"use":true,"note":""}]}]}
Exactly one entry for every key in the work list (an empty "panels" list is not allowed: every figure has at least one panel).

Then run:  ${CHECK} ${name}
Fix your result file and re-run until it prints OK. Finally return the structured result: shard = "${name}", n_items = number of figures, n_flagged = number of panels with use true, summary = one or two sentences.`

const names = args || []
log(`${names.length} work lists`)
const out = await pipeline(names, n => agent(prompt(n), { label: n, phase: 'Panels', model: 'sonnet', schema: RET }))
return { tasks: names.length, failed: out.map((r, i) => (!r || !r.validated) ? names[i] : null).filter(Boolean), results: out.filter(Boolean) }
