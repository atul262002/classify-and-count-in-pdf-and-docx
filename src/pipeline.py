from __future__ import annotations

import json
import os
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median
from typing import List, Literal

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.preprocessing import normalize

from config import BACK_MATTER_HINTS, FRONT_MATTER_HINTS, SUPPORTED_EXTENSIONS
from parsers import Block, parse_docx, parse_pdf

Role = Literal["front_matter", "main_spine", "back_matter"]
Level = Literal["H1", "H2", "H3", "H4+"]


@dataclass
class Heading:
    text: str
    level: Level
    role: Role
    page: int
    order: int
    score: float


def _is_noise_line(text: str) -> bool:
    if len(text) > 220:
        return True
    if len(text) < 3:
        return True
    if re.fullmatch(r"[\W_]+", text):
        return True
    if re.fullmatch(r"\d+", text):
        return True
    return False


def _looks_like_heading_candidate(block: Block, body_size: float) -> float:
    text = block.text
    if _is_noise_line(text):
        return 0.0
    score = 0.0
    words = text.split()
    alpha_ratio = sum(ch.isalpha() for ch in text) / max(1, len(text))
    if 1 <= len(words) <= 16:
        score += 0.25
    if len(words) <= 8:
        score += 0.10
    if block.font_size and block.font_size > body_size * 1.08:
        score += min(0.35, (block.font_size - body_size) / max(1.0, body_size))
    if block.is_bold:
        score += 0.2
    if re.match(r"^(\d+(\.\d+){0,3}|[IVXLC]+)\s+.+", text):
        score += 0.15
    title_case_ratio = sum(w[:1].isupper() for w in words if w) / max(1, len(words))
    if title_case_ratio >= 0.6:
        score += 0.08
    if alpha_ratio < 0.45:
        score -= 0.25
    if text.endswith((".", ";", ",")):
        score -= 0.15
    return max(0.0, min(1.0, score))


def _pick_heading_levels(headings: List[Heading], blocks: List[Block]) -> None:
    def style_level(style_name: str | None) -> Level | None:
        if not style_name:
            return None
        m = re.search(r"heading\s*([1-9])", style_name.lower())
        if not m:
            return None
        n = int(m.group(1))
        if n <= 1:
            return "H1"
        if n == 2:
            return "H2"
        if n == 3:
            return "H3"
        return "H4+"

    def numbering_level(text: str) -> Level | None:
        m = re.match(r"^\s*(\d+(?:\.\d+){0,5})\s+", text)
        if not m:
            return None
        depth = m.group(1).count(".") + 1
        if depth <= 1:
            return "H1"
        if depth == 2:
            return "H2"
        if depth == 3:
            return "H3"
        return "H4+"

    # First assign explicit levels from style/numbering.
    unresolved: List[Heading] = []
    for h in headings:
        b = blocks[h.order]
        lvl = style_level(b.style_name) or numbering_level(h.text)
        if lvl:
            h.level = lvl
        else:
            unresolved.append(h)

    if not unresolved:
        return

    sized = []
    for h in unresolved:
        b = blocks[h.order]
        if b.font_size:
            sized.append((h, float(b.font_size)))
    if not sized:
        return

    # Robust ranking by discrete font-size bands avoids percentile collapse.
    rounded_unique = sorted({round(size, 1) for _, size in sized}, reverse=True)
    if len(rounded_unique) == 1:
        only = rounded_unique[0]
        for h, size in sized:
            if size >= only:
                h.level = "H1"
        return

    band_to_level: dict[float, Level] = {}
    for i, band in enumerate(rounded_unique):
        if i == 0:
            band_to_level[band] = "H1"
        elif i == 1:
            band_to_level[band] = "H2"
        elif i == 2:
            band_to_level[band] = "H3"
        else:
            band_to_level[band] = "H4+"

    for h, size in sized:
        h.level = band_to_level[round(size, 1)]


def _matches_hint(text_lower: str, hints: set) -> bool:
    """
    Match heading text against a hint set strictly:
    the heading must equal the hint, start with it, or contain it as a
    standalone phrase bounded by word boundaries — not a loose substring.
    """
    import re as _re
    for hint in hints:
        pattern = r"(^|\b)" + _re.escape(hint) + r"(\b|$)"
        if _re.search(pattern, text_lower):
            return True
    return False


