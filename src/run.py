from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from config import DEFAULT_OUTPUT_DIR
from pipeline import run_pipeline
from viewer import build_viewer_html


def build_comparison(output_dir: Path) -> Path:
    heur_csv = output_dir / "heuristic.results.csv"
    ai_csv = output_dir / "ai_local.results.csv"
    heur = pd.read_csv(heur_csv)
    ai = pd.read_csv(ai_csv)
    merged = heur.merge(ai, on="document", suffixes=("_heur", "_ai"))
    out = output_dir / "pipeline_comparison.csv"
    merged.to_csv(out, index=False)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Document heading-structure ingestor")
    parser.add_argument("--input-dir", default=".", help="Directory containing DOCX/PDF files")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Output directory")
    args = parser.parse_args()

    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    heur = run_pipeline(input_dir=input_dir, output_dir=output_dir, pipeline_name="heuristic")
    ai = run_pipeline(input_dir=input_dir, output_dir=output_dir, pipeline_name="ai_local")
    comp = build_comparison(output_dir)
    viewer_path = build_viewer_html(output_dir, output_dir / "viewer.html")
    report = {
        "runs": [heur, ai],
        "comparison_csv": str(comp),
        "viewer_html": str(viewer_path),
    }
    (output_dir / "run_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
