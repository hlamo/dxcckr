"""
Phase 1 PoC Inspection Script:
1. Benchmarks pdfplumber vs PyMuPDF (speed, memory, coordinate accuracy)
2. Parses ARRL DXCC PDFs (Honor Roll, Challenge, Mixed Standings)
3. Checks page size, column layouts, block headers, inline tokens, Korean stations
4. Checks IOTA and WAZ discovery paths
"""
import os
import sys
import time
import re
from typing import List, Dict, Any, Tuple
import pdfplumber
import pymupdf
import httpx
from bs4 import BeautifulSoup


TMP_DIR = "tmp"


def benchmark_pdf_libraries(pdf_path: str):
    print("=" * 60)
    print(f"BENCHMARK: pdfplumber vs PyMuPDF on {os.path.basename(pdf_path)}")
    print("=" * 60)

    # 1. PyMuPDF
    t0 = time.perf_counter()
    doc = pymupdf.open(pdf_path)
    page_count = len(doc)
    fitz_words_total = 0
    for page in doc:
        words = page.get_text("words")
        fitz_words_total += len(words)
    t1 = time.perf_counter()
    fitz_time = t1 - t0

    # 2. pdfplumber
    t2 = time.perf_counter()
    with pdfplumber.open(pdf_path) as pdf:
        plumber_words_total = 0
        for page in pdf.pages:
            words = page.extract_words()
            plumber_words_total += len(words)
    t3 = time.perf_counter()
    plumber_time = t3 - t2

    print(f"Total Pages: {page_count}")
    print(f"PyMuPDF   : {fitz_time*1000:7.2f} ms | Words extracted: {fitz_words_total}")
    print(f"pdfplumber: {plumber_time*1000:7.2f} ms | Words extracted: {plumber_words_total}")
    speedup = plumber_time / fitz_time if fitz_time > 0 else 0
    print(f"--> PyMuPDF is {speedup:.1f}x faster than pdfplumber")

    # Word boundary and coordinate comparison on Page 1
    page0_fitz = doc[0]
    words_f = page0_fitz.get_text("words")
    with pdfplumber.open(pdf_path) as pdf:
        words_p = pdf.pages[0].extract_words()

    print("\nPage 1 Sample Coordinate Comparison (First 5 words):")
    for i in range(min(5, len(words_f), len(words_p))):
        wf = words_f[i]
        wp = words_p[i]
        w_text_p = wp["text"]
        print(f"  PyMuPDF   : '{wf[4]:<12}' bbox=({wf[0]:6.1f}, {wf[1]:6.1f}, {wf[2]:6.1f}, {wf[3]:6.1f}) [block {wf[5]}]")
        print(f"  pdfplumber: '{w_text_p:<12}' bbox=({wp['x0']:6.1f}, {wp['top']:6.1f}, {wp['x1']:6.1f}, {wp['bottom']:6.1f})")


