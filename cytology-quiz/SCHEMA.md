# Case record schema (one JSON object per line in `data/<source>/cases.jsonl`)

```json
{
  "id": "bwisc-0001",                 // unique; prefix per source: bwisc-, psatlas-, pscotm-
  "source": "bethesda_cervical",      // bethesda_cervical | papsoc_atlas | papsoc_cotm
  "source_url": "https://...",        // page the case was taken from
  "organ_system": "Gynecologic",      // Gynecologic, Thyroid, Salivary, Urine, Lung, Pancreas, Lymph node, Serous effusion, Breast, Soft tissue, ...
  "reporting_system": "Bethesda (cervical)", // Bethesda (cervical|thyroid), Milan, Paris, Papanicolaou Society (pancreaticobiliary|respiratory), IAC Yokohama, International System (serous fluid), none
  "specimen": "Cervical Pap test",    // as stated, or null
  "preparation": "ThinPrep",          // ThinPrep, SurePath, conventional smear, Diff-Quik, cell block, ... or null
  "stain": "Papanicolaou",            // or null
  "clinical_history": "...",          // text shown to the resident BEFORE answering; null if none
  "question": "...",                  // optional prompt in the source's own words, else null
  "answer_category": "HSIL",          // the reporting-system category (the thing a resident must name), or null
  "answer_diagnosis": "...",          // specific diagnosis / final interpretation
  "discussion": "...",                // teaching text shown AFTER answering (key features, differential, follow-up)
  "images": [
    {
      "file": "images/bwisc-0001_1.jpg",   // path relative to data/<source>/
      "original_url": "https://...",       // the largest version the site serves (never a thumbnail)
      "width": 1200, "height": 900,
      "caption": "..."                     // caption text; may reveal the answer
    }
  ],
  "credit": "Image courtesy of ..., The Bethesda System online atlas (bethesda.soc.wisc.edu)",
  "retrieved": "2026-12-06"
}
```

Rules:
- Text fields hold plain text (HTML stripped, whitespace collapsed). Unknown = null, never invented.
- Captions or titles that give away the answer stay in `caption` / `answer_*`; `clinical_history` and `question` must not reveal the answer.
- Always store the largest image the site offers (check for full-size links, `normal_`/`thumb_` prefixes, srcset, lightbox targets).
