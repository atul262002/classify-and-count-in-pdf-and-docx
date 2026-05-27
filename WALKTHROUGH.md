# Short Walkthrough

## Goal
Infer heading structure from real-world `.docx` and `.pdf` documents and report:
- Heading levels (`H1`, `H2`, `H3`, `H4+`)
- Section roles (`front_matter`, `main_spine`, `back_matter`)

## Two Pipelines

1. **Heuristic (non-AI)**
   - Uses layout/text signals only:
     - font-size contrast
     - bold ratio
     - heading-like text shape (length, numbering, capitalization)
     - punctuation/noise filters
   - Classifies section role with keyword hints + position in document.

2. **AI Local**
   - Reuses the same heading detection/leveling.
   - Role classification uses local NLP (`TF-IDF + cosine similarity`) against role prototypes.
   - Blends semantic score with position priors for stability on noisy documents.

## How It Runs

`src/run.py` runs both pipelines across all supported files in one folder and writes:
- Per-document heading details (`*.headings.json`)
- Per-document summary (`*.summary.json`)
- Pipeline-level CSVs (`heuristic.results.csv`, `ai_local.results.csv`)
- Side-by-side comparison (`pipeline_comparison.csv`)

## Why this design

- Keeps extraction deterministic and fast for messy mixed formats.
- Avoids per-document tuning by relying on robust relative cues (percentiles, medians).
- Produces auditable outputs at document level for manual review and scoring.

## Known Gaps

- OCR is not included for image-only/scanned PDFs.
- Some PDFs flatten typography, reducing heading separability.
- H-level granularity depends on available font metadata quality.
