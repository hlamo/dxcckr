"""Multi-column PDF word extraction and reading-order layout sorter using PyMuPDF."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import pymupdf


@dataclass(frozen=True)
class WordBox:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    page_num: int = 1


def sort_page_words_by_column(
    words: Sequence[WordBox],
    page_width: float = 612.0,
    min_col_gap: float | None = None,
) -> list[WordBox]:
    """Dynamically detect columns from x0 coordinates and sort words in reading order.

    Reading order: left-most column top-to-bottom, then next column, etc.
    Does not hardcode A4 vs US Letter dimensions.
    """
    if not words:
        return []

    gap_threshold = min_col_gap if min_col_gap is not None else max(25.0, page_width * 0.045)

    # Cluster x0 values to identify column start positions
    sorted_x0 = sorted(w.x0 for w in words)
    col_centers: list[float] = []
    cluster: list[float] = [sorted_x0[0]]

    for x in sorted_x0[1:]:
        if x - cluster[-1] > gap_threshold:
            col_centers.append(sum(cluster) / len(cluster))
            cluster = [x]
        else:
            cluster.append(x)
    col_centers.append(sum(cluster) / len(cluster))

    def assign_col(w: WordBox) -> int:
        return min(range(len(col_centers)), key=lambda idx: abs(w.x0 - col_centers[idx]))

    return sorted(words, key=lambda w: (assign_col(w), round(w.y0, 1), w.x0))


def extract_sorted_words_from_pdf(
    pdf_path: Path | str,
    header_ratio: float = 0.04,
    footer_ratio: float = 0.935,
    page1_body_y_ratio: float = 0.25,
) -> list[WordBox]:
    """Extract words from all pages of a PDF and sort them by column reading order.

    On Page 1, words above page1_body_y_ratio (title/preamble paragraph) are kept
    in raw order and excluded from column clustering so full-width prose does not
    collapse multi-column x0 gaps.
    """
    doc = pymupdf.open(str(pdf_path))
    all_sorted: list[WordBox] = []
    try:
        for page_idx, page in enumerate(doc):
            rect = page.rect
            y_min = rect.height * header_ratio
            y_max = rect.height * footer_ratio
            raw_words = page.get_text("words")
            page_words = [
                WordBox(
                    x0=float(w[0]),
                    y0=float(w[1]),
                    x1=float(w[2]),
                    y1=float(w[3]),
                    text=str(w[4]).strip(),
                    page_num=page_idx + 1,
                )
                for w in raw_words
                if y_min <= float(w[1]) and float(w[3]) <= y_max and str(w[4]).strip()
            ]
            if page_idx == 0:
                p1_body_y = rect.height * page1_body_y_ratio
                preamble = [w for w in page_words if w.y0 < p1_body_y]
                body = [w for w in page_words if w.y0 >= p1_body_y]
                all_sorted.extend(preamble)
                all_sorted.extend(sort_page_words_by_column(body, page_width=rect.width))
            else:
                all_sorted.extend(sort_page_words_by_column(page_words, page_width=rect.width))
    finally:
        doc.close()
    return all_sorted


def words_from_mock_dicts(
    mock_words: Iterable[dict],
    page_width: float = 612.0,
    y_min: float = 0.0,
    y_max: float = 10000.0,
) -> list[WordBox]:
    """Convert synthetic fixture word dictionaries into sorted WordBox objects."""
    by_page: dict[int, list[WordBox]] = {}
    for w in mock_words:
        y0 = float(w.get("top", w.get("y0", 0.0)))
        y1 = float(w.get("bottom", w.get("y1", y0 + 10.0)))
        if not (y_min <= y0 <= y_max):
            continue
        pnum = int(w.get("page", 1))
        box = WordBox(
            x0=float(w["x0"]),
            y0=y0,
            x1=float(w.get("x1", float(w["x0"]) + 30.0)),
            y1=y1,
            text=str(w["text"]).strip(),
            page_num=pnum,
        )
        if box.text:
            by_page.setdefault(pnum, []).append(box)

    result: list[WordBox] = []
    for pnum in sorted(by_page.keys()):
        result.extend(sort_page_words_by_column(by_page[pnum], page_width=page_width))
    return result
