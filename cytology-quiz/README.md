# Cytopathology interpretation self-assessment

A self-assessment bank for pathology residents, built from public cytopathology society sites and other free
cytology atlases and case collections. History and full-resolution images come first. The resident submits the
reporting-system category, which is then locked, then the diagnosis; the reference answer, the source's further
questions, captions and teaching discussion follow only after that.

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
   Only cytology and cell-block pictures are shown at this point. On a screen at least 1100 px wide the picture takes
   the window below the header, with the thumbnails in a rail on its left, and the history and the steps are in a
   column on the right that scrolls by itself, its buttons always at the bottom; a long history shows its first lines
   and "Show all". The picture keeps its zoom and centre when the window or the viewer changes size. On tablets (and
   windows 768 to 1099 px wide, such as a laptop at 150 % zoom) the picture is above the answer and stays in view while
   you answer, with the history beside the steps; on phones the picture is above the answer. The answer is given in
   steps, and nothing is asked twice.
   Each step is put into the page only when it is reached:
   - **The reporting category**, where the case has one: choose it (click, keys `1`–`9`, or the arrow keys) and submit
     it. It is then locked and stays on screen as your choice; whether it was right is shown only with the reference
     answer, so that it cannot steer the diagnosis. In the weekly challenge the locked category is stored at once, so a
     reload or a second tab cannot change it.
   - **Name the diagnosis** in free text. It is marked at once against the case's answer key: a match, close, or no match.
     The reference answer is not shown yet. Where the category is itself the diagnosis (HSIL, NILM, a Milan or Paris
     category), there is nothing to type: the category you chose is the answer.
   - **The source's diagnosis question**, where it has one and your typed diagnosis did not match.
   - The **reference answer** appears, with a verdict for the category (right, one step away, or wrong) and for the
     diagnosis.
   - **The source's further questions** (clinical, immunostains, management, differential), where it has them, one at a
     time: each is locked and marked when you submit it (letter keys pick an option). They come after the reference
     because most of them presuppose the diagnosis.

   `Enter` submits each step. A case without a category starts at the diagnosis.
4. **Reveal:** captions, teaching pictures (histology, immunostains, radiology, labelled figures), the discussion, any
   audit note, the credit and a link to the original page. `→` goes to the next case.
5. **My performance:**
   - points overall;
   - sensitivity per reporting-system category, with the misses one step away counted apart;
   - a confusion matrix per system (reference vs your answer; a cell of one-step misses is marked °, and a cell that
     also holds other misses shows how many of them were one step away, as in `3 (2°)`);
   - "How categories are marked" (closed until opened): the pairs of categories one step apart, per system, in the order
     of `audit/category_steps.json`;
   - points by organ;
   - the cases where you dropped points, each with "try again";
   - CSV export or copy.

   Attempts are kept in the browser's local storage on that device. Several tabs of the quiz share one history. If the
   browser keeps nothing (private mode, storage full, some embedded views), a banner says so on every page.
6. **Link-only cases** (on Setup: at the bottom, or under the weekly challenge on a wide screen): cases from sources that forbid copying, listed with links to the original site.
   Each diagnosis stays hidden until you click "show", and so does a title that would give it away.

### Points

Getting the category right matters more than the diagnosis, so most of the points are given there.

| Part | Points |
|---|---|
| Reporting-system category: the reference or an alternative the source accepts | 5 |
| Category one step away from the reference or from an accepted alternative (see below) | 2 |
| Any other category, or none submitted | 0 |
| Typed diagnosis matches the reference | 3 |
| Typed diagnosis is close (right family, wrong entity) | 2 |
| Diagnosis taken from the source's options instead | 1 |
| Each further question from the source | 1 |

The category's points are the same whether or not the category is itself the diagnosis, so the category step says
"5 points, 2 if one step away" on every case and gives nothing away. Most per case, with every further question
answered:

| Kind of case | Most points |
|---|---|
| No category | 3, plus 1 per further question |
| Category, and a diagnosis to type | 5 + 3 = 8, plus 1 per further question |
| The category is itself the diagnosis (HSIL, NILM, a Milan or Paris category) | 5, plus 1 per further question |
| Build without the audit: category only | 5, plus 1 per further question |
| Build without the audit: a diagnosis typed and marked by yourself | 3 once you have marked it (0 before), plus 1 per further question |

