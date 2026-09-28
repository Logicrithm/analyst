# Human analyst practice: what must be known or asked before analyzing a tabular dataset

Scope note: primary sources actually read in full or in part were the CRISP-DM 1.0 Step-by-step guide (full text extracted from PDF), Leek & Peng, Science 2015 (full text extracted from the AAAS-hosted PDF), Gebru et al. "Datasheets for Datasets" (full text extracted from the arXiv PDF), the Quartz Bad Data Guide (GitHub README), the Frictionless Table Schema spec, the Microsoft TDSP lifecycle doc (GitHub), and the abstract pages for Ambig-DS and ConDABench. Several requested practitioner sources (Peng & Matsui book, R4DS EDA chapter, Randy Au, Kozyrkov's full HBR piece) could not be fetched (403/404/paywall). They are listed under Gaps rather than paraphrased from memory.

## 1. What do the process frameworks (CRISP-DM, TDSP, Leek/Peng epicycle) say must happen before analysis?

### Takeaway
CRISP-DM and TDSP both put a human-facing "business understanding" step first, and it cannot be skipped: find out what decision the work serves, what counts as success and who judges it, what terms mean, and whether the data may be used at all. Only then comes "data understanding" (collect, describe, explore, verify quality). CRISP-DM says outright that much knowledge about the data sits outside the data, with people and on paper, and that some business assumptions cannot be checked against the data.

### Cited Findings
**CRISP-DM 1.0, Phase 1: Business Understanding (tasks and their outputs)**
- The four tasks are: 1.1 Determine business objectives, 1.2 Assess situation, 1.3 Determine data mining goals, 1.4 Produce project plan. — [CRISP-DM 1.0 Step-by-step guide (Chapman et al., 2000)](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- The reason for task 1.1: the analyst must "thoroughly understand, from a business perspective, what the client really wants to accomplish". Customers often have "many competing objectives and constraints". If this step is neglected, you may spend "a great deal of effort producing the correct answers to the wrong questions." — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- Outputs of 1.1 are **Background**, **Business objectives** and **Business success criteria**. Their activities include:
  - identify key people, an internal sponsor and the primary user or domain expert
  - identify the target group for the result ("a written report for top management or... a running system used by naive end users?")
  - describe the current solution and its pros and cons
  - "Specify all business questions as precisely as possible"
  - specify expected benefits in business terms
  - specify success criteria and "Identify who assesses the success criteria"

  If a criterion is subjective (e.g. "give useful insights"), the guide says "it should be indicated who would make the subjective judgment." Every success criterion should relate to at least one business objective. — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- The outputs of 1.2 Assess situation are:
  - **Inventory of resources**: personnel, data (fixed extracts vs live or warehoused data), compute, software
  - **Requirements, assumptions and constraints**: "make sure that you are allowed to use the data"; capture requirements on comprehensibility, accuracy, security, legal restrictions and privacy
  - **Risks and contingencies**: includes risks from "poor quality and coverage" of data sources
  - **Terminology**: a glossary of business terms, built by talking "to domain experts to understand their terminology"
  - **Costs and benefits**

  — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- CRISP-DM separates assumptions about the data, which "can be checked during data mining", from "non-checkable assumptions about the business upon which the project rests". The latter are "particularly important to list... if they form conditions on the validity of the results". Its example of making an implicit assumption explicit: "a minimum number of customers with age above 50 is necessary". — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- 1.3 Determine data mining goals turns the business goal into technical terms. Business goal example: "Increase catalogue sales to existing customers". Data mining goal: "Predict how many widgets a customer will buy, given their purchases over the past three years, relevant demographic information and the price of the item". The data mining success criteria are a different thing from the business success criteria. — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)

**CRISP-DM 1.0, Phase 2: Data Understanding (tasks, outputs and checklist items)**
- **2.1 Collect initial data** produces the *Initial data collection report*. Activities:
  - check that everything needed is actually available
  - set selection criteria for attributes and tables
  - "Think about how long history one should use even if available (e.g. even if 18 months data is available, maybe only 12 months is needed)"
  - note that merged sources create new quality problems

  "Good idea!" note: "some knowledge about the data may be on non-electronic sources (e.g., People, Printed text, etc.)". — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- **2.2 Describe data** produces the *Data description report*. Activities:
  - "Identify data and method of capture"
  - report tables and their relations; check volume and "number of multiples"
  - check attribute types and value ranges
  - "Understand the meaning of each attribute and attribute value in business terms"
  - "Is the attribute meaning used consistently?"
  - "Interview domain expert on his opinion of attribute relevance"
  - keys: "Analyze key relations" and "Check amount of overlaps of key attribute values across tables"

  — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- **2.3 Explore data** produces the *Data exploration report*: sub-population characteristics and the formation of hypotheses. The guide adds: "Blind search is not necessarily useless but a more directed search towards business objectives is preferable." — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- **2.4 Verify data quality** produces the *Data quality report*. Guiding questions: "Is the data complete (does it cover all the cases required)?", "Are there missing values...? If so, how are they represented, where do they occur and how common are they?" Activities:
  - "Identify special values and catalogue their meaning"
  - check coverage and keys
  - "Meaning of missing data"
  - attributes with different values but similar meanings (e.g. "low fat, diet")
  - spelling and case variants
  - decide whether a deviation "is noise or may indicate an interesting phenomenon"
  - plausibility checks, including common-sense conflicts ("teenagers with high income")
  - flat-file checks: delimiter consistency and field counts per record

  — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- In Modeling, CRISP-DM asks the analyst to compare each technique's assumptions "with those in the Data Description Report". The data understanding outputs are therefore inputs to method choice. — [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)

**Microsoft TDSP**
- Business Understanding goal: "Clearly and explicitly specify the model target(s) as 'sharp' question(s)". The tip: "imagine that you are approaching an oracle that can tell you anything in the universe, as long as the answer is a number or a name." Data sources must be "Relevant" to the question and an "Accurate" measure of the target and features. — [Azure/Microsoft-TDSP lifecycle-detail.md](https://github.com/Azure/Microsoft-TDSP/blob/master/Docs/lifecycle-detail.md)
- TDSP names five question types:
  - "How much or how many? (regression)"
  - "Which category? (classification)"
  - "Which group? (clustering)"
  - "Is this weird? (anomaly detection)"
  - "Which option should be taken? (recommendation)"

  — [Azure/Microsoft-TDSP](https://github.com/Azure/Microsoft-TDSP/blob/master/Docs/lifecycle-detail.md)
- TDSP artifacts:
  - Business Understanding: a **Charter document** (a living document), **Data sources**, and **Data dictionaries** (descriptions, schema, validation rules)
  - Data Acquisition & Understanding: a **Data Quality Report**, a solution architecture, and a checkpoint to "Reevaluate the project to determine value in continuing"

  — [Azure/Microsoft-TDSP](https://github.com/Azure/Microsoft-TDSP/blob/master/Docs/lifecycle-detail.md); template folder: [Azure-TDSP-ProjectTemplate Data_Dictionaries](https://github.com/Azure/Azure-TDSP-ProjectTemplate/tree/master/Docs/Data_Dictionaries)
- The current Microsoft Learn URLs for TDSP business understanding now redirect to unrelated Cloud Adoption Framework content, so TDSP appears to be de-emphasized or retired on Learn. The GitHub docs are the surviving primary source. — observed via [learn.microsoft.com redirect](https://learn.microsoft.com/en-us/azure/architecture/data-science-process/lifecycle-business-understanding)

**Kozyrkov: decision framing**
- Kozyrkov advises decision-makers to "commit to your default decision up front" before looking at data. She warns against people who "chase data with too much zeal... but never improving their decisions." — [Kozyrkov, HBR 2019, "The First Thing Great Decision Makers Do"](https://hbr.org/2019/06/the-first-thing-great-decision-makers-do)
- A related piece argues that a decision is only data-*driven* if the data, rather than something else, actually drives it. Otherwise it is merely "data-inspired". — [Kozyrkov, "Data-Driven? Think again"](https://kozyrkov.medium.com/data-inspired-5c78db3999b2) (search snippet only; not fetched)

### Inferences
- The frameworks agree on this order:
  1. the decision or objective, and who judges success
  2. constraints and permission to use the data
  3. terminology
  4. data acquisition and description
  5. quality verification
  6. exploration

  An automated system should mirror this: ask about purpose and success before profiling, but profile before asking detailed semantic questions, so that questions can be grounded in actual columns and values.
- Several CRISP-DM "Describe/Verify" activities explicitly require a human: meaning in business terms, meaning of missing data, catalogue of special values, domain-expert relevance, and whether the attribute meaning is used consistently. Many others are automatable: types, ranges, key overlaps, delimiter checks, spelling variants and plausibility flags. That split is a natural design boundary.
- The "default action" (Kozyrkov) and the "business success criteria plus who assesses them" (CRISP-DM) are the cheapest high-value questions. They determine whether any analysis could change a decision.

### Gaps
- SEMMA (SAS), OSEMN (Mason & Wiggins) and the Blitzstein/Pfister Data Science Process were not fetched; I have no primary citations for their steps. SEMMA is generally described as starting at "Sample" with no business-understanding phase, but this is unverified here.
- The Peng & Matsui "Art of Data Science" chapter on the epicycle and on stating the question returned HTTP 403. I could not verify its wording: the five epicycle activities, the three-step epicycle, and the "characteristics of a good question" list.

## 2. What do the documentation standards capture that cannot be inferred from the data?

### Takeaway
Datasheets for Datasets gives the most complete list of context that cannot be inferred from the data: purpose, what a row represents, sample vs population and the sampling strategy, timeframe, collection mechanism, who collected it, preprocessing already applied, sensitive attributes, consent, and uses the data should not be put to. Machine-readable schemas (Frictionless Table Schema) capture types, keys, constraints and missing-value tokens. Notably, Table Schema has no standard field for units.

### Cited Findings
- **Datasheets for Datasets** (Gebru, Morgenstern, Vecchione, Wortman Vaughan, Wallach, Daumé III, Crawford; CACM Dec 2021; arXiv 1803.09010). It proposes that every dataset be accompanied by a datasheet documenting "motivation, composition, collection process, recommended uses". There are seven sections: Motivation, Composition, Collection Process, Preprocessing/cleaning/labeling, Uses, Distribution, Maintenance. — [arXiv 1803.09010](https://arxiv.org/abs/1803.09010)
- Datasheet questions that map directly to non-inferable tabular context (verbatim from the paper) — [Gebru et al.](https://arxiv.org/pdf/1803.09010):
  - "For what purpose was the dataset created?"
  - "What do the instances that comprise the dataset represent (e.g., documents, photos, people, countries)?" This is the **grain / unit of observation** question.
  - "How many instances are there in total (of each type, if appropriate)?"
  - "Does the dataset contain all possible instances or is it a sample (not necessarily random) of instances from a larger set?"
  - "If the dataset is a sample from a larger set, what was the sampling strategy (e.g., deterministic, probabilistic with specific sampling probabilities)?"
  - "Is there a label or target associated with each instance?"
  - "Is any information missing from individual instances?"
  - "Are relationships between individual instances made explicit...?"
  - "Are there recommended data splits...?"
  - "Are there any errors, sources of noise, or redundancies in the dataset?"
  - "Is the dataset self-contained, or does it link to or otherwise rely on external resources...?"
  - "Does the dataset identify any subpopulations (e.g., by age, gender)?"
  - "Is it possible to identify individuals... either directly or indirectly (i.e., in combination with other data)...?"
  - "Does the dataset contain data that might be considered sensitive in any way (e.g., ... race or ethnic origins... financial or health data; biometric or genetic data; forms of government identification...; criminal history)?"
  - "How was the data associated with each instance acquired?"
  - "Over what timeframe was the data collected?"
  - "Did you collect the data from the individuals in question directly, or obtain it via third parties...?"
  - "Were the individuals in question notified...?" / "Did the individuals in question consent to the collection and use of their data?"
  - "Were any ethical review processes conducted...?"
  - "Was any preprocessing/cleaning/labeling of the data done (e.g., discretization or bucketing... removal of instances, processing of missing values)?"
  - "Has the dataset been used for any tasks already?"
  - "Are there tasks for which the dataset should not be used?"
  - "Is there anything about the composition of the dataset or the way it was collected and preprocessed/cleaned/labeled that might impact future uses?"
- **Data Cards** (Pushkarna, Zaldivar et al., FAccT 2022). These are "structured summaries of ML datasets with explanations of processes and rationale that shape the data". Themes are broken into questions at three granularities, called "telescopes, periscopes, and microscopes". Each block has a title, a prompting question, and an answer space with predetermined choices or suggested answer structures. — [arXiv 2204.01075](https://arxiv.org/abs/2204.01075); [FAccT PDF](https://facctconference.org/static/pdfs_2022/facct22-3533231.pdf) (search-result summary; full paper not fetched)
- **Dataset Nutrition Label** (Holland et al., 2018; Harvard-MIT Assembly). It is made of stand-alone qualitative and quantitative "modules", such as Metadata, Provenance and Statistics. The prototype had seven modules, demonstrated on ProPublica's Dollars for Docs data. — [arXiv 1805.03677](https://arxiv.org/abs/1805.03677); [Data Nutrition Project](https://datanutrition.org/label/) (search-result summary)
- **Frictionless Table Schema**:
  - Field descriptor properties: `name` (required), `title`, `description`, `type`, `format`, `example`, `constraints` (`required`, `unique`, `minLength`/`maxLength`, `minimum`/`maximum`, `pattern`, `enum`) and `rdfType`.
  - Table-level properties: `missingValues`, `primaryKey`, `foreignKeys`.
  - The spec has no `unit` property.

  — [Frictionless Table Schema spec](https://specs.frictionlessdata.io/table-schema/)

### Inferences
- A practical "ask the human" schema for an automated analyst can be modeled as a slimmed datasheet plus a Table Schema. Per dataset: purpose, grain, population vs sample, timeframe, collection mechanism, prior processing, sensitivity. Per column: meaning, unit, missing-value codes, allowed values, key role.
- Because Table Schema lacks units, the system should add its own unit field (and currency, and whether values are inflation- or seasonally-adjusted). Units cannot be inferred from values alone; the Quartz guide lists "Units are not specified" as a source-side problem.
- The Data Cards "telescope → periscope → microscope" layering is a usable template for question ordering: broad purpose first, then dataset-level facts, then column-level detail.

### Gaps
- DCAT (W3C Data Catalog Vocabulary) was not fetched. No citation here for which of its properties, such as temporal/spatial coverage, provenance or license, are relevant.
- The full list of Data Cards themes (the 31 themes are commonly cited) was not verified from the primary PDF.

## 3. What do practitioner checklists say about data problems (Quartz Bad Data Guide, R4DS, Leek, Randy Au)?

### Takeaway
The Quartz Bad Data Guide sorts known data pathologies by who can fix them. The source or a domain expert is needed for a large share: meaning of missing values, zeros standing in for missing values, units, ambiguous field names, provenance, category definitions, sampling, margin of error, and manual edits. Those should become questions to the human. Truncation, epoch dates, stripped leading zeros, encoding and duplicates are detectable automatically, but still need human confirmation of what they mean.

### Cited Findings
- The **Quartz Bad Data Guide** groups problems into four buckets. — [Quartz/bad-data-guide](https://github.com/Quartz/bad-data-guide)
  - *Issues your source should solve*:
    - values are missing
    - zeros replace missing values
    - data missing that you know should be there
    - duplicated rows or values
    - inconsistent spelling, name order or date formats (MM/DD vs DD/MM)
    - units not specified
    - badly chosen categories ("other" buckets, false binaries, shifting definitions)
    - ambiguous field names (e.g. "residence": home or tax address?)
    - provenance not documented
    - suspicious values (65,535; 255; epoch dates; "Null Island")
    - data too coarse
    - totals differ from published aggregates
    - spreadsheet limits of 65,536 rows or 255 columns
    - dates in 1900/1904/1969/1970
    - text converted to numbers (leading zeros stripped from ZIP/FIPS codes)
    - numbers stored as text
  - *Issues you should solve*:
    - garbled text or line endings; data in PDFs
    - data too granular
    - human-entered data
    - formatting and annotations mixed into the data
    - aggregations computed on missing values
    - sample not random; sample biased
    - margin of error too large or unknown
    - data manually edited
    - inflation, seasonality
    - manipulated timeframe or frame of reference
  - *Issues a third-party expert should help solve*:
    - untrustworthy author; opaque collection process
    - unrealistic precision
    - inexplicable outliers
    - an index masking variation
    - p-hacking; Benford's Law failures
    - "too good to be true"
  - *Issues a programmer should help solve*:
    - aggregated to the wrong categories or geographies
    - data in scanned documents
- The guide's summary advice: prefer primary sources over redistributed versions; never divide a yearly figure by 12 without distribution data; treat undocumented edits as red flags. — [Quartz/bad-data-guide](https://github.com/Quartz/bad-data-guide)
- Randy Au's Counting Stuff newsletter describes itself as focused on "the mundane but important work of data collection, cleaning, and research methodology". — [About Counting Stuff](https://www.counting-stuff.com/about/) (search snippet)

### Inferences
- Map each Quartz item to an action: "detect automatically, then ask" (e.g. 0 vs NULL, 65,535, 1970-01-01, stripped leading zeros), "ask only" (units, field meaning, provenance, sampling, manual edits, category definitions), or "reconcile" (totals vs published aggregates; ask the human for the reference total).
- "Totals differ from published aggregates" suggests a high-value question: "Is there a known total or benchmark this data should reconcile to?" A human can answer it in seconds, and it validates completeness.

### Gaps
- R4DS 2e EDA chapter: both URLs tried (r4ds.hadley.nz/eda and /eda.html) returned 404, so there is no direct citation for Wickham's "variation / covariation" framing or his missing- and unusual-value advice.
- Jeff Leek's "Elements of Data Analytic Style" (Leanpub), Emily Riederer's writing (e.g. on column-name contracts), the "Bad Data Handbook" (O'Reilly, McCallum ed.), and Vicki Boykis were not fetched. There are no citations for their checklists.
- Randy Au: no specific article on grain or "what is a row" could be located by search. His substack post "Data Cleaning IS Analysis, Not Grunt Work" returned 404. There is no verified quote from him.
- Kozyrkov's analyst-vs-statistician role distinction (analysts explore for inspiration; statisticians test pre-committed hypotheses) is commonly attributed to her. It was not verified in a fetched source.

## 4. Which context can never be inferred from the data itself (grain, provenance, sampling, time coverage, definitions, units, known issues, sensitivity)?

### Takeaway
The sources agree that the following must come from people or documentation:
- the purpose and the decision it serves
- what one row represents
- whether the rows are the whole population or a sample, and how they were selected
- how and when values were captured, including processing already applied
- what each field and code means (including units and missing-value codes)
- known issues and edits
- whether the data may legally or ethically be used

Data profiling can raise suspicions about each of these, but cannot settle them.

### Cited Findings
- **Grain / unit of observation**: Datasheets asks "What do the instances... represent?" and "How many instances... (of each type)". CRISP-DM asks the analyst to "Report tables and their relations", "Check data volume, number of multiples" and "Analyze key relations". — [Gebru et al.](https://arxiv.org/pdf/1803.09010); [CRISP-DM 1.0](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)
- **Coarse vs granular**: Quartz lists both "Data are too coarse" (e.g. states instead of counties) and "Data are too granular" as problems. The right grain depends on the question. — [Quartz](https://github.com/Quartz/bad-data-guide)
- **Provenance and collection process**: Datasheets asks how data were acquired, who collected it, whether from subjects or third parties, and over what timeframe. CRISP-DM asks the analyst to "Identify data and method of capture". Quartz: "Provenance is not documented" and "Collection process is opaque". — [Gebru et al.](https://arxiv.org/pdf/1803.09010); [CRISP-DM](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf); [Quartz](https://github.com/Quartz/bad-data-guide)
- **Sample vs population**: Datasheets asks whether the data is all possible instances or a sample "(not necessarily random)", and what the sampling strategy was. Quartz: "Sample is not random", "Sample is biased", "Margin-of-error is unknown". — [Gebru et al.](https://arxiv.org/pdf/1803.09010); [Quartz](https://github.com/Quartz/bad-data-guide)
- **Time coverage**: Datasheets asks "Over what timeframe was the data collected?" CRISP-DM says to think about how much history to use. Quartz warns about manipulated timeframes and baselines, inflation, and seasonality. — [Gebru et al.](https://arxiv.org/pdf/1803.09010); [CRISP-DM](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf); [Quartz](https://github.com/Quartz/bad-data-guide)
- **Definitions and units**: CRISP-DM wants the meaning of each attribute "in business terms", a terminology glossary, a check on "Is the attribute meaning used consistently?", and a catalogue of special values. Quartz: "Units are not specified", "Field names are ambiguous", "Categories are badly chosen". Frictionless Table Schema has no unit property. — [CRISP-DM](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf); [Quartz](https://github.com/Quartz/bad-data-guide); [Table Schema](https://specs.frictionlessdata.io/table-schema/)
- **Meaning of missingness**: CRISP-DM lists "Meaning of missing data" and asks how missing values "are represented". Quartz: "Zeros replace missing values", "Aggregations were computed on missing values". Table Schema: `missingValues` must be declared. — [CRISP-DM](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf); [Quartz](https://github.com/Quartz/bad-data-guide); [Table Schema](https://specs.frictionlessdata.io/table-schema/)
- **Known issues and prior processing**: Datasheets asks about errors, noise and redundancies, and any preprocessing (bucketing, instance removal, missing-value processing). Quartz: "Data have been manually edited". — [Gebru et al.](https://arxiv.org/pdf/1803.09010); [Quartz](https://github.com/Quartz/bad-data-guide)
- **Sensitivity, PII, consent, permission**: CRISP-DM: "make sure that you are allowed to use the data"; capture "security, legal restrictions, privacy". Datasheets asks about identifiability (direct or via combination), sensitive categories, consent, notification, and ethical review. — [CRISP-DM](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf); [Gebru et al.](https://arxiv.org/pdf/1803.09010)
- **Non-checkable business assumptions**: CRISP-DM explicitly separates these and asks for them to be listed when they condition the validity of the results. — [CRISP-DM](https://www.kde.cs.uni-kassel.de/wp-content/uploads/lehre/ws2012-13/kdd/files/CRISPWP-0800.pdf)

### Inferences (proposed ordered "ask the human" sequence, synthesized from the above)
1. **Decision and purpose** (CRISP-DM 1.1; Kozyrkov): What decision will this inform? What will you do if the analysis shows nothing (the default action)? Who is the audience, and in what form (a report or a running system)?
2. **Question type** (Leek & Peng; TDSP): Do you want a description, a pattern search, a generalization to a population, a prediction for individual units, or a causal effect? Where relevant, name the target variable. This comes early because it determines which later questions matter; for example, sampling matters for inference and consent matters for deployment.
3. **Success criteria and who judges them** (CRISP-DM): What result would count as useful? Is there a benchmark or published total the data should reconcile with (Quartz)?
4. **Permission and sensitivity** (CRISP-DM "allowed to use"; Datasheets): Any PII or sensitive attributes? Any restrictions on use or output? This must come before any row-level values are shown back or sent anywhere.
5. **Grain** (Datasheets): What does one row represent? Confirm with the detected candidate key and duplicates. Ask this after profiling, so it can be phrased as a confirmation: "It looks like one row per order-line; is that right?"
6. **Population vs sample; selection and filters** (Datasheets; Quartz): Is this everything, or a subset? How were rows chosen? Were any rows removed?
7. **Time coverage and timing semantics** (Datasheets; Quartz): What period does it cover? Which date column is the event time? Time zone? Is the latest period complete?
8. **Column semantics** (CRISP-DM "meaning in business terms"; Table Schema): Ask only about the columns profiling flags as ambiguous. Cover units and currency, code meanings, special and sentinel values, missing-value meaning, and whether values were adjusted (for inflation or seasonality).
9. **Provenance and known issues** (Datasheets; Quartz): Where did the data come from and how was it captured (system log, manual entry, survey)? Any known problems, manual edits, or definition changes over time?
10. **Iterate** (CRISP-DM exploration feeds back into goals): After first findings, return to the human with specific anomalies instead of generic questions.

- Rationale for the ordering: questions whose answers change the scope or method (purpose, question type, permission) come before questions that only refine interpretation (column semantics). Questions about the data's structure should come after automatic profiling, so the human confirms or corrects a hypothesis instead of answering from scratch. This lowers the burden on them; it is my synthesis, not a quoted recommendation.

### Gaps
- None of the sources gives an empirically validated order for these questions. The ordering above is a synthesis.

## 5. Taxonomy of analysis types and how question type maps to methods

### Takeaway
Leek & Peng (Science 2015) say that "the most frequent failure in data analysis is mistaking the type of question being considered". They define six types: descriptive, exploratory, inferential, predictive, causal, mechanistic. Each type limits what claims can be made. TDSP's five "sharp question" types map to ML task families. The descriptive/diagnostic/predictive/prescriptive analytics ladder, commonly attributed to Gartner, was not verified from a primary source here.

### Cited Findings
- Leek & Peng's six types (from the full text) — [Leek & Peng, Science 347:1314 (2015), AAAS PDF](https://www.aaas.org/sites/default/files/Stats_What_Question_2015.pdf?g_zGQR5m3rDJqwXqJ3DxLI5pXZ3hNdHk=); [PubMed 25721505](https://pubmed.ncbi.nlm.nih.gov/25721505/)
  - **Descriptive**: "summarize the measurements in a single data set without further interpretation". Example: the US Census.
  - **Exploratory**: searches for "discoveries, trends, correlations, or relationships... to generate ideas or hypotheses". It "can rarely confirm those discoveries".
  - **Inferential**: "quantifies whether an observed pattern will likely hold beyond the data set in hand". In nonrandomized data it can usually establish only that a relationship exists, not the mechanism behind it.
  - **Predictive**: uses features "to predict another measurement (the outcome) on a single person or unit". It does "not necessarily explain why".
  - **Causal**: "what happens to one measurement on average if you make another measurement change". It gives magnitude and direction on average.
  - **Mechanistic**: changing one measurement "always and exclusively leads to a specific, deterministic behavior in another". "Outside of engineering... extremely challenging and rarely achievable."
- Leek & Peng's examples of mistakes: inferential analyses of cellphones and brain cancer "interpreted as causal", and exploratory Google flu search terms "interpreted as a predictive analysis". They name the danger of "causal creep", where secondary analyses get the same weight as the randomized primary analysis. They also advise that "each step in the analysis should be labeled according to its original intent." — [Leek & Peng 2015](https://www.aaas.org/sites/default/files/Stats_What_Question_2015.pdf?g_zGQR5m3rDJqwXqJ3DxLI5pXZ3hNdHk=)
- A secondary summary of the paper's table of common mislabellings: correlation taken as causation, overfitting, data dredging, "n of 1" analysis. — [WebFetch summary of AAAS PDF](https://www.aaas.org/sites/default/files/Stats_What_Question_2015.pdf?g_zGQR5m3rDJqwXqJ3DxLI5pXZ3hNdHk=) (the table text did not extract cleanly, so treat these as approximate labels)
- TDSP maps questions to methods: how much/many → regression; which category → classification; which group → clustering; is this weird → anomaly detection; which option → recommendation. — [Azure/Microsoft-TDSP](https://github.com/Azure/Microsoft-TDSP/blob/master/Docs/lifecycle-detail.md)
- Leek's course materials cover the same six-type taxonomy. — [jtleek.com Types of Data Science Questions](http://jtleek.com/modules/01_DataScientistToolbox/03_01_typesOfQuestions/) (not fetched)

### Inferences
- How each question type maps to methods and requirements:

  | Question type | Methods | Requirements and claim limits |
  |---|---|---|
  | Descriptive | Summaries, counts, distributions, cross-tabs | No uncertainty claims beyond the data |
  | Exploratory | Visualization, correlation scans | Results should be labeled "hypothesis-generating"; needs multiple-comparison caution |
  | Inferential | Confidence intervals, hypothesis tests, regression with standard errors | Requires knowing the sampling design, so the sample-vs-population question becomes mandatory |
  | Predictive | Train/test splits, cross-validation, held-out metrics | Requires the target, the prediction unit, and the prediction-time availability of features (leakage) |
  | Causal | Randomized experiments, or quasi-experimental designs with stated assumptions | Requires knowing the assignment mechanism, which cannot be inferred from observational data |
  | Mechanistic | Domain models | Out of scope for generic tabular tools |

- For an automated system, the question type should be pinned down with the human before analysis, and every output should be labeled by its type (Leek & Peng's "labeled according to its original intent") to prevent causal creep in generated narratives.

### Gaps
- No primary source was fetched for the Gartner descriptive/diagnostic/predictive/prescriptive analytics ladder. I could not verify its origin or year.

## 6. How is requirements elicitation / clarification handled in LLM data-analysis agents (2023–2026)?

### Takeaway
Recent benchmarks (2025–2026) find that LLM data-science agents usually do not ask. They "silently commit" to plausible but wrong framings of the target or evaluation objective and produce clean artifacts that hide the error. A single clarifying question recovers much of the lost performance, but agents cannot reliably tell when to ask. Deciding when to ask is itself an open research problem, with information-gain-based approaches being proposed.

### Cited Findings
- **Ambig-DS** (Stoisser, Boubnovski Martell, Boldsen, Märtens, Kitchen; arXiv 2605.09698, May 2026). It covers two ambiguity types: *prediction-target* ambiguity and *evaluation-objective* ambiguity. There are 112 tasks: Ambig-DS-Target has 51, built on DSBench; Ambig-DS-Objective has 61, built on MLE-bench. Findings across five agents:
  - agents silently commit to wrong interpretations, producing "clean, executable artifacts that hide their incorrect assessment"
  - one clarifying question recovers substantial performance under ideal conditions
  - agents "cannot reliably tell when to use it": permissive prompts cause over-asking on clear tasks, and conservative prompts cause silent defaulting
  - the authors conclude that recognizing underspecification, "not pipeline execution, is the bottleneck"

  — [arXiv 2605.09698](https://arxiv.org/abs/2605.09698) (abstract; exact per-model numbers not in abstract)
- **ConDABench** (Dutta, Gupta, Hasanbeig et al.; arXiv 2510.13835, Oct 2025). It targets "under-specified goals and unclean data" in conversational data analysis. It has 1,420 problems generated from articles describing dataset insights, plus an interactive evaluation harness. Newer LLMs perform better overall but are "not necessarily better at solving tasks that require sustained, long-form engagement." — [arXiv 2510.13835](https://arxiv.org/abs/2510.13835)
- Adjacent 2026 work (titles and snippets from search; full papers not read):
  - "Knowing but Not Showing: LLMs Recognize Ambiguity but Rarely Ask Clarifying Questions": recognizing ambiguity and asking are two distinct abilities. — [arXiv 2605.25284](https://arxiv.org/abs/2605.25284)
  - "Ask or Assume? Uncertainty-Aware Clarification-Seeking in Coding Agents": an uncertainty-aware multi-agent scaffold reached 69.40% on an underspecified SWE-bench Verified variant. — [HF papers 2603.26233](https://huggingface.co/papers/2603.26233)
  - Information-gain-driven clarification. — [arXiv 2606.03135](https://arxiv.org/html/2606.03135v1); CIGAsk "Counterfactual Information Gain" for how to ask, plus an "Asymmetric Ambiguity Bonus" for when to ask — [arXiv 2609.24290](https://arxiv.org/html/2609.24290)
  - "What Prompts Don't Say" on underspecification in LLM prompts. — [arXiv 2505.13360](https://arxiv.org/pdf/2505.13360)
  - A tri-agent framework evaluating whether agents clarify "all necessary missing entities and dimensions". — [arXiv 2609.02054](https://arxiv.org/pdf/2609.02054)

### Inferences
- Design implication: an automated analyst should not rely on the LLM's own judgment to decide when to ask. Instead it should use a *structured, mandatory* intake for the highest-impact, non-inferable items: decision, question type, target, success metric, grain confirmation, population/sample, permission. Free-form clarification should be reserved for anomalies found during profiling. This matches Ambig-DS's finding that prompt-based "ask if unsure" either over-asks or under-asks.
- Ambig-DS's two ambiguity types (target and evaluation objective) correspond directly to CRISP-DM's "data mining goals" and "data mining success criteria". The frameworks have long required exactly the questions agents now fail to ask.
- When the human is unavailable, the system should state its assumed interpretation explicitly. This follows CRISP-DM's instruction to make implicit assumptions explicit, and avoids producing "clean artifacts" that hide a framing choice.

### Gaps
- For Ambig-DS and ConDABench I read only abstracts: no per-model accuracy numbers, no exact recovery figures from one clarifying question, and no taxonomy detail beyond the two ambiguity types.
- I did not find papers specifically on eliciting *dataset semantics* (grain, units, missing-value codes) from users in LLM table-analysis systems, as opposed to task framing. This may exist but did not surface in searches.
