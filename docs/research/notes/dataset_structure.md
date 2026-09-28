# Automatic Detection of Whole-Dataset Structure in Tabular Data

Scope: inferring grain/keys, dataset kind, layout, cross-table relationships, target column/task type, and the profiling statistics underneath them. State as of Sept 2026. Evidence labels used below: **PROVEN** = peer-reviewed method with measured numbers; **HEURISTIC** = shipped in a tool, no published accuracy; **OPEN** = no reliable solution found.

---

## Q1. Data profiling foundations: UCCs, FDs, INDs; algorithms and Python libraries (feeds grain, keys, joins)

### Takeaway
Exact discovery of unique column combinations (UCC = candidate keys), functional dependencies (FD) and inclusion dependencies (IND = foreign-key candidates) is a solved-but-exponential problem: the algorithms are correct and mature (TANE, HyFD, HyUCC, SPIDER etc.), but none scale to "100 columns x 1M rows" in the classic benchmark, and they return far too many valid dependencies to be meaningful without ranking. In Python, `desbordante` (C++ core with pybind11 bindings, pandas input) is the practical way to run them.

### Cited Findings
- The Abedjan/Golab/Naumann survey (VLDB Journal 24(4):557-581, 2015) classifies profiling into single-column tasks (cardinalities, value distributions, patterns, types) and harder multi-column tasks: correlations, unique column combinations, functional dependencies, inclusion dependencies, plus conditional variants — [Survey PDF (HPI)](https://hpi.de/fileadmin/user_upload/fachgebiete/naumann/publications/2015/dataprofiling_main.pdf); [Springer](https://link.springer.com/article/10.1007/s00778-015-0389-y)
- Metanome is HPI's (Java) profiling platform that hosts these algorithms — [Metanome project page](https://hpi.de/naumann/projects/data-profiling-and-analytics/metanome-data-profiling.html)
- Papenbrock et al. evaluated 7 FD-discovery algorithms (TANE, FUN, FD_Mine, DFD, Dep-Miner, FastFDs, FDep). Key measured results (4h time limit, 100 GB memory limit):
  - Lattice-traversal algorithms (TANE, FUN, DFD) scale roughly linearly with rows but degrade with columns; difference/agree-set algorithms (Dep-Miner, FastFDs) and induction (FDep) scale with columns but struggle with many rows — [Papenbrock et al., PVLDB 8(10) 2015](http://www.vldb.org/pvldb/vol8/p1082-papenbrock.pdf)
  - "None of the state-of-the-art algorithms ... scales to datasets with hundreds of columns or millions of rows. Given a dataset with 100 columns and 1 million rows ... DFD, Dep-Miner, FastFDs and FDep will starve in runtime, whereas TANE, FUN and FdMine will use up any available memory." — [same](http://www.vldb.org/pvldb/vol8/p1082-papenbrock.pdf)
  - Result-set explosion: ncvoter (19 cols, 1,000 rows) has 758 minimal FDs; hepatitis (20 cols, 155 rows) 8,250; horse (27 cols, 368 rows) 128,726; plista (63 cols, 1,000 rows) 178,152; flight (109 cols, 1,000 rows) 982,631; uniprot (223 cols, 1,000 rows) unknown (every algorithm hit time or memory limit) — [same, Table 1](http://www.vldb.org/pvldb/vol8/p1082-papenbrock.pdf)
  - FD_Mine emitted ~1.1 million non-minimal FDs on ncvoter where only 758 minimal FDs exist — [same](http://www.vldb.org/pvldb/vol8/p1082-papenbrock.pdf)
  - TANE exceeded 128 GB at 40-60 columns on plista/uniprot; "TANE is the best algorithm for 40 columns and 100,000 rows, but one probably needs 256 GB main memory or more"; FDep best at 100 cols x 300,000 rows "but it will still run for days" — [same](http://www.vldb.org/pvldb/vol8/p1082-papenbrock.pdf)
  - Authors conclude that large FD result sets need ranking by interestingness before a user can make sense of them — [same](http://www.vldb.org/pvldb/vol8/p1082-papenbrock.pdf)
- HyFD (SIGMOD 2016) is a hybrid: fast approximation on a sample of record pairs plus efficient validation; it "not only outperforms all existing approaches, but also scales to much larger datasets," usually performing best, though bottom-up TANE/FUN win on unusual synthetic data where all FDs sit at one lattice level (fd-reduced-30) — [HyFD paper (HPI PDF)](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2016_papenbrock_a.pdf); [ACM DL](https://dl.acm.org/doi/10.1145/2882903.2915203)
- Desbordante: high-performance C++ profiler; Python package `desbordante` (Python >= 3.10, on PyPI) via pybind11; relational algorithms accept pandas DataFrames. Supports discovery/validation of exact and approximate FDs (g1, mu+, tau, pdep, rho), probabilistic FDs, UCCs (exact and approximate g1), INDs (exact and approximate g'3), order dependencies, association rules, matching dependencies, denial constraints, conditional FDs/INDs and more — [Desbordante GitHub](https://github.com/Desbordante/desbordante-core)
- Desbordante supports "dynamic" variants for some patterns that update results after table edits instead of recomputing, claimed "up to several orders of magnitude faster" in some situations — [Desbordante GitHub (search summary)](https://github.com/Desbordante/desbordante-core)
- A 2026 arXiv paper describes conditional-dependency discovery in Desbordante — [arXiv 2607.04030](https://arxiv.org/html/2607.04030)

### Inferences
- For a single unknown table, the useful profiling products are: (a) minimal UCCs of size 1-3 (candidate keys / grain), (b) FDs with small LHS (e.g., `entity_id -> static attributes`, which reveals entity-level vs row-level columns in a panel), (c) approximate FDs/UCCs (g1 error thresholds) because real data is dirty — an exact-only approach will miss the "almost key" that is the true grain.
- Practical guardrails: cap LHS size (2-3), drop high-cardinality free-text/float columns before FD/UCC mining, sample rows for discovery then validate on the full table. The Papenbrock numbers show full-lattice mining on wide tables (60+ columns) is infeasible even on 1,000 rows.
- Raw FD output is unusable directly (hundreds of thousands of FDs on 60-100 column tables); a ranking layer (smallest LHS, column-name semantics, position of columns, low error) is mandatory.

### Gaps
- No published head-to-head speed numbers for Desbordante vs Metanome were found in the README; HyUCC / SPIDER / BINDER / FAIDA runtime numbers were not retrieved in this pass.
- A Sept 2026 arXiv paper on UCC discovery with limited memory exists ([arXiv 2609.00783](https://arxiv.org/pdf/2609.00783)) but was not read.

---

## Q2. Grain / unit of observation and primary key detection

### Takeaway
Candidate keys are exactly computable (minimal UCCs), but choosing the *primary* key (and hence the grain) among many spurious UCCs requires scoring heuristics; the best measured system (HoPF) recovers ~88% of PKs on schemas with documented keys. Grain as a *semantic* statement ("one row = one patient-visit") is not solved by any tool found; it is currently LLM/human territory built on top of the UCC result.

### Cited Findings
- HoPF (Jiang & Naumann, J. Intelligent Information Systems 2020) takes precomputed UCCs and INDs as input and uses score functions plus pruning to pick true PKs and FKs; on 3 benchmarks + 2 real datasets (TPC-H, TPC-E, AdventureWorksDW, SCOP, MusicBrainz) it retrieves on average 88% of primary keys and 91% of foreign keys — [HoPF paper](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- Scale of the ambiguity: primary-key candidate combination space before pruning was 7.67e7 (TPC-H, 8 tables) up to 3.73e25 (MusicBrainz, 124 tables); HoPF's "cliff" pruning (a sharp drop in candidate scores after the true key) shrinks this drastically, e.g. SCOP to 2 combinations, but loses some true PKs on TPC-E and MusicBrainz — [HoPF paper, Table 2](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- Known failure: join tables with multi-column PKs — if a subset of the columns is already a minimal UCC (common on sample data), the true composite key is never a candidate — [HoPF paper](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- HoPF deliberately favours recall, on the assumption that "it is easier for users to remove false positives from a small result than to discover false negatives" — i.e., the design assumes a human validates — [HoPF paper](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- Wickham's tidy principle "each type of observational unit forms a table" and the messy pattern "multiple types of observational units are stored in the same table" are the conceptual definition of grain problems — [Wickham, Tidy Data, JSS 59(10) 2014](https://www.jstatsoft.org/v59/i10/)
- Small open-source tool `paneldx` validates a claimed panel key: duplicate entity-period rows, attributes that should be invariant per entity, monotone counters that should not decrease; it compares against shuffled entity labels and reports pass (>=40% of columns explained), warn (15-40%), inconclusive (<15%); undeclared-key search is a two-column combinatorial scan, O(n^2) in columns (23 s on a 24k x 31 table) — [paneldx GitHub](https://github.com/stemmatics/paneldx) (single-maintainer project, no peer review; treat as design inspiration, not evidence)

### Inferences
- Recommended pipeline: (1) minimal UCCs up to size 3 (exact + approximate); (2) score candidates: fewer columns, name patterns (`id`, `_id`, `key`, `code`, `no`), integer/short-string type, leftmost position, no nulls, not a float/free-text column, not a timestamp alone unless the table is a single series; (3) apply a "cliff" in scores (HoPF) to decide if one candidate clearly wins; (4) if the winner is composite `{entity, time}` -> panel/time-series grain; `{entity}` -> cross-sectional entity table; `{event_id}` or none -> event/transaction log.
- A table with no UCC at all (exact duplicate rows) is itself a signal: raw logs, survey item-level dumps, or a denormalized join.
- FDs `entity -> X` separate entity-level attributes (static) from row-level measures; this is how to describe grain in words ("one row per customer per month; name/region are customer-level").
- Uniqueness on a sample does not imply a key; validate on the full table and report approximate-key error rate.

### Gaps
- No benchmark was found that measures "grain description" accuracy (natural-language unit of observation) for either heuristics or LLMs.
- No measured results found for PK detection on single, key-less CSVs (HoPF evaluated multi-table DBs whose keys were documented).

---

## Q3. Dataset kind: cross-sectional vs time series vs panel vs event log vs transactional vs survey vs experiment

### Takeaway
Mainstream tools do **not** auto-classify dataset kind; they require the user to declare the time column and entity/series id (AutoGluon-TimeSeries `item_id` + `timestamp`; ydata-profiling `tsmode=True` + `sortby`). Frequency inference exists (`pandas.infer_freq`) but only for regular series and returns `None` otherwise. Kind classification is therefore a heuristic layer you must build: datetime column detection + key structure + regularity.

### Cited Findings
- AutoGluon-TimeSeries requires long format with `item_id` and `timestamp` forming a multi-index (`TimeSeriesDataFrame`); irregular data can be regularized by passing `freq` ("AutoGluon will automatically convert the irregular data into daily frequency and deal with missing values") or via `convert_frequency()`; static features are a separate DataFrame indexed by `item_id`; covariates are split into `known_covariates_names` vs everything else (past covariates) — user-declared — [AutoGluon TS in-depth](https://auto.gluon.ai/stable/tutorials/timeseries/forecasting-indepth.html)
- ydata-profiling time-series mode is not automatic: user sets `tsmode=True` and `sortby=<time column>`; once enabled it flags time-series variables based on autocorrelation, computes ACF/PACF, ADF-test NON_STATIONARY and SEASONAL warnings, and gap analysis from the distribution of intervals between timestamps — [ydata-profiling docs](https://docs.profiling.ydata.ai/latest/features/time_series_datasets/)
- `pandas.infer_freq`: requires >= 3 values (ValueError otherwise), must be datetime-like (TypeError otherwise), uses Series values not index, returns a frequency string or `None` if no frequency can be inferred — [pandas docs](https://pandas.pydata.org/docs/reference/api/pandas.infer_freq.html)
- DARE-bench (2026) includes prompting LLMs to identify the entity/group-id column that separates multiple independent series given a timestamp and target column; it reports that even strong models (gpt-o4-mini) "struggle to achieve good performance, especially in machine learning modeling tasks" — [DARE-bench arXiv 2602.24288](https://arxiv.org/pdf/2602.24288) (task-specific accuracy for entity identification not retrieved)
- ydata describes time-series datasets as single- or multi-entity, where multi-entity sets carry an identifier/name/code tracking each entity over time — [ydata blog](https://ydata.ai/resources/understanding-the-structure-of-time-series-datasets.html)

### Inferences
- Deterministic decision rules (HEURISTIC, no published accuracy):
  - No datetime-like column -> cross-sectional (or survey/experiment, see below).
  - Datetime column T is itself unique -> single time series; run `infer_freq` on sorted T; `None` -> irregular (event-like).
  - Exists low/medium-cardinality column E such that `{E, T}` is a (near-)UCC and E repeats across many T -> panel / multi-series. Check balance: share of entities present at each period; median series length >= 3 is required even for `infer_freq`.
  - Datetime present but no `{E,T}` key, timestamps at sub-second/irregular spacing, and an id column with many rows per id plus a categorical "action/status/activity" column -> event log (process-mining shape: case id, activity, timestamp).
  - Rows with an order/basket/invoice id repeating over several item rows, quantity/price columns -> transactional (line-item grain = `{order_id, line/item}`).
  - Many columns sharing Likert-like small integer domains (1-5, 1-7) or repeated question prefixes (Q1_, Q2_) plus a respondent id -> survey (and usually wide layout).
  - A low-cardinality column named/valued like `group/variant/arm/treatment/control` (2-5 levels, roughly balanced) plus a binary/continuous outcome and a unit id -> experiment/A-B.
- Per-series `infer_freq` on panels (group-by E) is more robust than on the whole column; report the modal frequency and the share of series that conform.
- Survey and experiment detection lean heavily on column-name semantics — this is where an LLM over column names + a few sampled values is the practical tool, but no measured accuracy exists.

### Gaps
- No published benchmark or tool found that classifies a table into cross-sectional / time series / panel / event log / transactional / survey / experiment with measured accuracy. This is an **OPEN** problem.
- sktime (mtype/scitype checks) and Darts (`TimeSeries.from_group_dataframe`) data-format handling were not verified in this pass; both are believed to require explicit time/group columns but this is unconfirmed here.

---

## Q4. Layout: tidy vs wide vs long, and detecting the need to reshape

### Takeaway
Wickham's 2014 taxonomy defines the targets; Microsoft's Auto-Tables (VLDB 2023 Best Paper) is the strongest measured system for detecting *and* synthesizing the reshape without examples: 57% top-1 / 75% top-3 on 244 real cases, ~0.2 s per table, vs GPT-3.5 at 2.9% top-1. Roughly 30-50% of real spreadsheet/web tables are non-relational.

### Cited Findings
- Tidy principles: each variable a column, each observation a row, each type of observational unit a table. Five most common messy problems: column headers are values, not variable names; multiple variables stored in one column; variables stored in both rows and columns; multiple types of observational units in one table; a single observational unit spread over multiple tables — [Wickham, Tidy Data, JSS 2014](https://www.jstatsoft.org/v59/i10/); [R4DS ch. 5](https://r4ds.hadley.nz/data-tidy.html)
- Auto-Tables supports 8 operators: stack, wide-to-long, transpose, pivot, explode, ffill, subtitles, and none (already relational) — [Auto-Tables arXiv](https://arxiv.org/html/2307.14565v2)
- Prevalence: "around 30-50%" of sampled spreadsheet/web tables fail relational standards; the abstract states "over 30%" — [Auto-Tables arXiv](https://arxiv.org/html/2307.14565v2); [PVLDB 16(11):3391-3403](https://www.vldb.org/pvldb/vol16/p3391-he.pdf)
- Method: self-supervised training data generated via inverse operators (1.4M training pairs, no manual labels); input-only CNN-style model scanning rows/columns with 1x1 and 1x2 filters; re-ranking by quality of the resulting table — [Auto-Tables arXiv](https://arxiv.org/html/2307.14565v2)
- Accuracy on ATBench (244 real cases from forums, Jupyter notebooks, real spreadsheets/web tables): Hit@1 57%, Hit@3 75%; GPT-3.5 Hit@1 2.9%; TaBERT 19.3%; by-example systems given 100 output cells: Foofah upper bound 47.1%, FlashRelate 54.5% — [Auto-Tables arXiv](https://arxiv.org/html/2307.14565v2)
- Latency: mean 0.224 s per case, median 0.127 s; SentenceBERT embedding is 91.5% of runtime — [Auto-Tables arXiv](https://arxiv.org/html/2307.14565v2)
- Benchmark is public — [Auto-Tables-Benchmark GitHub](https://github.com/LiPengCS/Auto-Tables-Benchmark); an extended version appeared in The VLDB Journal 34(4), 2025 — [ACM DL](https://dl.acm.org/doi/10.1007/s00778-025-00921-z)
- MMTU (2025), a large table understanding/reasoning benchmark, includes table-transformation tasks among its multi-task set — [MMTU arXiv 2506.05587](https://arxiv.org/pdf/2506.05587) (specific numbers not retrieved)

### Inferences
- Cheap wide-layout detectors worth implementing before any model (HEURISTIC): (a) >= k column headers that parse as dates/years/months/quarters or share a prefix with a numeric/sequence suffix (`sales_2019, sales_2020`, `Q1..Q12`, `wk1..wk52`) -> wide-to-long (`pd.melt` / `pd.wide_to_long`); (b) many columns with identical dtype and similar value distribution -> candidate for stacking; (c) a key/value pair of columns (`variable`,`value` or `metric`,`amount`) with a small-cardinality "variable" column -> long, candidate for pivot; (d) cells containing delimiters (`;`, `,`, `|`) in a column that otherwise looks categorical -> explode; (e) leading blank cells in a categorical column below non-blank ones -> ffill (merged-cell export); (f) first column holds variable names and header row holds entity names -> transpose.
- Auto-Tables' 3% GPT-3.5 top-1 suggests plain LLM prompting is weak at *synthesizing* reshape programs; newer LLMs likely do better but no 2025-26 re-measurement was found. Use LLMs to name the resulting variable columns, not to choose the operator blindly.
- Always propose reshapes, never silently apply: even the best system is wrong at top-1 on 43% of real cases.

### Gaps
- No measured evaluation of 2025-26 frontier LLMs on ATBench was found.
- No Python-installable open-source Auto-Tables model was confirmed (the benchmark is public; code/model availability not verified).

---

## Q5. Relationships across multiple tables (foreign keys, joins, schema matching)

### Takeaway
IND discovery produces enormous numbers of spurious candidates (e.g., 236,151 INDs vs 168 true FKs in MusicBrainz); FK detection = IND discovery + scoring, reaching ~91% FK recall (HoPF) when keys are also inferred. For join discovery on clean data with shared identifiers, classical value-overlap and name matchers are already near-perfect; the hard, open case is coded/abbreviated schemas and semantic (non-equal-value) joins, where LLM/embedding methods help but remain far from perfect (Hit@5 ~0.71 on an industrial ERP).

### Cited Findings
- IND candidate explosion before/after HoPF FK prefiltering: TPC-H 90 -> 33, TPC-E 511 -> 175, AdventureWorks 19,602 -> 2,047, SCOP 6,450 -> 2,062, MusicBrainz 236,151 -> 28,722; true FKs in MusicBrainz = 168 — [HoPF paper, Tables 1 and 3](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- HoPF prefilter example: if the ordered values of A are a consecutive subsequence of B (typical of two auto-increment surrogate keys), A ⊆ B is dropped as a spurious FK — [HoPF paper](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- FK detection without knowing primary keys "is much worse", so PKs must be discovered first or jointly — [HoPF paper](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- HoPF with PK reduction recovered, e.g., 35 PKs and 88 FKs on SCOP (41 and 77 without PK reduction) — [HoPF paper, Table 4](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- Earlier FK work: Rostin et al. (WebDB 2009) learned FKs from INDs using features/rules with a classifier — [Semantic Scholar](https://www.semanticscholar.org/paper/A-Machine-Learning-Approach-to-Foreign-Key-Rostin-Albrecht/2762f8b22fa9513a73f6d73205450e144fab3045); Zhang et al. (PVLDB 2010) handle single- and multi-column FKs with a "Randomness" rule approximated in two passes over the data and rank candidates by earth-mover distance between value distributions — [ACM DL](https://dl.acm.org/doi/abs/10.14778/1920841.1920944); HoPF reports outperforming Zhang et al. in precision and recall "in most cases" — [HoPF paper](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- Valentine (ICDE 2021) is the standard schema-matching benchmark/tool: defines four matching scenarios as encountered in dataset discovery, a principled dataset fabrication process, and a comprehensive evaluation of existing schema-matching techniques; also usable as a Python tool for matching columns across tables (scenario names and matcher list not verified in this pass; the ColRel paper below re-uses Valentine's classic matchers: Cupid, COMA, Similarity Flooding, distribution-based, Jaccard) — [Valentine GitHub](https://github.com/delftdata/valentine); [TU Delft](https://research.tudelft.nl/en/publications/valentine-evaluating-matching-techniques-for-dataset-discovery/)
- ColRel (arXiv, Aug 2026; industrial ERP case): on joinable ChEMBL-clean pairs, "joinability is driven by strong instance evidence ... many methods achieve near-perfect performance, with Hit@5 and MRR close to 1.00"; e.g., Cupid Rec@|GT| 0.99, F1 0.94; Jaccard F1 0.85; COMA-Schema Rec@|GT| 1.00. On the coded ERP schema, even their LLM-enriched Stage 2 reaches Hit@5 = 0.71, MRR 0.51-0.57; business dictionaries are needed to interpret coded names — [ColRel arXiv 2608.26750](https://arxiv.org/pdf/2608.26750)
- LLM schema matching (Parciak et al., 2024, MIMIC-IV -> OMOP health benchmark, names + descriptions only, no instances): quality suffers from too little *and* too much context in the prompt; newer LLM versions are more decisive; LLMs are useful to bootstrap matching and complement string-similarity baselines, but results require verification — [Parciak et al. arXiv 2407.11852](https://arxiv.org/pdf/2407.11852)
- Join-discovery benchmarks: LakeBench (PVLDB 17, 2024) uses P@k/R@k for joinable/unionable table search — [LakeBench PDF](https://www.vldb.org/pvldb/vol17/p1925-chai.pdf); DeepJoin uses pre-trained LMs for joinable table discovery — [DeepJoin, PVLDB](https://dl.acm.org/doi/10.14778/3603581.3603587); a 2025 critique argues benchmark scores often fail to measure true semantic capability because simple lexical or generic embeddings already score high — [Something's Fishy in the Data Lake, arXiv 2505.21329](https://arxiv.org/pdf/2505.21329) (claim taken from search summary; not read in full)

### Inferences
- For a user uploading 2-10 CSVs, the reliable pipeline is: per-table PK candidates -> unary INDs across tables (desbordante SPIDER-class algorithms, or a simple set-containment check on distinct values when data fits in memory) -> keep INDs whose RHS is a PK candidate -> score by name similarity (`customer_id` vs `id` in `customers`), containment ratio, cardinality ratio (many-to-one), distribution similarity, and drop surrogate-integer coincidences (HoPF consecutive-range rule).
- Small-integer ID columns (1..N) produce many spurious inclusions; name evidence is essential to disambiguate them.
- Use approximate INDs (e.g., >= 95% containment) because real FKs have orphans; report orphan rate as a data-quality fact.
- LLMs add most value when names are coded/abbreviated or when the join is semantic (different values for same concept); for equal-value joins they add little over overlap statistics.

### Gaps
- Aurum and Starmie numbers were not retrieved in this pass.
- No published precision/recall found for LLM-only foreign key detection (without value-overlap evidence) on a standard benchmark.

---

## Q6. Target column detection and task type (classification vs regression)

### Takeaway
Every mainstream AutoML tool checked requires the user to name the target (AutoGluon `label`, H2O `y`, Vertex AI target column); none guess it. They do infer *task type* from the target with simple cardinality/dtype rules (AutoGluon's are public and reproducible). Target inference itself has been done by LLMs from schema only (AnnotatedTables, GPT-3.5, 2,720 usable tables) but validated only weakly ("most" tasks had AUROC > 0.5); it is a **suggestion** capability, not a reliable one.

### Cited Findings
- AutoGluon `TabularPredictor`: `label` is a required argument ("Name of the column that contains the target variable to predict"); if `problem_type=None` it is inferred from label values — [AutoGluon API](https://auto.gluon.ai/stable/api/autogluon.tabular.TabularPredictor.html)
- AutoGluon's exact inference rules (`infer_problem_type`): drop NaN/inf; exactly 2 unique values -> binary; dtype object/category/string -> multiclass; float -> multiclass only if unique_ratio <= threshold AND unique_count <= 1000 AND all values are integer-valued, else regression; int -> multiclass if unique_ratio <= threshold AND unique_count <= 1000, else regression; threshold = 0.05 if rows > 1000, else 0.1. The source carries a TODO admitting integer labels with a wide spread "could still be regression" — [AutoGluon source, core/utils/utils.py](https://github.com/autogluon/autogluon/blob/master/core/src/autogluon/core/utils/utils.py)
- H2O AutoML requires the target in `train(y=...)` — [H2O AutoML docs](https://docs.h2o.ai/h2o/latest-stable/h2o-docs/automl.html) (via search summary); Vertex AI tabular: the user designates the target column — [search summary citing Google docs](https://docs.cloud.google.com/video-intelligence/automl/docs?authuser=0)
- AnnotatedTables (Hu et al., 2024): ChatGPT (GPT-3.5) was given each table's name, column names, dtypes (and a sample row in the SQL setup) and asked to pick numeric input columns and a categorical target "such that the target may be predicted from the inputs non-trivially", answering in JSON; tables where models could not be trained were discarded; 2,720 classification problems remained (out of 32,119 Kaggle databases); "most" problems had AUROC > 0.5 for both TabPFN and AutoGluon, which the authors take as evidence targets have non-trivial relationships with inputs — [AnnotatedTables arXiv 2406.16349](https://arxiv.org/pdf/2406.16349)
- Same paper: TabPFN performs on par with AutoGluon on average over those 2,720 LLM-annotated tasks — [AnnotatedTables](https://arxiv.org/pdf/2406.16349)
- A 2025 arXiv paper uses LLMs "pre-hoc" to guide AutoML model selection and benchmarking for tabular datasets from dataset descriptions — [arXiv 2510.01842](https://arxiv.org/pdf/2510.01842) (not read in detail)

### Inferences
- "AUROC > 0.5 for most tables" is a very weak validation: it shows the chosen column is somewhat predictable, not that it is the column a human would choose. No precision against human-chosen targets was reported. Treat LLM target guessing as ranking suggestions.
- Practical target-candidate scoring (HEURISTIC): name cues (`target, label, y, outcome, class, churn, default, fraud, survived, price, sales, status, result, is_*`), last-column position (Kaggle/UCI convention), not a key/UCC, not a date, not free text, not constant, low missingness; and a data-driven check: how well other columns predict it (quick LightGBM/TabPFN CV) — combined with an LLM ranking over names + a few rows. Always require user confirmation.
- Leakage traps a target detector must flag: columns that are functionally dependent on the candidate target (FD target -> X or X -> target with near-zero error), post-outcome timestamps, IDs that encode the label; the FD/approximate-FD profiling from Q1 directly supports this.
- Task-type inference: copy AutoGluon's rules but add: integer labels with wide spread (e.g., counts, years, prices in integers) -> regression; ordered small-integer (Likert) -> ordinal/multiclass flag; if the "target" is a datetime or a value per entity over time -> forecasting, not tabular regression.
- A dataset may legitimately have no target (descriptive analysis, clustering); the system should allow "none".

### Gaps
- PyCaret, FLAML, auto-sklearn and DataRobot target handling was not directly verified in this pass (widely understood to require an explicit target, but not sourced here).
- No benchmark found that measures top-1/top-k accuracy of target-column identification versus human ground truth (e.g., on OpenML/Kaggle where the target is known). This is an **OPEN**, easily-constructible evaluation.

---

## Q7. What is reliably automatable vs requires a human

### Takeaway
Reliable: exact/approximate profiling statistics (uniqueness, UCCs up to small size, INDs, FDs with bounded LHS), datetime detection and regular-frequency inference, task-type inference once the target is known, value-overlap joins on clean IDs. Suggest-and-confirm: primary key choice, FK choice, reshape operator, dataset kind, grain description. Human/LLM-assisted and unmeasured: target choice, semantic joins on coded schemas, survey/experiment recognition.

### Cited Findings
- Profiling is exact but result sets explode and need interpretation/ranking — [Papenbrock et al. 2015](http://www.vldb.org/pvldb/vol8/p1082-papenbrock.pdf)
- PK/FK: 88% / 91% average recall with a design that expects expert validation — [HoPF](https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2020_jiang_holistic.pdf)
- Reshaping: 57% top-1, 75% top-3 without examples — [Auto-Tables](https://arxiv.org/html/2307.14565v2)
- Time series: tools require user-declared time/entity columns; `infer_freq` returns None on irregular data — [AutoGluon TS](https://auto.gluon.ai/stable/tutorials/timeseries/forecasting-indepth.html); [ydata-profiling](https://docs.profiling.ydata.ai/latest/features/time_series_datasets/); [pandas](https://pandas.pydata.org/docs/reference/api/pandas.infer_freq.html)
- Target: all checked AutoML tools require it — [AutoGluon](https://auto.gluon.ai/stable/api/autogluon.tabular.TabularPredictor.html); [H2O](https://docs.h2o.ai/h2o/latest-stable/h2o-docs/automl.html)
- Joins: near-perfect on instance-overlap joins, Hit@5 0.71 on coded ERP schemas even with LLM enrichment — [ColRel](https://arxiv.org/pdf/2608.26750)

### Inferences
- Architecture implied by the evidence: deterministic profiling core (desbordante/pandas) -> heuristic scorers producing ranked hypotheses with confidence and evidence strings -> optional LLM pass over column names + small samples to name the grain, rank targets and label dataset kind -> single human confirmation step for PK, target, and any reshape. This matches how the best research systems are designed (recall-oriented candidates, human validates).
- Hype to discount: claims that an LLM "understands your dataset" end-to-end. The only measured LLM-vs-system comparison found for structure (Auto-Tables) had GPT-3.5 at 2.9% top-1; LLM target annotation was validated only by AUROC > 0.5; LLM schema matching is sensitive to prompt context size.

### Gaps
- No 2025-2026 end-to-end benchmark found that scores a system on all six structure questions for unknown tables.
- No measured study found on how often a single human confirmation step corrects automated key/target/kind guesses.
