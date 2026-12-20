# Sources: what was taken, on what terms

Collected 2026-12-06/07. The images and case text are the property of the sources listed below. They are copied here only
for private educational use by residents and are not redistributed in git. Check each source's terms before you share
a bundle outside your own training programme. Several sources need written permission for that; they are marked ⚠.

`quiz` means the cases appear in the quiz with their images. `link-only` means only the title, diagnosis and URL are
kept, and the case opens on the original site.

## Society sites

| Source (key) | What it is | Captured | Terms seen |
|---|---|---|---|
| Papanicolaou Society of Cytopathology: image atlas (`papsoc_atlas`) | Bethesda thyroid atlas, all 6 categories | quiz: 316 images as full-size originals; 18 histology images excluded | "may be freely used for education" with credit to PSC and TBSRTC |
| Papanicolaou Society: Case of the Month (`papsoc_cotm`) | 2002–2026 monthly cases with history, multiple-choice questions and discussion | quiz: 102 cases, 620 images; 75 cases have the source's own questions | No reuse statement; credited per case |
| ASC / UW–Madison: Bethesda cervical atlas (`bethesda_cervical`) | Online atlas of TBSRCC and the self-test | quiz: 426 records (all 409 atlas items, 21 self-test cases; 4 with no image); no unlisted item IDs exist | ⚠ © UW Board of Regents / ASC; no reuse terms |
| ASC / UW–Madison: Paris atlas (`wisc_paris`) | Paris System atlas and the PIRST self-test | quiz: 122 images (105 figures, 24 self-test); 7 have no image on the site | ⚠ © UW Board of Regents / ASC |
| ASC / UW–Madison: Milan atlas (`wisc_milan`) | Milan System atlas and the MIRST self-test | quiz: 205 (181 figures, 24 self-test) | ⚠ © UW Board of Regents / ASC |
| International Academy of Cytology (`iac`) | CytoQuiz 2026: history, multiple-choice questions and answer percentages | quiz: 24 cases, 92 images (up to 4296 px) | No reuse statement; contributors credited |
| European Federation of Cytology Societies (`efcs`) | (Young) EFCS Case of the Month, 2025–26 | quiz: 9 cases, 87 images (some taken from the case PDFs) | No statement found |
| Eurocytology, EFCS e-learning (`eurocytology`) | Training packages: cervix, thyroid, lymph node, lung, salivary, breast, effusions, pancreas, liver, spleen, paediatric | quiz: 966 figure groups, 1,371 images | "static images … can be accessed for personal and teaching use"; © Eurocytology |
| British Association for Cytopathology (`bac`) | Monthly case studies (public PDFs) and quizzes (members only) | link-only: 39 cases | ⚠ "Reproduction is prohibited other than in accordance with the copyright notice" |
| Society of Cytology Singapore / NUH Cytoweb (`sg_cytoquiz`) | CytoQuiz, case of the month, thyroid/salivary picture atlas | link-only: 51 cases | ⚠ No copying of images, text or quizzes without written permission |
| American Society of Cytopathology | CytoCE case studies, Cell Talks | nothing | cytopathology.org returns a Cloudflare error or bot challenge; education.cytopathology.org is unreachable; the case studies are login- or fee-gated |
| Australian, Canadian, Japanese, Indian, Korean, Hong Kong and other national societies | — | nothing | No free English-language case or image collection found (see SITES.md) |

## Other educational sites

| Source (key) | What it is | Captured | Terms seen |
|---|---|---|---|
| IARC/WHO cervical cytology atlas (`iarc_cervix`) | "Cytopathology of the uterine cervix – digital atlas" (CancerBase No. 8) | quiz: 655 images at the largest size served (756×570 or larger) | ⚠ © IARC, all rights reserved; "welcomes requests for permission" |
| IARC breast atlas (`iarc_breast`) | Breast fine-needle aspiration cytology chapter and FNAC case studies | quiz: 140 records, 390 images | ⚠ © IARC, all rights reserved |
| CytoJournal (`cytojournal`) | 91 quiz cases (all of them) and 101 cytology-centred case reports | quiz: 190 records, 619 images from cytojournal.com (PMC figure downloads are blocked by a captcha) | CC BY-NC-SA 3.0/4.0 or CC BY 2.0, recorded per article |
| Johns Hopkins Cytopathology Unknown Conference (`jhu_unknowns`) | 64 unknowns with multiple-choice questions and discussion | quiz: 64 cases, 191 images | No reuse statement. Answers appear only after a submit; the scraper submitted each quiz once, anonymously |
| BC Cancer CytoSleuth (`bccancer`) | 9 gyn and 18 non-gyn quiz cases | quiz: 27 cases, 144 images (≤550 px, the largest served) | No explicit statement |
| USC cytopathology Case of the Month (`usc_cotm`) | 25 case write-ups | quiz: 25 cases, 113 images | No statement |
| University of Basel / Pathorama (`basel`) | Urine (52) and lung (30) expert quizzes, 2004–05, with expert answer percentages | quiz: 82 cases, 407 images | © Institut für Pathologie Basel; no reuse terms |
| UAB PEIR (`peir`) | "Cytologically Yours" cases of the week and unknowns (2013–14), and PEIR cytology images | quiz: 137 records, 350 images | ⚠ Non-commercial educational use of "insubstantial portions"; written permission needed if used as "a substantial component in the curriculum" |
| Libre Pathology (`librepath`) | Pap test quizzes and cytology images in articles | quiz: 13 records; 271 more listed link-only because upload.wikimedia.org rate-limited this machine (HTTP 429 for 4+ hours). Re-run the scraper elsewhere to fetch them | CC BY-NC-SA 4.0 site; image licences recorded per file |
| Wikimedia Commons (`wikimedia`) | Category:Cytopathology tree, files with a stated diagnosis | quiz: 7 files; 190 more listed link-only for the same HTTP 429 reason (metadata in `cases_pending.jsonl`) | CC BY / BY-SA / CC0 / PD, recorded per file with author |
| ARUP case reports (`arup`) | 16 cytopathology cases | link-only | ⚠ Images © Brian Collins MD / ARUP; publication without written permission prohibited |
| NUS PathWeb | Cytopathology picture atlas and mystery cases | nothing | Site blocks automated access (Imperva); not bypassed |
| UCSF Cytology Case of the Week | — | nothing | Site blocks automated access (Cloudflare); archive needs a UCSF login |
| Wisconsin Bethesda thyroid atlas | — | nothing | thyroid.soc.wisc.edu is a placeholder; the test host is firewalled off campus |
| University of Toronto, PathologyOutlines | — | not attempted | Written permission required to copy images |

## Leads not followed

- **Not allowlisted:** the PEIR unknowns for Feb–May 2014 (OneDrive), the EFCS slide seminar 2015 and handouts 2016
  (Google Drive, OneDrive), the Eurocytology virtual slides, and the ASC Bulletin PDFs (cdn.ymaws.com).
- **Unreachable:** eurocytology.cloud resets every connection.
- **Probed and refused:** other `*.soc.wisc.edu` atlas names (serous, pancreas, lung, yokohama, sydney, kyoto), refused by
  the proxy. It is unknown whether any of them exist.
