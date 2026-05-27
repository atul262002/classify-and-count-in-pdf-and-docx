# Document Heading Structure Ingestor

This project is a runnable document-ingestion system for real-world `.docx` and
`.pdf` files. It reads a directory of documents, extracts likely headings, assigns
heading levels, classifies each heading by document role, and writes reviewable
JSON/CSV/HTML outputs.

The goal is to infer document structure without manually editing the source files,
without hardcoding answers for specific documents, and without manual tuning per
file.

## Problem Being Solved

Given a mixed dataset of DOCX and PDF documents, the system needs to determine:

- how many `H1` headings exist
- how many `H2` headings exist
- how many `H3` headings exist
- how many `H4+` headings exist
- which headings belong to `front_matter`
- which headings belong to the main document spine, called `main_spine`
- which headings belong to `back_matter`

The result must be inspectable document by document, because real documents are
messy: DOCX files may or may not use proper heading styles, PDFs often do not
contain semantic heading tags, and some files rely only on visual formatting.

## High-Level Flow

The pipeline works in five stages:

```text
input DOCX/PDF files
        |
        v
parse into normalized text blocks
        |
        v
score blocks as heading candidates
        |
        v
assign H1/H2/H3/H4+ levels
        |
        v
classify heading roles as front/main/back matter
        |
        v
write JSON, CSV, and HTML review outputs
```

The source documents are only read. They are never modified.

## Project Structure

```text
src/
  config.py       shared constants and heuristic role hints
  parsers.py      DOCX/PDF parsers that produce normalized blocks
  pipeline.py     heading detection, level assignment, role classification, exports
  run.py          command-line entrypoint that runs the full dataset
  viewer.py       static HTML viewer generator

outputs/
  *.headings.json       per-document heading details
  *.summary.json        per-document count summaries
  *.results.csv         pipeline-level aggregate counts
  pipeline_comparison.csv
  run_report.json
  index.html

requirements.txt
README.md
```

## Setup

Create and activate a Python environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Main dependencies:

- `python-docx` for DOCX parsing
- `PyMuPDF` for PDF parsing
- `pandas` for CSV output
- `numpy` and `scikit-learn` for scoring and fallback local NLP
- `sentence-transformers` for local CPU embedding-based role classification

The default local embedding model is:

```text
sentence-transformers/all-MiniLM-L6-v2
```

It runs on CPU. On the first run, it may be downloaded if it is not already cached.
If the model cannot load, the system falls back to a local scikit-learn TF-IDF
embedder so the run still completes.

## Running The Full Dataset

From the repository root:

```bash
python src/run.py --input-dir . --output-dir outputs
```

This does the following:

1. Finds every `.docx` and `.pdf` file in `--input-dir`.
2. Runs the `heuristic` pipeline.
3. Runs the `ai_local` pipeline.
4. Writes per-document heading files.
5. Writes per-document summary files.
6. Writes aggregate CSV reports.
7. Builds `outputs/pipeline_comparison.csv`.
8. Builds `outputs/index.html`.
9. Writes `outputs/run_report.json`.

You can also point it at another dataset folder:

```bash
python src/run.py --input-dir /path/to/documents --output-dir outputs
```

To use a different local embedding model:

```bash
DOCUMENT_LAYOUT_EMBED_MODEL=BAAI/bge-small-en-v1.5 python src/run.py --input-dir . --output-dir outputs
```

Other CPU-friendly model options include:

- `sentence-transformers/all-MiniLM-L6-v2`
- `BAAI/bge-small-en-v1.5`
- `intfloat/e5-small-v2`

## Output Files

For each document and each pipeline, the system writes two files.

Detailed heading file:

```text
outputs/<document>.<pipeline>.headings.json
```

Example item:

```json
{
  "text": "Chapter One",
  "level": "H1",
  "role": "main_spine",
  "page": 12,
  "order": 48,
  "score": 0.61
}
```

Fields:

- `text`: heading text extracted from the document
- `level`: inferred heading level, one of `H1`, `H2`, `H3`, `H4+`
- `role`: inferred section role, one of `front_matter`, `main_spine`, `back_matter`
- `page`: page number for PDFs; DOCX currently uses `0` because DOCX does not expose stable rendered pages
- `order`: original block order in the parsed document
- `score`: heading-likelihood score used during candidate detection

Summary file:

```text
outputs/<document>.<pipeline>.summary.json
```

