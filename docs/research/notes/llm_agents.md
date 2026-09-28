# LLM / Agent-Based "AI Data Analyst" Systems: How They Understand Data, and How Well It Works

Research date: 2026-09-25. About 18 tool calls. Confidence tags: **[verified]** means I fetched or searched the primary source in this session. **[prior-knowledge]** means it comes from my training knowledge; I give the canonical URL but did not re-fetch it this session, so the report writer should treat it as lower confidence. Paper numbers are what the authors report, not independent replications, unless noted.

---

## Q1. How does each system feed the dataset to the LLM, what does its data-understanding step output, and how are stages split among agents and models?

### Takeaway
There are three families. (a) **Static summary in the prompt**: LIDA's summarizer, PandasAI, and AutoKaggle's Reader give the LLM computed stats and sample rows. (b) **Code-execution discovery**: Data Interpreter, ChatGPT ADA, the Colab agent and AIDE have the LLM write `df.head()/info()` style code and read the output. (c) **Hybrid "profile-by-generated-script"**: DS-STAR has an analyzer agent write and run one Python script per file to produce a description, and that description then conditions every later step. That approach has the strongest ablation evidence of the three (see Q3). Multi-phase pipelines such as AutoKaggle split work into fixed phases (understanding → preliminary EDA → cleaning → in-depth EDA → features → modelling). They pass markdown reports between phases, and they already route cheap models to the reading and summarising roles.

### Cited Findings

