#!/usr/bin/env python3
"""Deterministic fact extraction for GEO workflow V1.

Parses product .docx files (paragraphs + tables with merged-cell handling),
streams matching product sections from 瑞顶产品.md (without loading full content
into output), and scans assets/media filenames for real hardware photos.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import docx

BASE64_IMG_RE = re.compile(r"!\[[^\]]*\]\(data:image/[^)]+\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def normalize_token(text: str) -> str:
    """Normalize model names for robust matching across spacing and hyphens."""
    return re.sub(r"[\s\-_]+", "", text).lower()


def extract_model_tokens(keyword: str) -> list[str]:
    """Generate strict model matching tokens from a product keyword."""
    norm = normalize_token(keyword)
    tokens = [norm]
    if norm.startswith("truetdr"):
        short = norm.removeprefix("truetdr")
        if short:
            tokens.append(short)
    elif norm.startswith("tdr"):
        short = norm.removeprefix("tdr")
        if short:
            tokens.append(short)
    # Deduplicate preserving order
    seen: set[str] = set()
    result: list[str] = []
    for tok in tokens:
        if tok and tok not in seen:
            seen.add(tok)
            result.append(tok)
    return result


def clean_cell_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def extract_docx_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"DOCX file not found: {path}")

    doc = docx.Document(str(path))
    paragraphs: list[dict[str, Any]] = []
    for idx, para in enumerate(doc.paragraphs):
        txt = clean_cell_text(para.text)
        if txt:
            paragraphs.append({"location": f"P{idx}", "text": txt})

    tables: list[dict[str, Any]] = []
    for ti, table in enumerate(doc.tables):
        rows_out: list[dict[str, Any]] = []
        raw_grid: list[list[str]] = []
        for ri, row in enumerate(table.rows):
            seen_tc_ids: set[int] = set()
            cells: list[str] = []
            for cell in row.cells:
                tc_id = id(cell._tc)
                if tc_id in seen_tc_ids:
                    # Horizontal merge in same row: skip duplicate cell reference
                    continue
                seen_tc_ids.add(tc_id)
                cells.append(clean_cell_text(cell.text))

            raw_grid.append(cells)
            row_record: dict[str, Any] = {
                "location": f"T{ti}R{ri}",
                "cells": cells,
            }
            if len(cells) == 3:
                row_record["structured"] = {
                    "category": cells[0],
                    "metric": cells[1],
                    "value": cells[2],
                }
            elif len(cells) == 2:
                row_record["structured"] = {
                    "category": cells[0],
                    "metric": cells[0],
                    "value": cells[1],
                }
            rows_out.append(row_record)

        # If header-matrix style table (e.g., TEROS 12 5x5), attach column-keyed view
        matrix_records: list[dict[str, Any]] = []
        if len(raw_grid) >= 2 and len(raw_grid[0]) >= 4:
            headers = raw_grid[0]
            for r_idx in range(1, len(rows_out)):
                row_cells = rows_out[r_idx]["cells"]
                if len(row_cells) == len(headers):
                    row_label = row_cells[0]
                    mapped = {
                        headers[c_idx]: row_cells[c_idx]
                        for c_idx in range(1, len(headers))
                    }
                    matrix_records.append(
                        {
                            "location": rows_out[r_idx]["location"],
                            "row_label": row_label,
                            "columns": mapped,
                        }
                    )

        tables.append(
            {
                "table_index": ti,
                "row_count": len(table.rows),
                "col_count": len(table.columns),
                "rows": rows_out,
                "matrix_view": matrix_records,
            }
        )

    return {
        "filename": path.name,
        "abs_path": str(path.resolve()),
        "paragraph_count": len(paragraphs),
        "table_count": len(tables),
        "paragraphs": paragraphs,
        "tables": tables,
    }


def stream_catalog_matches(catalog_path: Path, keywords: list[str]) -> dict[str, Any]:
    if not catalog_path.is_file():
        raise FileNotFoundError(f"Catalog markdown not found: {catalog_path}")

    keyword_tokens = {kw: extract_model_tokens(kw) for kw in keywords}
    matched_sections: list[dict[str, Any]] = []
    matched_keywords: set[str] = set()

    current_heading: str | None = None
    current_level: int = 0
    current_start: int = 0
    current_lines: list[dict[str, Any]] = []

    def flush_section(end_line: int) -> None:
        if current_heading is None:
            return
        norm_heading = normalize_token(current_heading)
        hits: list[str] = []
        for kw, toks in keyword_tokens.items():
            if any(tok in norm_heading for tok in toks):
                hits.append(kw)
        if not hits:
            return
        for h in hits:
            matched_keywords.add(h)
        matched_sections.append(
            {
                "source_file": catalog_path.name,
                "abs_path": str(catalog_path.resolve()),
                "heading": current_heading,
                "heading_level": current_level,
                "line_start": current_start,
                "line_end": end_line,
                "matched_keywords": hits,
                "lines": list(current_lines),
            }
        )

    with catalog_path.open("r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            stripped = raw_line.rstrip("\r\n")
            m = HEADING_RE.match(stripped)
            if m:
                flush_section(line_no - 1)
                current_level = len(m.group(1))
                current_heading = m.group(2).strip()
                current_start = line_no
                current_lines = []
                continue

            if current_heading is not None:
                cleaned = BASE64_IMG_RE.sub("[IMAGE_OMITTED]", stripped).strip()
                if cleaned:
                    current_lines.append(
                        {"location": f"L{line_no}", "text": cleaned}
                    )

        # Flush final section
        if current_heading is not None:
            flush_section(line_no)

    unmatched = [kw for kw in keywords if kw not in matched_keywords]
    return {
        "source_file": catalog_path.name,
        "abs_path": str(catalog_path.resolve()),
        "matched_sections": matched_sections,
        "unmatched_keywords": unmatched,
    }


def scan_media_filenames(
    media_dir: Path, keywords: list[str], out_dir: Path
) -> dict[str, Any]:
    if not media_dir.is_dir():
        raise FileNotFoundError(f"Media directory not found: {media_dir}")

    all_files = sorted(
        [
            p
            for p in media_dir.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS
        ],
        key=lambda p: p.name.lower(),
    )

    keyword_tokens = {kw: extract_model_tokens(kw) for kw in keywords}
    matched_by_keyword: dict[str, list[dict[str, Any]]] = {kw: [] for kw in keywords}
    slots: dict[str, dict[str, Any]] = {}

    for kw, toks in keyword_tokens.items():
        slot_prefix = re.sub(r"[^A-Za-z0-9]+", "", kw)
        idx = 0
        for img_path in all_files:
            stem_norm = normalize_token(img_path.stem)
            if any(tok in stem_norm for tok in toks):
                idx += 1
                slot_id = f"{slot_prefix}_{idx}"
                rel_path = os.path.relpath(img_path, out_dir)
                item = {
                    "slot_id": slot_id,
                    "keyword": kw,
                    "filename": img_path.name,
                    "abs_path": str(img_path.resolve()),
                    "rel_path_from_out_dir": rel_path.replace("\\", "/"),
                    "extension": img_path.suffix.lower(),
                }
                matched_by_keyword[kw].append(item)
                slots[slot_id] = item

    return {
        "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "media_dir": str(media_dir.resolve()),
        "total_media_files_scanned": len(all_files),
        "matched_count": len(slots),
        "matched_by_keyword": matched_by_keyword,
        "slots": slots,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract verified product facts and match media filenames for GEO workflow."
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        help="Output directory for facts_whitelist.json and matched_images.json",
    )
    parser.add_argument(
        "--docx",
        nargs="+",
        required=True,
        help="One or more product .docx file paths",
    )
    parser.add_argument(
        "--catalog-md",
        default=r"d:\RD业务\瑞顶产品.md",
        help="Path to 瑞顶产品.md (streamed by keyword, never dumped in full)",
    )
    parser.add_argument(
        "--keywords",
        nargs="+",
        required=True,
        help="Product keywords to match in catalog and media filenames",
    )
    parser.add_argument(
        "--media-dir",
        default=r"d:\RD业务\宣传\assets\media",
        help="Directory containing real hardware images (filenames scanned only)",
    )
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    docx_sources = [extract_docx_file(Path(p)) for p in args.docx]
    catalog_matches = stream_catalog_matches(Path(args.catalog_md), args.keywords)
    media_matches = scan_media_filenames(Path(args.media_dir), args.keywords, out_dir)

    whitelist = {
        "schema_version": "1.0",
        "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "keywords": args.keywords,
        "docx_sources": docx_sources,
        "catalog_md_matches": catalog_matches,
    }

    whitelist_path = out_dir / "facts_whitelist.json"
    images_path = out_dir / "matched_images.json"

    whitelist_path.write_text(
        json.dumps(whitelist, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    images_path.write_text(
        json.dumps(media_matches, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"[OK] Wrote {whitelist_path}")
    for d in docx_sources:
        print(
            f"  - DOCX {d['filename']}: {d['paragraph_count']} paragraphs, {d['table_count']} tables"
        )
    print(
        f"  - Catalog {catalog_matches['source_file']}: "
        f"{len(catalog_matches['matched_sections'])} matched sections; "
        f"unmatched keywords: {catalog_matches['unmatched_keywords']}"
    )
    print(
        f"[OK] Wrote {images_path} "
        f"({media_matches['matched_count']} matched out of {media_matches['total_media_files_scanned']} files)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