Example shape:

```json
{
  "document": "example.pdf",
  "pipeline": "ai_local",
  "heading_counts": {
    "H1": 12,
    "H2": 24,
    "H3": 8,
    "H4+": 3
  },
  "role_counts": {
    "front_matter": 4,
    "main_spine": 40,
    "back_matter": 3
  },
  "total_headings": 47
}
```

Aggregate files:

- `outputs/heuristic.results.csv`
  - one row per document for the heuristic pipeline
- `outputs/ai_local.results.csv`
  - one row per document for the local-AI pipeline
- `outputs/heuristic.all_summaries.json`
  - all heuristic summaries in one JSON file
- `outputs/ai_local.all_summaries.json`
  - all local-AI summaries in one JSON file
- `outputs/pipeline_comparison.csv`
  - side-by-side comparison of heuristic and local-AI counts
- `outputs/run_report.json`
  - short run metadata with paths to important outputs

## Reviewing Results

The easiest way to review results is the generated HTML viewer:

```bash
cd outputs
python -m http.server 8000
```

Then open:

```text
http://localhost:8000/index.html
```

The viewer lets you:

- search by document name
- compare `heuristic` and `ai_local` counts
- inspect extracted heading text
- filter headings by level
- filter headings by role
- review individual heading scores, pages, and order

The viewer is static HTML generated from the JSON and CSV output files. It does
not require a backend server beyond a simple static file server.

## How Parsing Works

The parser normalizes both DOCX and PDF content into a shared `Block` structure:

```text
text, page, order, style_name, font_size, is_bold, source
```

This keeps the rest of the pipeline format-agnostic.

### DOCX Parsing

DOCX files are parsed with `python-docx`.

For each paragraph:

- empty paragraphs are skipped
- whitespace is normalized
- paragraph style name is captured when present
- run-level font sizes are averaged
- boldness is estimated from how many runs are bold
- document order is preserved

DOCX files often contain useful semantic information, especially style names like
`Heading 1`, `Heading 2`, or `Heading 3`. When those styles exist, the level
assignment step uses them as high-confidence evidence.

### PDF Parsing

PDF files are parsed with `PyMuPDF`.

For each page:

- text blocks are read from the PDF text dictionary
- spans are combined into a block of text
- font sizes are averaged across spans
- boldness is estimated from font names and font flags
- page number and block order are preserved

PDFs usually do not contain true heading semantics. For PDFs, typography and
position are the main evidence: larger text, bold text, shorter lines, numbering,
and repeated visual patterns.

## How Heading Detection Works

Every parsed block receives a heading-likelihood score.

The scoring logic favors blocks that look like headings:

- short text
- one to sixteen words
- very short title-like lines
- font size larger than the estimated body text size
- bold formatting
- numbering patterns such as `1 Title`, `1.2 Title`, or Roman numerals
- high title-case ratio

The scoring logic penalizes blocks that look less like headings:

- very long text
- extremely short text
- punctuation-only text
- numeric-only text
- low alphabetic character ratio
- body-like lines ending with `.`, `;`, or `,`

The body font size is estimated from the median of usable font sizes in the
document. This makes the system relative to each document instead of relying on a
single global font-size threshold.

After scoring, the pipeline uses an adaptive threshold:

```text
max(0.42, 75th_percentile(candidate_scores) * 0.9)
```

That means a block must pass a minimum quality bar, but the threshold still adapts
to each document's formatting.

## How Heading Levels Are Assigned

After headings are detected, each heading is assigned one of:

```text
H1, H2, H3, H4+
```

The level assignment uses three layers of evidence.

### 1. DOCX Style Names

If a DOCX paragraph style looks like `Heading N`, it is mapped directly:

```text
Heading 1 -> H1
Heading 2 -> H2
Heading 3 -> H3
Heading 4 or deeper -> H4+
```

This is the strongest signal when present.

### 2. Numbering Depth

If the heading starts with a numbered pattern, the number depth is used:

```text
1 Title       -> H1
1.2 Title     -> H2
1.2.3 Title   -> H3
1.2.3.4 Title -> H4+
```

This helps with documents where styles are missing but headings are logically
numbered.

### 3. Font-Size Bands

If style and numbering do not decide the level, the remaining headings are grouped
by rounded font-size bands:

```text
largest font band      -> H1
second-largest band    -> H2
third-largest band     -> H3
all smaller/deeper     -> H4+
```

