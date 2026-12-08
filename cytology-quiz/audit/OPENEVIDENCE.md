# Questions the fact check could not settle

Each item is a statement the audit added or changed and could support only with medium confidence from PubMed. The question is worded so that it can be pasted as it stands into a clinical evidence tool such as OpenEvidence. “Now” says what the quiz does until the answer is known. To apply an answer, add a ruling to `audit/evidence.json` (`key:<case>:<question index>`, `category:<case>` or `note:<case>`), then run `tools/audit_apply.py`, `tools/audit_report.py` and `tools/build_quiz_data.py`.

No question is open.

## Settled

Answers from a clinical evidence tool (OpenEvidence) to the 34 questions of OPENEVIDENCE.md, supplied by the project owner on 8 December 2026 as 'Cytopathology Quiz Fact Check: Answers to the 34 Questions'. Short citations are first author and year as given there. The rulings are in `audit/evidence.json`.

Several answers rest on papers that quote the classification books, not on the books themselves (Milan 2nd edition: cj-20-22; WHO lung reporting system: jhu-03; Bethesda 2014: iarc-00019353; WHO-HAEM5 and ICC 2022: cj-08-17; WHO soft tissue 5th edition: cj-15-09, cj-20-10; WHO breast 5th edition: cj-17-04, iarcbr-case-AEA; WHO kidney: pscotm-2009-09; ACR on radial scar: pscotm-2012-06; ESMO on LCNEC: pscotm-2006-11). The notes do not quote those books; check the book before one does.