def _role_by_heuristic(text: str, position: float) -> Role:
    t = text.lower().strip()

    # Keyword wins over position, but only on strict word-boundary matches.
    if _matches_hint(t, FRONT_MATTER_HINTS):
        return "front_matter"
    if _matches_hint(t, BACK_MATTER_HINTS):
        # Extra guard: a back-matter keyword found well before the end
        # is more likely a section reference, not actual back matter.
        if position > 0.60:
            return "back_matter"
    # Position-based fallback — kept tight to avoid over-classification.
    if position < 0.10:
        return "front_matter"
    if position > 0.88:
        return "back_matter"
    return "main_spine"


_ROLE_NAMES: List[Role] = ["front_matter", "main_spine", "back_matter"]

_ROLE_DESCRIPTIONS = {
    "front_matter": (
        "Opening material before the main body of a book or report. It prepares, "
        "introduces, credits, or lists navigational material and appears before "
        "the sustained numbered or repeated main sections."
    ),
    "main_spine": (
        "The central body of the document. These headings form the repeated "
        "chapter, part, unit, or section sequence that carries the primary content."
    ),
    "back_matter": (
        "Closing material after the main body. It supplements, documents, indexes, "
        "or concludes the work and appears after the sustained main section sequence."
    ),
}

_SENTENCE_MODEL = None
_SENTENCE_MODEL_NAME = None
_SENTENCE_MODEL_FAILED = False


def _heading_contexts(headings: List[Heading]) -> List[str]:
    total = max(1, len(headings) - 1)
    contexts = []
    for idx, h in enumerate(headings):
        prev_text = headings[idx - 1].text if idx else ""
        next_text = headings[idx + 1].text if idx + 1 < len(headings) else ""
        pos = idx / total
        contexts.append(
            "heading: {text}\nlevel: {level}\nposition: {pos:.3f}\n"
            "previous heading: {prev_text}\nnext heading: {next_text}".format(
                text=h.text,
                level=h.level,
                pos=pos,
                prev_text=prev_text,
                next_text=next_text,
            )
        )
    return contexts


