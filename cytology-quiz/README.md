# Cytopathology interpretation self-assessment

A self-assessment bank for pathology residents, built from public cytopathology society sites and other free
cytology atlases and case collections. History and full-resolution images come first; the reporting-system category,
diagnosis, captions and teaching discussion are revealed only after the resident commits an answer.

**For education only. Not for diagnosis.** Images and case text belong to their sources. They are downloaded to this
machine for private educational use and are **not** in git (`data/`, `cases.js` and `bundle/` are ignored). Each case
carries its source's credit line and a link to the original page. See [SOURCES.md](SOURCES.md) for what was taken from
each site, its terms, and what was left out.

## Use it

1. Open `quiz.html` in Chrome, Edge, Firefox or Safari. It works offline, from the file system, with no server.
2. **Setup:** choose sources, organ/site and reporting systems, and the number of cases. Options:
   - only cases with a reporting-system category;
   - prefer unseen cases;
   - only previously missed cases;
   - show a timer.
3. **Case:** pan and zoom the full-size image (wheel or pinch, drag, double-click, `+`/`-`/`0`, "1:1" for actual pixels, ↗ to open the file).
   Answer whatever applies:
   - **Category** in the case's reporting system: Bethesda cervical or thyroid, Milan, Paris, International System
     (serous fluid), IAC Yokohama or Sydney, Papanicolaou Society pancreaticobiliary or respiratory, WHO lung.
     Keys `1`–`9` choose a category.
   - **The source's own questions**, where it has them (multiple choice, sometimes more than one accepted answer).
   - **Your diagnosis**, free text.

   `Enter` commits.
4. **Reveal:** the reference category and diagnosis, the image captions, the discussion, the credit and a link to the
   original page. Grade your free-text diagnosis: Correct `1`, Partly `2`, Missed `3`. `→` goes to the next case.
5. **My performance:**
   - overall score;
   - sensitivity per reporting-system category;
   - a confusion matrix per system (reference vs your answer);
   - score by organ;
   - the missed cases, each with review and "retry these";
   - CSV export.

   Attempts are kept in the browser's local storage on that device.
6. **Link-only cases** (bottom of Setup): cases from sources that forbid copying, listed with links to the original site.
   Each diagnosis stays hidden until you click "show".

Scoring: each case scores the mean of its parts. The parts are the category (right or wrong), each source question
(right or wrong), and your self-grade (1, 0.5 or 0).

## Phone demo

`python3 -I tools/make_demo.py` builds `demo/` (git-ignored): 80 cases with images resized to 1600 px, taken only from
sources that allow educational reuse (Papanicolaou Society thyroid atlas, CytoJournal, Libre Pathology, Wikimedia
Commons). It is small enough to host and open on a phone.

## Rebuild or refresh the data

The hosts each scraper needs must be allowed by the network. In Claude Code cloud, this is the environment
"Stoipath (cytology atlases)". The scrapers are resumable, so re-running one skips files it already has.

```
cd cytology-quiz
python3 -I tools/scrape_<source>.py              # one per source; see SOURCES.md
python3 -I tools/build_quiz_data.py              # merge data/*/cases.jsonl -> cases.js; prints counts per category
python3 -I tools/package_bundle.py --zip         # standalone folder + zip with only the images in use
python3 -I tools/package_bundle.py out --sources wisc_paris,wisc_milan   # a subset
```

The record format is defined in [SCHEMA.md](SCHEMA.md).

`build_quiz_data.py` also does the following:
- puts category wording into one form per reporting system;
- puts organ names into one form;
- leaves out histology-only items;
- turns the sources' multiple-choice formats into one format;
- moves cases with no copyable image into the link-only list, including records in `cases_pending.jsonl` whose images have not downloaded yet.

The site survey these sources came from is in [SITES.md](SITES.md) and [SITES.json](SITES.json).
