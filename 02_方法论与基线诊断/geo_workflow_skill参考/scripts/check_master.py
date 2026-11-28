#!/usr/bin/env python3
"""Rule-based pre-gate audit for 01_geo_master.md.

Checks pending verification placeholders, forbidden machine-translation terms,
banned marketing phrases, sensitive patterns, 6-section GEO structure,
image slot validity, and numeric/unit tokens against facts_whitelist.json.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

PLACEHOLDER_RE = re.compile(r"\[待人工核对[^\]]*\]")
IMAGE_SLOT_RE = re.compile(r"\[\[IMAGE_SLOT:([A-Za-z0-9_]+)(?:\|([^\]]*))?\]\]")
NUMERIC_TOKEN_RE = re.compile(
    r"(?:[±<>≤≥~～\-+]?\s*\d+(?:\.\d+)?(?:\s*[~～\-–]\s*[±<>≤≥\-+]?\d+(?:\.\d+)?)?\s*"
    r"(?:m³/m³|m3/m3|cm³|μS/cm|uS/cm|μA|uA|mA|VDC|V|ms|ps|s|cm|mm|m|℃|°C|%|MHz|εa|J/day|FS)?)"
)


def strip_frontmatter(md_text: str) -> tuple[str, int]:
    """Strip YAML frontmatter and return (body_text, body_start_line_1based)."""
    lines = md_text.splitlines()
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                return "\n".join(lines[idx + 1 :]), idx + 2
    return md_text, 1


def collect_whitelist_corpus(whitelist: dict[str, Any]) -> str:
    parts: list[str] = []
    for doc in whitelist.get("docx_sources", []):
        for p in doc.get("paragraphs", []):
            parts.append(p.get("text", ""))
        for t in doc.get("tables", []):
            for r in t.get("rows", []):
                parts.extend(r.get("cells", []))
    for sec in whitelist.get("catalog_md_matches", {}).get("matched_sections", []):
        parts.append(sec.get("heading", ""))
        for line in sec.get("lines", []):
            parts.append(line.get("text", ""))
    return "\n".join(parts)


def run_checks(
    master_path: Path,
    glossary_path: Path,
    whitelist_path: Path,
    images_path: Path,
) -> dict[str, Any]:
    raw_text = master_path.read_text(encoding="utf-8")
    body_text, start_line = strip_frontmatter(raw_text)
    body_lines = body_text.splitlines()

    glossary = json.loads(glossary_path.read_text(encoding="utf-8"))
    whitelist = json.loads(whitelist_path.read_text(encoding="utf-8"))
    images = json.loads(images_path.read_text(encoding="utf-8"))

    # 1. Placeholders
    placeholders: list[dict[str, Any]] = []
    for offset, line in enumerate(body_lines):
        for m in PLACEHOLDER_RE.finditer(line):
            placeholders.append(
                {"line": start_line + offset, "text": m.group(0)}
            )

    # 2. Forbidden translations
    forbidden_hits: list[dict[str, Any]] = []
    for term in glossary.get("terms", []):
        for bad in term.get("forbidden_zh", []):
            if not bad:
                continue
            for offset, line in enumerate(body_lines):
                if bad in line:
                    forbidden_hits.append(
                        {
                            "line": start_line + offset,
                            "term_id": term["id"],
                            "forbidden_zh": bad,
                            "expected_zh": term["standard_zh"],
                        }
                    )

    # 3. Banned marketing phrases
    marketing_hits: list[dict[str, Any]] = []
    for phrase in glossary.get("banned_marketing_phrases", []):
        for offset, line in enumerate(body_lines):
            if phrase in line:
                marketing_hits.append(
                    {"line": start_line + offset, "phrase": phrase}
                )

    # 4. Sensitive patterns
    sensitive_hits: list[dict[str, Any]] = []
    for item in glossary.get("sensitive_patterns", []):
        pat = re.compile(item["pattern"])
        for offset, line in enumerate(body_lines):
            if pat.search(line):
                sensitive_hits.append(
                    {
                        "line": start_line + offset,
                        "rule": item["name"],
                        "match": pat.search(line).group(0),  # type: ignore[union-attr]
                    }
                )

    # 5. Structure check (6 sections)
    entity = glossary.get("entity_standards", {})
    has_h1 = any(line.startswith("# ") for line in body_lines)
    has_summary_box = any(line.startswith("> ") for line in body_lines)
    has_table = any(
        line.strip().startswith("|") and "---" in line for line in body_lines
    )
    has_pitfalls = any(
        re.match(r"^##\s+.*(避坑|排错|埋设|安装)", line) for line in body_lines
    )
    has_qa = any(
        re.match(r"^##\s+.*(Q&A|问答|常见疑问)", line, re.I) for line in body_lines
    )
    has_company = entity.get("company_name", "") in body_text
    has_website = entity.get("website", "") in body_text
    has_cta = entity.get("default_cta", "") in body_text

    structure = {
        "has_h1": has_h1,
        "has_summary_box": has_summary_box,
        "has_markdown_table": has_table,
        "has_pitfalls_section": has_pitfalls,
        "has_qa_section": has_qa,
        "has_company_name": has_company,
        "has_website": has_website,
        "has_default_cta": has_cta,
        "all_passed": all(
            [
                has_h1,
                has_summary_box,
                has_table,
                has_pitfalls,
                has_qa,
                has_company,
                has_website,
                has_cta,
            ]
        ),
    }

    # 6. Image slots
    known_slots = images.get("slots", {})
    image_slots_used: list[dict[str, Any]] = []
    invalid_image_slots: list[dict[str, Any]] = []
    for offset, line in enumerate(body_lines):
        for m in IMAGE_SLOT_RE.finditer(line):
            slot_id = m.group(1)
            caption = (m.group(2) or "").strip()
            rec = {
                "line": start_line + offset,
                "slot_id": slot_id,
                "caption": caption,
                "matched_file": known_slots.get(slot_id, {}).get("filename"),
            }
            if slot_id in known_slots:
                image_slots_used.append(rec)
            else:
                invalid_image_slots.append(rec)

    # 7. Numeric token scan
    corpus_norm = re.sub(r"\s+", "", collect_whitelist_corpus(whitelist))
    numeric_lines: list[dict[str, Any]] = []
    for offset, line in enumerate(body_lines):
        if line.strip().startswith("[[IMAGE_SLOT:"):
            continue
        tokens = [t.strip() for t in NUMERIC_TOKEN_RE.findall(line) if t.strip()]
        # Keep meaningful tokens (with digits)
        meaningful = []
        for tok in tokens:
            if not re.search(r"\d", tok):
                continue
            compact = re.sub(r"\s+", "", tok)
            in_whitelist = compact in corpus_norm
            meaningful.append({"token": tok, "exact_in_whitelist": in_whitelist})
        if meaningful:
            numeric_lines.append(
                {
                    "line": start_line + offset,
                    "tokens": meaningful,
                    "line_preview": line.strip()[:120],
                }
            )

    return {
        "master_file": str(master_path),
        "placeholders_count": len(placeholders),
        "placeholders": placeholders,
        "forbidden_zh_hits": forbidden_hits,
        "banned_marketing_hits": marketing_hits,
        "sensitive_hits": sensitive_hits,
        "structure": structure,
        "image_slots_used": image_slots_used,
        "invalid_image_slots": invalid_image_slots,
        "numeric_lines": numeric_lines,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit 01_geo_master.md against rules.")
    parser.add_argument("--master", required=True, help="Path to 01_geo_master.md")
    parser.add_argument(
        "--glossary",
        default=str((Path(__file__).resolve().parent.parent / "assets" / "glossary.json")),
        help="Path to glossary.json",
    )
    parser.add_argument("--whitelist", required=True, help="Path to facts_whitelist.json")
    parser.add_argument("--images", required=True, help="Path to matched_images.json")
    parser.add_argument("--json-out", help="Optional path to save audit JSON")
    args = parser.parse_args()

    result = run_checks(
        Path(args.master),
        Path(args.glossary),
        Path(args.whitelist),
        Path(args.images),
    )

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    print(f"Placeholders [待人工核对]: {result['placeholders_count']}")
    print(f"Forbidden ZH hits: {len(result['forbidden_zh_hits'])}")
    print(f"Banned marketing hits: {len(result['banned_marketing_hits'])}")
    print(f"Sensitive hits: {len(result['sensitive_hits'])}")
    print(f"Structure all_passed: {result['structure']['all_passed']}")
    print(
        f"Image slots valid: {len(result['image_slots_used'])}, "
        f"invalid: {len(result['invalid_image_slots'])}"
    )

    has_error = bool(
        result["forbidden_zh_hits"]
        or result["banned_marketing_hits"]
        or result["sensitive_hits"]
        or not result["structure"]["all_passed"]
        or result["invalid_image_slots"]
    )
    if has_error:
        print("[FAIL] Rule audit found blocking issues:", file=sys.stderr)
        print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print("[PASS] Rule audit passed (check pending placeholders at Human Gate 1).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