def _semantic_role_similarity(contexts: List[str]) -> np.ndarray:
    """
    Prefer a small open-source sentence-transformer on CPU. If it is unavailable
    or the model is not already cached, fall back to a local TF-IDF embedder so
    the ingestor still runs independently.
    """
    role_texts = [_ROLE_DESCRIPTIONS[name] for name in _ROLE_NAMES]
    model_name = os.environ.get("DOCUMENT_LAYOUT_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    global _SENTENCE_MODEL, _SENTENCE_MODEL_NAME, _SENTENCE_MODEL_FAILED
    try:
        if _SENTENCE_MODEL_FAILED:
            raise RuntimeError("sentence-transformer load failed earlier in this process")
        if _SENTENCE_MODEL is None or _SENTENCE_MODEL_NAME != model_name:
            from sentence_transformers import SentenceTransformer

            _SENTENCE_MODEL = SentenceTransformer(model_name, device="cpu")
            _SENTENCE_MODEL_NAME = model_name
        role_vecs = _SENTENCE_MODEL.encode(role_texts, normalize_embeddings=True, show_progress_bar=False)
        heading_vecs = _SENTENCE_MODEL.encode(contexts, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(heading_vecs) @ np.asarray(role_vecs).T
    except Exception:
        _SENTENCE_MODEL_FAILED = True
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True)
        matrix = vectorizer.fit_transform(role_texts + contexts)
        role_vecs = normalize(matrix[: len(_ROLE_NAMES)])
        heading_vecs = normalize(matrix[len(_ROLE_NAMES) :])
        return cosine_similarity(heading_vecs, role_vecs)


def _main_spine_priors(headings: List[Heading]) -> np.ndarray:
    """
    Estimate document roles from structure rather than fixed front/back keywords.
    The broadest repeated heading level is treated as the main spine anchor; the
    AI similarity scores then decide borderline cases using heading context.
    """
    total = max(1, len(headings) - 1)
    priors = np.zeros((len(headings), len(_ROLE_NAMES)), dtype=float)
    level_counts = Counter(h.level for h in headings)
    spine_levels = [level for level, count in level_counts.items() if count >= 3]
    spine_level = None
    for level in ("H1", "H2", "H3", "H4+"):
        if level in spine_levels:
            spine_level = level
            break

    if spine_level:
        spine_indexes = [idx for idx, h in enumerate(headings) if h.level == spine_level]
        start = spine_indexes[0]
        end = spine_indexes[-1]
    else:
        start = max(0, int(round(len(headings) * 0.10)))
        end = min(len(headings) - 1, int(round(len(headings) * 0.88)))

    for idx in range(len(headings)):
        pos = idx / total
        if idx < start:
            priors[idx, 0] += 0.30
        elif idx > end:
            priors[idx, 2] += 0.30
        else:
            priors[idx, 1] += 0.24

        if pos < 0.08:
            priors[idx, 0] += 0.18
        elif pos > 0.92:
            priors[idx, 2] += 0.18
        elif 0.12 <= pos <= 0.88:
            priors[idx, 1] += 0.10
    return priors


def _role_by_ai(headings: List[Heading]) -> List[Role]:
    if not headings:
        return []
    contexts = _heading_contexts(headings)
    semantic_scores = _semantic_role_similarity(contexts)
    blended = semantic_scores + _main_spine_priors(headings)
    return [_ROLE_NAMES[int(np.argmax(row))] for row in blended]


def load_blocks(path: Path) -> List[Block]:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return parse_docx(path)
    if suffix == ".pdf":
        return parse_pdf(path)
    raise ValueError(f"Unsupported extension: {suffix}")


def infer_headings(path: Path, use_ai: bool = False) -> List[Heading]:
    blocks = load_blocks(path)
    if not blocks:
        return []
    usable_sizes = [b.font_size for b in blocks if b.font_size and 5.0 <= b.font_size <= 40.0]
    body_size = median(usable_sizes) if usable_sizes else 11.0
    candidate_scores = [_looks_like_heading_candidate(b, body_size) for b in blocks]
    threshold = max(0.42, float(np.percentile(candidate_scores, 75)) * 0.9)
    headings: List[Heading] = []
    total = len(blocks)
    for idx, (b, score) in enumerate(zip(blocks, candidate_scores)):
        if score < threshold:
            continue
        role = _role_by_heuristic(b.text, idx / max(1, total - 1))
        headings.append(
            Heading(
                text=b.text,
                level="H3",
                role=role,
                page=b.page,
                order=b.order,
                score=round(score, 4),
            )
        )
    if not headings:
        return []
    _pick_heading_levels(headings, blocks)
    if use_ai:
        ai_roles = _role_by_ai(headings)
        for h, role in zip(headings, ai_roles):
            h.role = role
    return headings


def summarize(headings: List[Heading]) -> dict:
    level_counts = Counter(h.level for h in headings)
    role_counts = Counter(h.role for h in headings)
    return {
        "heading_counts": {
            "H1": level_counts.get("H1", 0),
            "H2": level_counts.get("H2", 0),
            "H3": level_counts.get("H3", 0),
            "H4+": level_counts.get("H4+", 0),
        },
        "role_counts": {
            "front_matter": role_counts.get("front_matter", 0),
            "main_spine": role_counts.get("main_spine", 0),
            "back_matter": role_counts.get("back_matter", 0),
        },
        "total_headings": len(headings),
    }


def run_pipeline(input_dir: Path, output_dir: Path, pipeline_name: str) -> dict:
    use_ai = pipeline_name == "ai_local"
    output_dir.mkdir(parents=True, exist_ok=True)
    docs = [
        p
        for p in sorted(input_dir.iterdir())
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    all_summary = []
    comparison_rows = []
    for doc in docs:
        headings = infer_headings(doc, use_ai=use_ai)
        doc_summary = summarize(headings)
        detail_path = output_dir / f"{doc.stem}.{pipeline_name}.headings.json"
        summary_path = output_dir / f"{doc.stem}.{pipeline_name}.summary.json"
        detail_payload = [asdict(h) for h in headings]
        detail_path.write_text(json.dumps(detail_payload, indent=2), encoding="utf-8")
        summary_payload = {"document": doc.name, "pipeline": pipeline_name, **doc_summary}
        summary_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")
        all_summary.append(summary_payload)
        comparison_rows.append(
            {
                "document": doc.name,
                "pipeline": pipeline_name,
                **doc_summary["heading_counts"],
                **doc_summary["role_counts"],
                "total_headings": doc_summary["total_headings"],
            }
        )
    pd.DataFrame(comparison_rows).to_csv(output_dir / f"{pipeline_name}.results.csv", index=False)
    all_path = output_dir / f"{pipeline_name}.all_summaries.json"
    all_path.write_text(json.dumps(all_summary, indent=2), encoding="utf-8")
    return {"pipeline": pipeline_name, "documents_processed": len(docs)}
