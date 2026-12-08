# Questions the fact check could not settle

Each item is a statement the audit added or changed and could support only with medium confidence from PubMed. The question is worded so that it can be pasted as it stands into a clinical evidence tool such as OpenEvidence. “Now” says what the quiz does until the answer is known. To apply an answer, edit `audit/manual.json` (a record's `reader_note`, or its `set` / `accept` / `choices`) and rebuild, or send the answers back with the case ids.

## Answer keys changed against the source

### cj-18-01 · Lymph node

**Question:** In a cervical lymph node FNA showing pigmented pleomorphic plasmacytoid tumour cells, which immunostains reliably separate metastatic melanotic medullary thyroid carcinoma from metastatic melanoma, and is HMB45 positivity with TTF1 negativity compatible with melanotic medullary carcinoma?

**Now:** Question 1: source key B, audit proposed A/B; both the source's and the corrected answer are accepted.

**What the fact check found:** Melanotic (pigmented) medullary thyroid carcinoma is rare and mimics melanoma cytologically; without calcitonin/CEA confirmation and with HMB45 positivity and TTF1 negativity, metastatic melanoma cannot be excluded from the pre-answer findings (pigmented pleomorphic plasmacytoid cells with giant cells in neck nodes), so accepting both A and B is defensible.

### cj-20-22 · Salivary

**Question:** Under the Milan System 2nd edition, should a cellular cystic salivary gland FNA of bland oncocytoid cells with granular cytoplasm, without features of a specific benign neoplasm, be categorized as Neoplasm: Benign or as SUMP?

**Now:** Question 1: source key C, audit proposed D; both the source's and the corrected answer are accepted.

**What the fact check found:** Milan 2nd ed. (2023) keeps IVA for aspirates diagnostic of a specific benign neoplasm. A cellular cystic aspirate of bland oncocytoid cells with granular cytoplasm, with no features of a specific benign entity, belongs in SUMP (oncocytic/oncocytoid pattern). Excision showed intraductal carcinoma, which supports SUMP over IVA.

### jhu-03 · Lung

**Question:** In an EBUS-TBNA of a lung mass showing a well-differentiated neuroendocrine tumour without necrosis and with fewer than 2 mitoses per 10 HPF, is a cytologic interpretation of 'atypical carcinoid' considered acceptable under the WHO Reporting System for Lung Cytopathology, or should it be reported only as carcinoid tumour?

**Now:** Question 1: source key F, audit proposed E/F; the source's key was restored.

**What the fact check found:** WHO Reporting System for Lung Cytopathology (2022) and WHO Thoracic Tumours 5th ed.: typical versus atypical carcinoid is defined on resection (mitoses per 2 mm2, necrosis), so cytology should report carcinoid tumour; here the smears show <2 mitoses/10 HPF and no necrosis, so nothing supports 'atypical carcinoid' and accepting it would teach that the subtype can be called on cytology. Option F alone is correct.

### jhu-26 · Soft tissue / bone

**Question:** On FNA smears of a periesophageal spindle cell lesion, can GIST be reliably distinguished from leiomyoma on cytomorphology alone without c-KIT/DOG1/desmin immunostains?

**Now:** Question 1: source key B, audit proposed B/C; both the source's and the corrected answer are accepted.

**What the fact check found:** Esophageal leiomyoma and GIST both give bland spindle-cell aspirates, and the source itself says the distinction rests on c-Kit/DOG1/desmin IHC, which is shown only after the answer (WHO 5th ed. soft tissue and digestive system). Leiomyoma is therefore defensible from the pre-answer material.

### pscotm-2009-09 · Kidney / adrenal

**Question:** What is the current consensus on the cell of origin of renal mucinous tubular and spindle cell carcinoma: proximal convoluted tubule or distal nephron (loop of Henle/collecting duct)?

**Now:** Question 4: source key C, audit proposed A/C; both the source's and the corrected answer are accepted.

**What the fact check found:** Histogenesis of mucinous tubular and spindle cell carcinoma remains disputed: early work proposed distal nephron/loop of Henle origin, while later immunophenotypic and expression studies (AMACR, overlap with papillary RCC) favour a proximal nephron origin (Arora et al. 2018, PMID 28843710: 'current studies suggest that the tumor originates from the proximal nephron, although it is still controversial'), so accepting A and C is fair.

### pscotm-2010-06 · Salivary

**Question:** According to WHO 5th edition head and neck classification, is every acinic cell carcinoma of the salivary gland classified as malignant, or are any acinic cell neoplasms regarded as benign?

**Now:** Question 3: source key B, audit proposed A/B; both the source's and the corrected answer are accepted.

**What the fact check found:** WHO 5th ed. Head and Neck defines acinic cell carcinoma as a malignant epithelial neoplasm (ICD-O /3), and the old 'acinic cell tumor' concept is obsolete, so 'always malignant' is true by definition. B (dyscohesive cells with vacuolated or granular cytoplasm) also remains correct.

### pscotm-2012-09 · Pancreas / biliary

**Question:** In pancreatic acinar cell carcinoma, what proportion of cases show any chromogranin-positive tumour cells on immunohistochemistry, compared with the proportion showing nuclear beta-catenin staining?

**Now:** Question 4: source key D, audit proposed A/D; the source's key was restored.

**What the fact check found:** Now that option D reads 'nuclear beta-catenin', D is the single best answer. About a quarter of ACCs have APC/beta-catenin pathway alterations (Abraham 2002, PMID 11891193). Scattered chromogranin-positive cells are a well-known feature of ACC (the source says so itself; WHO 5th ed.), so chromogranin is not clearly the 'most likely negative' stain and should not be co-keyed.

### pscotm-2024-06 · Soft tissue / bone

**Question:** In published series of malignant tenosynovial giant cell tumor, what proportion of cases arise around large joints such as the knee or hip?

**Now:** Question 3: source key B, audit proposed A/B; both the source's and the corrected answer are accepted.

**What the fact check found:** Malignant diffuse-type TGCT arises within or near the large joints of the extremities, mainly the knee and hip, in older adults (Li et al. 2008, PMID 18301053; WHO 5th ed. soft tissue). Option A is therefore also true, alongside the prior or concurrent benign TGCT in B.

### pscotm-2024-12 · Lung

**Question:** Is mild nuclear pleomorphism with mitotic activity considered a key diagnostic cytologic feature of schwannoma in fine-needle aspirates, or only an occasional finding?

**Now:** Question 2: source key D, audit proposed D/E; both the source's and the corrected answer are accepted.

**What the fact check found:** Schwannoma cytology (WHO Soft Tissue and Bone 5th ed.; WHO lung cytology system 2022): key features are spindle cells with wavy/buckled tapered nuclei, palisading and fibrillary or myxoid stroma; bland ovoid blunt-ended nuclei (D) are a smooth muscle feature, and mild pleomorphism with mitotic activity (E) is only an occasional degenerative finding, not a key characteristic, so both answer the 'NOT a key characteristic' question.

## Categories changed against the source

### iarc-00019353 · Gynecologic

**Question:** In a cervical Pap test, should a small cohesive cluster of immature squamous metaplastic cells that appears less atypical at high magnification than at low magnification be reported as NILM or ASC-H under the Bethesda System 2014?

**Now:** Source category 'ASC-H', audit proposed 'NILM'; the corrected category is keyed and the source's is also accepted.

**What the fact check found:** Bethesda 2014: immature squamous metaplasia without significant nuclear atypia is NILM; the IARC atlas legend itself states the cluster is immature metaplasia 'not typical of ASC-H', though the image is filed under the ASC-H heading and was not seen here.

### cj-20-22 · Salivary

**Question:** Under the Milan System 2nd edition, is a cellular cystic parotid FNA of bland oncocytoid epithelial cells without a specific benign diagnosis (excision later low-grade intraductal carcinoma) best placed in category IVA or IVB SUMP?

**Now:** Source category 'IVA. Benign neoplasm', audit proposed 'IVB. SUMP'; the corrected category is keyed and the source's is also accepted.

**What the fact check found:** Milan 2nd ed. (2023): a non-specific oncocytic/oncocytoid cellular aspirate that cannot be called a specific benign neoplasm is SUMP (IVB), not IVA. That fits the morphology described and the carcinoma found at excision.

## Notes for the reader (held back, not shown to residents)

### bwisc-0267 · Gynecologic

**Question:** Does the WHO 2020 (5th edition) classification of female genital tumours list glassy cell carcinoma of the cervix as a distinct entity, or regard it as a poorly differentiated variant of adenosquamous carcinoma?

**Now:** Note written but not shown to residents: WHO 5th edition no longer recognises glassy cell carcinoma as a distinct entity; it is regarded as a poorly differentiated variant of adenosquamous carcinoma.

**What the fact check found:** WHO Classification of Tumours, Female Genital Tumours, 5th ed. (2020) does not list glassy cell carcinoma as a separate entity and treats it as a poorly differentiated form of (HPV-associated) adenosquamous carcinoma; case series still describe it as an adenosquamous subtype (PMID 35117596).

### cj-08-17 · Lymph node

**Question:** In WHO-HAEM5 and ICC 2022, how should acute megakaryoblastic leukaemia arising 6 months after BEP chemotherapy for a mediastinal non-seminomatous germ cell tumour be classified: germ cell tumour-associated haematological neoplasm, myeloid neoplasm post cytotoxic therapy, or both?

**Now:** Note written but not shown to residents: The FAB term 'AML M7' is obsolete; WHO 5th edition calls this acute megakaryoblastic leukaemia. In a young man with a mediastinal non-seminomatous germ cell tumour, megakaryoblastic leukaemia is classically a germ cell tumour-associated haematological neoplasm clonally related to the tumour (often sharing isochromosome 12p), rather than simply a complication of the etoposide/platinum chemotherapy.

**What the fact check found:** WHO-HAEM5 (2022) AML defined by differentiation; Nichols et al. NEJM 1990 (PMID 2158625) showed haematological neoplasia with mediastinal GCT is not attributable to cisplatin chemotherapy and is most often AMKL; shared i(12p) (PMID 24831771). Source case: mediastinal mixed GCT, BEP then AMKL 6 months later.

### cj-13-12 · Salivary

**Question:** In the WHO classification of salivary gland tumours, was cystadenocarcinoma (papillary cystadenocarcinoma) removed as a distinct entity and merged into adenocarcinoma NOS in the 4th edition (2017) or only in the 5th edition (2022)?

**Now:** Note written but not shown to residents: Cystadenocarcinoma (papillary cystadenocarcinoma) has not been a separate WHO entity since the 4th edition (2017); such tumours are now classified as salivary adenocarcinoma/carcinoma, NOS, once specific types such as intraductal carcinoma, secretory carcinoma and mucinous adenocarcinoma are excluded.

**What the fact check found:** WHO Head and Neck Tumours 4th ed. (2017) subsumed cystadenocarcinoma into adenocarcinoma NOS and moved low-grade cribriform cystadenocarcinoma to intraductal carcinoma (Skalova et al. 2019, PMID 31162284); WHO 5th ed. retains salivary carcinoma NOS. The note wrongly dates the change to the 5th edition.

### cj-14-14 · Soft tissue / bone

**Question:** In soft-tissue myoepithelial carcinoma, what proportion of cases occur in adults versus children, and are paediatric soft-tissue myoepithelial tumours more often malignant than adult ones?

**Now:** Note written but not shown to residents: Soft-tissue myoepithelial tumours occur at all ages (about 3 to 83 years, mean 38); paediatric cases are more often histologically malignant, but most myoepithelial carcinomas occur in adults.

**What the fact check found:** Hornick and Fletcher 2003 (PMID 12960802): 101 soft-tissue myoepithelial tumours, age 3-83 years, mean 38; paediatric series (Gleason and Fletcher 2007) show a majority of malignant cases in children; WHO 5th ed. soft tissue.

### cj-14-25 · Soft tissue / bone

**Question:** Which tarsal bone is most frequently involved in osteoarticular tuberculosis of the foot, calcaneus or talus?

**Now:** Note written but not shown to residents: The calcaneum (calcaneus) is the tarsal bone most commonly involved by tuberculosis; the source's key for additional question Q2 (talus) contradicts its own explanation.

**What the fact check found:** Foot tuberculosis series (Dhillon et al. 2012, PMID 22448060: 11 of 24 osteolytic foot TB cases in the calcaneus versus 1 talus) and orthopaedic literature identifying the calcaneus as the tarsal bone most often involved.

### cj-15-09 · Pancreas / biliary

**Question:** In the WHO Classification of Soft Tissue and Bone Tumours 5th edition, is solitary fibrous tumour coded only as intermediate (rarely metastasizing), or are the benign (8815/0) and malignant (8815/3) codes still retained alongside risk stratification?

**Now:** Note written but not shown to residents: WHO 5th edition (2020) replaces the old typical versus malignant split for solitary fibrous tumour with a risk-stratification model based on age, size, mitoses and necrosis; most SFTs are coded intermediate (rarely metastasizing), and an 8 cm tumour such as this one is not low risk on size alone. Nuclear STAT6 expression, which reflects the NAB2-STAT6 fusion, is the diagnostic marker and is far more specific than CD34 or bcl-2.

**What the fact check found:** WHO Classification of Soft Tissue and Bone Tumours 5th ed. (2020), which still lists 'solitary fibrous tumour, malignant' (8815/3) alongside SFT NOS (8815/1), so 'rather than benign or malignant' overstates the change; risk models and STAT6 are confirmed in the review PMID 34200924.

### cj-17-04 · Breast

**Question:** In adenoid cystic carcinoma of the breast, how frequent is perineural invasion on resection, and does the WHO 5th edition breast classification describe it as uncommon?

**Now:** Note written but not shown to residents: Breast adenoid cystic carcinoma usually shows small, uniform basaloid cells with scant cytoplasm and inconspicuous nucleoli, so overt nuclear atypia is not expected. It is separated from collagenous spherulosis mainly by high cellularity with crowded three-dimensional basaloid clusters and the absence of a benign proliferative background with bipolar naked nuclei.

**What the fact check found:** The cytology statement matches standard descriptions (Gokhale et al., J Cytol 2014, PMID 25210240; Sola Perez et al., Acta Cytol 1993, PMID 8362587). The perineural-invasion claim was removed: reported frequency in breast ACC varies widely (about 30% in Emerick et al., Crit Rev Oncol Hematol 2022, PMID 35973662; 6 of 14 cases in Bhutani et al. 2018, PMID 30189404), so calling it clearly uncommon and a second correct answer is not secure.

### cj-18-01 · Lymph node

**Question:** In a lymph node FNA with pigmented pleomorphic plasmacytoid tumour cells, which immunostains and serum tests reliably distinguish melanotic (pigmented) medullary thyroid carcinoma from metastatic melanoma, and how often is melanotic medullary carcinoma HMB45-positive or TTF-1-negative?

**Now:** Note written but not shown to residents: On smears alone, melanotic medullary carcinoma cannot be reliably separated from metastatic melanoma; calcitonin, CEA and TTF-1 immunostains (with a melanocytic marker such as SOX10) and serum calcitonin are needed. An HMB45-positive, TTF-1-negative profile, as here, does not exclude melanoma.

**What the fact check found:** WHO Endocrine and Neuroendocrine Tumours 5th ed. (2022) medullary thyroid carcinoma (calcitonin, CEA, TTF-1 positive; melanotic variant may express HMB45) and Bethesda thyroid 3rd ed. (2023) on calcitonin confirmation; 'cannot be separated' was too absolute and melanocytic markers were missing.

### cj-18-15 · Lymph node

**Question:** In the WHO 5th edition soft tissue classification, what percentage of round cell (hypercellular) component defines high-grade myxoid liposarcoma, and is 'round cell liposarcoma' still an accepted name?

**Now:** Note written but not shown to residents: WHO 5th edition grades myxoid liposarcoma as low or high grade (high grade with a round-cell component of more than about 5%); 'round cell liposarcoma' is no longer used as a separate name.

**What the fact check found:** WHO Soft Tissue and Bone Tumours 5th ed. (2020) uses myxoid liposarcoma with 'high-grade' replacing 'round cell liposarcoma'; >5% round cell (hypercellular) component denotes high grade with poorer outcome (Saifuddin et al., PMID 33792747), although the exact cut-off is variably applied (PMID 36661410).

### cj-20-10 · Thyroid

**Question:** For a suspected primary synovial sarcoma of the thyroid diagnosed on fine-needle aspiration, does the WHO 5th edition soft tissue classification accept SS18-SSX fusion-specific immunohistochemistry as equivalent to SS18 rearrangement testing, and is TLE1 immunohistochemistry insufficient for confirmation?

**Now:** Note written but not shown to residents: Here the diagnosis rests on CK, EMA and CD99 positivity only; at an unusual site such as the thyroid, synovial sarcoma should be confirmed by showing SS18 rearrangement (FISH, RT-PCR or sequencing) or SS18-SSX fusion-specific immunohistochemistry, since TLE1 is not specific. Without that, SETTLE, which is also biphasic, cytokeratin-positive and seen in young patients, has not been excluded.

**What the fact check found:** WHO Classification of Soft Tissue and Bone Tumours 5th ed. (2020) lists SS18 rearrangement as an essential criterion in morphologically or anatomically unusual cases; TLE1 is sensitive but not specific, so the original note's equating TLE1 with molecular confirmation is wrong.

### cj-20-17 · Breast

**Question:** In a breast aspirate showing non-necrotising granulomas with MRSA grown on culture and resolution on antibiotics, should the lesion be classified as infective granulomatous mastitis rather than idiopathic granulomatous mastitis?

**Now:** Note written but not shown to residents: Idiopathic granulomatous mastitis is a diagnosis of exclusion that requires negative cultures and special stains for organisms. Here MRSA grew from the aspirate and the lesion resolved on antibiotics, so a bacterial (infective) granulomatous mastitis or abscess should be favoured over idiopathic granulomatous mastitis.

**What the fact check found:** WHO Breast Tumours 5th ed. and standard breast pathology texts treat idiopathic granulomatous mastitis as a diagnosis of exclusion after infection is ruled out; the wording was softened because S. aureus can also secondarily infect idiopathic granulomatous mastitis, so the culture alone does not prove the granulomas are infective.

### cj-20-38 · CNS / CSF

**Question:** In the WHO 2021 thoracic classification, how should a lung neuroendocrine tumour metastatic to brain with 2-3 mitoses per 10 HPF, focal necrosis and Ki-67 >20% be classified, and is 'neuroendocrine tumour grade 3' an accepted lung category?

**Now:** Note written but not shown to residents: The WHO 5th edition thoracic classification has no 'neuroendocrine tumour grade 3': lung neuroendocrine tumours are typical or atypical carcinoids, separated by mitoses per 2 mm2 and necrosis rather than Ki-67, so 2-3 mitoses/10 HPF with focal necrosis falls in the atypical carcinoid range. A Ki-67 above 20% does not by itself make a carcinoid high grade, but it should prompt careful morphologic exclusion of large cell neuroendocrine carcinoma.

**What the fact check found:** WHO Classification of Tumours, Thoracic Tumours, 5th ed. (2021): typical carcinoid <2 mitoses/2 mm2 without necrosis, atypical carcinoid 2-10 mitoses/2 mm2 and/or punctate necrosis; Ki-67 not a grading criterion; tumours with elevated proliferation are discussed but not a formal grade 3 category. Original note asserted the case 'corresponds to' atypical carcinoid without acknowledging the Ki-67 >20%/LCNEC question.

### iarcbr-case-ABA · Breast

**Question:** Under the IAC Yokohama System for breast FNAB, in which category should a fibroepithelial lesion with hypercellular stromal fragments suggestive of benign phyllodes tumour be reported?

**Now:** Note written but not shown to residents: Under the IAC Yokohama System, a fibroepithelial lesion with cellular stromal fragments raising phyllodes tumour is reported as Atypical, with core biopsy or excision advised. FNAB cannot reliably separate cellular fibroadenoma from benign phyllodes tumour or grade phyllodes tumours; that needs histology.

**What the fact check found:** IAC Yokohama System (2020) places fibroepithelial lesions with cellular stroma, where cellular fibroadenoma cannot be separated from phyllodes tumour, in the Atypical category and recommends core biopsy or excision; PT grading requires histology. PubMed series using the system (Marabi et al., Cancer Cytopathol 2021, PMID 34029453) treat fibroepithelial lesions as a problematic group, but I could not read the primary Yokohama text to confirm the exact wording.

### iarcbr-case-AEA · Breast

**Question:** What is the typical age distribution (peak decades and mean age) of solitary central intraductal papilloma of the breast compared with papillary carcinoma, according to the WHO Classification of Breast Tumours 5th edition?

**Now:** Note written but not shown to residents: Solitary intraductal papillomas occur over a wide age range, most often in the 4th to 6th decades, so age does not separate papilloma from papillary carcinoma. FNAC cannot reliably make this distinction, and excision or core biopsy is advised.

**What the fact check found:** WHO Classification of Breast Tumours 5th ed. (intraductal papilloma: wide age range, most frequent in middle age) and Yokohama system guidance that papillary lesions on FNAC usually fall in Atypical/Suspicious with core biopsy or excision advised (e.g. PMID 38861943, 34029453).

### iarc-00019353 · Gynecologic

**Question:** In Bethesda 2014 cervical cytology, should a small cohesive cluster of immature squamous metaplastic cells that looks atypical at low power but bland at high power be reported as NILM or as ASC-H?

**Now:** Note written but not shown to residents: This cluster is immature squamous metaplasia, a benign mimic of ASC-H, and is reported as NILM; it is filed under ASC-H in the atlas only as a pitfall.

**What the fact check found:** The IARC atlas legend calls the cluster immature metaplasia that is 'not typical of ASC-H'. Bethesda 2014 lists immature squamous metaplasia as a benign mimic of ASC-H, reportable as NILM when the cells lack significant atypia. I could not view the image to confirm it shows no atypia.

### jhu-39 · Urine

**Question:** Among newly diagnosed urothelial carcinomas of the bladder, are low-grade non-invasive papillary tumours more frequent than high-grade urothelial carcinomas (all stages combined)?

**Now:** Note written but not shown to residents: In the Paris System 2nd edition (2022), low-grade urothelial neoplasm is no longer a separate category and is reported as negative for HGUC (NHGUC). Low-grade non-invasive papillary tumours, not HGUC, are the most frequent urothelial neoplasms.

**What the fact check found:** LGUN folded into NHGUC in TPS 2nd ed. (PMID 35094954); WHO 5th ed. and epidemiologic data show most newly diagnosed bladder tumours are non-muscle-invasive, predominantly low-grade papillary Ta tumours.

### psatlas-0451 · Thyroid

**Question:** In thyroid fine-needle aspirates of CD20-positive B-cell lymphoma with plasmacytoid cells, is extranodal marginal zone (MALT) lymphoma with plasmacytic differentiation the most frequent subtype, compared with lymphoplasmacytic lymphoma or DLBCL with plasmacytoid features?

**Now:** Note written but not shown to residents: 'Plasmacytoid B-cell lymphoma' is not an entity in the current WHO classification; a CD20-positive lymphoma with plasmacytoid cells should be classified by subtype (in the thyroid most often extranodal marginal zone lymphoma with plasmacytic differentiation).

**What the fact check found:** WHO-HAEM5 2022 / ICC 2022 contain no 'plasmacytoid B-cell lymphoma' entity; extranodal marginal zone lymphoma (often with plasmacytic differentiation, arising in Hashimoto thyroiditis) is the usual plasmacytoid B-cell lymphoma of the thyroid, though DLBCL is the most common thyroid lymphoma overall.

### pscotm-2006-11 · Lung

**Question:** In pulmonary large cell neuroendocrine carcinoma, do RB1-based molecular subtypes (SCLC-like vs NSCLC-like) currently guide the choice of first-line chemotherapy in clinical guidelines?

**Now:** Note written but not shown to residents: LCNEC, defined in 1991, is a distinct WHO entity with SCLC-like (RB1/TP53-mutated) and NSCLC-like (RB1 wild-type) molecular subsets that may differ in response to chemotherapy. On cytology and small biopsies it is usually reported as non-small cell carcinoma, possible LCNEC, or as high-grade neuroendocrine carcinoma, because a definitive diagnosis generally requires a resection.

**What the fact check found:** WHO Thoracic Tumours 5th ed. (2021) and WHO Reporting System for Lung Cytopathology (2022); predictive value of subsets is retrospective only (Derks et al., Clin Cancer Res 2018, PMID 29066508), so 'relevant to therapy' was softened.

### pscotm-2009-09 · Kidney / adrenal

**Question:** In renal mucinous tubular and spindle cell carcinoma, does current evidence (immunoprofile and gene expression) favour a proximal tubule origin over a distal nephron/collecting duct origin, or is histogenesis still considered uncertain in the WHO 5th edition?

**Now:** Note written but not shown to residents: The cell of origin of mucinous tubular and spindle cell carcinoma is unsettled: it was first described as a low-grade collecting duct (distal nephron) tumour, but its AMACR positivity, frequent RCC-marker/CD10 expression and overlap with papillary RCC point to proximal tubular differentiation. Neither origin should be taught as established.

**What the fact check found:** WHO Classification of Tumours 5th ed. (urinary and male genital, 2022) describes MTSCC histogenesis as uncertain; it co-expresses proximal (AMACR, variable CD10/RCC marker) and distal-type (CK7, sometimes HMWCK) markers, so the original note overstates the case for a proximal origin.

### pscotm-2012-06 · Breast

**Question:** For a radial scar without atypia diagnosed on 14-gauge or vacuum-assisted breast core biopsy with imaging concordance, what are current pooled upgrade rates to malignancy and do current guidelines (NHSBSP, ASBrS, ACR) recommend surgical excision, vacuum-assisted excision, or imaging surveillance?

**Now:** Note written but not shown to residents: Current practice no longer requires routine surgical excision of an imaging-concordant radial scar without atypia on core biopsy: pooled upgrade rates to malignancy are about 1-5% (lowest after vacuum-assisted biopsy), so vacuum-assisted excision or imaging surveillance is accepted. Radial scar with atypia still has a substantially higher upgrade rate and is usually excised.

**What the fact check found:** Farshid & Buckley meta-analysis of 3163 radial scars (PMID 30460464): upgrade without atypia 5% for 14G core, 2% mixed gauges, 1% VAB, vs up to 29% with atypia; Conlon et al. (PMID 25634748). The note's 1-3% understated the 14G figure.

### pscotm-2012-09 · Pancreas / biliary

**Question:** In pancreatic acinar cell carcinoma, what proportion of cases show nuclear beta-catenin immunostaining, and how often is chromogranin negative versus positive only in scattered cells?

**Now:** Note written but not shown to residents: Acinar cell carcinoma retains membranous beta-catenin and shows aberrant nuclear beta-catenin in a subset (about a quarter of cases); chromogranin is usually negative or marks only scattered cells.

**What the fact check found:** WHO Classification of Digestive System Tumours 5th ed., acinar cell carcinoma: CTNNB1/APC pathway alterations in roughly 20-25% with nuclear beta-catenin in that subset; scattered chromogranin-positive cells are common, diffuse staining defines mixed tumours.

### pscotm-2026-04 · Pancreas / biliary

**Question:** How often do Giardia trophozoites found in transduodenal EUS-FNA of a pancreatic head mass represent duodenal contamination versus true pancreatic involvement, and what follow-up is recommended?

**Now:** Note written but not shown to residents: Giardia trophozoites in a transduodenal EUS-FNA of the pancreatic head usually come from the duodenal lumen and should not be accepted as the explanation for a solid hypoechoic pancreatic mass. With a 29 mm mass and enlarged nodes in a 73-year-old smoker, carcinoma has not been excluded and repeat sampling or close follow-up is needed.

**What the fact check found:** Standard EUS-FNA contamination teaching; rare true pancreatic Giardia lesions are reported (Shah et al., Cureus 2017, PMID 28348938, mass resolved after treatment), so the original absolute wording 'do not explain' was softened.

### peir-lib-22860 · Serous effusion

**Question:** In the Rappaport lymphoma classification, which modern WHO entities did 'poorly differentiated lymphocytic lymphoma' correspond to, and which lymphoma type is most common in malignant pleural effusions?

**Now:** Note written but not shown to residents: 'Poorly differentiated lymphoma' is an obsolete Rappaport-era term (it mostly covered small cleaved-cell lymphomas, not large-cell lymphoma) and has no WHO equivalent. A lymphoma in an effusion is now classified as a specific WHO entity, most often diffuse large B-cell lymphoma, using flow cytometry or cell-block immunostains and, where needed, molecular studies.

**What the fact check found:** Rappaport classification (poorly differentiated lymphocytic lymphoma corresponded mostly to follicular/small cleaved-cell lymphomas, large-cell lymphoma was 'histiocytic') compared with WHO 5th edition haematolymphoid classification; the original note wrongly tied the term to large-cell lymphoma.
