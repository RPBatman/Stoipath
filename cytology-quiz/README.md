# Cytopathology interpretation self-assessment

A self-assessment bank for pathology residents, built from public cytopathology society sites and other free
cytology atlases and case collections. History and full-resolution images come first; the reporting-system category,
diagnosis, captions and teaching discussion are revealed only after the resident commits an answer.

**For education only. Not for diagnosis.** Images and case text belong to their sources. They are downloaded to this
machine for private educational use and are **not** in git (`data/`, `cases.js`, `img/`, `demo/` and `bundle/` are ignored). Each case
carries its source's credit line and a link to the original page. See [SOURCES.md](SOURCES.md) for what was taken from
each site, its terms, and what was left out.

## Use it

1. Open `quiz.html` in Chrome, Edge, Firefox or Safari. It works offline, from the file system, with no server.
2. **Setup:** choose sources, organ/site and reporting systems, and the number of cases. Options:
   - only cases with a reporting-system category;
   - only cases whose typed diagnosis is marked automatically;
   - prefer unseen cases;
   - only cases where you dropped points;
   - show a timer.
3. **Case:** pan and zoom the picture (wheel or pinch, drag, double-click, `+`/`-`/`0`, "1:1" for actual pixels).
   Only cytology and cell-block pictures are shown at this point. The answer is given in steps, and nothing is asked twice:
   - **Step 1, name the diagnosis** in free text. It is marked at once against the case's answer key: a match, close, or no match.
     The reference answer is not shown yet.
   - **Step 2, the options**, where the case has them: the category in its reporting system (keys `1`–`9`) and the
     source's own diagnosis question. A part that your typed diagnosis already settled is left out, and a source
     question that only repeats the category question is not asked.
   - The **reference answer** appears.
   - **Step 3, the source's further questions** (immunostains, management, differential), where it has them. Where
     their wording could give the category away, they come here and not beside the category question.

   `Enter` commits each step.
4. **Reveal:** captions, teaching pictures (histology, immunostains, radiology, labelled figures), the discussion, any
   audit note, the credit and a link to the original page. `→` goes to the next case.
5. **My performance:**
   - points overall;
   - sensitivity per reporting-system category;
   - a confusion matrix per system (reference vs your answer);
   - points by organ;
   - the cases where you dropped points, each with "try again";
   - CSV export or copy.

   Attempts are kept in the browser's local storage on that device. Several tabs of the quiz share one history. If the
   browser keeps nothing (private mode, storage full, some embedded views), a banner says so on every page.
6. **Link-only cases** (bottom of Setup): cases from sources that forbid copying, listed with links to the original site.
   Each diagnosis stays hidden until you click "show", and so does a title that would give it away.

### Points

| Part | Points |
|---|---|
| Typed diagnosis matches the reference | 3 |
| Typed diagnosis is close (right family, wrong entity) | 2 |
| Diagnosis taken from the options instead | 1 |
| Reporting-system category | 1 |
| Each further question from the source | 1 |

Where the reference diagnosis is the category itself (HSIL, NILM, a Milan or Paris category), typing it earns the 3 points
and the category is not asked again. If the automatic marking refuses an answer you think is equivalent, practice mode
lets you mark it yourself; such answers are recorded as self-marked.

"Skip the rest" after a typed answer keeps the points of that answer. Further questions count towards the maximum only
once they have been put to you and committed.

How a typed diagnosis is marked (`tools/dxmatch.py`; the page carries the same code):

- **One diagnosis.** Of several joined by "vs", "or", ";", "?" or "/", the first counts. The same holds for
  "LSIL, HSIL", "LSIL and HSIL" or "LSIL (HSIL)": the page knows the other diagnoses of the same site and marks the one
  named first. After the reference appears it says so when this happened.
- **A risk tier in front is not a second diagnosis**: "Malignant: adenocarcinoma" or "benign phyllodes tumour" is marked on
  the diagnosis. Where the tier is what the case asks for (a "Benign" or "HSIL" record), another tier in front counts.
- **Denials are read**: "no malignant cells", "negative for malignancy and dysplasia", "r/o lymphoma" do not assert what
  they deny.
- **Spelling**: case, accents, plurals and British or American spelling do not matter. One slip is forgiven in words of
  7 letters or more (two from 14), but never when what was typed is itself a term of the collection: "adenoma" is not
  read as "adenocarcinoma", "LGSIL" not as "HGSIL", "satisfactory" not as "unsatisfactory", "typical" not as "atypical".