Where the reference diagnosis is the category itself, nothing is typed; where such a case also has a diagnosis
question from the source, that question is not asked (asking it only after a wrong category would give the verdict
away) and adds nothing. If the automatic marking refuses an answer you think is equivalent, practice mode lets you
mark it yourself; such answers are recorded as self-marked.

Nothing of the category's mark (right, one step away, wrong, its points) is shown, stored or added to the points in
the header before the reference answer, in practice and in the weekly challenge alike.

Attempts made in the earlier order (diagnosis first: records without `order`, or with `order` `dx`, including a
weekly-challenge case begun on that version and finished now) keep the earlier points: 1 for the category and no
partial credit. Stored attempts are never marked again.

#### One step away

Which categories are one step apart is a table, `audit/category_steps.json`, one list of pairs per reporting system
(with a note on the reasoning). A pair counts in both directions: with the pair `ASC-US`–`LSIL`, ASC-US on an LSIL case
earns 2, and LSIL on an ASC-US case earns 2. A category is one step away when it forms a pair with the reference
category or with an alternative the source accepts, and is not itself right. The verdict says which: "one step from
the reference", or one step from the named alternative the source accepts. Categories in no pair (an adequacy call
such as "Unsatisfactory" or "Nondiagnostic", and Bethesda cervical "Other malignant neoplasm") are never one step from
anything, and a system without pairs gives no partial credit.

To change the table, edit the file and rebuild:

```
{ "systems": { "Bethesda (thyroid)": { "pairs": [["II. Benign", "III. Atypia of undetermined significance (AUS)"], ...],
                                     "note": "..." }, ... } }
python3 -I tools/build_quiz_data.py            # or with --no-audit; both read the table
```

The category names must be written exactly as in the option lists of `tools/build_quiz_data.py` (`ORDER`). The build
refuses, naming the entry, a system or category it does not know, a system written twice, a pair that is not two
category names or names one category twice, and a pair given twice (in either order); a file it cannot read (not
UTF-8, a folder) is refused naming the file. It writes the pairs into `cases.js` beside the option lists (they say nothing about any
case). A page given a `cases.js` without the table, or with a damaged one, gives no partial credit and says so under
"How categories are marked".

"Skip the rest" after the category or a typed answer keeps the points of what was submitted. Further questions count
towards the maximum only once they have been put to you: each one when you submit it, and the rest as wrong when you
leave them out.

Each stored attempt says which order it was made in (`order`: `cat` for category first; attempts of the earlier
version, which asked the diagnosis first, read as `dx`). Both kinds count in "My performance" as they were scored; the
summary gives category accuracy for each order when both are present, and the CSV has the columns `order`, `catIsDx`,
`catSecs` (seconds to the category lock) and `catNear` after `secs`. In a record, `mcOk` is true only for the reference
category or an accepted alternative, and `catNear` is true for a category one step away (false for any other, empty
where the case has no category; records made before it existed read as false). Only attempts made category first
have one-step misses: an attempt of the earlier order records `catNear` false and, in "My performance" and the CSV, is
never counted as one step away, as it earned nothing for it.

How a typed diagnosis is marked (`tools/dxmatch.py`; the page carries the same code):

