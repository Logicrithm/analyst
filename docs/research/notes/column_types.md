# Automatic Column Type Inference (Storage/Statistical and Semantic Types)

Scope: what a Python system can use to decide, per column of an unknown table, whether it is an ID/key, continuous numeric, count, nominal categorical, ordinal, boolean, datetime, free text, geographic, currency/percentage, or PII. Research date: Sept 2026. Numbers are as reported by the cited source; where PDF text extraction was used (Sato, Pythagoras) the layout was checked by hand but table column alignment is noted where uncertain.

## 1. Rule/heuristic approaches (AutoGluon, ydata-profiling/visions, Frictionless, DuckDB, pandas) and their thresholds

### Takeaway
Production tools decide storage type by "does it parse?" over a sample with a tolerance, and decide categorical/text/ID with a handful of hard-coded cut-offs (e.g. fewer than 5 distinct values → categorical in ydata-profiling; unique ratio > 0.01 and 3 or more words on average → text in AutoGluon). None of them attempts ordinal, ID, count, currency or PII semantics; those have to be layered on top.

### Cited Findings
**AutoGluon (feature type inference, `autogluon/common/features/infer_types.py`)**
- Text (NLP) detection: samples at most 5,000 rows; returns "not text" if `unique_ratio <= 0.01`; returns "not text" if the average word count is below 3. Otherwise an object column is treated as text. — [AutoGluon infer_types.py](https://raw.githubusercontent.com/autogluon/autogluon/master/common/src/autogluon/common/features/infer_types.py)
- Datetime-as-object detection: samples at most 500 rows, tries datetime conversion, and rejects if more than 80% of the converted values are null (`result.isnull().mean() > 0.8`). So a column where only 20% of values parse can still become a datetime. — [AutoGluon infer_types.py](https://raw.githubusercontent.com/autogluon/autogluon/master/common/src/autogluon/common/features/infer_types.py)
- Category and bool come straight from the pandas dtype (`pd.CategoricalDtype` → category; dtype name `bool` → bool). There is no separate "is this int column really categorical" test in that file. — [AutoGluon infer_types.py](https://raw.githubusercontent.com/autogluon/autogluon/master/common/src/autogluon/common/features/infer_types.py)
- Downstream mapping: int/float pass through unchanged (IdentityFeatureGenerator); object/category → CategoryFeatureGenerator; text → TextSpecialFeatureGenerator (word count, capital ratio, symbol counts) plus TextNgramFeatureGenerator (sklearn CountVectorizer); datetime and datetime-like object → int (ms since epoch). — [AutoGluon auto_ml_pipeline.py](https://raw.githubusercontent.com/autogluon/autogluon/master/features/src/autogluon/features/generators/auto_ml_pipeline.py)

**ydata-profiling (uses the visions typeset)**
- `vars.num.low_categorical_threshold` = 5: "If the number of distinct values is smaller than this number, then the series is considered to be categorical." — [ydata-profiling settings](https://docs.profiling.ydata.ai/latest/advanced_settings/available_settings/)
- `vars.cat.cardinality_threshold` = 50 (warn if distinct values exceed it); `vars.cat.imbalance_threshold` = 0.5; `vars.cat.words` = False by default (word distribution is off because it is costly). — [ydata-profiling settings](https://docs.profiling.ydata.ai/latest/advanced_settings/available_settings/)

**Frictionless Framework (Detector)**
- Default `sample_size` = 100 rows; `field_confidence` = 0.9 (a field with 9 integers and 1 string is still typed integer); `field_missing_values` = `[""]` only; `field_float_numbers` = False. Candidate types include yearmonth, geopoint, duration, geojson, object, array, datetime, time, date, integer, number, boolean, year, string. At confidence 1.0 the schema is guaranteed to conform to the sample. — [Frictionless Detector docs](https://framework.frictionlessdata.io/docs/framework/detector.html)

**DuckDB CSV sniffer**
- Default sample 20,480 rows (`sample_size=-1` reads the whole file). Candidate types tried in priority order: NULL, BOOLEAN, TIME, DATE, TIMESTAMP, TIMESTAMPTZ, BIGINT, DOUBLE, VARCHAR (fallback); TINYINT/SMALLINT/INTEGER/DECIMAL/FLOAT are optional candidates. — [DuckDB auto-detection docs](https://duckdb.org/docs/current/data/csv/auto_detection.html)
- Ambiguous dates (e.g. `01-02-2000`) are resolved by a fixed preference (ISO 8601 first); header detection works by checking if the first row's types differ from the rest, so it cannot detect a header when every column is VARCHAR. — [DuckDB auto-detection docs](https://duckdb.org/docs/current/data/csv/auto_detection.html)

### Inferences
- The thresholds are small and mostly unrelated to each other: ydata-profiling treats a 6-level Likert column stored as integers as numeric (6 ≥ 5), while AutoGluon treats a free-text column with 2-word values as categorical (avg words < 3). A system should compute its own evidence (distinct count, unique ratio, token stats, parse rates) and not inherit any single library's cut-off.
- Frictionless's 100-row sample and DuckDB's 20,480-row sample both mean a sentinel or rare format beyond the sample breaks the inferred type at load time. Profile the full column (or a large stratified sample) before committing types.
- AutoGluon accepting a datetime when 20% of values parse is lenient. A stricter parse-rate threshold (e.g. ≥ 90–95% of non-missing values) plus a check for a single consistent format is safer for a general analysis tool (this is a design recommendation, not a measured result).
- No heuristic tool here separates ID vs measure, count vs continuous, nominal vs ordinal, or detects currency/percent/PII. Those need dedicated rules (see sections 5 and 6).

### Gaps
- pandas `read_csv` / `infer_objects` and pyarrow CSV inference rules, visions typeset internals, and dataprep's type detection were not fetched in this pass. Their exact rules (e.g. pandas' default NA strings list) are not cited here.
- No measured accuracy found for any of these heuristic tools on a common benchmark, apart from ptype's comparison (section 2).

## 2. Probabilistic type inference (ptype) vs heuristics

### Takeaway
ptype (Ceritli, Williams, Geddes 2020) is the best-measured "storage type plus missing/anomaly" method: 93% type accuracy on 610 messy real-world columns vs 69–90% for heuristic tools, and it finds missing-value encodings with AUC 0.93. It only covers five syntactic types.

### Cited Findings
- Evaluation: 25 training and 43 test datasets (UCI ML, data.gov.uk and others), 610 test columns of Boolean/Date/Float/Integer/String; test columns contained up to 56% non-type entries (average 11%). — [ptype, arXiv 1911.10081](https://arxiv.org/html/1911.10081)
- Overall type accuracy: ptype 93%, Trifacta 90%, F# 73%, messytables 72%, readr 69%, TDDA 61%. — [ptype, arXiv 1911.10081](https://arxiv.org/html/1911.10081)
- Missing/anomaly (type vs non-type) detection: ptype AUC 0.93 vs Trifacta 0.77 (p < 0.00005); it identifies encodings such as "NULL", "NA", "-99" and unseen anomalies. — [ptype, arXiv 1911.10081](https://arxiv.org/html/1911.10081)
- Method: probabilistic finite-state machines per type plus missing and anomaly models; runtime is linear in unique values, about 10K unique values per second. — [ptype, arXiv 1911.10081](https://arxiv.org/html/1911.10081)
- Stated limitations: non-standard date formats lower accuracy; leading whitespace in Booleans undetected; dates split across columns not recognised; ambiguous cases give flat posteriors. — [ptype, arXiv 1911.10081](https://arxiv.org/html/1911.10081)
- messytables weights successful conversions per type, but good weight settings are hard to find and it cannot handle disguised missing values; hypoparsr handles many missing-data encodings but not anomalies, which hurts its type inference. — [ptype (Springer)](https://link.springer.com/article/10.1007/s10618-020-00680-1)

### Inferences
- The main gain over heuristics comes from modelling missing and anomalous cells explicitly, not from a better parser. A heuristic system can get part of the benefit by first detecting sentinel values and then typing the rest (section 7).
- ptype's 93% on 5 types is a ceiling for the easy part of the problem. Semantic distinctions (ID, ordinal, count) sit on top and are not measured by it.

### Gaps
- No independent replication of ptype's numbers on a newer benchmark found. The package's maintenance status in 2025–2026 was not checked.

## 3. Deep-learning semantic types (Sherlock, Sato, DoDuo, TURL) and real-data critiques

### Takeaway
Sherlock/Sato-style models score about 0.88–0.93 support-weighted F1 on 78 web-table types, but macro F1 is much lower (0.64–0.74), numeric columns are weak, and accuracy drops sharply under domain shift to real CSV/database tables (GitTables). Treat them as weak features, not as the decision-maker.

### Cited Findings
- Sato (VLDB 2020) uses 78 semantic types from VizNet. On multi-column tables: single-column base model (Sherlock-style) macro F1 0.642, support-weighted F1 0.879; Sato macro 0.735 (+14.4%), weighted 0.925 (+5.3%). On all tables: base 0.692/0.867, Sato 0.756/0.902. — [Sato, arXiv 1911.06311](https://arxiv.org/pdf/1911.06311)
- In the same paper, a default fine-tuned BERT reached support-weighted F1 0.866 vs 0.852 for the Sherlock model. — [Sato, arXiv 1911.06311](https://arxiv.org/pdf/1911.06311)
- The 78 types follow a long-tailed distribution; Sato helps rare types most. Types it names as commonly co-occurring or confusable include (age, weight), (age, name), (code, description); person, ranking and sales are among the 15 least frequent types. — [Sato, arXiv 1911.06311](https://arxiv.org/pdf/1911.06311)
- GitTables (1M tables from GitHub CSVs) differs structurally from web tables: average 142 rows × 12 columns vs about 15 rows × 4–6 columns for web tables; 57.9% numeric columns vs 51.4% in WDC WebTables; "id" is the dominant column type, and it is absent from the top web-table columns. — [GitTables (ar5iv)](https://ar5iv.labs.arxiv.org/html/2106.07258)
- Domain shift (Sherlock-type model, five types: address, class, status, name, description; 500 columns each): trained and tested on VizNet macro F1 0.77; trained on VizNet, tested on GitTables 0.66; trained and tested on GitTables 0.86. — [GitTables (ar5iv version)](https://ar5iv.labs.arxiv.org/html/2106.07258). A later version reports VizNet → VizNet 0.90 (±0.01) vs VizNet → GitTables 0.62 (±0.05), and GitTables-trained 0.86 (±0.02). — [GitTables v3](https://arxiv.org/pdf/2106.07258v3). **The two versions give different numbers. Both show a drop of about 0.1–0.3 macro F1.**
- Numeric columns: Pythagoras (EDBT 2024) states existing semantic-type models were built mainly for non-numeric data and that predicting numeric column types needs context from table names, headers and neighbouring text columns. In its SportsTables experiment, Sherlock's support-weighted F1 was 0.609 on numeric columns vs 0.856 on non-numeric; Sato's was 0.703 vs 0.961. On GitTables Numeric, Sherlock was 0.725 vs 0.989 and Sato 0.733 vs 0.991. — [Pythagoras, EDBT 2024](https://openproceedings.org/2024/conf/edbt/paper-196.pdf)
- Pythagoras (a GNN over a table graph) claims about +22% F1 over the best existing approach on numeric columns. A fine-tuned GPT-3.5 baseline reached weighted F1 0.829 (SportsTables) and 0.813 (GitTables) on numeric columns. The text says DoDuo reached "only moderate" 0.623/0.564 (weighted/macro) on SportsTables. — [Pythagoras, EDBT 2024](https://openproceedings.org/2024/conf/edbt/paper-196.pdf) (PDF text extraction; row labels for some baselines were ambiguous.)
- The Pythagoras ablation shows the most important signal for numeric columns is the neighbouring non-numeric columns of the same table. — [Pythagoras, EDBT 2024](https://openproceedings.org/2024/conf/edbt/paper-196.pdf)
- A Megagon Labs write-up (authors behind Sato/DoDuo) summarises Sato's +14.4% macro / +5.3% weighted F1 gain over Sherlock from table context. — [Megagon Labs blog](https://megagonlabs.medium.com/semantic-type-detection-why-it-matters-current-approaches-and-how-to-improve-it-62027bf8632f)

### Inferences
- The headline 0.9+ numbers are support-weighted on web tables where frequent easy types (name, city, year) dominate. For a system that sees mostly numeric, ID-heavy CSVs (the GitTables profile), expect roughly macro F1 0.4–0.7 from these models without retraining.
- The 78-type ontology (Sherlock/Sato) does not match the target label set (ID, count, ordinal, currency, PII). Any use would need label remapping and would still leave ID/ordinal/count undecided.
- Pythagoras's finding (numeric type depends on headers and neighbouring text) supports using the column header plus table context as first-class evidence, which LLM approaches do naturally.

### Gaps
- DoDuo's own reported numbers (SIGMOD 2022, WikiTable/VizNet) and TURL's CTA numbers were not fetched. Only third-party numbers (Pythagoras, ArcheType) are cited.
- Sherlock's original KDD 2019 headline figure was not fetched directly. The 0.852 weighted F1 is as reported in the Sato paper.
- No 2025–2026 "Sherlock on messy enterprise data" study beyond GitTables/Pythagoras was found in this pass.

## 4. LLM-based column type annotation (Korini & Bizer, ArcheType, 2025–2026 work)

### Takeaway
LLMs are the strongest zero-/few-shot option on small, well-defined label sets (about 85–89% micro-F1 zero-shot with ChatGPT on 32 types; about 92% F1 fine-tuned GPT-4o on SOTAB V2). They degrade badly on large or specialised label sets (27–36% on a 56-type domain benchmark) and make patterned, repeatable errors. Accuracy depends heavily on prompt design and label remapping.

### Cited Findings
- Korini & Bizer (TaDA @ VLDB 2023, best paper), gpt-3.5-turbo-0301, temperature 0, SOTAB downsampled to 32 types (test: 41 tables, 250 columns; music, hotels, events, restaurants): zero-shot 85.25% micro-F1; 1-shot 88.44%; a two-step pipeline (predict table domain first, then annotate with domain-relevant labels) 89.47% zero-shot. A fine-tuned RoBERTa needed 356 labelled columns to reach 89.73%. — [Korini & Bizer, arXiv 2306.00745](https://arxiv.org/html/2306.00745v2)
- Explicit step-by-step instructions improved F1 by up to about 35%; table-format prompts gained 28–39% micro-F1 over a column-format baseline. — [Korini & Bizer](https://arxiv.org/html/2306.00745v2); [Uni Mannheim award note](https://www.uni-mannheim.de/dws/news/best-paper-award-at-vldb-tabular-data-analysis-workshop/)
- ArcheType (VLDB 2024) has four stages: context sampling, prompt serialisation, model query, label remapping. Context sampling and label remapping gave the most consistent gains. — [ArcheType, arXiv 2310.18208](https://arxiv.org/abs/2310.18208)
- ArcheType zero-shot weighted micro-F1 (GPT / T5 / UL2): SOTAB-27 66.0 / 62.5 / 60.9; D4-20 87.3 / 84.6 / 82.4; Amstr-56 27.2 / 29.2 / 35.8; Pubchem-20 65.9 / 72.0 / 70.9. — [ArcheType (arXiv HTML)](https://arxiv.org/html/2310.18208v3)
- Fine-tuned ArcheType-LLAMA (LLaMA-7B, Alpaca-tuned) on SOTAB-91: 85.97 ± 0.6 F1 vs DoDuo 84.82 ± 0.6, using less than 1% of the training data. On T2D: ArcheType-T5 88.9 vs DoDuo (WikiTables-trained) 75.7. On Efthymiou: 78.5 vs TURL-FT 74.6. — [ArcheType (arXiv HTML)](https://arxiv.org/html/2310.18208v3)
- ArcheType's stated failure modes: zero-shot performance drops as the label set grows; errors are "patterned and predictable" under a fixed prompt (some classes near-perfect, others fail completely); adding table names or summary statistics, which helps fine-tuned models, hurts zero-shot. — [ArcheType (arXiv HTML)](https://arxiv.org/html/2310.18208v3)
- 2025 study (Korini & Bizer group, arXiv 2503.02718): best F1 on SOTAB V2 was GPT-4o 91.8% (fine-tuned + refined label definitions), GPT-4o-mini 89.1%, Llama-70B 87.8%, Llama-8B 80.7%. On WikiTURL, the best was 71.0% (GPT-4o). On Limaye, 88.4%. — [arXiv 2503.02718](https://arxiv.org/html/2503.02718v1)
- Same study: error-based definition refinement gave about +3.9%; LLM self-correction hurt performance in over half of the tested scenarios; generating refined definitions used over 40× the tokens of the baseline; fine-tuning needed 6–10× fewer inference tokens and was cheaper above about 9,000 columns, while prompting was cheaper for small volumes. — [arXiv 2503.02718](https://arxiv.org/html/2503.02718v1)
- ZTab (arXiv, March 2026) generates pseudo-tables from a domain configuration (types plus sample schemas) and fine-tunes a smaller LM. It targets large type inventories and privacy concerns about sending data to closed LLMs. The abstract gives no headline numbers. — [ZTab, arXiv 2603.11436](https://arxiv.org/abs/2603.11436)

### Inferences
- For the target label set (about 11 generic analysis types plus PII subtypes), label-set size is small, which is where LLMs do best. Expect accuracy nearer the 85–90% range than the 27–66% range, but only if labels are well defined (the definition-refinement result) and outputs are remapped to a closed set.
- "Patterned errors" plus temperature-0 determinism means an LLM will be consistently wrong on the same kind of column. Pair it with deterministic validators (parse rates, checksums, regex) that can veto it.
- Cost: one LLM call per column (or per table, using the table-format prompt that did best) is cheap for occasional analysis. The fine-tune-vs-prompt break-even (about 9K columns) matters only at scale.
- Privacy: sending sample values to a hosted LLM leaks data. That argues for sending headers plus summary statistics plus redacted or synthetic examples, or using a local model. Note that ArcheType found summary statistics hurt zero-shot, so this trade-off needs testing.

### Gaps
- SemTab challenge 2023–2025 leaderboard numbers were not fetched. SemTab mostly targets knowledge-graph (Wikidata/DBpedia) matching, which is less relevant to generic analysis types.
- No benchmark found that measures LLMs on the specific generic label set asked about (ID vs count vs ordinal vs nominal, etc.). Accuracy for that framing is unmeasured.
- Run-to-run consistency at temperature > 0 and results for newer 2025–2026 frontier models were not found for CTA specifically.

## 5. Numeric-coded categoricals, ordinals, and IDs vs measures

### Takeaway
No source found gives measured error rates for the classic heuristics (distinct-count cut-off, monotonic unique ints means ID, leading zeros means code). The only tool default found is ydata-profiling's "fewer than 5 distinct values means categorical". The research literature says numeric semantic types are the hardest case and need header/context signals.

### Cited Findings
- ydata-profiling: numeric column with fewer than 5 distinct values is treated as categorical. — [ydata-profiling settings](https://docs.profiling.ydata.ai/latest/advanced_settings/available_settings/)
- AutoGluon keeps int/float columns numeric unless the pandas dtype is already category. — [AutoGluon infer_types.py](https://raw.githubusercontent.com/autogluon/autogluon/master/common/src/autogluon/common/features/infer_types.py)
- "id" is the most common column type in real GitHub CSV tables. — [GitTables](https://ar5iv.labs.arxiv.org/html/2106.07258)
- Numeric columns cannot be typed reliably from values alone. Neighbouring text columns and headers are the most important evidence, and baseline models lose about 0.1–0.35 weighted F1 on numeric vs non-numeric columns. — [Pythagoras, EDBT 2024](https://openproceedings.org/2024/conf/edbt/paper-196.pdf)

### Inferences (design heuristics, not measured)
- ID/key: unique ratio ≈ 1.0, integer or fixed-length string, header matches `id|_id|key|code|no|number`, often monotonic or near-sequential. Flag ID also when leading zeros exist or length is constant, since a numeric parse would destroy them (zip/PIN codes, Aadhaar). The failure mode is a unique continuous measure (e.g. precise prices), so require integer or fixed-format as well.
- Numeric-coded nominal (zip, PIN code, product code, 1–5 codes): fixed width, leading zeros, arithmetic meaningless, or small distinct count with integer values. Headers like `code`, `zip`, `pincode`, `type`, `category` are strong signals. The distinct-count threshold alone misclassifies Likert (ordinal) and small counts (e.g. number of children).
- Ordinal: string levels matching known scales (Low/Medium/High, Poor to Excellent, Strongly disagree to Strongly agree, S/M/L/XL, education levels) or integers 1–5/1–7/1–10 with a header suggesting rating/score/level/grade. Order cannot be inferred from values alone for unfamiliar scales, so this is where an LLM or user confirmation adds the most.
- Count vs continuous: non-negative integers, no decimals, usually right-skewed, header like `count|num_|n_|qty|visits`. Mis-typing a count as continuous mostly matters for model choice (Poisson vs Gaussian).
- Currency/percentage: detect by symbol/suffix (₹, $, Rs., %, INR) and thousands separators (including Indian lakh grouping 1,00,000) before numeric parsing, then strip and store the unit as metadata.

### Gaps
- No measured error rates found for any ID-vs-measure, nominal-vs-ordinal, or count-vs-continuous heuristic. This is a real gap in the literature. A project would need its own labelled test set.
- dataprep's and visions' specific rules for these cases were not fetched.

## 6. PII detection (Presidio, India-specific identifiers, column-level PII)

### Takeaway
Presidio covers the main Indian identifiers (Aadhaar, PAN, voter ID, passport, vehicle registration, GSTIN) with regex plus context, and checksum/validation for Aadhaar, vehicle registration and GSTIN. Pattern recognizers are robust for structured IDs but miss format variants and cannot infer PII from context. A 2025 study found a context-aware LLM (GPT-4o) beat Presidio and CASSED on real-world Kaggle/OpenML tables at column level.

### Cited Findings
- Presidio India entities and methods: IN_PAN (pattern, context); IN_AADHAAR (pattern, context, checksum); IN_VEHICLE_REGISTRATION (pattern, context, checksum); IN_VOTER (pattern, context); IN_PASSPORT (pattern, context); IN_GSTIN (pattern, context, validation). — [Presidio supported entities](https://raw.githubusercontent.com/microsoft/presidio/main/docs/supported_entities.md)
- Generic: EMAIL_ADDRESS (pattern, context, RFC-822 validation); PHONE_NUMBER (custom logic, pattern, context); PERSON (custom logic and context, i.e. NER); CREDIT_CARD (12–19 digits, pattern and checksum). — [Presidio supported entities](https://raw.githubusercontent.com/microsoft/presidio/main/docs/supported_entities.md)
- Known gap: InAadhaarRecognizer matched 12 consecutive digits but not `xxxx-xxxx-xxxx` or `xxxx xxxx xxxx` formats (GitHub issue #1632). — [Presidio issue #1632](https://github.com/microsoft/presidio/issues/1632)
- A community PR adds an Indian UPI ID recognizer; another PR improved the IN_PAN regex and added three recognizers. — [Presidio PR #2036](https://github.com/data-privacy-stack/presidio/pull/2036); [Presidio PR #1323](https://github.com/microsoft/presidio/pull/1323)
- Column-level PII in structured data (arXiv 2506.22305): GPT-4o using column name, values, other columns and the dataset description beat CASSED and Presidio on Kaggle and OpenML tables. CASSED was best on DeSSI (its own training set), and all methods were similar on MIMIC-Demo-Ext. Context-agnostic methods (CASSED, Presidio) struggled most when PII lacked direct patterns. — [arXiv 2506.22305](https://arxiv.org/abs/2506.22305)

### Inferences
- For tabular PII, run value-level recognizers over a sample of each column and aggregate (e.g. flag if at least X% of non-null values match and validate). Add header matching (`aadhaar`, `pan`, `mobile`, `email`, `dob`, `name`). Normalise spaces and dashes before matching Aadhaar or phone numbers, given issue #1632.
- Checksums greatly reduce false positives for 12-digit numbers: a random 12-digit ID column would otherwise match Aadhaar's pattern. PAN (`AAAAA9999A`) and GSTIN are very specific formats. Person names are the weakest category, because NER on isolated cell values without sentence context is unreliable. Use header plus value evidence plus (optionally) an LLM.
- Indian phone numbers (10 digits starting 6–9, optional +91/0 prefix) and PIN codes (6 digits) overlap with generic numeric codes. Header context is decisive.

### Gaps
- No measured precision/recall found for Presidio's Indian recognizers specifically.
- Search snippets from PIIBench (arXiv 2604.15776) and "Mind the Gap" (arXiv 2609.03464) mentioned Presidio metrics (e.g. low DATE_TIME precision on dates of birth, small robustness gap from its regex components), but the snippets were garbled and mixed between papers. They were not verified and are not relied on here.
- Whether Presidio's Aadhaar checksum is Verhoeff was not confirmed from source code in this pass (only "checksum" is documented).

## 7. Missing-value sentinel / disguised missing value detection (FAHES and others)

### Takeaway
Disguised missing values (-99, "NA", "?", 11111111, "Some college") are a known cause of wrong type inference. FAHES (KDD 2018) and ptype both address them. ptype has the clearest measured result (AUC 0.93 for type vs non-type cells). FAHES's accuracy numbers were not retrievable.

### Cited Findings
- FAHES (Qahtan, Elmagarmid, Castro Fernandez, Ouzzani, Tang; KDD 2018) finds disguised missing values (DMVs) as detectable outliers (e.g. -99 in an age column) and as detectable inliers (values repeated across random records, such as a default dropdown value). It has three parts: a profiler that generates rules for repeated patterns, an outlier detection module, and a module for values used repeatedly in random records. It handles both MCAR and MAR mechanisms. — [FAHES, ACM DL](https://dl.acm.org/doi/10.1145/3219819.3220109); [Semantic Scholar](https://www.semanticscholar.org/paper/FAHES:-A-Robust-Disguised-Missing-Values-Detector-Qahtan-Elmagarmid/14968f7307e92b05c313adc6192a2d7df659dcd2)
- ptype detects missing encodings such as "NULL", "NA", "-99" with AUC 0.93 vs Trifacta's 0.77. — [ptype](https://arxiv.org/html/1911.10081)
- Frictionless treats only `""` as missing by default; ptype's test data had up to 56% non-type entries per column (average 11%). — [Frictionless Detector](https://framework.frictionlessdata.io/docs/framework/detector.html); [ptype](https://arxiv.org/html/1911.10081)

### Inferences
- Order of operations matters: detect sentinels first, then infer type on the rest. A single "-999" does not break numeric typing, but a string "?" pushes a whole numeric column to object in pandas. It also skews statistics if left numeric.
- A practical detector combines: (a) a known-token list (`""`, NA, N/A, null, None, "-", "?", ".", "missing", "unknown"); (b) numeric extremes that are round and repeated (-1, -9, -99, -999, 9999, 0 where zero is impossible); (c) FAHES-style "too-frequent single value" checks relative to the column's distribution. Report candidates for confirmation instead of silently replacing them.

### Gaps
- FAHES's measured precision/recall could not be retrieved (paper behind ACM; search did not surface figures).
- No 2024–2026 benchmark comparing DMV detectors (FAHES, ptype, LLM-based) was found.
