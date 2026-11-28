#!/usr/bin/env python3
"""Render GEO Markdown master into WeChat Official Account inline-CSS HTML.

Design system (Journal Minimalist · Research Cyan-Blue #164E63):
- Unified left-aligned baseline (text-align:left) to avoid CJK/Latin justification gaps.
- Academic three-line tables (horizontal rules only, no vertical gridlines, no zebra stripes)
  inside mobile-safe horizontal-scroll containers.
- Clear H1 -> H2 -> H3 -> body typography hierarchy with generous top whitespace.
- Dedicated Q&A styling with compact #164E63 badge pills.
- Quiet, left-aligned image upload strips without leaking local filesystem paths.
- 100% inline CSS inside #wechat-article for lossless WeChat Official Account pasting.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

import mistune
from bs4 import BeautifulSoup, NavigableString, Tag

IMAGE_SLOT_RE = re.compile(r"\[\[IMAGE_SLOT:([A-Za-z0-9_]+)(?:\|([^\]]*))?\]\]")
PLACEHOLDER_RE = re.compile(r"(\[待人工核对[^\]]*\])")
QA_HEAD_RE = re.compile(r"^(Q\d+)[：:]\s*(.+)$")

PRIMARY_COLOR = "#164E63"
PRIMARY_TINT = "#E6F1F5"
ACCENT_COLOR = "#C2410C"
HEADING_COLOR = "#111827"
BODY_COLOR = "#2B2B2B"
MUTED_COLOR = "#6B7280"
BG_SOFT = "#F7F8FA"
BG_HEADER = "#F3F5F8"
BORDER_SUBTLE = "#E5E7EB"

FONT_STACK = (
    '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", '
    '"Microsoft YaHei", "Helvetica Neue", Arial, sans-serif'
)


def strip_frontmatter(md_text: str) -> tuple[str, dict[str, str]]:
    lines = md_text.splitlines()
    meta: dict[str, str] = {}
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                for fm_line in lines[1:idx]:
                    if ":" in fm_line:
                        k, v = fm_line.split(":", 1)
                        meta[k.strip()] = v.strip().strip('"').strip("'")
                return "\n".join(lines[idx + 1 :]), meta
    return md_text, meta


def build_image_slot_card(slot_id: str, caption: str, slots: dict[str, Any]) -> str:
    info = slots.get(slot_id)
    if info:
        filename = html.escape(info["filename"])
        keyword = html.escape(info.get("keyword", ""))
        local_path = html.escape(info.get("abs_path", ""))
    else:
        filename = f"未匹配到槽位 {html.escape(slot_id)}"
        keyword = "待指定"
        local_path = ""

    cap_text = html.escape(caption) if caption else f"{keyword} 真机实拍图"
    return (
        f'<section data-image-slot="{html.escape(slot_id)}" '
        f'data-local-path="{local_path}" '
        f'style="margin:16px 0; padding:10px 14px; border:1px dashed #CBD5E1; '
        f'border-radius:6px; background:#FAFAFA; text-align:left;">'
        f'<p style="margin:0 0 3px 0; font-size:13px; font-weight:600; color:{PRIMARY_COLOR}; text-align:left;">'
        f'配图位（{html.escape(slot_id)}）· 建议上传：<span style="color:{HEADING_COLOR};">{filename}</span></p>'
        f'<p style="margin:0; font-size:12px; color:{MUTED_COLOR}; text-align:left;">建议图注：{cap_text}</p>'
        f"</section>"
    )


def build_cta_box(entity: dict[str, Any], body_text_already: str | None = None) -> str:
    cta_line = html.escape(entity["default_cta"])
    extra_html = ""
    if body_text_already:
        extra_html = (
            f'<p style="margin:0 0 10px 0; font-size:13.5px; line-height:1.75; '
            f'color:{BODY_COLOR}; text-align:left;">{body_text_already}</p>'
        )
    return (
        f'<section data-rd-cta="true" style="margin:24px 0 8px 0; padding:14px 16px; '
        f'background:{BG_SOFT}; border-top:2px solid {PRIMARY_COLOR}; border-right:none; '
        f'border-bottom:1px solid {BORDER_SUBTLE}; border-left:none; border-radius:0 0 6px 6px; text-align:left;">'
        f"{extra_html}"
        f'<p style="margin:0; font-size:13.5px; line-height:1.7; font-weight:700; '
        f'color:{PRIMARY_COLOR}; text-align:left;">{cta_line}</p>'
        "</section>"
    )


def _split_qa_paragraph(p: Tag, soup: BeautifulSoup) -> list[Tag] | None:
    """Split '**Q1：...**\\n**答：...** ...' into styled question & answer paragraphs."""
    meaningful = [
        node
        for node in p.contents
        if not (isinstance(node, NavigableString) and not str(node).strip())
    ]
    if not meaningful:
        return None
    first = meaningful[0]
    if not (isinstance(first, Tag) and first.name == "strong"):
        return None
    m = QA_HEAD_RE.match(first.get_text(" ", strip=True))
    if not m:
        return None

    q_label, q_title = m.group(1), m.group(2)

    # Collect nodes after the first <strong> (skipping leading <br/> or whitespace)
    idx_first = p.contents.index(first)
    rest_nodes = p.contents[idx_first + 1 :]
    while rest_nodes:
        head = rest_nodes[0]
        if isinstance(head, Tag) and head.name == "br":
            rest_nodes = rest_nodes[1:]
        elif isinstance(head, NavigableString) and not str(head).strip():
            rest_nodes = rest_nodes[1:]
        else:
            break

    q_p = soup.new_tag("p")
    q_p["data-qa-question"] = q_label
    q_p["style"] = (
        f"margin:22px 0 8px 0; font-size:15.5px; line-height:1.55; "
        f"font-weight:700; color:{HEADING_COLOR}; text-align:left;"
    )
    badge = soup.new_tag("span")
    badge["style"] = (
        f"display:inline-block; background:{PRIMARY_TINT}; color:{PRIMARY_COLOR}; "
        f"font-size:12px; font-weight:700; padding:1px 7px; border-radius:4px; "
        f"margin-right:7px; vertical-align:baseline;"
    )
    badge.string = q_label
    q_p.append(badge)
    q_p.append(NavigableString(q_title))

    a_p = soup.new_tag("p")
    a_p["data-qa-answer"] = q_label
    a_p["style"] = (
        f"margin:0 0 15px 0; font-size:15px; line-height:1.8; "
        f"letter-spacing:0.04em; color:{BODY_COLOR}; text-align:left;"
    )
    for node in rest_nodes:
        a_p.append(node)

    return [q_p, a_p]


def style_soup_inline(
    soup: BeautifulSoup,
    entity: dict[str, Any],
) -> tuple[int, bool]:
    """Mutate parsed HTML inside soup to enforce WeChat-compatible inline CSS."""
    cta_text = entity["default_cta"]
    cta_rendered = False

    # 1. Academic three-line tables wrapped in horizontal-scroll touch containers
    for tbl in list(soup.find_all("table")):
        assert isinstance(tbl, Tag)
        hint = soup.new_tag("p")
        hint["style"] = (
            f"margin:0 0 6px 0; font-size:11.5px; color:{MUTED_COLOR}; text-align:left;"
        )
        hint.string = "注：手机端可左右滑动查看完整参数表 →"

        wrapper = soup.new_tag("section")
        wrapper["style"] = (
            "width:100%; overflow-x:auto; -webkit-overflow-scrolling:touch; "
            "margin:0 0 20px 0; border:none; background:#FFFFFF;"
        )
        tbl["style"] = (
            f"width:100%; min-width:560px; border-collapse:collapse; "
            f"font-size:13px; line-height:1.6; color:{BODY_COLOR}; margin:0; "
            f"border-top:1.5px solid {PRIMARY_COLOR}; border-bottom:1.5px solid {PRIMARY_COLOR}; "
            f"border-left:none; border-right:none;"
        )
        tbl.insert_before(hint)
        tbl.wrap(wrapper)

        for th in tbl.find_all("th"):
            th["style"] = (
                f"background:{BG_HEADER}; color:{HEADING_COLOR}; font-weight:700; text-align:left; "
                f"padding:9px 10px; border-top:none; border-left:none; border-right:none; "
                f"border-bottom:1px solid {PRIMARY_COLOR}; white-space:nowrap;"
            )

        data_rows = [tr for tr in tbl.find_all("tr") if tr.find_all("td")]
        total_data_rows = len(data_rows)
        for r_idx, tr in enumerate(data_rows):
            tds = tr.find_all("td")
            row_bottom = "none" if r_idx == total_data_rows - 1 else f"1px solid {BORDER_SUBTLE}"
            for ci, td in enumerate(tds):
                if ci == 0:
                    td["style"] = (
                        f"padding:8px 10px; border-top:none; border-left:none; border-right:none; "
                        f"border-bottom:{row_bottom}; vertical-align:top; background:#FFFFFF; "
                        f"font-weight:600; color:{HEADING_COLOR}; min-width:96px; "
                        f"word-break:break-word; text-align:left;"
                    )
                else:
                    td["style"] = (
                        f"padding:8px 10px; border-top:none; border-left:none; border-right:none; "
                        f"border-bottom:{row_bottom}; vertical-align:top; background:#FFFFFF; "
                        f"min-width:130px; word-break:break-word; text-align:left;"
                    )

    # 2. Headings hierarchy
    for h1 in soup.find_all("h1"):
        h1["style"] = (
            f"margin:0 0 18px 0; font-size:21px; line-height:1.42; "
            f"font-weight:700; color:{HEADING_COLOR}; text-align:left; border:none;"
        )

    for h2 in soup.find_all("h2"):
        h2["style"] = (
            f"margin:32px 0 14px 0; padding:0 0 0 10px; font-size:17.5px; line-height:1.45; "
            f"font-weight:700; color:{HEADING_COLOR}; border-left:3px solid {PRIMARY_COLOR}; "
            f"background:transparent; text-align:left;"
        )

    for h3 in soup.find_all("h3"):
        h3["style"] = (
            f"margin:20px 0 8px 0; font-size:16px; line-height:1.5; "
            f"font-weight:700; color:{PRIMARY_COLOR}; text-align:left;"
        )

    # 3. Summary blockquote
    for bq in soup.find_all("blockquote"):
        bq["style"] = (
            f"margin:14px 0 20px 0; padding:14px 16px; background:{BG_SOFT}; "
            f"border-left:3px solid {PRIMARY_COLOR}; border-radius:0 6px 6px 0; "
            f"font-size:14px; line-height:1.7; letter-spacing:0.03em; "
            f"color:{BODY_COLOR}; text-align:left;"
        )
        bq_ps = bq.find_all("p", recursive=False)
        bq_has_ul = bool(bq.find("ul", recursive=False))
        for pi, p in enumerate(bq_ps):
            p_margin = "0 0 8px 0" if (pi == 0 and bq_has_ul) else "0"
            p["style"] = (
                f"margin:{p_margin}; font-size:14px; line-height:1.7; "
                f"letter-spacing:0.03em; color:{BODY_COLOR}; text-align:left;"
            )
        for bq_ul in bq.find_all("ul", recursive=False):
            bq_ul["style"] = (
                f"margin:0; padding-left:18px; color:{BODY_COLOR}; text-align:left;"
            )
            bq_lis = bq_ul.find_all("li", recursive=False)
            for li_idx, bq_li in enumerate(bq_lis):
                li_margin = "0" if li_idx == len(bq_lis) - 1 else "0 0 6px 0"
                bq_li["style"] = (
                    f"margin:{li_margin}; font-size:14px; line-height:1.7; "
                    f"letter-spacing:0.03em; color:{BODY_COLOR}; text-align:left;"
                )
        # Subtle warm accent on the very first lead label inside summary box
        first_strong = bq.find("strong")
        if first_strong:
            first_strong["style"] = f"color:{ACCENT_COLOR}; font-weight:700;"

    # 4. Lists & dividers
    for ul in soup.find_all("ul"):
        if ul.find_parent("blockquote"):
            continue
        ul["style"] = f"margin:6px 0 14px 0; padding-left:20px; color:{BODY_COLOR}; text-align:left;"

    for ol in soup.find_all("ol"):
        if ol.find_parent("blockquote"):
            continue
        ol["style"] = f"margin:0 0 16px 0; padding-left:20px; color:{BODY_COLOR}; text-align:left;"

    for li in soup.find_all("li"):
        if li.find_parent("blockquote"):
            continue
        li["style"] = (
            f"margin:0 0 10px 0; font-size:15.5px; line-height:1.8; "
            f"letter-spacing:0.04em; color:{BODY_COLOR}; text-align:left;"
        )
        for p in li.find_all("p"):
            p["style"] = (
                f"margin:0 0 6px 0; font-size:15.5px; line-height:1.8; "
                f"letter-spacing:0.04em; color:{BODY_COLOR}; text-align:left;"
            )

    for hr in soup.find_all("hr"):
        hr["style"] = f"border:none; border-top:1px solid {BORDER_SUBTLE}; margin:24px 0;"

    # 5. Paragraphs, Q&A splitting, and standardized CTA
    for p in list(soup.find_all("p")):
        if p.find_parent("blockquote") or p.find_parent("section") or p.find_parent("li"):
            continue
        txt = p.get_text(" ", strip=True)
        if cta_text in txt:
            p_html = "".join(str(c) for c in p.contents)
            if txt.strip() == cta_text.strip():
                box_soup = BeautifulSoup(build_cta_box(entity), "html.parser")
            else:
                cleaned = p_html.replace(cta_text, "").strip()
                box_soup = BeautifulSoup(
                    build_cta_box(entity, cleaned if cleaned else None),
                    "html.parser",
                )
            p.replace_with(box_soup)
            cta_rendered = True
            continue

        qa_pair = _split_qa_paragraph(p, soup)
        if qa_pair:
            p.replace_with(*qa_pair)
            continue

        if not p.get("style"):
            p["style"] = (
                f"margin:0 0 15px 0; font-size:15.5px; line-height:1.8; "
                f"letter-spacing:0.04em; color:{BODY_COLOR}; text-align:left;"
            )

    # 6. Inline emphasis and code (no heavy blue boxes)
    for strong in soup.find_all("strong"):
        if not strong.get("style"):
            strong["style"] = f"color:{HEADING_COLOR}; font-weight:700;"

    for code in soup.find_all("code"):
        code["style"] = (
            "font-family:Consolas, Monaco, monospace; font-size:13.5px; "
            "background:#F4F6F8; color:#1E293B; padding:1px 4px; border-radius:3px;"
        )

    # 7. Highlight any [待人工核对...] tokens
    placeholder_count = 0
    for text_node in list(soup.find_all(string=True)):
        if text_node.parent and text_node.parent.name in ("script", "style"):
            continue
        raw_str = str(text_node)
        if "[待人工核对" in raw_str:
            parts = PLACEHOLDER_RE.split(raw_str)
            frag = BeautifulSoup("", "html.parser")
            for part in parts:
                if not part:
                    continue
                if PLACEHOLDER_RE.fullmatch(part):
                    placeholder_count += 1
                    span = frag.new_tag("span")
                    span["style"] = (
                        "display:inline-block; background:#FFF3CD; color:#856404; "
                        "border:1px solid #F0AD4E; border-radius:4px; "
                        "padding:1px 6px; font-size:12.5px; font-weight:700;"
                    )
                    span.string = part
                    frag.append(span)
                else:
                    frag.append(part)
            text_node.replace_with(frag)

    if not cta_rendered:
        cta_soup = BeautifulSoup(build_cta_box(entity), "html.parser")
        soup.append(cta_soup)
        cta_rendered = True

    return placeholder_count, cta_rendered


def render_wechat_html(
    md_path: Path,
    out_path: Path,
    glossary_path: Path,
    images_path: Path | None = None,
) -> tuple[int, dict[str, str]]:
    raw_md = md_path.read_text(encoding="utf-8")
    body_md, fm_meta = strip_frontmatter(raw_md)
    glossary = json.loads(glossary_path.read_text(encoding="utf-8"))
    entity = glossary["entity_standards"]

    slots: dict[str, Any] = {}
    if images_path and images_path.is_file():
        slots = json.loads(images_path.read_text(encoding="utf-8")).get("slots", {})

    def _slot_repl(match: re.Match[str]) -> str:
        slot_id = match.group(1).strip()
        caption = (match.group(2) or "").strip()
        return "\n\n" + build_image_slot_card(slot_id, caption, slots) + "\n\n"

    preprocessed_md = IMAGE_SLOT_RE.sub(_slot_repl, body_md)

    md_parser = mistune.create_markdown(escape=False, plugins=["table"])
    raw_html = md_parser(preprocessed_md)

    soup = BeautifulSoup(raw_html, "html.parser")
    placeholder_count, _ = style_soup_inline(soup, entity)

    article_inner = str(soup)
    page_title = html.escape(fm_meta.get("title", md_path.stem))
    status_label = html.escape(fm_meta.get("status", "preview"))

    if placeholder_count > 0:
        warn_banner = (
            f'<span style="background:#FFF3CD; color:#856404; border:1px solid #F0AD4E; '
            f'padding:4px 10px; border-radius:4px; font-size:12px; font-weight:700;">'
            f'⚠ 尚有 {placeholder_count} 处 [待人工核对] 占位，请核对后再发</span>'
        )
    else:
        warn_banner = (
            '<span style="background:#D4EDDA; color:#155724; border:1px solid #C3E6CB; '
            'padding:4px 10px; border-radius:4px; font-size:12px; font-weight:700;">'
            '✓ 已无待核对占位符，可复制到公众号后台</span>'
        )

    full_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{page_title} - 微信公众号排版预览</title>
</head>
<body style="margin:0; padding:0; background:#F1F5F9; font-family:{FONT_STACK};">
  <div id="preview-toolbar" style="position:sticky; top:0; z-index:99; background:{PRIMARY_COLOR}; color:#FFFFFF; padding:10px 16px; display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; box-shadow:0 2px 8px rgba(0,0,0,0.10);">
    <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
      <strong style="font-size:14px;">瑞顶 GEO 公众号排版预览</strong>
      <span style="font-size:12px; opacity:0.88;">状态：{status_label}</span>
      {warn_banner}
    </div>
    <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
      <button type="button" onclick="setWidth('375px')" style="cursor:pointer; border:1px solid rgba(255,255,255,0.45); background:rgba(255,255,255,0.12); color:#FFF; padding:5px 10px; border-radius:4px; font-size:12px;">手机端 375px</button>
      <button type="button" onclick="setWidth('677px')" style="cursor:pointer; border:1px solid rgba(255,255,255,0.45); background:rgba(255,255,255,0.12); color:#FFF; padding:5px 10px; border-radius:4px; font-size:12px;">公众号桌面 677px</button>
      <button type="button" onclick="copyArticle()" style="cursor:pointer; border:none; background:#10B981; color:#FFF; padding:6px 12px; border-radius:4px; font-size:12px; font-weight:700;">一键复制公众号正文</button>
      <span id="copy-status" style="font-size:12px; color:#D1FAE5;"></span>
    </div>
  </div>

  <div id="preview-stage" style="max-width:375px; margin:20px auto 40px auto; background:#FFFFFF; border-radius:10px; box-shadow:0 4px 18px rgba(17,24,39,0.08); overflow:hidden; transition:max-width 0.2s ease;">
    <section id="wechat-article" style="padding:22px 18px 26px 18px; font-family:{FONT_STACK}; font-size:15.5px; line-height:1.8; letter-spacing:0.04em; color:{BODY_COLOR}; background:#FFFFFF; box-sizing:border-box; text-align:left;">
      {article_inner}
    </section>
  </div>

  <script>
    function setWidth(w) {{
      document.getElementById('preview-stage').style.maxWidth = w;
    }}
    function copyArticle() {{
      var node = document.getElementById('wechat-article');
      var range = document.createRange();
      range.selectNodeContents(node);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      var ok = false;
      try {{
        ok = document.execCommand('copy');
      }} catch (e) {{
        ok = false;
      }}
      sel.removeAllRanges();
      document.getElementById('copy-status').textContent = ok ? '已复制富文本，请直接粘贴进公众号后台' : '请按 Ctrl+A / 手动框选正文复制';
    }}
  </script>
</body>
</html>
"""
    out_path.write_text(full_html, encoding="utf-8")
    return placeholder_count, fm_meta


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render 01_geo_master.md to WeChat inline-CSS HTML."
    )
    parser.add_argument("--input", required=True, help="Path to 01_geo_master.md")
    parser.add_argument("--output", required=True, help="Path to 03_wechat_ready.html")
    parser.add_argument(
        "--glossary",
        default=str((Path(__file__).resolve().parent.parent / "assets" / "glossary.json")),
        help="Path to glossary.json",
    )
    parser.add_argument("--images", help="Optional path to matched_images.json")
    args = parser.parse_args()

    placeholder_count, _ = render_wechat_html(
        Path(args.input),
        Path(args.output),
        Path(args.glossary),
        Path(args.images) if args.images else None,
    )
    print(f"[OK] Rendered {args.output}")
    if placeholder_count > 0:
        print(
            f"[WARN] {placeholder_count} [待人工核对...] placeholders present; preview mode only."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