- **One diagnosis.** Of several, the first counts, whether they are joined by "vs", "or", ";", "?" or "/", written one
  after the other ("LSIL, HSIL", "LSIL and HSIL", "LSIL (HSIL)") or share their noun ("low- and high-grade squamous
  intraepithelial lesion", "CIN 1-3", "small and non-small cell carcinoma"). One mixed finding ("acute and chronic
  sialadenitis") is one answer, and a statement of adequacy in front ("Satisfactory for evaluation. HSIL") is no
  diagnosis. The page knows the other diagnoses of the same site and reporting system. After the reference appears it
  says so when the right diagnosis was in the answer but not first.
- **A category in front of the diagnosis.** The case's own category (or one it also accepts) is skipped:
  "V. Suspicious for malignancy: papillary thyroid carcinoma" is marked on the carcinoma. Another category of the same
  reporting system, set off by punctuation, is a different answer named first: "II. Benign: papillary thyroid
  carcinoma" earns nothing, and neither does the pasted list of all categories. A loose risk word directly in front of
  a specific diagnosis ("benign phyllodes tumour") is read as part of it.
- **Where the category is what the case asks for** (a "Malignant" or "HSIL" record), an answer worded as another
  category earns no full credit, and neither does a diagnosis that comes after a hedge ("suspicious for
  adenocarcinoma", "Suspicious: adenocarcinoma" on a "Malignant" record). A hedge after the diagnosis does no harm
  ("adenocarcinoma, suspicious for lung primary").
- **Denials are read**, before or after what they deny: "no malignant cells", "negative for malignancy and dysplasia",
  "r/o lymphoma", "HSIL unlikely", "lymphoma not identified" and "malignancy cannot be excluded" assert nothing. A
  denial reaches as far as its part of the answer: a comma, a sentence stop or a spaced dash sets a remark off, so
  "HSIL - invasion not identified" is HSIL. "Negative" denies as "negative for" and as the first word of the answer:
  "HPV-negative squamous cell carcinoma" is a carcinoma.
- **Spelling**: case, accents, plurals, full-width letters and British or American spelling do not matter. One slip is
  forgiven in words of 7 letters or more (two from 14), but never when what was typed is itself a term of the
  collection, or one of sixteen listed words that would pass as a slip of a key word: "adenoma" is not read as
  "adenocarcinoma", "LGSIL" not as "HGSIL", "satisfactory" not as "unsatisfactory", "typical" not as "atypical",
  "injection" not as "infection".
- **Compounds**: a compound typed in two parts is one word where the collection knows it as one. A combining form
  from a list of 67 ("adeno", "lympho", "micro", "neuro" ...) is joined to the word that follows it after a hyphen or
  a space when the two together are a word of the answer keys (or a slip or short form of one): "adeno-carcinoma",
  "muco epidermoid", "neuro endo tumour". "pseudo", "intra", "extra", "inter", "peri" and "para" are joined to
  whatever follows, and "un-", "bi-", "pre-", "sub-" after a hyphen. A compound is then marked as its one-word
  spelling is, not as its second half: "adeno-squamous carcinoma" is no squamous carcinoma, "intra-ductal" is not
  "ductal", "pseudo-lymphoma" is no lymphoma. A form in front of a word it does not belong to is left alone ("endo
  adenocarcinoma" stays an adenocarcinoma), and forms that name a second site beside the first ("tubo-ovarian",
  "gastro-intestinal") are not on the list: there each half counts. "Microcarcinoma" is read as "micro carcinoma".
- **Words cut short**: a word cut short stands for the key word when at least six letters and six tenths of it are
  there ("granuloma" for "granulomatous", "thyroidit" for "thyroiditis", "adenocarc." for "adenocarcinoma"). Not
  accepted: a word that stops exactly in front of an ending that names something else (-itis, -oma, -oid, -osum:
  "thyroid" is not "thyroiditis", "lipoblasts" are not a "lipoblastoma"; "liposarc" and "adenocarcin" are let
  through), a word that has such an ending itself ("sarcoma" is not "sarcomatoid"), an English adjective for the
  Latin name beside it ("intestinal metaplasia" is not Giardia intestinalis, "follicular lymphoma" is not cystitis
  follicularis), and a combining form on its own ("lympho", "carcino").

  Against the version before, these rules and 61 edited keys move 294 of 2.9 million gradings (every one of the 1,339
  keys against all 2,168 reference wordings; the rules account for nearly all of them, since few reference wordings
  use the synonyms the keys gained): 257 lose credit they should not have had (76 diagnoses with the word "follicular"
  earned full credit on the one case of cystitis follicularis; "Warthin tumor (cystadeno-lymphoma)" earned credit on 56
  lymphoma keys) and 37 gain it ("High-grade squamous intra-epithelial lesion" was not recognised as HSIL). No case's
  own reference wording changes its mark. Of 3,586 reference diagnoses rewritten with a hyphen or a space after a
  combining form, 1,048 on 509 cases were marked down before; 50 on 41 cases still are, all of them splits nobody
  types ("pre gnancy") or a short prefix followed by a space ("un satisfactory").

Measured on the 3,066 keyed cases (1,339 distinct answer keys):

- every reference diagnosis earns full credit, and none of the 4,656 wordings of them (the references and the
  sources' own texts) is marked down for naming another finding first;
- of 400 sampled answers that put another diagnosis of the same site in front of the right one, 390 lose full credit
  with each of the usual separators (comma, space, "and", bracket, "&", "+"), and with the right one in front 385
  keep it;
- the case's own category in front of the reference diagnosis keeps full credit in all 988 combinations (939 keys have
  a category), and another category of the system in front loses it in 96% (6,302 of 6,557 combinations).

The marking is a set of rules over answer keys, not a reader, and it errs on unusual wording in both directions:

- a misspelt rival diagnosis is not recognised as one, and a diagnosis of another organ in front of the right one is
  ignored;
- a finding that the collection also has as a diagnosis counts as the first answer when it comes first ("inflammation,
  HSIL"), and a general term in front of the specific one earns "close" ("NILM, reactive changes associated with
  radiation" on a radiation-change case);
- "Negative" in front of a diagnosis counts as another category only where the case's reporting system has such a
  category and words it so (not for cervical cases), and a category given by its number alone is not recognised;
- a remark that runs on without punctuation is read with the diagnosis ("HSIL invasion not identified" denies both),
  and an abbreviation that ends in a period is not the end of a sentence ("Candida sp. Invasion not identified.");
- two diagnoses that share their noun count as two only where the first is a diagnosis of the collection whose key
  needs that noun ("acinic and mucoepidermoid carcinoma" passes on a mucoepidermoid case).
- "close" means what the key's own partial alternatives say, usually the right class of lesion: "non-small cell
  carcinoma" is close on a small cell carcinoma, "non-Hodgkin lymphoma" on a Hodgkin lymphoma;
- an abbreviation is accepted only where the key lists it: "ca" for carcinoma in 250 of the 484 keys that accept a
  wording with "carcinoma", and "high-grade TCC" or "HL" are refused;
- a word of its own that would pass as a slip of a key word is told apart only when it is a term of the collection or
  on the list of sixteen; another real word of that kind is still read as the key word ("brachial cyst" on a branchial
  cyst);
- a diagnosis described without its name is close at best, and only where the key provides for it: "lymphocytic
  inflammation of the thyroid" and "granulomatous inflammation" are close on the 52 thyroiditis cases (not full, so
  that such a description in front of another diagnosis is not taken for a different answer on the other 362 thyroid
  cases);
- a synonym of several words is matched word by word, in any order: "sarcoma like" on the two sarcomatoid carcinoma
  cases also accepts "basal-like carcinoma and sarcoma";
- a compound is read as one word only where the keys know it or its first part always joins: "cyst-adenoma" earns what
  "adenoma" earns, and "micro-abscess" what "abscess" earns. Where one key knows a compound, the others must list it
  too if it means the same there ("microfollicular" beside "follicular", "endocervicitis" beside "cervicitis");
- a short form cut exactly in front of -oma, -itis or -oid is refused even where people use it ("hamart.",
  "mesotheli."), and so is a combining form typed alone ("lympho", "histio"; "histios" are histiocytes).

In practice mode an answer the page refuses can be marked by hand; in the weekly challenge it cannot. A case where
the category is the diagnosis has no typed answer, so nothing there is marked by hand.

### Weekly challenge and leaderboard

Each ISO week the page picks the same 20 cases for everyone who opens the same build (fewer in a small collection).
One attempt per case, the clock of a case starts when it first opens, nothing is self-marked, and the source of a
case is not shown until it has been answered. The week's cases stay out of practice sets and cannot be opened from "My
performance" until you have done them. A case answered in one tab is not offered again in another: a second tab that
had it open says so, and its next case (and that case's clock) opens only when you click Continue there. Once you have begun,
your set stays the same for the week even if the collection is rebuilt, and the result of an earlier week can still be
shown from the challenge card.

At the end the page gives a result line:

```
Cytology weekly challenge 2026-W52 v2 | Name | 52/68 points | 20/20 cases | 12/16 categories right | 9 diagnoses right | 16:40 | set 3FA2 | #9C01D7
```

`v2` marks a line of the category-first order; its points follow the weights above (5 for a category, 2 one step
away). `categories right` counts the categories that were right (a category one step away is not counted there) out of
the cases with a category question, and
`diagnoses right` counts typed diagnoses that matched plus categories that are themselves the diagnosis and were right.
`set` identifies the 20 cases, `#` is a check code over the line, `| mixed order` appears when some cases of the week
were begun on the earlier version of the page (diagnosis first), and `| not saved` when the browser could not keep the
result (so a repeat attempt cannot be ruled out). Whoever keeps the leaderboard pastes the lines people send into the
box under "Leaderboard" on the setup page. Lines of the earlier version (`... | 11 named unaided | ...`, without `v2`)
are still read, but each version ("category first", "mixed", "earlier version") is ranked on its own, never together.
The ranking appears in its own box across the width of the setup page. The page ranks them by points, then time, and

- ranks only lines whose check code is intact and whose case set is this build's set for that week; the others are
  listed below with the reason ("line was altered", "other case set");
- keeps one line per name and version (the better one) and says how many lines that name sent; "anonymous" lines are never merged;
- gives equal results the same rank, and reads several results pasted on one line.

This is a deterrent, not an examination system. The page marks answers on the reader's own device, the answers in
`cases.js` are scrambled and not encrypted, and pictures can always be captured with a screenshot. What the page does
do: answers and sources cannot be read off `cases.js` at a glance, picture files have meaningless names, and the page
blocks the context menu, dragging, copying and long-press saving of pictures. A leaderboard that has to withstand a
determined cheat needs a server that holds the answers and does the marking.

## The audit

Every picture and every record was reviewed by an automated review (no human pathologist): what each picture shows, whether it
can be shown before the answer, and whether the reference answer, category, history and source questions are right.
[audit/REPORT.md](audit/REPORT.md) has the method and the numbers. The 34 statements the audit's own fact check could not
settle were put to a clinical evidence tool; the answers are in `audit/evidence.json` and
[audit/OPENEVIDENCE.md](audit/OPENEVIDENCE.md) lists what each one decided. The rulings are data (`audit/overlay.json`,
`audit/dx_keys.json`, `audit/manual.json`, `audit/evidence.json`) and `tools/build_quiz_data.py` applies them at every
build, so a ruling can be changed without touching the scraped data.

## Phone demo

`python3 -I tools/make_demo.py` builds `demo/` (git-ignored): about 80 cases with pictures resized to 1600 px, taken only
from sources that allow educational reuse (Papanicolaou Society thyroid atlas, CytoJournal, Libre Pathology, Wikimedia
Commons), with the audit applied. It is small enough to host and open on a phone.

## Rebuild or refresh the data

The hosts each scraper needs must be allowed by the network. In the hosted build environment, this is the environment
"Stoipath (cytology atlases)". The scrapers are resumable, so re-running one skips files it already has.

```
cd cytology-quiz
python3 -I tools/scrape_<source>.py              # one per source; see SOURCES.md
python3 -I tools/build_quiz_data.py              # data/*/cases.jsonl + audit/ -> cases.js and img/; prints counts
                                                 # (audit/category_steps.json, the categories one step apart, is read by both builds)
python3 -I tools/build_quiz_data.py --no-audit   # the same without the audit's rulings
python3 -I tools/build_quiz_data.py --help       # (or -h) prints the usage and stops; any other argument the tool does not
                                                 # know stops it with a message (exit 2) before anything is read or written
python3 -I tools/package_bundle.py --zip         # standalone folder + zip with only the pictures in use
python3 -I tools/package_bundle.py out --sources wisc_paris,wisc_milan   # a subset
python3 -I tools/package_bundle.py --max-px 1600 --zip   # a lighter copy for a team drive (needs Pillow)
```

`--max-px N` makes every picture a JPEG of at most N pixels on its long side. Refused before anything of an earlier
run is removed: a value below 400, a machine without Pillow, and a picture that cannot be read at all (every picture
is decoded in full first, which adds about a minute). A picture that is damaged or cut short does not stop the run: it
is kept as far as it can be read and named in a warning, with a count in the last line (an animated GIF cut short
behind its first frame is such a picture; of a sound animated picture the first frame is kept, with a warning). A JPEG that already fits is
copied as it is, and so is an MPO (a JPEG with further pictures behind the first). The others are re-encoded so that
they look as the original does in Chromium:

- the colour profile is kept, and print (CMYK) colours are taken through their profile;
- a PNG that states its gamma and sRGB primaries without a profile is converted the way the browser converts it (319
  pictures); so is a PNG with a gamma alone, unless the value is within 5% of 1/2.2, where the browser shows it as
  stored, and a grey PNG whatever its primaries. The gamma that counts is that of the first gAMA chunk the browser
  reads (right checksum, four bytes, not zero). Not in the collection: a PNG that names sRGB by number (a cICP chunk)
  is kept as stored; one that names another colour space that way is converted by its profile or gamma with a warning
  that a browser may show it differently; a colour PNG with other primaries is kept as stored with a warning;
- a JPEG is turned when its first Exif segment that is not empty stores the orientation the way the browser accepts
  (one SHORT, 1 to 8), a PNG by its first eXIf chunk with a right checksum, an AVIF by its own turn; WebP and an
  orientation that stands only in XMP are not followed;
- anything drawn on transparency is put on white (seven teaching pictures carry dark caption text there), and so is
  the colour key of a 16-bit grey PNG; a 16-bit grey PNG, with or without transparency, stays grey and keeps its
  profile. A picture with transparency and a colour profile is flattened first and keeps the profile, so
  half-transparent areas can differ from the browser (the three such pictures compare well).

With 1600 the collection is 1.2 GB instead of 2.8 GB (5,688 pictures, 1,217 of them re-encoded); the zoom then stops at
1600 pixels for those. Every re-encoded picture was compared with its original, and a sample of 50 in Chromium; the
rules for gamma, orientation and 16-bit grey were measured on made-up pictures in Chromium 158 only. Not changed: 104
CMYK JPEGs without a profile (Bethesda cervical atlas and PSC thyroid atlas) fit and are copied; browsers do not agree
on how to show such a picture, in the full build either. The full-size build is the reference.

`--sources` with a key that no case and no link-only case carries is refused before anything is removed, with the list
of keys, and so is a selection that leaves nothing or an empty value (what a script passes when its variable is not
set).

Every bundle carries a `README.txt` for the person who receives only the folder: how to open it, that all parts of a
split download go into one folder, where results are kept, and the terms of use.

### Sharing with a training programme (Microsoft Teams, a shared drive)

Teams and SharePoint store the folder but do not run it. An `.html` file opened from a channel's Files is downloaded, or
shown in a sandboxed preview that loads neither `cases.js` nor the pictures and keeps no results; renaming it to `.aspx`
needs a SharePoint administrator and is being retired; a "Website" tab has only opened the browser since 2024. (Checked
in December 2026 against Microsoft's documentation as far as it could be reached; these products change often.) What
works without an administrator:

1. `python3 -I tools/package_bundle.py --max-px 1600 --zip`, and upload the one zip to the Files of a **private** team
   of the programme. No sharing link for "anyone" or for the whole organisation: see the ⚠ sources in `SOURCES.md`.
2. Each trainee downloads the zip, unpacks it to a folder on their own computer and opens `quiz.html` in Edge or
   Chrome. A phone or tablet cannot run the quiz from a folder. The first screen says so when a large part of the
   pictures is missing (a download unpacked only in part, a folder still syncing): it tries 12 pictures spread over
   the collection. A smaller gap is reported when a picture of a case fails to load. The note stays until the page is
   reloaded and asks not to start or continue the weekly challenge until the folder is complete. Not noticed: a
   picture file that was cut short by an interrupted copy loads without a message and shows only its upper part;
   unpack or copy the collection again when a picture looks like that.
3. Results stay in each trainee's browser (in Chrome and Edge all pages opened from disk share one store per browser
   profile, so two people on one Windows account see each other's results). For the weekly challenge, trainees post
   their result line in the channel and anyone pastes the lines into the leaderboard box.
4. A correction of texts or answer keys needs only `quiz.html` and `cases.js` again (12 MB) from a run with the same
   options: pictures are named after their contents, so their names do not change.

A link that opens the quiz directly needs a web host behind the organisation's sign-in, which is a job for its IT
department; the folder is static and needs nothing on the server.

`package_bundle.py`, `make_demo.py` and `tests/build_noaudit.py` write only into a folder that is absent, empty, or an
earlier output of the same tool (it carries a `.quiz_output` marker). Any other folder is refused before anything is
changed: the project folder, its parents, its `data/`, `img/`, `tools/`, `audit/`, `tests/` and `docs/`, hidden folders
such as `.cache/`, and the output of another of these tools. A run that is interrupted leaves a folder the same tool
accepts again. The zip holds exactly the files of that run; it is written as `<out>.zip.part` and takes its name only
when complete, so a zip under its name is always whole (a part file left by a killed run is replaced by the next run
with `--zip`). `package_bundle` also refuses, before anything is removed, an earlier output whose `README.txt` is not
wholly a text the tool has written (a line added by hand makes it someone else's: move the file away first), a part
file that is not its own, and an output folder, `img/` folder or zip that cannot be written. Any other
file error ends the run with one line and exit 1; the output is then incomplete and the next run starts it again.

The record format is defined in [SCHEMA.md](SCHEMA.md).

`build_quiz_data.py` does the following:
- puts category wording into one form per reporting system, and organ names into one form;
- turns the sources' multiple-choice formats into one format;
- applies the audit: which pictures may be shown before the answer, cytology panels cut from mixed figures, corrected
  fields, withheld history sentences, excluded records, answer keys for typed diagnoses;
- decides which source question is the diagnosis question, leaves out a source question that only repeats the category
  question (one that asks for more than the category, such as endocervical or endometrial among atypical glandular
  cells, is kept), removes the source's own option letters, and keeps a repeated question once;
- writes the marking tables for typed answers (the vocabulary of all answer keys, the other diagnoses per site, the
  sites that share a reporting system or its wording, and the categories of each system), scrambled like the answers;
- gives every picture a meaningless name under `img/` and scrambles the answer half of each case;
- moves cases with no copyable picture into the link-only list.

Records whose scraped text the audit repaired (histories, source questions) take the repaired text from
`data/_audit/text.json`. That file is source text, so it stays with the scraped data and is not in git; without it the
build still runs and those records keep their scraped text.

## Tests

```
(python3 -m http.server 8765 --bind 127.0.0.1 &)                 # in cytology-quiz/
node tests/flow.js                                               # each kind of case in the order category, diagnosis, reference, further questions;
                                                                 # the points of the category (5, 2 one step away in either direction, 0), the maxima;
                                                                 # nothing of a later step in the page early; the lock; keys; the weekly challenge and its result line
node tests/integrity.js                                          # two tabs (a category or typed answer recorded in one stands in the other), skip,
                                                                 # storage refused, leaderboard input of both versions, a rebuilt collection;
                                                                 # the pairs of category steps in cases.js are those of audit/category_steps.json, and in
                                                                 # Bethesda (cervical) none joins NILM and AGC (the programme director's decision)
node tests/marking.js                                            # the marking rules on the page, and cases.js without usable marking tables
                                                                 # or without a usable table of category steps (no partial credit, no error)
node tests/soak.js 300 7                                         # random walk over 300 cases; nothing marked, recorded or shown before the reference
node tests/folder.js                                             # opened from a folder (file://) and over a port of its own: pictures missing or all there, no cases.js,
                                                                 # the link to the teaching pictures on a phone, a one-column window and a wide screen
                                                                 # (the page and the answer column stay put, the viewer stays in view), phone-width results
node tests/layout.js                                             # wide and short-wide screens: no page scroll, viewer share, submit in view at every step, the
                                                                 # category on the first screen, the rail beside the viewer, the reference scrolled into view, line
                                                                 # length; refit and zoom kept when the viewer changes size; tablets keep the picture in view;
                                                                 # setup, ranking and results in columns (attempts at the points the page states, one-step misses
                                                                 # among them); a double click does not skip the reveal
                                                                 # (QUIZ_PAGE=/path/to/quiz.html tests another copy of the page with this folder's data)
(cd demo && python3 -m http.server 8766 --bind 127.0.0.1 &) ; node tests/phone.js    # phone viewport, on the demo build (header on one line, viewer size, zoom kept;
                                                                 # the weekly challenge case by case, step by step, up to the first case with a category)
python3 -I tools/audit_dxkeys.py --parity                        # the page marks typed answers exactly as tools/dxmatch.py
python3 -I tools/dxmatch.py                                      # the marking rules on their own examples
python3 -I tools/build_quiz_data.py --selftest                   # also: each kind of faulty entry in the table of category steps is refused (a
                                                                 # "systems" that is a list or a string too); the pairs written into cases.js,
                                                                 # in the order of audit/category_steps.json
python3 -I tests/build_noaudit.py /tmp/noaudit && node tests/noaudit.js /tmp/noaudit   # the page on a build without the audit (the table of category steps too)
python3 -I tests/tools_safety.py                                       # make_demo / package_bundle / build_noaudit never delete or overwrite what they did not make
                                                                       # and what --max-px makes of pictures made up in the test (skipped without Pillow);
                                                                       # build_quiz_data.py --help / -h prints the usage and stops, and an unknown argument
                                                                       # stops it with a message, neither reading nor writing anything
```

The tests need Node with Playwright and a built `cases.js`.

The site survey these sources came from is in [SITES.md](SITES.md) and [SITES.json](SITES.json).