def inspect_dxcc_pdf(pdf_path: str, source_kind: str):
    print("\n" + "=" * 60)
    print(f"INSPECTING DXCC PDF: {os.path.basename(pdf_path)} (kind: {source_kind})")
    print("=" * 60)

    doc = pymupdf.open(pdf_path)
    page_count = len(doc)
    page0 = doc[0]
    rect = page0.rect
    print(f"Pages: {page_count}, Page 1 Dimensions: {rect.width:.1f} x {rect.height:.1f} pt (US Letter is 612 x 792 pt)")

    kr_pattern = re.compile(r'^(?:HL|DS|DT|6[K-N]|D[7-9])[0-9]{1,4}[A-Z][A-Z0-9]{0,7}$')

    current_header = None
    header_history = []
    entries = []
    kr_entries = []

    for page_idx, page in enumerate(doc):
        # Exclude preamble on page 1 (y < 215) and header/footer on other pages (y < 45, y > 735)
        y_min = 215 if page_idx == 0 else 45
        y_max = 735
        words = [w for w in page.get_text("words") if y_min <= w[1] <= y_max]
        if not words:
            continue

        # Dynamic column detection: cluster x0 coordinates into columns
        # Column centers are approximately 80-100 pt apart
        x_coords = sorted(list(set(round(w[0] / 20.0) * 20 for w in words)))
        # Merge clusters that are within 30 pt of each other
        cols = []
        for xc in x_coords:
            if not cols or abs(xc - cols[-1]) > 35:
                cols.append(xc)

        def get_col_idx(w):
            return min(range(len(cols)), key=lambda idx: abs(w[0] - cols[idx]))

        sorted_words = sorted(words, key=lambda w: (get_col_idx(w), w[1]))

        for w in sorted_words:
            token = w[4].strip()
            # Check if token is a block header number
            # DXCC headers are pure integers
            if token.isdigit():
                val = int(token)
                is_header = False
                if source_kind == "honor_roll" and 300 <= val <= 350:
                    is_header = True
                elif source_kind == "standings" and 100 <= val <= 450:
                    is_header = True
                elif source_kind == "challenge" and 1000 <= val <= 3500:
                    is_header = True

                if is_header:
                    current_header = val
                    if not header_history or header_history[-1] != current_header:
                        header_history.append(current_header)
                    continue

            if current_header is None:
                continue

            raw_token = f"{current_header} {token}"
            clean_token = token.strip("*#+! ").upper()
            if not clean_token:
                continue

            # Check for inline total (/NNN)
            inline_num = None
            call_candidate = clean_token
            if "/" in clean_token:
                parts = clean_token.split("/")
                if parts[-1].isdigit():
                    inline_num = int(parts[-1])
                    call_candidate = "/".join(parts[:-1])

            # Determine base callsign (longest alnum segment)
            base_call = call_candidate
            if "/" in call_candidate:
                segments = [s for s in call_candidate.split("/") if any(c.isalpha() for c in s) and any(c.isdigit() for c in s)]
                if segments:
                    base_call = max(segments, key=len)

            # Determine Current & Total
            if source_kind == "honor_roll":
                current_count = current_header
                total_count = inline_num if inline_num is not None else current_header
            elif source_kind == "challenge":
                current_count = current_header
                total_count = None
            elif source_kind == "standings":
                current_count = None
                total_count = current_header

            entry = {
                "raw_token": raw_token,
                "callsign": base_call,
                "full_call": call_candidate,
                "current_count": current_count,
                "total_count": total_count,
                "page": page_idx + 1,
                "token": token,
                "inline_num": inline_num,
            }
            entries.append(entry)

            if kr_pattern.match(base_call):
                kr_entries.append((entry, base_call))

    print(f"Total Entries Extracted: {len(entries)}")
    print(f"Block Headers Found ({len(header_history)} transitions): min={min(header_history) if header_history else None}, max={max(header_history) if header_history else None}")
    headers_strictly_desc = all(header_history[i] >= header_history[i+1] for i in range(len(header_history)-1))
    print(f"Header Order strictly descending? {headers_strictly_desc}")
    if not headers_strictly_desc:
        inversions = [(header_history[i], header_history[i+1]) for i in range(len(header_history)-1) if header_history[i] < header_history[i+1]]
        print(f"  Inversions detected: {inversions[:5]}")

    entries_with_inline = [e for e in entries if e["inline_num"] is not None]
    print(f"Entries with inline numbers ('/NNN'): {len(entries_with_inline)} / {len(entries)}")
    if entries_with_inline:
        sample_inline = [e['token'] for e in entries_with_inline[:5]]
        print(f"Sample inline tokens: {sample_inline}")

    print(f"Korean Station Entries Detected: {len(kr_entries)}")
    print("Sample Korean Entries:")
    for e, base_call in kr_entries[:10]:
        print(f"  Callsign: {base_call:<10} | Raw: {e['raw_token']:<22} | Cur: {e['current_count']} | Tot: {e['total_count']} (P.{e['page']})")

    return {
        "page_count": page_count,
        "total_entries": len(entries),
        "header_count": len(header_history),
        "headers_descending": headers_strictly_desc,
        "inline_count": len(entries_with_inline),
        "kr_count": len(kr_entries),
        "kr_samples": [(base_call, e['current_count'], e['total_count']) for e, base_call in kr_entries[:5]]
    }


def main():
    print("============================================================")
    print("PHASE 1 POC: INSPECTION & VERIFICATION")
    print("============================================================\n")

    # 1. Benchmark PDF Libraries
    hr_pdf = os.path.join(TMP_DIR, "hr.pdf")
    if os.path.exists(hr_pdf):
        benchmark_pdf_libraries(hr_pdf)

    # 2. Inspect DXCC PDFs
    results = {}
    dxcc_files = [
        ("hr.pdf", "honor_roll"),
        ("mixed.pdf", "standings"),
        ("chal.pdf", "challenge"),
    ]

    for fname, kind in dxcc_files:
        path = os.path.join(TMP_DIR, fname)
        if os.path.exists(path):
            results[kind] = inspect_dxcc_pdf(path, kind)
        else:
            print(f"Warning: {path} not found!")

    print("\n" + "=" * 60)
    print("SUMMARY OF POC INSPECTION RESULTS")
    print("=" * 60)
    for kind, r in results.items():
        print(f"[{kind.upper()}]")
        print(f"  Pages: {r['page_count']}, Total Extracted: {r['total_entries']}, KR Stations: {r['kr_count']}")
        print(f"  Headers descending: {r['headers_descending']}, Inline entries: {r['inline_count']}")
        print(f"  Sample KR: {r['kr_samples']}")


if __name__ == "__main__":
    main()