On the 3,066 keyed cases: every reference diagnosis earns full credit under these rules; of 400 sampled answers that put
another diagnosis of the same site in front of the right one, 392 lose full credit whatever the separator; and 19 of
4,656 reference texts (all of them a source's own wording that opens with another finding) are marked down.

### Weekly challenge and leaderboard

Each ISO week the page picks the same 20 cases for everyone who opens the same build (fewer in a small collection).
One attempt per case, the clock of a case starts when it first opens, nothing is self-marked, and the source of a
case is not shown until it has been answered. The week's cases stay out of practice sets and cannot be opened from the
results page until you have done them. A case answered in one tab is not offered again in another. Once you have begun,
your set stays the same for the week even if the collection is rebuilt, and the result of an earlier week can still be
shown from the challenge card.

At the end the page gives a result line:

```
Cytology weekly challenge 2026-W50 | Name | 52/64 points | 20/20 cases | 11 named unaided | 16:40 | set 3FA2 | #9C01D7
```

`set` identifies the 20 cases, `#` is a check code over the line, and `| not saved` appears before the code when the
browser could not keep the result (so a repeat attempt cannot be ruled out). Whoever keeps the leaderboard pastes the
lines people send into the box under "Leaderboard" on the setup page. The page ranks them by points, then time, and

- ranks only lines whose check code is intact and whose case set is this build's set for that week; the others are
  listed below with the reason ("line was altered", "other case set");
- keeps one line per name (the better one) and says how many lines that name sent; "anonymous" lines are never merged;
- gives equal results the same rank, and reads several results pasted on one line.

This is a deterrent, not an examination system. The page marks answers on the reader's own device, the answers in
`cases.js` are scrambled and not encrypted, and pictures can always be captured with a screenshot. What the page does
do: answers and sources cannot be read off `cases.js` at a glance, picture files have meaningless names, and the page
blocks the context menu, dragging, copying and long-press saving of pictures. A leaderboard that has to withstand a
determined cheat needs a server that holds the answers and does the marking.

## The audit

Every picture and every record was reviewed by model agents (no human pathologist): what each picture shows, whether it
can be shown before the answer, and whether the reference answer, category, history and source questions are right.
[audit/REPORT.md](audit/REPORT.md) has the method and the numbers; [audit/OPENEVIDENCE.md](audit/OPENEVIDENCE.md) lists
the points that still need checking, each worded as a question for a clinical evidence tool. The rulings are data
(`audit/overlay.json`, `audit/dx_keys.json`, `audit/manual.json`) and `tools/build_quiz_data.py` applies them at every
build, so a ruling can be changed without touching the scraped data.

## Phone demo

`python3 -I tools/make_demo.py` builds `demo/` (git-ignored): about 80 cases with pictures resized to 1600 px, taken only
from sources that allow educational reuse (Papanicolaou Society thyroid atlas, CytoJournal, Libre Pathology, Wikimedia
Commons), with the audit applied. It is small enough to host and open on a phone.

## Rebuild or refresh the data

The hosts each scraper needs must be allowed by the network. In Claude Code cloud, this is the environment
"Stoipath (cytology atlases)". The scrapers are resumable, so re-running one skips files it already has.

```
cd cytology-quiz
python3 -I tools/scrape_<source>.py              # one per source; see SOURCES.md
python3 -I tools/build_quiz_data.py              # data/*/cases.jsonl + audit/ -> cases.js and img/; prints counts
python3 -I tools/build_quiz_data.py --no-audit   # the same without the audit's rulings
python3 -I tools/package_bundle.py --zip         # standalone folder + zip with only the pictures in use
python3 -I tools/package_bundle.py out --sources wisc_paris,wisc_milan   # a subset
```

`package_bundle.py`, `make_demo.py` and `tests/build_noaudit.py` write only into a folder that is absent, empty, or an
earlier output of the same tool (it carries a `.quiz_output` marker). Any other folder, the project folder and its
`data/`, `img/`, `tools/`, `audit/` and `tests/` are refused before anything is changed. The zip holds exactly the files
of that run.

The record format is defined in [SCHEMA.md](SCHEMA.md).

`build_quiz_data.py` does the following:
- puts category wording into one form per reporting system, and organ names into one form;
- turns the sources' multiple-choice formats into one format;
- applies the audit: which pictures may be shown before the answer, cytology panels cut from mixed figures, corrected
  fields, withheld history sentences, excluded records, answer keys for typed diagnoses;
- decides which source question is the diagnosis question, leaves out a source question that only repeats the category
  question, removes the source's own option letters, and keeps a repeated question once;
- writes the marking tables for typed answers (the vocabulary of all answer keys and, per site, the other diagnoses),
  scrambled like the answers;
- gives every picture a meaningless name under `img/` and scrambles the answer half of each case;
- moves cases with no copyable picture into the link-only list.

Records whose scraped text the audit repaired (histories, source questions) take the repaired text from
`data/_audit/text.json`. That file is source text, so it stays with the scraped data and is not in git; without it the
build still runs and those records keep their scraped text.

## Tests

```
(python3 -m http.server 8765 --bind 127.0.0.1 &)                 # in cytology-quiz/
node tests/flow.js                                               # each kind of case, the weekly challenge, the leaderboard
node tests/integrity.js                                          # two tabs, skip, storage refused, leaderboard input, a rebuilt collection
node tests/soak.js 300 7                                         # random walk over 300 cases with invariants checked
(cd demo && python3 -m http.server 8766 --bind 127.0.0.1 &) ; node tests/phone.js    # phone viewport, on the demo build
python3 -I tools/audit_dxkeys.py --parity                        # the page marks typed answers exactly as tools/dxmatch.py
python3 -I tools/dxmatch.py                                      # the marking rules on their own examples
python3 -I tools/build_quiz_data.py --selftest
python3 -I tests/build_noaudit.py /tmp/noaudit && node tests/noaudit.js /tmp/noaudit   # the page on a build without the audit
python3 -I tests/tools_safety.py                                       # make_demo / package_bundle / build_noaudit never delete or overwrite what they did not make
```

The tests need Node with Playwright and a built `cases.js`.

The site survey these sources came from is in [SITES.md](SITES.md) and [SITES.json](SITES.json).