This is especially important for PDFs and visually formatted DOCX files.

## How Role Classification Works

The project runs two pipelines so results can be compared.

### Heuristic Pipeline

The `heuristic` pipeline classifies roles with:

- strict front-matter and back-matter hint matching from `src/config.py`
- document position fallback

The hint matching is intentionally strict. It checks whole heading text, prefix
matches, or standalone phrase matches instead of arbitrary substring matches. This
reduces false positives where a word appears inside normal body content.

Position fallback:

```text
first 10% of blocks -> likely front_matter
last 12% of blocks  -> likely back_matter
middle              -> main_spine
```

Back-matter hints also require the heading to appear after 60% of the document,
because a word like "references" or "appendix" can appear earlier as a normal
section reference.

### Local-AI Pipeline

The `ai_local` pipeline keeps the same detected headings and heading levels, but
replaces role assignment with local semantic classification.

For each heading, it builds context like:

```text
heading: Chapter One
level: H1
position: 0.236
previous heading: Contents
next heading: The Arrival
```

That context is embedded with a local sentence-transformer model on CPU. The
default is:

```text
sentence-transformers/all-MiniLM-L6-v2
```

The heading context is compared against reusable descriptions of:

- `front_matter`
- `main_spine`
- `back_matter`

The semantic score is then blended with structure priors. The structure prior tries
to find the broadest repeated heading level, because the main body of a book or
report usually forms a repeated sequence of chapters, parts, sections, or similar
major headings.

This means `ai_local` uses:

- heading meaning
- nearby heading context
- relative document position
- inferred heading level
- repeated main-spine structure

If the sentence-transformer model cannot be imported or loaded, the code falls
back to a local character n-gram TF-IDF similarity model. That fallback is weaker
than sentence embeddings, but it keeps the system fully runnable.

## How Counts Are Computed

After headings are detected and classified, counting is straightforward:

- `heading_counts` is a count of heading levels
- `role_counts` is a count of heading roles
- `total_headings` is the total number of extracted headings

The count logic lives in `summarize()` in `src/pipeline.py`.

The pipeline writes these counts for every document and then combines them into
CSV files so the full dataset can be reviewed quickly.

## Why There Are Two Pipelines

The two pipelines serve different purposes:

- `heuristic` is deterministic and easy to audit.
- `ai_local` is more flexible for ambiguous wording and softer section labels.

Both pipelines share the same extraction and heading-level logic. They differ only
in role classification. This makes disagreements useful: when the two pipelines
disagree, that document or heading is often worth reviewing in the viewer.

## Generalization Strategy

The system avoids file-specific rules. It generalizes by using document-relative
signals:

- median font size instead of fixed font size
- adaptive score threshold instead of a single static cutoff
- style names when available, but not required
- numbering depth when available, but not required
- font-size bands when styles and numbering are absent
- local AI role classification from reusable role descriptions
- structural priors based on repeated heading sequences

This is intended to work on documents outside the provided dataset as long as the
document contains extractable text and some heading-like layout or numbering cues.

## Assumptions

- Source files contain extractable text.
- Most headings are shorter than body paragraphs.
- Headings often use larger fonts, bold styling, numbering, or title-case patterns.
- DOCX heading styles are useful when present but cannot be assumed.
- PDF files usually need typography-based inference because semantic tags are often absent.
- Front matter is usually near the beginning.
- Back matter is usually near the end.
- The main body usually appears as the largest repeated heading sequence.

## Known Limitations

- OCR is not included. Scanned/image-only PDFs may produce little or no usable text.
- Some PDFs fragment lines or merge unrelated text blocks.
- Some PDFs lose font information during export.
- Decorative layouts, tables, magazines, slide decks, and heavily designed pages can reduce accuracy.
- Running headers, footers, and page artifacts may sometimes look like headings.
- DOCX page numbers are reported as `0` because DOCX does not provide stable rendered pages without layout/rendering.
- Role classification is probabilistic, especially in the `ai_local` pipeline.

## Verified Command

The project has been run across the provided dataset with:

```bash
python src/run.py --input-dir . --output-dir outputs
```

The run report is written to:

```text
outputs/run_report.json
```

The main files to inspect are:

```text
outputs/pipeline_comparison.csv
outputs/ai_local.results.csv
outputs/heuristic.results.csv
outputs/index.html
```
