# Document Heading Structure Ingestor

This project provides a **full document-ingestion system** that processes mixed DOCX/PDF corpora and infers document structure:

- heading levels: `H1`, `H2`, `H3`, `H4+`
- section roles: `front_matter`, `main_spine`, `back_matter`
- per-document review output + cross-document comparison

It includes **two pipelines**:

1. `heuristic` (no AI model)
2. `ai_local` (local CPU AI role classification with an open-source sentence embedding model, no paid API)

---

## 1) What the system does

- Scans an input folder for supported files (`.docx`, `.pdf`)
- Extracts normalized text blocks and typography/layout signals
- Scores each block as heading vs non-heading
- Assigns heading level (`H1` to `H4+`)
- Assigns heading role (`front_matter`, `main_spine`, `back_matter`)
- Writes document-level JSON outputs and aggregate CSV reports
- Builds a browser-based viewer for side-by-side comparison and search

The source files are read-only: **documents are never modified**.

---

## 2) Architecture and files

- `src/parsers.py`
  - DOCX parsing (`python-docx`)
  - PDF parsing (`PyMuPDF`)
  - Outputs unified `Block` objects (`text`, `page`, `order`, `style_name`, `font_size`, `is_bold`)

- `src/pipeline.py`
  - heading candidate scoring
  - heading level assignment
  - role classification (heuristic and AI-local)
  - export to JSON/CSV

- `src/run.py`
  - executes both pipelines on full input set
  - builds comparison CSV
  - builds `viewer.html`

- `src/viewer.py`
  - generates static interactive HTML viewer from output files

---

## 3) Detailed approach

### 3.1 Unified parsing layer

The core design is to normalize DOCX/PDF into a shared block representation so downstream logic remains format-agnostic.

#### DOCX flow

- Reads each paragraph from the document.
- For each paragraph:
  - extracts cleaned text
  - tracks paragraph style name (for example: `Heading 1`, `Heading 2`)
  - aggregates run-level font size (average)
  - estimates boldness from run-level bold ratio
- Produces ordered blocks with `order` index preserving document sequence.

Why this works:
- DOCX often carries semantic hints in style names.
- Run-level typography is usually reliable for relative heading strength.

#### PDF flow

- Reads each page as structured text dictionary.
- Iterates text blocks and spans.
- Aggregates:
  - block text
  - average span font size
  - approximate bold signal from font metadata/flags
  - page number and global order

Why this works:
- PDF has no native paragraph styles, so typography and shape become primary cues.

---

### 3.2 Heading candidate detection

Each block gets a heading-likelihood score based on multiple weak signals:

- length constraints (shorter lines favored)
- font-size contrast above estimated body size
- boldness signal
- numbering patterns (e.g., `1`, `1.2`, `1.2.3`)
- title-case tendency
- penalties for noisy/body-like lines:
  - very long lines
  - punctuation-heavy endings (`.`, `;`, `,`)
  - low alphabetic ratio

Candidates above an adaptive threshold are retained as headings.

---

### 3.3 Heading level assignment (`H1/H2/H3/H4+`)

The leveler now combines explicit and inferred cues:

1. **DOCX style override (highest confidence)**
   - If style matches `Heading N`, map directly:
     - `Heading 1` -> `H1`
     - `Heading 2` -> `H2`
     - `Heading 3` -> `H3`
     - `Heading 4+` -> `H4+`

2. **Numbering-depth override**
   - `1 Title` -> `H1`
   - `1.2 Title` -> `H2`
   - `1.2.3 Title` -> `H3`
   - deeper -> `H4+`

3. **Font-band fallback**
   - Remaining unresolved headings are grouped by rounded font-size bands.
   - Largest band -> `H1`, second -> `H2`, third -> `H3`, rest -> `H4+`.

This change directly addresses earlier low `H2` counts caused by percentile collapse when many headings shared similar sizes.

---

### 3.4 Front vs Main vs Back matter classification

#### Heuristic pipeline (`heuristic`)

Role is assigned using:

1. keyword hints
   - front-matter terms: `preface`, `contents`, `foreword`, `introduction`, etc.
   - back-matter terms: `appendix`, `references`, `index`, `glossary`, etc.
2. position fallback in document
   - early section -> likely `front_matter`
   - middle section -> `main_spine`
   - late section -> likely `back_matter`

#### Local AI pipeline (`ai_local`)

- Reuses the same heading detection and heading-level assignment.
- Builds contextual text for each heading:
  - heading text
  - inferred heading level
  - relative position in the document
  - previous and next headings
- Uses `sentence-transformers/all-MiniLM-L6-v2` on CPU by default to embed heading contexts and role descriptions.
- Blends semantic similarity with structural priors from the detected main-spine heading sequence.
- If `sentence-transformers` or the model is unavailable, automatically falls back to a local scikit-learn character n-gram TF-IDF embedder. This keeps the project runnable without paid APIs or manual tuning.

You can choose another local sentence-transformer model with:

```bash
DOCUMENT_LAYOUT_EMBED_MODEL=BAAI/bge-small-en-v1.5 python src/run.py --input-dir . --output-dir outputs
```

Good CPU-friendly options include:
- `sentence-transformers/all-MiniLM-L6-v2`
- `BAAI/bge-small-en-v1.5`
- `intfloat/e5-small-v2`

This gives a second perspective that is not tied to per-file answers and does not require manual document-specific tuning.

---

## 4) Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The first `ai_local` run may download the configured open-source embedding model if it is not already cached. After that, it runs locally on CPU. If the download is not possible, the fallback classifier still runs.

---

## 5) Run

Run from folder containing documents:

```bash
python src/run.py --input-dir . --output-dir outputs
```

This runs both pipelines and builds the viewer.

---

## 6) Review results

### Static files

Per document and per pipeline:
- `outputs/<doc>.heuristic.headings.json`
- `outputs/<doc>.heuristic.summary.json`
- `outputs/<doc>.ai_local.headings.json`
- `outputs/<doc>.ai_local.summary.json`

Aggregates:
- `outputs/heuristic.results.csv`
- `outputs/ai_local.results.csv`
- `outputs/pipeline_comparison.csv`
- `outputs/run_report.json`

### Interactive viewer

- Open `outputs/viewer.html` directly, or:

```bash
cd outputs
python -m http.server 8000
```

Then open [http://localhost:8000/viewer.html](http://localhost:8000/viewer.html)

Viewer features:
- document search
- side-by-side pipeline comparison
- heading text search
- level and role filters
- per-document heading inspection

---

## 7) Assumptions

- Most headings are shorter than paragraph bodies.
- Heading hierarchy correlates with style/numbering/font prominence.
- Front and back matter are often position-skewed toward beginning/end.
- The main body usually forms the largest repeated heading sequence.
- The local AI role classifier is used for section roles; heading detection and H-level assignment still depend mainly on layout and typography signals.

---

## 8) Known limitations

- Image-only/scanned PDFs need OCR (not included currently).
- Some PDFs lose reliable style/font metadata during export.
- Wrapped or fragmented PDF extraction can split/merge headings.
- Very creative layouts (magazines, posters, slide-like docs) may reduce precision.

---

## 9) Why two pipelines

The two pipelines are intentionally complementary:

- `heuristic`: deterministic, auditable, stable baseline
- `ai_local`: semantic role inference for softer language cases

Comparing both helps identify disagreements and review high-ambiguity documents faster.