**DS-STAR (Google, arXiv 2509.21825, 2025) [verified]**
- A data-file analyzer agent generates a Python script for each data file that parses and loads it and "extract[s] its essential properties". For structured data that means column names and data types. For unstructured data it means file metadata and text summaries. The script is executed (`d_i = exec(s_desc^i)`), and the resulting descriptions become context for all later planning. This lets the system handle JSON, unstructured text and markdown alongside CSV. — [DS-STAR paper (HTML)](https://arxiv.org/html/2509.21825)
- Agents: **Planner** (next high-level executable step, from query plus data descriptions), **Coder** (implements the plan), **Verifier** (LLM judge of whether the cumulative plan, code and execution result are sufficient), **Router** (decides whether to add a new step or fix an existing one), **Debugger** (fixes errors using tracebacks plus "rich data context"), **Finalizer** (output formatting), and **Retriever** (embedding top-K file selection when there are more than 100 files). — [DS-STAR paper](https://arxiv.org/html/2509.21825)
- Base model is Gemini-2.5-Pro with at most 20 rounds per task. DS-STAR+ (for research reports) uses **Gemini-2.5-Flash for most modules and Gemini-2.5-Pro for the writer agent**. — [DS-STAR paper](https://arxiv.org/html/2509.21825)
- Cost: about 3.5x more input tokens than ReAct, about $0.23 per task with Gemini-2.5-Pro. — [DS-STAR paper](https://arxiv.org/html/2509.21825)

**Data Interpreter (MetaGPT / DeepWisdom, arXiv 2402.18679; ACL Findings 2025) [verified]**
- Has no dedicated static profiling step. Understanding is built up through a **hierarchical task graph**, where each node holds a task description, type, status, execution feedback and dependencies, plus an **action graph** of executable code snippets. Context is "automatically constructed and acquired through the inter-dependencies among tasks, avoiding the need to retrieve the entire context at once". In practice the early nodes are EDA and data-inspection code whose outputs feed later nodes. — [Data Interpreter paper (HTML)](https://arxiv.org/html/2402.18679)
- Tools are retrieved by semantic match between task metadata and tool schemas before code generation. — [Data Interpreter paper](https://arxiv.org/html/2402.18679)
- Part of the MetaGPT framework as an off-the-shelf tool. — [MGX blog](https://mgx.dev/blog/data-interpreter)

**LIDA (Microsoft, arXiv 2303.02927, 2023) [partly verified]**
- Has a SUMMARIZER → GOAL EXPLORER → VISGENERATOR → INFOGRAPHER pipeline, plus edit, explain, evaluate/repair and recommend. The summarizer produces "a compact summary of the data". — [microsoft/lida GitHub](https://github.com/microsoft/lida)
- The repo itself warns that LIDA works best with datasets that have "a small number of columns (<= 10)" because of context-size limits. That is a direct admission that summary-in-prompt profiling does not scale to wide tables. — [microsoft/lida GitHub](https://github.com/microsoft/lida)
- Reported error rate: "< 3.5% on over 2200 visualizations generated (compared to a baseline of over 10% error rate)". This is visualization-code execution errors, not analytical correctness. — [microsoft/lida GitHub](https://github.com/microsoft/lida)
- [prior-knowledge] The summarizer has two stages. First, pandas-based stats per column: dtype, number of unique values, a few sampled values, min/max/std for numeric columns. Second, an optional LLM "enrichment" pass that adds a semantic type and a natural-language description per field and for the dataset. The result is a compact JSON summary. The `summary_method` options are "default" (stats only) and "llm" (enriched). — [LIDA paper](https://arxiv.org/abs/2303.02927)
- License is MIT. The repo shows about 160 commits and is not archived. — [microsoft/lida GitHub](https://github.com/microsoft/lida). [prior-knowledge] Activity has been low since 2024.

**AutoKaggle (M-A-P / ByteDance Seed, arXiv 2410.20424, ICLR 2025 submission) [verified]**
- Six phases: "(i) background understanding, (ii) preliminary exploratory data analysis, (iii) data cleaning, (iv) in-depth exploratory data analysis, (v) feature engineering, and (vi) model building, validation, and prediction". — [AutoKaggle paper (HTML)](https://arxiv.org/html/2410.20424)
- Data-understanding input: the **Reader** reads the competition's overview.txt and "the sample data of both training and testing sets". Its output is a structured `competition_info.txt` in markdown. Preliminary EDA then runs code. — [AutoKaggle paper](https://arxiv.org/html/2410.20424)
- Agents: Reader, Planner, Developer, Reviewer, Summarizer. At the end of each phase the Summarizer writes a report answering questions such as "which features were involved in this phase? What changes did they undergo?", which is the hand-off context for the next phase. — [AutoKaggle paper](https://arxiv.org/html/2410.20424)
- **Model routing already built in**: Reader, Reviewer and Summarizer run on **GPT-4o-mini**. Planner runs on GPT-4o or o1-mini. Developer runs on GPT-4o. — [AutoKaggle paper](https://arxiv.org/html/2410.20424)

**Google Colab Data Science Agent (Dec 2024 trusted testers; public March 2025) [verified]**
- Gemini 2.0-powered. The user uploads a dataset and describes a goal, and the agent generates a full executable Jupyter notebook (plan, then code cells), rather than returning snippets. — [Google Developers Blog](https://developers.googleblog.com/en/data-science-agent-in-colab-with-gemini/); [VentureBeat](https://venturebeat.com/ai/google-launches-free-gemini-powered-data-science-agent-on-its-colab-python-platform)
- At launch it ranked 4th on the DABstep leaderboard, behind o3-mini, o1 and Claude 3.5 Sonnet agents. — [VentureBeat](https://venturebeat.com/ai/google-launches-free-gemini-powered-data-science-agent-on-its-colab-python-platform)
- Vendor anecdote: Lawrence Berkeley National Lab reportedly cut processing time "from one week to five minutes". This is a single vendor-reported case. — [learnprompting summary](https://learnprompting.org/blog/google-data-science-agent)

**Agent K v1.0 (Huawei Noah's Ark / UCL, arXiv 2411.03562) [verified, via secondary summaries]**
- An end-to-end Kaggle agent built on structured reasoning and experiential learning (memory). It reports a 92.5% success rate across tabular, CV, NLP and multimodal tasks. Against 5,856 human Kaggle competitors it ranked in the top 38%. The "Grandmaster level" headline is based on medal-equivalent counts, not an actual Kaggle rank. — [Paper PDF](https://arxiv.org/pdf/2411.03562); [Lukyanenko review](https://andlukyane.com/blog/paper-review-agentk)

**Others (mostly prior knowledge, not re-verified)**
- **AIDE (Weco AI, `WecoAI/aideml`)** [prior-knowledge]: frames ML engineering as tree search over candidate solution scripts (draft, debug, improve), choosing nodes by validation metric. It has no separate profiling stage. Data understanding happens implicitly through the preview it gets (a generated directory/file preview with shapes and column info) and through code execution. MIT license. Technical report is arXiv 2502.13138. — [aideml GitHub](https://github.com/WecoAI/aideml)
- **DS-Agent (arXiv 2402.17453, ICML 2024)** [prior-knowledge]: case-based reasoning. It retrieves human expert Kaggle solutions and insights to plan, then revises based on execution feedback. It has a development stage (full CBR loop) and a cheaper deployment stage that adapts past successful solutions. The abstract reports a 100% success rate in development with GPT-4 and a low per-run deployment cost (about $1.60 with GPT-4, about $0.13 with open-source models). I did not re-verify these numbers. — [DS-Agent paper](https://arxiv.org/abs/2402.17453)
- **ChatGPT Advanced Data Analysis / Code Interpreter** [prior-knowledge]: a sandboxed Python kernel. The model usually starts by loading the file with pandas and printing `head()`, `info()` and `describe()`, and all later answers are conditioned on those printed outputs. It has no persistent profile artifact. OpenAI has published no benchmark numbers for ADA itself.
- **PandasAI (`sinaptik-ai/pandas-ai`)** [prior-knowledge]: sends the schema plus a few sample rows (optionally anonymized or synthetic) to the LLM, which writes pandas or SQL code that runs locally. It has no multi-step profiling. The core library is MIT, with an enterprise-licensed folder.
- **Data Formulator (`microsoft/data-formulator`, arXiv 2309.10094; DF2 arXiv 2408.16119)** [prior-knowledge]: a visualization-authoring tool. The user specifies "concepts" and encodings, and the AI writes data transformation code. Data understanding is mostly delegated to the user plus a table sample in the prompt. MIT, actively maintained through 2025.
- **Jupyter AI** [prior-knowledge]: a chat and magic-command extension for JupyterLab (BSD-3). It can include notebook or cell context but has no dedicated dataset profiler.
- **Julius AI**: a closed commercial product. I found no technical documentation of its data-ingestion architecture. Practitioner comparisons note "persistent data context" and automatic charts. — [RankerToolAI comparison](https://rankertoolai.com/blog/julius-ai-vs-chatgpt-data-analysis/) (low-quality source)
- 2025–2026 successors seen in search results but not examined: DatawiseAgent (notebook-centric, arXiv 2503.07044), "Scaling Generalist Data-Analytic Agents" (arXiv 2509.25084), DataSage (arXiv 2511.14299), EvoDS (arXiv 2606.03841), and a CBR-augmented R&D-Agent with a local small LM (arXiv 2606.05250). — [DatawiseAgent](https://arxiv.org/pdf/2503.07044); [Scaling Generalist Data-Analytic Agents](https://arxiv.org/pdf/2509.25084); [EvoDS](https://arxiv.org/pdf/2606.03841); [CBR R&D-Agent](https://arxiv.org/pdf/2606.05250)

### Inferences
- The field has converged on **"understanding = run code, keep the printed output as context"** rather than dumping raw rows. The difference between systems is whether that output is (i) produced once as a structured artifact (DS-STAR descriptions, AutoKaggle competition_info.txt and phase reports) or (ii) left scattered through a chat or notebook history (ADA, Colab, Data Interpreter).
- Static summary-in-prompt (LIDA) hits a hard limit around 10 columns. For wider tables, a design needs per-column profiles that are compressed or retrieved.
- Phase reports (AutoKaggle) and data descriptions (DS-STAR) are the natural hand-off points for multi-model pipelines: a cheap model can write or consume them.

### Gaps
- I could not confirm the exact current LIDA summarizer fields from the repo page, because the fetched page lacked module detail. The description above is prior knowledge.
- I found no public architecture documentation for Julius AI or the internals of ChatGPT ADA.
- I did not examine the AutoGen and CrewAI data-analysis examples in detail. They are generic "coder + executor (+ critic)" conversation patterns with no dedicated profiling step (prior knowledge).
- I did not verify current maintenance status beyond LIDA: last commit dates for aideml, AutoKaggle, DS-Agent, MetaGPT or data-formulator. DS-STAR's official code release status was not checked.

---

## Q2. What do benchmarks show about where agents fail, especially misreading data, wrong assumptions about columns, and not checking data quality?

### Takeaway
Agents do well on "easy", single-file, well-described tasks (about 75–95%). They collapse on tasks that require cross-referencing documentation, domain rules or multiple heterogeneous files: DABstep hard is about 14% for plain agents and about 45% for the best specialised system. Observed failure modes are planning failures (not consulting documentation at the right time), format and instruction failures, Value/Key errors from wrong assumptions about data, and brittle cleaning and feature-engineering code. There is little quantified breakdown of "misread the data" errors specifically.

### Cited Findings

**DABstep (Adyen + Hugging Face, arXiv 2506.23719, 2025) [verified]**
- 450 tasks (95 core questions parameterised): 72 easy (16%) and 378 hard (84%). Built from a real financial-payments analytics platform. Files include payments.csv (138k+ rows), fees.json (1,000+ entries), merchant_data.json, merchant_category_codes.csv, acquirer_countries.csv, manual.md and payments-readme.md. Answers are factoid-style with automatic checking. — [DABstep paper (HTML)](https://arxiv.org/html/2506.23719)
- Best baseline agents on hard tasks: o4-mini 14.55% (easy 76.39%), Claude 3.7 Sonnet 13.76% (75.00%), o3-mini 13.76% (72.22%), Gemini 2.5 Pro 12.70% (66.67%). Cost per full run ranged from $2 to $435 depending on model. — [DABstep paper](https://arxiv.org/html/2506.23719)
- Failure modes (qualitative, not quantified): agents "fail to consult required documentation at the right point" and miss implicit rules; they write inefficient low-level code (explicit for-loops); they frequently "fail to follow the specified output format guidance"; and o1 and R1 show high prompt sensitivity. — [DABstep paper](https://arxiv.org/html/2506.23719)
- Specialised systems do much better: DS-STAR scores 87.50% easy and 45.24% hard, versus Amity DA Agent 80.56%/41.01%, ReAct 81.94%/19.84% and AutoGen 59.72%/10.32% (numbers from the DS-STAR paper). — [DS-STAR paper](https://arxiv.org/html/2509.21825)

**DSBench (arXiv 2409.07703, ICLR 2025) [verified]**
- Best agent on data-analysis tasks: AutoGen + GPT-4o at 34.12%, versus vanilla GPT-4o at 23.39% and humans at 64.06% on sampled tasks. Data modelling: best agent 34.74% RPG (relative performance gap) versus human 65.02%. — [DSBench (OpenReview PDF)](https://openreview.net/pdf?id=DSsSPr0RZJ)

**InfiAgent-DABench (arXiv 2401.05507, ICML 2024) [verified]**
- GPT-4 scored 78.99%. [prior-knowledge] The benchmark has 257 questions over 52 CSV files, uses closed-form formatted answers, and is now close to saturated. — [InfiAgent-DABench](https://arxiv.org/pdf/2401.05507)
- Data Interpreter (GPT-4o) reports 94.93% versus a 75.92% baseline. — [Data Interpreter](https://arxiv.org/html/2402.18679). Search results say that **reproducibility challenges have been noted for the 94.93% figure**. — [search summary referencing DatawiseAgent / Scaling Generalist Data-Analytic Agents](https://arxiv.org/pdf/2509.25084) (I did not locate the exact sentence, so treat as unconfirmed.)

**DA-Code (arXiv 2410.07331, EMNLP 2024) [verified, with a conflict]**
- 500 tasks covering data wrangling, EDA and ML. The DA-Agent baseline has an overall score of 31.5 with a 99.5% completion rate, according to a search summary. [prior-knowledge] The abstract states the best LLM reaches about 30.5% accuracy, so the two figures are 30.5 and 31.5 depending on source and configuration. — [DA-Code](https://arxiv.org/pdf/2410.07331)
- On DA-Code, DS-STAR scores 38.5, model-only Gemini-2.5-Pro 37.0, ReAct 22.5 and AutoGen 30.8. **Agent scaffolding adds little over a strong base model here.** — [DS-STAR paper](https://arxiv.org/html/2509.21825)

**KramaBench (data-lake pipelines) [verified, via DS-STAR]**
- DS-STAR 44.69%, DA-Agent 39.79%, ReAct 30.31%, AutoGen 22.83%. — [DS-STAR paper](https://arxiv.org/html/2509.21825)

**AutoKaggle error analysis [verified]**
- The most frequent errors are Value Errors (49 occurrences) and Key Errors (44). Key Errors are the typical "wrong column-name assumption" failure. Data-cleaning and feature-engineering phases had the highest error rates, 25% and 22.5%. — [AutoKaggle paper](https://arxiv.org/html/2410.20424)
- AutoKaggle (GPT-4o) scored 0.85 valid submission and 0.82 comprehensive score across 8 Kaggle tasks, with an average valid submission rate 28% higher than AIDE. — [AutoKaggle paper](https://arxiv.org/html/2410.20424); [HF paper page](https://huggingface.co/papers/2410.20424)

**MLE-bench (OpenAI, arXiv 2410.07095) and 2026 leaderboard [partly verified]**
- [prior-knowledge] The original result: o1-preview + AIDE won at least a bronze medal in 16.9% of 75 Kaggle competitions.
- 2026 state: MLEvolve claims #1 on the MLE-bench leaderboard with a 65.3% medal rate on a 12-hour budget. Famou-Agent 2.0 reports 80.3% on MLE-Bench *Lite* over 24h with Gemini-3-Pro. ScienceFlow reports 70.22 ± 1.18% over 24h. EurekAgent reports 85.71% on a *selected subset*. These are self-reported and use different subsets and budgets, so they are not directly comparable. — [MLEvolve GitHub](https://github.com/InternScience/MLEvolve); [EurekAgent](https://arxiv.org/pdf/2606.13662); [ScienceFlow](https://arxiv.org/pdf/2608.14354)
- One paper documents a **medal-rate gap between MLE-bench scores and real live-Kaggle leaderboards**, which suggests MLE-bench overstates real performance. — [ResearchGate figure](https://www.researchgate.net/figure/Medal-rate-gap-between-MLE-Bench-leaderboard-and-leaderboard-of-real-Kaggle-competition_tbl1_394488122)

**Insight-discovery agents [verified]**
- DataSage (Nov 2025) names three consistent limitations of current data-insight agents: "insufficient domain knowledge utilization", "shallow analytical depth" and "error-prone code generation". Its fixes are external knowledge retrieval, multi-role debate and multi-path reasoning, evaluated on InsightBench. — [DataSage arXiv 2511.14299](https://arxiv.org/abs/2511.14299)
- ConDABench (arXiv 2510.13835) evaluates LLMs interactively for data analysis, which points to underspecified questions and clarification as a recognised failure area. — [ConDABench](https://arxiv.org/pdf/2510.13835)

**DiscoveryBench, BLADE, DSEval [prior-knowledge, not re-verified]**
- DiscoveryBench (arXiv 2407.01725): data-driven hypothesis discovery; the best system scores about 25%. BLADE (arXiv 2408.09667): agents make basic but narrow analysis decisions compared with the diversity of expert analyses. DSEval (arXiv 2402.17168): a "bootstrapped" DS-agent evaluation. — [DiscoveryBench](https://arxiv.org/abs/2407.01725); [BLADE](https://arxiv.org/abs/2408.09667); [DSEval](https://arxiv.org/abs/2402.17168)

### Inferences
- The largest failure category on realistic benchmarks is **understanding the data plus its documentation and domain rules**, not coding. The hard/easy gap on DABstep (about 14% vs 75% for raw agents) is about joining files and applying rules from manual.md. That is a data-understanding problem.
- Key Errors and Value Errors dominating AutoKaggle's error log is indirect evidence that agents code against assumed schemas and types rather than observed ones.
- Benchmark saturation is uneven. InfiAgent-DABench is near-saturated and has reproducibility doubts, while DABstep-hard, DSBench and DiscoveryBench remain far from human level.

### Gaps
- I found no benchmark that quantifies what share of errors come specifically from "misread column semantics" or "ignored data-quality issues" such as missing values, duplicates or unit mismatches. DABstep gives qualitative categories only.
- I did not fetch the current DABstep leaderboard (2026). Top entries may exceed DS-STAR's 45%.

---

## Q3. Is there evidence that explicit profiling or summarising before analysis helps, compared with letting the agent explore with code? What about hallucinated statistics and validation such as "numbers must come from code"?

### Takeaway
The strongest direct evidence is DS-STAR's ablation. Removing the data-file analyzer, which is a code-generated, executed profile per file, drops DABstep-hard accuracy from **45.24% to 26.98%**, a 40% relative loss and the largest drop of any component. Verification and testing components also carry large measured gains: AutoKaggle's unit tests (0.85 vs 0.10 completion) and DS-STAR's verifier (45.24 vs 34.66). The best profiling is itself code-generated and executed, so it is not "profile vs code" but "profile via code, once, up front, as a persistent artifact".

### Cited Findings
- DS-STAR ablation on DABstep hard: full system 45.24%. Without the analyzer (data descriptions) 26.98%. Without the verifier 34.66%. Without the router 39.95%. — [DS-STAR paper](https://arxiv.org/html/2509.21825)
- DS-STAR's debugger uses tracebacks **plus data descriptions** ("rich data context") to fix errors, so the profile is reused throughout the loop and not only for planning. — [DS-STAR paper](https://arxiv.org/html/2509.21825)
- AutoKaggle ablations: without unit tests, completion falls to 0.10 (vs 0.85). Without its ML tools library, valid submission falls to 0.58 (vs 0.85). — [AutoKaggle paper](https://arxiv.org/html/2410.20424)
- Data Interpreter ablations: iterative graph refinement and programmable node generation (step-by-step verified code) each contribute measurable gains; the paper reports a +10.6% comprehensive-score boost for node generation. — [Data Interpreter paper](https://arxiv.org/html/2402.18679)
- LIDA's self-evaluate-and-repair loop reduces visualization errors from over 10% to under 3.5%. — [microsoft/lida](https://github.com/microsoft/lida)
- Practitioner reports on hallucinated statistics (low-to-moderate source quality, mostly SEO-style comparison blogs):
  - the most dangerous failure is "confident-looking wrong answers rather than admitting uncertainty", for example silently wrong year-over-year percentages when time series have gaps
  - all tested tools (ChatGPT, Julius, Claude) "assume your data is mostly clean"
  - with abstract column labels or sparse data, tools can "hallucinate summary statistics"
  - re-running the same question gives different analytical choices that the tool does not flag

  — [RankerToolAI](https://rankertoolai.com/blog/julius-ai-vs-chatgpt-data-analysis/); [Fastero](https://fastero.com/blog/chatgpt-vs-julius-ai-data-analysis-compared); [Infinisynapse](https://infinisynapse.com/en/blog/julius-ai-data-analysis)
- A generic industry article describes data-analysis hallucination as the model citing a figure (e.g., "sales increased 15% in 2020") that exists nowhere in the data. — [Maxim AI](https://www.getmaxim.ai/articles/ensuring-reliability-in-ai-agents-addressing-hallucinations-in-llm-powered-applications/)
- Multi-agent error propagation ("hallucination cascade") is now studied directly (arXiv 2606.07937). This matters for phase-based pipelines, where a wrong early summary contaminates later phases. — [Hallucination Cascade](https://arxiv.org/pdf/2606.07937)

### Inferences
- A practical design rule supported by the evidence: (1) generate the profile **by executing code**, not by LLM reading of rows; (2) store it as a structured artifact reused by planner and debugger; (3) add an explicit verifier or test step; (4) have final reports cite only numbers that appear in execution outputs. Point (4) is standard practice in DS-STAR, ADA-style systems and AutoKaggle, but I found no paper that isolates "numbers must trace to code output" as an ablation.
- Phase pipelines are at risk of cascading errors. Validating the understanding-stage artifact, for example re-checking dtypes and null counts with code, is cheap insurance.

### Gaps
- I found no controlled study comparing a *static LLM-free profile* (e.g., ydata-profiling output) in the prompt against a code-generated profile against pure exploration.
- I found no quantitative rate of hallucinated numbers in final reports of any production AI analyst. Practitioner claims are anecdotal and come from low-rigor blogs.
- I did not locate peer-reviewed practitioner critiques, for example from well-known data scientists' blogs. The search surfaced mainly vendor and SEO comparison posts.

---

## Q4. Multi-model routing: is there evidence for cheap models on some stages and strong models on others?

### Takeaway
Two data-science systems already route in production designs. AutoKaggle uses GPT-4o-mini for its Reader, Reviewer and Summarizer and GPT-4o or o1-mini for planning and coding. DS-STAR+ uses Gemini-2.5-Flash for most modules and 2.5-Pro only for writing. Neither publishes a clean ablation of the routing choice itself. Base-model strength strongly affects the hard tasks: DS-STAR with DeepSeek-V3 falls from 45% to 28.6% on DABstep-hard. Generic (non-DS) evidence such as Minions supports planner-strong / worker-cheap splits.

### Cited Findings
- AutoKaggle model assignment: Reader, Reviewer and Summarizer on GPT-4o-mini; Planner on GPT-4o or o1-mini; Developer on GPT-4o. — [AutoKaggle paper](https://arxiv.org/html/2410.20424)
- DS-STAR+: Gemini-2.5-Flash for most modules, Gemini-2.5-Pro for the writer. — [DS-STAR paper](https://arxiv.org/html/2509.21825)
- DS-STAR's model sensitivity on DABstep: Gemini-2.5-Pro 87.50/45.24, GPT-5 88.89/43.12, DeepSeek-V3 79.17/28.57 (easy/hard). The architecture transfers across frontier models, but a weaker model loses about 17 points on hard tasks. — [DS-STAR paper](https://arxiv.org/html/2509.21825)
- DABstep leaderboard: small and cheap reasoning models (o4-mini 14.55%, o3-mini 13.76%) match or beat larger models (Gemini 2.5 Pro 12.70%) on hard tasks, and run costs span $2 to $435. — [DABstep paper](https://arxiv.org/html/2506.23719)
- DS-Agent reports a cheap "deployment stage" that reuses past solutions with open-source models at much lower cost per run [prior-knowledge]. — [DS-Agent](https://arxiv.org/abs/2402.17453)
- General (non-DS) evidence: Stanford's Minions (2025) paired a small local model with a frontier model that decomposes tasks, reaching 97.9% of frontier quality at 5.7x lower cost (as reported in a secondary source). — [MindStudio blog](https://www.mindstudio.ai/blog/ai-model-routing-cut-costs-planning-execution). TACIT-Switch (arXiv 2608.27911) learns when to escalate from a cheap to a strong model mid-task. — [TACIT-Switch](https://arxiv.org/pdf/2608.27911)
- A cautionary practitioner post argues that cheaper per-token models can produce the same total agent bill because of more steps and retries. — [beam.ai](https://beam.ai/agentic-insights/cheaper-llms-ai-agent-cost)

### Inferences
- The best-supported split for a data-analysis pipeline: a cheap model for reading, summarising, reviewing and formatting (these are "compress known information" tasks); a strong model for planning and for anything involving joining sources or domain rules, the DABstep-hard type of task. Profiling code is simple enough for a cheap model, but interpreting the profile against the question should use the strong model.
- Because DS-STAR's profile step is executed code, a cheap model producing it is low-risk. Any error surfaces as an execution error or odd output, not a silent hallucination.

### Gaps
- I found no published ablation that swaps only the summariser or profiler model (cheap vs strong) while holding everything else fixed in a DS agent.
- I did not verify the Minions numbers from the primary paper (secondary blog only).

---

## Licensing / maintenance quick reference (mostly prior knowledge, verify before relying on it)
- microsoft/lida: MIT, not archived, about 160 commits [verified]; low activity since 2024 [prior-knowledge].
- MetaGPT (Data Interpreter): MIT, active [prior-knowledge].
- WecoAI/aideml: MIT [prior-knowledge].
- microsoft/data-formulator: MIT, active 2025 [prior-knowledge].
- AutoKaggle (multimodal-art-projection): code released; license not checked.
- DS-Agent (guosyjlu/DS-Agent): code released; license not checked.
- PandasAI: MIT core with an enterprise-licensed directory [prior-knowledge].
- Jupyter AI: BSD-3 [prior-knowledge].
- MLEvolve (InternScience): open source on GitHub [verified exists]; license not checked.
- DS-STAR: whether official code was released was not checked.
