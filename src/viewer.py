from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _collect_details(output_dir: Path) -> dict:
    details = {}
    for path in sorted(output_dir.glob("*.headings.json")):
        name = path.name
        if ".heuristic.headings.json" in name:
            doc = name.replace(".heuristic.headings.json", "")
            details.setdefault(doc, {})["heuristic"] = _load_json(path)
        elif ".ai_local.headings.json" in name:
            doc = name.replace(".ai_local.headings.json", "")
            details.setdefault(doc, {})["ai_local"] = _load_json(path)
    return details


def _collect_summaries(output_dir: Path) -> dict:
    summaries = {}
    for path in sorted(output_dir.glob("*.summary.json")):
        data = _load_json(path)
        doc = data["document"]
        pipeline = data["pipeline"]
        summaries.setdefault(doc, {})[pipeline] = data
    return summaries


def build_viewer_html(output_dir: Path, viewer_file: Path) -> Path:
    comparison_csv = output_dir / "pipeline_comparison.csv"
    if not comparison_csv.exists():
        raise FileNotFoundError(
            f"Missing comparison file: {comparison_csv}. Run the pipelines first."
        )
    comparison_rows = pd.read_csv(comparison_csv).to_dict(orient="records")
    details = _collect_details(output_dir)
    summaries = _collect_summaries(output_dir)

    payload = {
        "comparison_rows": comparison_rows,
        "details": details,
        "summaries": summaries,
    }

    html_template = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Document Structure Viewer</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 0; background: #f5f7fb; color: #1d2433; }
    .wrap { max-width: 1200px; margin: 0 auto; padding: 20px; }
    .card { background: #fff; border-radius: 10px; padding: 16px; margin-bottom: 16px; box-shadow: 0 1px 4px rgba(0,0,0,.08); }
    h1, h2, h3 { margin: 0 0 12px; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th, td { border-bottom: 1px solid #e9edf4; padding: 8px; text-align: left; }
    th { background: #f3f6fc; }
    input, select { padding: 8px; border-radius: 8px; border: 1px solid #cfd8e8; margin-right: 8px; }
    .muted { color: #6b7280; font-size: 13px; }
    .chips { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0 0; }
    .chip { background: #eef2ff; padding: 4px 8px; border-radius: 999px; font-size: 12px; }
    .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .heading-row { padding: 8px; border-bottom: 1px solid #edf1f7; }
    .heading-meta { font-size: 12px; color: #687089; }
    .doc-btn { margin: 4px 6px 4px 0; padding: 7px 10px; border: 1px solid #d4dced; background: #fff; border-radius: 8px; cursor: pointer; }
    .doc-btn.active { background: #2563eb; color: white; border-color: #2563eb; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>Document Heading Structure Viewer</h1>
      <div class="muted">Compare heuristic vs local-AI pipeline results, filter headings, and inspect document-level outputs.</div>
      <div class="chips">
        <span class="chip">Pipelines: heuristic + ai_local</span>
        <span class="chip">Search: document + heading text</span>
        <span class="chip">Role + level filters</span>
      </div>
    </div>

    <div class="card">
      <h2>Comparison Table</h2>
      <input id="docSearch" placeholder="Search document name..." />
      <table id="comparisonTable">
        <thead>
          <tr>
            <th>Document</th>
            <th>Pipeline</th>
            <th>H1</th><th>H2</th><th>H3</th><th>H4+</th>
            <th>Front</th><th>Main</th><th>Back</th><th>Total</th>
          </tr>
        </thead>
        <tbody></tbody>
      </table>
    </div>

    <div class="card">
      <h2>Document Explorer</h2>
      <div id="docButtons"></div>
      <div id="docSummary" class="grid2"></div>
      <div style="margin-top:10px;">
        <input id="headingSearch" placeholder="Search heading text..." />
        <select id="levelFilter">
          <option value="">All Levels</option>
          <option>H1</option><option>H2</option><option>H3</option><option>H4+</option>
        </select>
        <select id="roleFilter">
          <option value="">All Roles</option>
          <option>front_matter</option><option>main_spine</option><option>back_matter</option>
        </select>
      </div>
      <div class="grid2" style="margin-top:12px;">
        <div>
          <h3>Heuristic Headings</h3>
          <div id="heurList"></div>
        </div>
        <div>
          <h3>AI Local Headings</h3>
          <div id="aiList"></div>
        </div>
      </div>
    </div>
  </div>

  <script>
    const data = __DATA_JSON__;
    const comparisonBody = document.querySelector("#comparisonTable tbody");
    const docSearch = document.getElementById("docSearch");
    const docButtons = document.getElementById("docButtons");
    const docSummary = document.getElementById("docSummary");
    const headingSearch = document.getElementById("headingSearch");
    const levelFilter = document.getElementById("levelFilter");
    const roleFilter = document.getElementById("roleFilter");
    const heurList = document.getElementById("heurList");
    const aiList = document.getElementById("aiList");

    const docs = Object.keys(data.details).sort();
    let activeDoc = docs[0] || null;

    function renderComparison() {
      const q = (docSearch.value || "").toLowerCase().trim();
      comparisonBody.innerHTML = "";
      data.comparison_rows.forEach((row) => {
        if (q && !row.document.toLowerCase().includes(q)) return;
        const heur = `
          <tr>
            <td>${row.document}</td><td>heuristic</td>
            <td>${row["H1_heur"]}</td><td>${row["H2_heur"]}</td><td>${row["H3_heur"]}</td><td>${row["H4+_heur"]}</td>
            <td>${row["front_matter_heur"]}</td><td>${row["main_spine_heur"]}</td><td>${row["back_matter_heur"]}</td><td>${row["total_headings_heur"]}</td>
          </tr>`;
        const ai = `
          <tr>
            <td>${row.document}</td><td>ai_local</td>
            <td>${row["H1_ai"]}</td><td>${row["H2_ai"]}</td><td>${row["H3_ai"]}</td><td>${row["H4+_ai"]}</td>
            <td>${row["front_matter_ai"]}</td><td>${row["main_spine_ai"]}</td><td>${row["back_matter_ai"]}</td><td>${row["total_headings_ai"]}</td>
          </tr>`;
        comparisonBody.insertAdjacentHTML("beforeend", heur + ai);
      });
    }

    function renderButtons() {
      docButtons.innerHTML = "";
      docs.forEach((doc) => {
        const btn = document.createElement("button");
        btn.className = "doc-btn" + (doc === activeDoc ? " active" : "");
        btn.textContent = doc;
        btn.onclick = () => { activeDoc = doc; renderButtons(); renderDoc(); };
        docButtons.appendChild(btn);
      });
    }

    function summaryCard(title, s) {
      if (!s) return `<div class="card"><h3>${title}</h3><div class="muted">No data</div></div>`;
      return `<div class="card">
        <h3>${title}</h3>
        <div class="muted">Total headings: ${s.total_headings}</div>
        <div class="chips">
          <span class="chip">H1 ${s.heading_counts.H1}</span>
          <span class="chip">H2 ${s.heading_counts.H2}</span>
          <span class="chip">H3 ${s.heading_counts.H3}</span>
          <span class="chip">H4+ ${s.heading_counts["H4+"]}</span>
          <span class="chip">Front ${s.role_counts.front_matter}</span>
          <span class="chip">Main ${s.role_counts.main_spine}</span>
          <span class="chip">Back ${s.role_counts.back_matter}</span>
        </div>
      </div>`;
    }

    function renderHeadingList(listEl, rows) {
      const q = (headingSearch.value || "").toLowerCase().trim();
      const level = levelFilter.value;
      const role = roleFilter.value;
      listEl.innerHTML = "";
      const filtered = rows.filter((h) => {
        if (q && !h.text.toLowerCase().includes(q)) return false;
        if (level && h.level !== level) return false;
        if (role && h.role !== role) return false;
        return true;
      });
      if (!filtered.length) {
        listEl.innerHTML = `<div class="muted">No matching headings.</div>`;
        return;
      }
      filtered.forEach((h) => {
        listEl.insertAdjacentHTML("beforeend", `
          <div class="heading-row">
            <div>${h.text}</div>
            <div class="heading-meta">Level: ${h.level} | Role: ${h.role} | Page: ${h.page} | Score: ${h.score}</div>
          </div>
        `);
      });
    }

    function renderDoc() {
      if (!activeDoc) return;
      const s = data.summaries[activeDoc] || {};
      const d = data.details[activeDoc] || {};
      docSummary.innerHTML = summaryCard("Heuristic Summary", s.heuristic) + summaryCard("AI Local Summary", s.ai_local);
      renderHeadingList(heurList, d.heuristic || []);
      renderHeadingList(aiList, d.ai_local || []);
    }

    [docSearch, headingSearch, levelFilter, roleFilter].forEach((el) => {
      el.addEventListener("input", () => { renderComparison(); renderDoc(); });
      el.addEventListener("change", () => { renderComparison(); renderDoc(); });
    });

    renderComparison();
    renderButtons();
    renderDoc();
  </script>
</body>
</html>
"""

    html = html_template.replace("__DATA_JSON__", json.dumps(payload))
    viewer_file.write_text(html, encoding="utf-8")
    return viewer_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Build static HTML viewer from output files.")
    parser.add_argument("--output-dir", default="outputs", help="Directory containing pipeline outputs")
    parser.add_argument("--viewer-file", default="outputs/viewer.html", help="Output viewer HTML path")
    args = parser.parse_args()

    output_dir = Path(args.output_dir).resolve()
    viewer_file = Path(args.viewer_file).resolve()
    viewer_file.parent.mkdir(parents=True, exist_ok=True)

    built = build_viewer_html(output_dir, viewer_file)
    print(str(built))


if __name__ == "__main__":
    main()
