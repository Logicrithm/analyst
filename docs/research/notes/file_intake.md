# Stage 0 Intake: Reading an Unknown Tabular File Correctly (format, encoding, dialect, header/table region, sizing)

Research date: 2026-09-25. Numbers below are as reported by the cited source; vendor-reported benchmarks are flagged as such. Items marked "[unverified this session]" come from background knowledge and were not re-checked against a live source here; the report writer should treat them as lower confidence.

## 1. Format detection: magic bytes vs extension, and what the big readers do

### Takeaway
Binary formats (xlsx/ods = ZIP, xls = OLE2, Parquet = `PAR1`, SQLite = `SQLite format 3\0`, gzip/bz2/xz/zstd, SPSS `$FL2`, Feather/Arrow `ARROW1`) are reliably identified by magic bytes; text formats (CSV/TSV/JSON/JSONL/XML/HTML/fixed-width) have no magic and are where classic libmagic-style tools are weakest. Google's Magika (deep-learning, ICSE 2025) is the only tool with a published head-to-head benchmark and claims its largest gains precisely on text types. A practical design is: magic bytes first for binary, then content probing for text, with the extension as a tie-breaker hint, never as ground truth.

### Cited Findings
- Magika (Google) is a deep-learning content-type detector; the model runs on one CPU with ~1MB of weights; inputs are three 512-byte windows from the beginning, middle and end of the file; ~5 ms per file after model load — [Magika ICSE 2025 listing](https://www.computer.org/csdl/proceedings-article/icse/2025/056900a695/251mGPEq0Ok); [Magika paper PDF](https://reyammer.io/publications/2025_icse_magika.pdf)
- Magika paper: trained on 24M samples for 113 content types (GitHub + VirusTotal), average F1 99% on a 1.2M-sample holdout; reports +4% F1 over the best existing tool on binary types and +22% F1 on text types. Later versions: ~100M samples, 200+ content types, ~99% average accuracy — [Magika paper](https://reyammer.io/publications/2025_icse_magika.pdf); [google/magika GitHub](https://github.com/google/magika)
- puremagic: pure-Python, zero runtime dependencies, cross-platform alternative to python-magic/libmagic; since v2.0 it has a "deep scan" doing content-aware analysis for Office documents, text, CSV, JSON, HDF5 and scientific formats. Trade-off: fewer file types than libmagic — [puremagic GitHub](https://github.com/cdgriffith/puremagic); [Libraries.io puremagic 2.2.0](https://libraries.io/pypi/puremagic)
- python-magic wraps libmagic (the Unix `file` command's library) and needs the libmagic system library installed, making it less portable (notably on Windows) — [CodeCut python-magic article](https://codecut.ai/python-magic-file-type-detection/); [puremagic GitHub](https://github.com/cdgriffith/puremagic)
- chardet 7.x (2026 rewrite) also added MIME-type detection of "40+ binary file formats" via magic numbers as part of its detection pipeline — [chardet PyPI](https://pypi.org/project/chardet/); [chardet GitHub](https://github.com/chardet/chardet)
- Frictionless `describe` auto-detects the source type and produces a Resource/Schema/Package descriptor; `resource.infer(stats=True)` adds encoding, hash, field counts and schema. Its own guide shows a failure: on `country-2.csv` with a comment line on top, default inference takes the comment line as the header and produces a malformed schema, so manual configuration was needed — [Frictionless "Describing Data" guide](https://framework.frictionlessdata.io/docs/guides/describing-data.html)

### Inferences
- For v1 scope, a small hand-written signature table covers every binary format in scope: ZIP (`PK\x03\x04`, then inspect `[Content_Types].xml` / `mimetype` to tell xlsx from ods from docx), OLE2 (`D0 CF 11 E0`, xls or old .doc), `PAR1` at head and tail (Parquet), `ARROW1` (Feather v2/Arrow IPC), `SQLite format 3\0`, gzip `1F 8B`, bz2 `BZh`, xz `FD 37 7A 58 5A 00`, zstd `28 B5 2F FD`, SPSS `$FL2`/`$FL3`, Stata .dta (binary header / `<stata_dta>` for v117+), SAS7BDAT (fixed 32-byte magic). This needs no dependency and beats extension trust. [Signature bytes are from background knowledge, unverified this session.]
- Text-format disambiguation (CSV vs TSV vs JSON vs JSONL vs XML/HTML vs fixed-width) is better done by cheap parse attempts on a sample (json.loads on the first non-space char `{`/`[`; line-by-line json for JSONL; `<` for XML/HTML; delimiter consistency for CSV; column-aligned whitespace for fixed-width) than by libmagic. Magika is a reasonable optional second opinion, and it is the only option with a published text-type benchmark.
- Compressed inputs should be peeled first (detect compression by magic, decompress a stream, then re-run detection on the inner bytes), because extensions like `.csv.gz` are often right but `.gz` alone says nothing about the inner format.

### Gaps
- No independent benchmark was found comparing python-magic, puremagic and filetype on CSV/TSV/JSONL specifically; Magika's comparison is self-reported by Google.
- How pandas and Polars choose a reader: neither sniffs file format. The user picks `read_csv` / `read_excel` / `read_parquet` explicitly; pandas `read_excel` chooses its engine (openpyxl, xlrd, odf, pyxlsb, calamine) by extension/content. [unverified this session]
- DuckDB picks a reader from the file extension in `FROM 'file.ext'` (csv, parquet, json; `.gz`/`.zst` compression is inferred from the suffix). [unverified this session]

## 2. Encoding detection: chardet vs charset-normalizer vs cchardet/uchardet

### Takeaway
The field changed in 2026: chardet 7.x is an MIT-licensed rewrite that now claims to beat charset-normalizer on both accuracy and speed. charset-normalizer's own README now concedes a near-tie (chardet 7.5 at 99% vs charset-normalizer 98% on 477 files). Every published number is vendor-reported and was measured on small corpora. cchardet is the weakest and effectively legacy. For analysis intake, check the BOM and try strict UTF-8 first, then use a detector, and treat Latin-1 vs cp1252 vs other single-byte codepages as inherently ambiguous.

### Cited Findings
- charset-normalizer README benchmark on 477 files (CPython 3.12, charset-normalizer 3.5.1, chardet 7.5): chardet 99% accuracy, mean 0.4-0.6 ms/file (0.8 ms uncapped); charset-normalizer 98%, mean 0.4 ms, p99 2.7 ms; cchardet 94%, mean 0.6 ms. On a 272 MiB UTF-8 file, uncapped chardet took 3.4 s against 0.3 s for charset-normalizer (10x). The README says sub-ms differences are not meaningful and it will stop updating the benchmark — [charset-normalizer GitHub README](https://github.com/Ousret/charset_normalizer)
- charset-normalizer 3.5.1 is MIT-licensed; features: encoding detection, "Unicode transposition", language detection, CLI, binary detection — [charset-normalizer docs](https://charset-normalizer.readthedocs.io/en/latest/)
- chardet 7.0.0 release notes: MIT-licensed rewrite (previously LGPL), drop-in API replacement for 5.x/6.x; "96.8% accuracy on 2,179 test files" (+2.3 pp vs chardet 6.0.0, +7.7 pp vs charset-normalizer); 41x faster than 6.0.0 with mypyc (28x pure Python) and 7.5x faster than charset-normalizer; language detection 90.5% across 49 languages — [chardet 7.0.0 release](https://github.com/chardet/chardet/releases/tag/7.0.0)
- Later chardet 7.x marketing (PyPI): 99.7% accuracy (+15.3 pp vs chardet 6.0.0, +13.1 pp vs charset-normalizer 3.5.0), 312x faster than 6.0.0, 1.3x faster than charset-normalizer; 13-stage pipeline (BOM → magic numbers → structural probing → byte-validity filtering → bigram statistical models); Python 3.10+, zero dependencies; language detection 91.8% across 49 languages. The rewrite was done by maintainer Dan Blanchard using Claude — [chardet PyPI](https://pypi.org/project/chardet/); [chardet GitHub](https://github.com/chardet/chardet). **Conflict:** the 7.0.0 release notes say 96.8% while later PyPI text says 99.7%, and the deltas against chardet 6 and charset-normalizer also differ. These are probably different versions or test sets; none is independent.
- **Date conflict:** the fetched 7.0.0 release page was summarised as "March 4, 2025", but a Yocto patch upgrading python3-chardet 5.2.0 → 7.0.1 is dated 2026-03-05, and the 2026 rewrite is described as such elsewhere. March 2026 is the more consistent date — [Yocto patchwork](https://patchwork.yoctoproject.org/project/oe-core/patch/20260305074250.377829-1-jiaying.song.cn@windriver.com/); [chardet changelog 7.0.1](https://chardet.readthedocs.io/en/7.0.1/changelog.html)
- Latest chardet on Libraries.io is 7.4.3; the charset-normalizer README references chardet 7.5 — [Libraries.io chardet](https://libraries.io/pypi/chardet); [charset-normalizer README](https://github.com/Ousret/charset_normalizer)
- CleverCSV's `read_table`/`read_dataframe` detect encoding automatically and run faster with optional cChardet installed — [CleverCSV GitHub](https://github.com/alan-turing-institute/CleverCSV)
- Encoding is a real failure source for dialect tools: in García (2024), CleverCSV failed to read 37 test files because of encoding errors — [García 2024, Data Science (IOS Press) preprint](https://datasciencehub.net/system/files/ds-paper-803.pdf)

### Inferences
- A recommended decision order for intake: (1) BOM check (UTF-8 `EF BB BF`, UTF-16 LE/BE `FF FE`/`FE FF`, UTF-32). Strip the UTF-8 BOM, or it ends up glued to the first header name. (2) Strict `bytes.decode('utf-8')` on the sample: UTF-8's structure makes false positives rare on non-ASCII text. (3) Only if that fails, run a statistical detector (chardet 7 or charset-normalizer). (4) If the detector says ISO-8859-1, prefer cp1252 when bytes 0x80-0x9F are present, because real-world "Latin-1" from Windows Excel exports is usually cp1252. (5) Record the confidence and the runner-up in the intake report.
- UTF-16 without a BOM shows up as alternating NUL bytes. A NUL-byte heuristic catches it cheaply, and naive "is it binary?" checks misclassify it as binary.
- Short files and pure-ASCII files are the fundamental limit. If every byte is below 0x80, all ASCII-compatible encodings agree and the answer does not matter. If only a handful of high bytes exist (for example one "é" in 10k rows), detectors are guessing. Sampling only the head of a file can miss the first non-ASCII byte, so a full scan or a decode-with-fallback during the real read is safer.
- License: chardet ≤6 was LGPL; 7.x is MIT per its release notes; charset-normalizer is MIT. Both are acceptable for most projects.

### Gaps
- No independent (non-vendor) benchmark of chardet 7 vs charset-normalizer was found. Both corpora are small (477 files and 2,179 files).
- No published per-encoding confusion matrix (for example Latin-1 vs cp1252, or cp1250 vs cp1252) was found for either tool in this session.
- uchardet (C, Mozilla-derived; the basis for cchardet) had no current accuracy numbers beyond the 94% cchardet row above. cchardet's maintenance status was not verified; it is widely regarded as unmaintained / not building on recent Pythons [unverified this session].
- It is unclear whether any public controversy exists over the LGPL→MIT relicensing of an AI-assisted rewrite. The search snippet mentioned the new license but no dispute details were verified.

## 3. CSV dialect detection: csv.Sniffer vs CleverCSV vs DuckDB, plus decimal/thousands and quoting

### Takeaway
Python's `csv.Sniffer` is fast but measurably weaker: 85.7% overall and 64.0% on messy files (GitHub corpus), and it fails outright on many files. CleverCSV's pattern-plus-type "data consistency" score reaches 93.8% and 85.6% on the same sets, and 99.7% on government data. DuckDB's sniffer uses a small candidate grid (4 delimiters × 3 quotes × escapes) scored by column-count consistency on a 20,480-row sample. With lenient options it tops the Pollock robustness benchmark, but auto-detect mode alone scores noticeably lower. Space-as-delimiter confusion, single-column files, and files where a spurious character outnumbers the real delimiter are the recurring failures in every approach. Decimal-comma and thousands separators are not part of any of these detectors' published dialect search.

### Cited Findings
**CleverCSV (van den Burg, Nazábal, Sutton; Data Mining and Knowledge Discovery, 2019)**
- Method: a "data consistency measure" = pattern score (regularity of row lengths / cell patterns) × type score (fraction of cells matching known types), with tie-breaking. Test set: 5,000 files each from GitHub and UK gov data (data.gov.uk), independent of a development set of 4,536 GitHub + 3,776 UKdata files; scraped May/June 2018 — [CleverCSV paper (arXiv 1811.11242)](https://arxiv.org/abs/1811.11242)
- Overall full-dialect accuracy, GitHub corpus (n=4,873): HypoParsr 80.61%, Python Sniffer 85.66%, Wrangler suitability 38.60%, pattern-only 91.16%, type-only 83.38%, no-tie-breaking 90.72%, CleverCSV full 93.76%. Delimiter accuracy: Sniffer 86.95% vs CleverCSV 94.91% — [CleverCSV paper Table 1a](https://arxiv.org/abs/1811.11242)
- UKdata corpus (n=4,969): HypoParsr 90.44%, Sniffer 90.84%, pattern-only 99.40%, CleverCSV 99.68% — [CleverCSV paper Table 1b](https://arxiv.org/abs/1811.11242)
- Messy (non-standard) files: GitHub (983 files) Sniffer 63.99% vs CleverCSV 85.55% (HypoParsr 59.92%); UKdata (31 files) Sniffer 80.65% vs CleverCSV 93.55%. That averages +21.3% over Sniffer on messy files. "Standard" is defined as comma delimiter, `"` or no quote, and no escape char — [CleverCSV paper Table 2](https://arxiv.org/abs/1811.11242)
- The GitHub corpus had 35 distinct dialects vs 8 in UKdata. Programmer-made files are harder than government-portal files — [CleverCSV paper §5.5.1](https://arxiv.org/abs/1811.11242)
- Complete-failure rates: CleverCSV 0% on UKdata and 0.31% on GitHub (ties only). Python Sniffer failures were 77.5% exceptions and 22.5% timeouts. HypoParsr was retracted from CRAN at the maintainer's request — [CleverCSV paper §5.5.2, footnote 8](https://arxiv.org/abs/1811.11242)
- CleverCSV failure modes: mostly a wrong delimiter, usually predicting space instead of comma when cells contain regular whitespace; single-column comma files, where a human would infer the delimiter from quoting or the header; and cases where the type detector under-scores the right dialect. Sniffer is by far the fastest; CleverCSV's mean time is "well below one second", with complexity O(|x|·|Θx|) (file size × candidate dialects) — [CleverCSV paper §5.5.2 and §5.5.4](https://arxiv.org/abs/1811.11242)
- CleverCSV library: MIT license, ~1.3k stars, active; `detect`, `read_table`, `read_dataframe`, `standardize` (to RFC-4180), and `wrangle`. v0.8.0 made detection faster; passing a sample (e.g. `fp.read(10000)`) is recommended for large files — [CleverCSV GitHub](https://github.com/alan-turing-institute/CleverCSV)

**Follow-up: table-uniformity method (García 2024, Data Science / IOS Press preprint; tool "CSVsniffer")**
- On a 148-file "simple Pollock" set: the proposed method gets 99.32% (reading 10 or 25 records) and 100% (50 records) vs CleverCSV 94.59%. On 179 files that CleverCSV originally failed on: 88.83-89.39% vs CleverCSV 79.58%. On a "really messy" subset: 86.51-87.30% vs 76.98% — [García 2024 preprint](https://datasciencehub.net/system/files/ds-paper-803.pdf); code: [ws-garcia/CSVsniffer](https://github.com/ws-garcia/CSVsniffer)
- Findings from that paper: reading only ~10 records is usually enough, and adding more records sometimes flipped a correct detection to a wrong one. CleverCSV took ~19 minutes to run the test suite. Both methods do poorly when space is a candidate delimiter, and when a non-delimiter character occurs more often than the true delimiter. With unknown data types, uniformity-based methods drift toward single-field dialects. The author concludes that detection should use a sample, not the whole file — [García 2024 preprint §9](https://datasciencehub.net/system/files/ds-paper-803.pdf)
- Caveat: single author, small test sets, and a comparison against CleverCSV only (not DuckDB or Sniffer) — [García 2024 preprint](https://datasciencehub.net/system/files/ds-paper-803.pdf)

**DuckDB sniffer**
- Phases: dialect detection → type detection → header detection → type replacement (user overrides) → type refinement over more of the file. Default sample: 20,480 rows (10 × 2,048-row chunks); `sample_size=-1` scans the whole file. Candidate delimiters `,` `|` `;` `\t`; quotes `"` `'` none; escapes `"` `'` `\` none. It picks the dialect with the most consistent column count per row and, secondarily, the most columns. Sniffing a 1.72 GB NYC-taxi CSV (10.9M rows) took 0.11 s vs 2.43 s to load (~4% overhead) — [DuckDB blog, Oct 2023](https://duckdb.org/2023/10/27/csv-sniffer); [DuckDB auto-detection docs](https://duckdb.org/docs/current/data/csv/auto_detection.html)
- `sniff_csv(file)` returns Delimiter, Quote, Escape, NewLineDelimiter, Comment, SkipRows, HasHeader, Columns (types), DateFormat, TimestampFormat, and a ready-to-run `Prompt` SQL string. That makes it directly usable as an intake-report generator — [DuckDB auto-detection docs](https://duckdb.org/docs/current/data/csv/auto_detection.html)
- Type order: NULL → BOOLEAN → TIME → DATE → TIMESTAMP → TIMESTAMPTZ → BIGINT → DOUBLE → VARCHAR; extra candidates are available via `auto_type_candidates`. Date candidates, in priority order: ISO 8601, %y-%m-%d, %Y-%m-%d, %d-%m-%y, %d-%m-%Y, %m-%d-%y, %m-%d-%Y. Day-first formats come before month-first ones, so an ambiguous `03-04-2024` resolves day-first — [DuckDB auto-detection docs](https://duckdb.org/docs/current/data/csv/auto_detection.html)
- Header rule: the first row is a header if its types deviate from the rows below it; if every column is VARCHAR, it assumes a header exists (overridable) — [DuckDB auto-detection docs](https://duckdb.org/docs/current/data/csv/auto_detection.html)
- 2023 limitations stated by DuckDB: no multi-table CSV detection, no null-string identification, and single-threaded sniffing, which makes full-file sniffing expensive — [DuckDB blog, Oct 2023](https://duckdb.org/2023/10/27/csv-sniffer)

**Pollock robustness benchmark (Vitagliano et al., PVLDB 16(8), 2023)**
- Built from an analysis of 245,000+ public CSVs; >2,200 polluted files covering the common RFC-4180 violations: inconsistent row widths, mixed/non-standard newlines, multiple header lines, unescaped quotes, multibyte delimiters, multiple tables per file — [Pollock paper](https://www.vldb.org/pvldb/vol16/p1870-vitagliano.pdf); [DuckDB Pollock blog, Apr 2025](https://duckdb.org/2025/04/16/duckdb-csv-pollock-benchmark); [Pollock GitHub](https://github.com/HPI-Information-Systems/Pollock)
- Weighted scores out of 10: DuckDB 1.2 (benchmark config) 9.599; SpreadDesktop 9.597; CleverCSV 0.7.4 9.453; Pandas 1.4.3 9.431; SQLite 3.39.0 9.375; DuckDB 1.2 auto-detect only (`null_padding=true, strict_mode=false, ignore_errors=true`) 8.439; UniVocity 2.9.1 7.936. Simple scores: DuckDB 9.961 (benchmark config) vs 9.075 (auto-detect) — [DuckDB Pollock blog](https://duckdb.org/2025/04/16/duckdb-csv-pollock-benchmark). Caveat: this is DuckDB's own write-up. "Benchmark config" means the reader was given the true dialect, so it measures parser robustness more than sniffing; the auto-detect row is the relevant number for intake.
- DuckDB leniency options: `strict_mode=false` (tolerates unescaped quotes, extra columns, mixed newlines), `null_padding=true` (pads short rows with NULL), `ignore_errors=true` (skips bad rows) — [DuckDB Pollock blog](https://duckdb.org/2025/04/16/duckdb-csv-pollock-benchmark)

### Inferences
- The gap between DuckDB's auto-detect score (8.44 weighted) and its benchmark-config score (9.60) is roughly the cost of sniffing errors on polluted files. Intake should therefore report the detected dialect with a confidence and let a later stage (or the user) override it, not silently commit.
- A robust design is a two-sniffer vote: DuckDB `sniff_csv` (fast, typed, gives SkipRows/Comment) plus CleverCSV `detect` on the first ~10k-100k chars. Agreement means high confidence. Disagreement triggers a fallback of trial-parsing both dialects and scoring column-count consistency plus type-parse rate (the CleverCSV idea) on a larger sample.
- Neither published algorithm searches decimal-comma or thousands-separator conventions. That needs a separate post-dialect pass: if the delimiter is `;` and numeric-looking cells match `^-?\d{1,3}(\.\d{3})*,\d+$`, then decimal=`,` and thousands=`.`. The `;`-delimiter plus decimal-comma pattern is the classic European Excel export. pandas exposes `decimal=` and `thousands=`; DuckDB has a `decimal_separator` option (not auto-detected per the docs fetched). [pandas/DuckDB option names from background knowledge; unverified this session]
- Space and tab as candidate delimiters are the riskiest case for every method, so fixed-width detection should be a separate branch: column-aligned whitespace across lines, not "space delimiter".
- pandas `read_csv(sep=None, engine='python')` delegates to `csv.Sniffer`, so it inherits Sniffer's ~64% messy-file accuracy. [pandas behavior from background knowledge; unverified this session]

### Gaps
- No published head-to-head of DuckDB's sniffer vs CleverCSV vs csv.Sniffer on the same corpus (for example the CleverCSV GitHub/UKdata test sets) was found. Pollock scores measure end-to-end loading, not dialect accuracy.
- The DuckDB "multi-hypothesis" parsing research (2024-2025) was not retrieved in this session.
- Polars' CSV inference (`infer_schema_length`, default 100 rows [unverified]) does not auto-detect the delimiter. No accuracy data was found.
- Accuracy numbers for decimal/thousands-separator detection: none found in any source.

## 4. Header rows, metadata/notes lines, totals rows, and multiple tables per file/sheet

### Takeaway
This is the least-solved part of intake. For line classification in "verbose" CSVs (metadata/header/group/data/derived/notes), the best published supervised model (Strudel, EDBT 2021) reaches 0.71-0.96 macro-F1 depending on the corpus. The data class is easy (F1 ≈ 0.99); derived/total rows (F1 0.36-0.83) and group headers are hard. Rule-based Pytheas is good at finding the table body (>95% precision/recall on its own Open Data corpora) but weak on minority line types. For spreadsheet table-region detection, exact-boundary F1 is still under 80% even for fine-tuned GPT-4 (SpreadsheetLLM 78.9%). Auto-Tables (restructuring non-relational tables) solves just over 70% of real cases. Treat all of these as proposers whose output a human or rule layer confirms, not as ground truth.

### Cited Findings
**Pytheas (Christodoulakis, Munson, Gabel, Demke Brown, Miller; PVLDB 13(11), 2020)**
- Rule-based with learned rule weights: parse to a 2D array, extract value signatures and patterns, compute cell → line class confidences (data vs non-data), then discover table body boundaries and headers with a confidence. Evaluated on two manually annotated sets totalling ~4,500 Open Data CSV files; reported >95% precision and recall on table discovery, beating prior methods — [Pytheas paper](http://www.vldb.org/pvldb/vol13/p2075-christodoulakis.pdf); [ACM DL](https://dl.acm.org/doi/abs/10.14778/3407790.3407810); [Pytheas GitHub](https://github.com/cchristodoulaki/Pytheas). The ">95%" figure comes from a search summary, not a table read in this session.

**Strudel (Jiang, Vitagliano, Naumann et al., HPI; EDBT 2021)**
- Random-forest classifier over content, context and computational features. It classifies lines, then cells, into six classes: metadata, header, group header, data, derived (aggregate/totals), notes — [Strudel paper, EDBT 2021](https://edbt2021proceedings.github.io/docs/p32.pdf); [Strudel GitHub](https://github.com/lanchiang/strudel)
- Datasets (files / lines): GovUK 226 / 97,212; SAUS 223 / 11,598; CIUS 269 / 34,556; DeEx 444 / 77,852; Troy 200 / 4,348 (held out) — [Strudel paper](https://edbt2021proceedings.github.io/docs/p32.pdf)
- Line-classification macro-F1 (Strudel / CRF / Pytheas): GovUK .751 / .733 / .518; SAUS .899 / .797 / .836; CIUS .960 / .947 / .692; DeEx .710 / .475 / .420. Accuracy is 0.94-0.99 for all three methods because data lines dominate, which makes accuracy a misleading metric here — [Strudel paper Table 6](https://edbt2021proceedings.github.io/docs/p32.pdf)
- Per-class weak spots: Strudel header F1 .774-.972, derived (totals) .361-.834, group header .357-.984; Pytheas group-header F1 is .000 on CIUS and .137 on DeEx, and Pytheas does not predict the derived class at all — [Strudel paper Table 6](https://edbt2021proceedings.github.io/docs/p32.pdf)
- Generalisation to the unseen Troy set: line macro-F1 .730 (metadata .935, header .798, data .937, notes .971, group .667, derived .070) — [Strudel paper Table 7](https://edbt2021proceedings.github.io/docs/p32.pdf)
- Related HPI follow-ups: aggregation-row detection in CSVs (EDBT 2022) and TASHEEH row-structure repair (EDBT 2024) — [Aggregation Detection in CSV Files](https://openproceedings.org/2022/conf/edbt/paper-44.pdf); [TASHEEH](https://openproceedings.org/2024/conf/edbt/paper-108.pdf)

**TableSense (Dong et al., Microsoft; AAAI 2019)**
- CNN-based spreadsheet table-region detection; reports 91.3% recall and 86.5% precision at EoB-2 (boundary within 2 cells), beating Excel's built-in detection and CV object detectors — [TableSense paper](https://www.microsoft.com/en-us/research/wp-content/uploads/2019/01/TableSense_AAAI19.pdf); [AAAI](https://ojs.aaai.org/index.php/AAAI/article/view/3770)

**SpreadsheetLLM (Microsoft, arXiv 2407.09025, 2024)**
- SheetCompressor (structural anchors, inverted-index translation, data-format aggregation) gives ~25x token compression (4.41x → 14.91x → 24.79x cumulative) and ~96% lower in-context-learning cost — [SpreadsheetLLM](https://arxiv.org/html/2407.09025)
- Table detection, EoB-0 (exact boundary) F1 on 188 sheets / 311 tables, overall: TableSense-CNN 0.666; GPT-4 without compression 0.520 (0.000 on "huge" sheets); GPT-4 + compression 0.759; Llama3 + compression 0.719; Mistral-v2 + compression 0.726; fine-tuned GPT-4 + compression 0.789 (reported as +12.3% over prior SOTA) — [SpreadsheetLLM](https://arxiv.org/html/2407.09025)
- Stated limitations: cell formatting (colors, borders) was excluded because it hurt LLM performance; no semantic compression for natural-language cells; anchor extraction can lose information — [SpreadsheetLLM](https://arxiv.org/html/2407.09025)

**Auto-Tables (Li, He et al., Microsoft; PVLDB 2023)**
- Synthesizes multi-step transforms (transpose, stack/unpivot, wide-to-long, etc.) that turn non-relational tables into relational form without user examples. Over 30% of real tables surveyed were non-relational. On a benchmark of 244 real cases from user spreadsheets and forums it solves >70% "at interactive speeds" — [Auto-Tables (arXiv 2307.14565)](https://arxiv.org/abs/2307.14565)

### Inferences
- Accuracy is dominated by data lines, so report macro-F1 or per-class F1 when evaluating an intake header detector. A detector that labels every line "data" would still score ~95% accuracy on these corpora.
- A practical v1 header/region pipeline: (a) for CSV, use DuckDB `SkipRows`/`HasHeader` plus a Pytheas-style rule. The first line where column count stabilises and cell types switch from mostly-text to type-consistent below marks the header/body boundary; lines above it with fewer non-empty cells are metadata. (b) Flag candidate totals rows (first cell matching `total|sum|grand total|subtotal`, or values equal to column sums) rather than dropping them silently, since derived rows are the hardest class (F1 as low as .07 on unseen data). (c) Treat trailing lines with 1-2 non-empty cells and long text as notes.
- For spreadsheets, openpyxl exposes merged-cell ranges and cell styles. Merged cells in the top rows are strong signals of multi-row headers or group headers, and fill values should be forward-propagated before header flattening. [openpyxl API from background knowledge; unverified this session]
- LLM-based detection is not yet reliable enough to trust unsupervised: 78.9% exact-boundary F1 at best. It also needs aggressive compression for large sheets, where plain GPT-4 hits 0% on huge ones. It fits as a fallback or confirmation step on small sheet samples, not as the primary detector.
- Multi-table CSV and multi-table sheets are an open problem in the mainstream tools: DuckDB lists it as unsupported, and Pollock includes it as a pollution type. Blank-row/blank-column segmentation followed by per-block header detection is the pragmatic baseline.

### Gaps
- Pytheas' exact table-discovery precision/recall per dataset was not read from the paper tables in this session (only the ">95%" summary).
- Mondrian (layout-template detection in spreadsheets, Vitagliano et al.) had no numbers retrieved in this session.
- No 2025-2026 LLM-based header-detection benchmark newer than SpreadsheetLLM was found in this session.
- Maintenance status of the Pytheas and Strudel repos was not checked. Both are research code and likely inactive [unverified]. TableSense code is not a maintained open-source library [unverified].

## 5. Size handling: sample vs full scan, streaming

### Takeaway
Every production sniffer samples by default: DuckDB uses 20,480 rows plus a later type-refinement pass, CleverCSV recommends passing a character sample, and Polars infers from the first N rows. Research shows the first ~10-50 records are usually enough for the dialect. Types and encoding are where head-only sampling fails, because rare values late in the file break inferred types and first non-ASCII bytes can appear deep in the file.

### Cited Findings
- DuckDB: sequential sample of 20,480 rows by default (`sample_size=-1` for a full scan). Sniffing cost ~4% of load time on a 1.72 GB file. Type refinement checks detected types against more of the file during the actual read — [DuckDB blog, Oct 2023](https://duckdb.org/2023/10/27/csv-sniffer); [DuckDB auto-detection docs](https://duckdb.org/docs/current/data/csv/auto_detection.html)
- García 2024: dialect accuracy was essentially the same with 10, 25 or 50 records (99.32% / 99.32% / 100% on simple files), and more records sometimes made detection worse. Conclusion: sample rather than read the whole file — [García 2024 preprint](https://datasciencehub.net/system/files/ds-paper-803.pdf)
- CleverCSV: its complexity grows with file size × number of candidate dialects; the recommendation for large files is to pass a sample such as `fp.read(10000)` — [CleverCSV paper](https://arxiv.org/abs/1811.11242); [CleverCSV GitHub](https://github.com/alan-turing-institute/CleverCSV)
- Encoding detection on large files: uncapped chardet took 3.4 s vs 0.3 s for charset-normalizer on a 272 MiB file. By default chardet caps how many bytes it examines — [charset-normalizer README](https://github.com/Ousret/charset_normalizer)
- Magika reads only three 512-byte windows (head, middle, tail), so cost is constant regardless of file size — [Magika paper](https://reyammer.io/publications/2025_icse_magika.pdf)

### Inferences
- Recommended intake budget: format and encoding checks on head + middle + tail windows (Magika-style), which catches trailing notes and footer totals; dialect detection on the first ~64 KB or ~1,000 lines; header/region detection on the first ~200 lines plus the last ~50. After that, run a streaming validation pass (DuckDB or chunked reading) that counts rows with wrong widths, decode errors and type-cast failures, and report those counts rather than failing.
- For columnar formats (Parquet, Feather, SQLite), intake should read metadata only (schema, row count, row groups) and never scan the data, because schema and row count are free.

### Gaps
- No published study quantifying how often head-only type inference is wrong on real files was found.
- Polars' and pandas' chunked/streaming profiling behaviour was not verified in this session.

## 6. Library maturity and maintenance (2025-2026)

### Takeaway
Safe core picks for a Python intake stage: DuckDB (sniffer + robust reader), charset-normalizer or chardet 7.x (both MIT and active), CleverCSV (MIT, active, but slower), puremagic (pure Python) or Magika (Google, maintained) for content typing. Treat as legacy or research-only: cchardet, HypoParsr (retracted from CRAN), and the Pytheas/Strudel/TableSense research code.

### Cited Findings
- CleverCSV: MIT, ~1.3k stars, 869 commits, described as active — [CleverCSV GitHub](https://github.com/alan-turing-institute/CleverCSV)
- charset-normalizer 3.5.1: MIT — [charset-normalizer docs](https://charset-normalizer.readthedocs.io/en/latest/)
- chardet 7.x: MIT rewrite (from LGPL), Python ≥3.10, zero dependencies; versions 7.0 → 7.4.3/7.5 shipped in 2026 — [chardet 7.0.0 release](https://github.com/chardet/chardet/releases/tag/7.0.0); [Libraries.io chardet](https://libraries.io/pypi/chardet); [chardet PyPI](https://pypi.org/project/chardet/)
- puremagic 2.2.0: zero dependencies, deep-scan for CSV/JSON/Office — [Libraries.io puremagic](https://libraries.io/pypi/puremagic); [puremagic GitHub](https://github.com/cdgriffith/puremagic)
- Magika: Google, published at ICSE 2025, with Python package and CLI — [google/magika](https://github.com/google/magika); [Magika overview](https://securityresearch.google/magika/introduction/overview/)
- HypoParsr: retracted from CRAN at the maintainer's request — [CleverCSV paper footnote 8](https://arxiv.org/abs/1811.11242)
- Pollock benchmark code and data are public — [Pollock GitHub](https://github.com/HPI-Information-Systems/Pollock)

### Inferences
- The chardet 7 relicensing removes the old LGPL concern that pushed many projects (including `requests`) toward charset-normalizer. Either is now fine on licensing, so choose on measured behaviour against your own sample files.
- Readers for the rest of v1 scope (openpyxl, python-calamine, odfpy, xlrd for legacy .xls only, pyreadstat for SPSS/Stata/SAS, pyarrow, sqlite3, lxml/`pandas.read_html`) are standard. Their maintenance status was not checked in this session.

### Gaps
- No GitHub activity metrics (last commit, open issues) were collected for DuckDB, Polars, pandas, openpyxl, python-calamine, pyreadstat, frictionless-py or python-magic in this session.
- Frictionless Detector defaults (buffer/sample sizes, field confidence, encoding library) were not retrieved; the describing-data guide page did not list them.