| Case | What | Decision | Basis | Sources |
|---|---|---|---|---|
| `cj-18-01` | answer key | question 1: key A/B | HMB45, S100 and Melan-A do not separate melanotic medullary carcinoma from melanoma; calcitonin, CEA and neuroendocrine markers do, and they are shown only after the answer. Both readings stay accepted. | Brzezinska 2023; Rai 2024; Singh K 2008; Wells 2015 |
| `cj-20-22` | answer key | question 1: key D | SUMP (IVB): IVA is reserved for benign neoplasms that meet the criteria of a specific entity. 'Neoplasm: Benign' is no longer accepted. | Pusztaszeri 2023; Pedrosa 2026; Xia 2024; Viswanathan 2021 |
| `jhu-03` | answer key | question 1: key F | Carcinoid tumour: no atypical criterion is present, and typical versus atypical is not assigned on cytology. The source's key stands. | Pelosi and Travis 2024; Reuling 2022; Singh S 2020 |
| `jhu-26` | answer key | question 1: key B/C | GIST and leiomyoma are not reliably separated on smears; CD117/DOG1 against desmin/SMA on cell block is required, and it is shown only after the answer. Both stay accepted. | McHugh 2021; Mousavi 2024; Sharzehi 2022 |
| `pscotm-2009-09` | answer key | question 4: key A/C | No consensus on the cell of origin; neither a proximal nor a distal origin can be the sole key. Both stay accepted. | Paner 2006; Kuehn 2007; Arora 2018; Shen 2007 |
| `pscotm-2010-06` | answer key | question 3: key A/B | Every acinic cell carcinoma is malignant, so 'always malignant' is true; the source's own key (the cytological picture) is true as well. | Masalunga 2026; Cavaliere 2020; Zurek 2023; Seifert and Sobin 1992 |
| `pscotm-2012-09` | answer key | question 4: key D | Nuclear beta-catenin (about 15-25% of cases) is positive less often than chromogranin (scattered cells in about a third), so beta-catenin is the stain most likely to be negative. The source's key stands. | Tihy 2026; Li C 2025; Klimstra 1994; Hoorens 1993 |
| `pscotm-2024-06` | answer key | question 3: key A/B | No single proportion: knee or hip cases range from 0 of 10 to 4 of 6 across series. Both stay accepted. | Bertoni 1997; Li CF 2008; Al-Ibraheemi 2019; Nakayama 2018 |
| `pscotm-2024-12` | answer key | question 2: key D/E | Mild pleomorphism with mitotic activity is an occasional finding, not a key feature of schwannoma; blunt-ended nuclei are not one either. Both answers to the 'NOT a key characteristic' question stay accepted. | Domanski 2006; Chebib 2015; Resnick 1997 |
| `iarc-00019353` | category | category NILM, ASC-H also accepted | NILM: ASC-H rests on high-power nuclear features, which this cluster lacks. ASC-H, under which the atlas files the picture, stays accepted as a judgement call. | Solomon 2002; Pang 2025; Alli and Ali 2003; Stoler and Schiffman 2001 |
| `cj-20-22` | category | category IVB. SUMP, no other accepted | SUMP (IVB) only; IVA is no longer accepted. | Pusztaszeri 2023; Pedrosa 2026; Xia 2024; Viswanathan 2021 |
| `bwisc-0267` | note | note shown, reworded | Shown with the wording that the term is no longer recommended. | McCluggage 2022; Herrera Ortiz 2026 |
| `cj-08-17` | note | note shown, reworded | Shown; it does not claim that the classifications mandate one label. | Taylor 2020; Nichols 1990; Hartmann 2000; Estey and Dohner 2006 |
| `cj-13-12` | note | note shown, reworded | Shown; it gives 2017. | Nishida 2023; Nakaguro 2020; Ripamonti 2021; Seethala 2024 |
| `cj-14-14` | note | note shown, reworded | Shown. | Hornick and Fletcher 2003; Gleason and Fletcher 2007; Wang L 2022 |
| `cj-14-25` | note | note shown, reworded | Shown; it gives the calcaneus and notes the conflict. | Dhillon and Nagi 2002; Dhillon and Tuli 2001; Prakash 2015; Gursu 2014 |
| `cj-15-09` | note | note shown, reworded | Shown, reworded: the tumour is not coded as intermediate only. | Zhang 2023; Tsuchida 2026; Anderson and Doyle 2021; Janik 2023 |
| `cj-17-04` | note | note shown, reworded | The longer note first drafted stays unshown (held as written: perineural invasion was found in 5 of 13 and 2 of 11 breast cases, so 'rare' overstates, and the WHO attribution was not confirmed). This short note on the double key of question 3 replaces it; written by the audit from the same evidence and the source's own text. | Ji 2022; Huang 2021; Ju 2016 |
| `cj-18-01` | note | note shown, reworded | Shown, reworded; no frequencies beyond the case reports. | Brzezinska 2023; Rai 2024; Singh K 2008; Wells 2015 |
| `cj-18-15` | note | note shown as written | Shown as written. | Marcelis 2026; Smith 1996; Creytens 2020 |
| `cj-20-10` | note | note shown, reworded | Shown, reworded from 'WHO accepts' to 'published validation supports'. | Folpe 2022; Baranov 2020; Kosemehmetoglu 2009; Wang AX 2025 |
| `cj-20-17` | note | note shown, reworded | Shown with the caveat that staphylococci can be secondary. | Barreto 2018; Mitchell KB 2026; Gautam 2026 |
| `cj-20-38` | note | note shown, reworded | Shown, reworded to the supported report form. | Pelosi and Travis 2024; Vocino Trucco 2024; Kasajima 2026; Beasley 2026 |
| `iarcbr-case-ABA` | note | note shown as written | Shown as written. | Wong 2021; De Rosa 2020 |
| `iarcbr-case-AEA` | note | note shown, reworded | Shown; the ages are cited from series, not from the WHO text. | Kulka 2022; Ko 2017; Liu 2025; Schnitt 2022; Nassar H 2006 |
| `iarc-00019353` | note | note shown as written | Shown as written; it agrees with NILM. | Solomon 2002; Pang 2025; Alli and Ali 2003; Stoler and Schiffman 2001 |
| `jhu-39` | note | note shown, reworded | Shown, reworded: low-grade tumours are not the more frequent. | Kamat 2016; Leyderman 2025; Nielsen 2014; Colla Ruvolo 2022 |
| `psatlas-0451` | note | note shown, reworded | Shown, limited to the plasmacytoid picture. | Derringer 2000; Sharma 2016; Suzuki 2019; Carlsen 2023 |
| `pscotm-2006-11` | note | note shown, reworded | Shown, with the statement that the subsets do not guide treatment. | Williams and Vivero 2022; Derks 2018; Zhuo 2020; Nassar AH 2025 |
| `pscotm-2009-09` | note | note shown, reworded | Shown, reworded: 'uncertain' is supported, 'favours proximal' is not. | Paner 2006; Kuehn 2007; Arora 2018; Shen 2007 |
| `pscotm-2012-06` | note | note shown, reworded | Shown for the rates and the NHSBSP guidance only. | Farshid and Buckley 2019; Delgado Casanova 2026; Quinn 2020; Elfgen 2023 |
| `pscotm-2012-09` | note | note shown, reworded | Shown, reworded: nuclear beta-catenin about 15-25%. | Tihy 2026; Li C 2025; Klimstra 1994; Hoorens 1993 |
| `pscotm-2026-04` | note | note shown, reworded | Shown as a qualitative note; no percentage is given. | Carter 2007; Mitchell CM 2011; Hurnik 2019; Grillo 2022 |
| `peir-lib-22860` | note | note shown, reworded | Shown, with the series that found T-lymphoblastic lymphoma first. | Habeshaw 1979; Garvin 1980; Weisenburger 1981; Vega 2006; Patel 2019 |
| `jhu-03` | note | note shown, reworded | Reworded so that it does not quote the WHO lung reporting system, whose wording was not confirmed. | Pelosi and Travis 2024; Reuling 2022; Singh S 2020 |
| `pscotm-2024-06` | note | note shown, written for this ruling | A note for the reader on the double key of question 3; written by the audit from the evidence given under key:pscotm-2024-06:2. | Bertoni 1997; Li CF 2008; Al-Ibraheemi 2019; Nakayama 2018 |
| `pscotm-2024-12` | note | note shown, written for this ruling | A note for the reader on the double key of question 2; written by the audit from the evidence given under key:pscotm-2024-12:1. | Domanski 2006; Chebib 2015; Resnick 1997 |
