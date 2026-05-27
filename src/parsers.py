from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import fitz
from docx import Document


@dataclass
class Block:
    text: str
    page: int
    order: int
    style_name: Optional[str] = None
    font_size: Optional[float] = None
    is_bold: Optional[bool] = None
    source: str = ""


def _clean_text(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    return cleaned


def parse_docx(path: Path) -> List[Block]:
    doc = Document(str(path))
    blocks: List[Block] = []
    order = 0
    for para in doc.paragraphs:
        text = _clean_text(para.text)
        if not text:
            continue
        sizes = []
        bold_count = 0
        run_count = 0
        for run in para.runs:
            if run.text and run.text.strip():
                run_count += 1
                if run.bold:
                    bold_count += 1
                if run.font and run.font.size:
                    sizes.append(run.font.size.pt)
        avg_size = sum(sizes) / len(sizes) if sizes else None
        is_bold = (bold_count / run_count) >= 0.5 if run_count else None
        blocks.append(
            Block(
                text=text,
                page=0,
                order=order,
                style_name=para.style.name if para.style else None,
                font_size=avg_size,
                is_bold=is_bold,
                source=path.name,
            )
        )
        order += 1
    return blocks


def parse_pdf(path: Path) -> List[Block]:
    doc = fitz.open(str(path))
    blocks: List[Block] = []
    order = 0
    for page_idx in range(len(doc)):
        page = doc[page_idx]
        raw = page.get_text("dict")
        for block in raw.get("blocks", []):
            if "lines" not in block:
                continue
            spans = []
            for line in block["lines"]:
                spans.extend(line.get("spans", []))
            text = _clean_text(" ".join(s.get("text", "") for s in spans))
            if not text:
                continue
            font_sizes = [s.get("size", 0.0) for s in spans if s.get("size")]
            avg_size = sum(font_sizes) / len(font_sizes) if font_sizes else None
            bold = False
            if spans:
                bold_hits = 0
                for s in spans:
                    font_name = (s.get("font") or "").lower()
                    flags = int(s.get("flags", 0))
                    if "bold" in font_name or (flags & 16):
                        bold_hits += 1
                bold = (bold_hits / len(spans)) >= 0.5
            blocks.append(
                Block(
                    text=text,
                    page=page_idx + 1,
                    order=order,
                    font_size=avg_size,
                    is_bold=bold,
                    source=path.name,
                )
            )
            order += 1
    doc.close()
    return blocks
