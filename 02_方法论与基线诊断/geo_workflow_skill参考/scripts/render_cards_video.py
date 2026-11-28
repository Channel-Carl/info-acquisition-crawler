#!/usr/bin/env python3
"""
render_cards_video.py — 瑞顶短视频流水线 Step 2B & 2C（全数据驱动版）
1. 从 01_storyboard.json ACT2.stages 动态渲染 1080x1920 竖屏 HTML 动效参数对比卡，并用 Playwright 录制成 clips/cards_clip.mp4
2. 读取 matched_images.json 与 ACT3.slides，使用 PIL + ffmpeg 合成零形变真机推拉镜头 clips/product_clip.mp4
3. 读取 glossary.json 与 ACT4，生成瑞顶定版片尾留资卡 clips/outro_clip.mp4
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_LOGO = Path(r"d:\RD业务\视频\logo_reading_bold.png")
DEFAULT_GLOSSARY = Path(__file__).resolve().parent.parent / "assets" / "glossary.json"
W, H = 1080, 1920
FPS = 30
VALID_THEMES = {"amber", "cyan", "emerald"}


def find_font(bold: bool = False) -> str:
    candidates = (
        [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"]
        if bold
        else [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc"]
    )
    for c in candidates:
        if Path(c).exists():
            return c
    raise FileNotFoundError("未找到系统中文字体 (msyh.ttc / msyhbd.ttc)")


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(find_font(bold=bold), size=size)


def draw_rounded_rect(draw: ImageDraw.ImageDraw, xy, radius: int, fill, outline=None, width: int = 1) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def build_cards_html(stages: list[dict[str, Any]], total_ms: int) -> str:
    """根据 01_storyboard.json ACT2.stages 动态生成 1080x1920 竖屏多阶段动效对比卡 HTML。"""
    if not stages:
        raise ValueError("01_storyboard.json 中 ACT2 缺少 stages 数组，无法渲染动效对比卡")

    raw_ratios = [float(s.get("ratio", 1.0 / len(stages))) for s in stages]
    ratio_sum = sum(raw_ratios) or 1.0
    norm_ratios = [r / ratio_sum for r in raw_ratios]

    stages_html_parts: list[str] = []
    js_lines: list[str] = []
    elapsed_ms = 0

    for s_idx, stage in enumerate(stages):
        vis_cls = "visible" if s_idx == 0 else "hidden"
        stage_id = f"stage{s_idx + 1}"
        pill = html.escape(str(stage.get("pill", "")))
        title_lines = stage.get("title_lines") or [stage.get("title", "核心对比")]
        title_html = "<br>".join(html.escape(str(line)) for line in title_lines)
        subtitle = str(stage.get("subtitle", "")).strip()
        sub_html = f'<div class="sub">{html.escape(subtitle)}</div>' if subtitle else ""

        cards = stage.get("cards") or []
        if not cards:
            raise ValueError(f"01_storyboard.json ACT2.stages[{s_idx}] 缺少 cards 数据")

        cards_html_parts: list[str] = []
        card_ids: list[str] = []
        for c_idx, card in enumerate(cards):
            cid = f"s{s_idx + 1}_c{c_idx + 1}"
            card_ids.append(cid)
            theme = str(card.get("theme", "cyan")).lower()
            if theme not in VALID_THEMES:
                theme = "cyan"

            c_title = html.escape(str(card.get("title", "")))
            c_tag = html.escape(str(card.get("tag", "")))
            c_body = str(card.get("body", "")).strip()
            body_html = f'<div class="card-body">{html.escape(c_body)}</div>' if c_body else ""

            metrics = card.get("metrics") or []
            metrics_html = ""
            if metrics:
                m_items: list[str] = []
                for m in metrics:
                    m_label = html.escape(str(m.get("label", "")))
                    m_val = html.escape(str(m.get("value", "")))
                    hl_cls = f" highlight-{theme}" if m.get("highlight") else ""
                    m_items.append(
                        f'<div class="metric">'
                        f'<div class="metric-label">{m_label}</div>'
                        f'<div class="metric-val{hl_cls}">{m_val}</div>'
                        f"</div>"
                    )
                metrics_html = f'<div class="metric-row">{"".join(m_items)}</div>'

            cards_html_parts.append(
                f'<div id="{cid}" class="card card-{theme}">'
                f'  <div class="card-header">'
                f'    <div class="card-title">{c_title}</div>'
                f'    <div class="tag tag-{theme}">{c_tag}</div>'
                f"  </div>"
                f"  {body_html}"
                f"  {metrics_html}"
                f"</div>"
            )

        pill_html = f'<div class="pill">{pill}</div>' if pill else ""
        stages_html_parts.append(
            f'<div id="{stage_id}" class="stage {vis_cls}">'
            f"  {pill_html}"
            f"  <h1>{title_html}</h1>"
            f"  {sub_html}"
            f'  {"".join(cards_html_parts)}'
            f"</div>"
        )

        # 安排各阶段入场与切幕时序
        if s_idx == 0:
            step = 1150 if len(card_ids) <= 2 else 700
            for i, cid in enumerate(card_ids):
                js_lines.append(
                    f"setTimeout(() => document.getElementById('{cid}').classList.add('show'), {250 + i * step});"
                )
        else:
            prev_id = f"stage{s_idx}"
            show_calls = "\n    ".join(
                f"setTimeout(() => document.getElementById('{cid}').classList.add('show'), {250 + i * 700});"
                for i, cid in enumerate(card_ids)
            )
            js_lines.append(
                f"setTimeout(() => {{\n"
                f"  document.getElementById('{prev_id}').classList.remove('visible');\n"
                f"  document.getElementById('{prev_id}').classList.add('hidden');\n"
                f"  document.getElementById('{stage_id}').classList.remove('hidden');\n"
                f"  document.getElementById('{stage_id}').classList.add('visible');\n"
                f"  {show_calls}\n"
                f"}}, {elapsed_ms});"
            )

        elapsed_ms += int(round(total_ms * norm_ratios[s_idx]))

    stages_html = "\n".join(stages_html_parts)
    js_block = "\n  ".join(js_lines)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1080px;
    height: 1920px;
    overflow: hidden;
    background: radial-gradient(circle at 20% 15%, #16335b 0%, #0b192c 55%, #07101e 100%);
    font-family: "Microsoft YaHei", "PingFang SC", sans-serif;
    color: #f8fafc;
    position: relative;
  }}
  .grid-bg {{
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(56, 189, 248, 0.06) 1px, transparent 1px),
      linear-gradient(90deg, rgba(56, 189, 248, 0.06) 1px, transparent 1px);
    background-size: 60px 60px;
  }}
  .stage {{
    position: absolute;
    inset: 0;
    padding: 190px 64px 380px 64px;
    display: flex;
    flex-direction: column;
    justify-content: flex-start;
    gap: 32px;
    transition: opacity 0.55s ease, transform 0.55s ease;
  }}
  .hidden {{
    opacity: 0;
    transform: translateY(36px);
    pointer-events: none;
  }}
  .visible {{
    opacity: 1;
    transform: translateY(0);
  }}
  .pill {{
    display: inline-block;
    align-self: flex-start;
    padding: 12px 28px;
    border-radius: 999px;
    background: rgba(56, 189, 248, 0.16);
    border: 2px solid rgba(56, 189, 248, 0.45);
    color: #7dd3fc;
    font-size: 30px;
    font-weight: 700;
    letter-spacing: 1px;
  }}
  h1 {{
    font-size: 62px;
    line-height: 1.22;
    font-weight: 800;
    color: #ffffff;
  }}
  .sub {{
    font-size: 34px;
    color: #94a3b8;
    margin-top: -12px;
  }}
  .card {{
    background: rgba(15, 31, 56, 0.88);
    border: 2px solid rgba(148, 163, 184, 0.22);
    border-radius: 28px;
    padding: 36px 40px;
    box-shadow: 0 20px 50px rgba(0, 0, 0, 0.35);
    opacity: 0;
    transform: translateY(28px);
    transition: opacity 0.5s ease, transform 0.5s ease;
  }}
  .card.show {{
    opacity: 1;
    transform: translateY(0);
  }}
  .card-amber {{ border-color: rgba(251, 191, 36, 0.55); background: rgba(38, 28, 14, 0.78); }}
  .card-cyan  {{ border-color: rgba(34, 211, 238, 0.65); background: rgba(12, 42, 58, 0.85); }}
  .card-emerald {{ border-color: rgba(52, 211, 153, 0.65); background: rgba(12, 45, 38, 0.85); }}
  .card-header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    margin-bottom: 18px;
  }}
  .card-title {{
    font-size: 40px;
    font-weight: 800;
    color: #ffffff;
  }}
  .tag {{
    font-size: 26px;
    font-weight: 700;
    padding: 8px 20px;
    border-radius: 12px;
    white-space: nowrap;
  }}
  .tag-amber {{ background: rgba(251, 191, 36, 0.2); color: #fcd34d; }}
  .tag-cyan  {{ background: rgba(34, 211, 238, 0.2); color: #67e8f9; }}
  .tag-emerald {{ background: rgba(52, 211, 153, 0.2); color: #6ee7b7; }}
  .card-body {{
    font-size: 33px;
    line-height: 1.55;
    color: #e2e8f0;
  }}
  .metric-row {{
    display: flex;
    gap: 18px;
    margin-top: 18px;
  }}
  .metric {{
    flex: 1;
    background: rgba(2, 6, 23, 0.45);
    border-radius: 16px;
    padding: 16px 20px;
  }}
  .metric-label {{
    font-size: 24px;
    color: #94a3b8;
    margin-bottom: 6px;
  }}
  .metric-val {{
    font-size: 34px;
    font-weight: 800;
    color: #ffffff;
  }}
  .highlight-amber {{ color: #fcd34d; }}
  .highlight-cyan  {{ color: #67e8f9; }}
  .highlight-emerald {{ color: #6ee7b7; }}
</style>
</head>
<body>
  <div class="grid-bg"></div>
  {stages_html}
<script>
  {js_block}
</script>
</body>
</html>
"""


def render_cards_clip(stages: list[dict[str, Any]], duration_sec: float, out_mp4: Path) -> None:
    """使用 Playwright 录制 1080x1920 HTML 动效信息卡并转码为标准 30fps MP4。"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_cards_"))
    try:
        total_ms = int(round(duration_sec * 1000))
        html_path = tmp_dir / "cards.html"
        html_path.write_text(build_cards_html(stages, total_ms), encoding="utf-8")

        video_tmp = tmp_dir / "pw_video"
        video_tmp.mkdir(parents=True, exist_ok=True)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": W, "height": H},
                record_video_dir=str(video_tmp),
                record_video_size={"width": W, "height": H},
            )
            page = context.new_page()
            page.goto(html_path.as_uri(), wait_until="load")
            page.wait_for_timeout(total_ms + 600)
            webm_path = Path(page.video.path())
            context.close()
            browser.close()

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(webm_path),
                "-t",
                f"{duration_sec:.3f}",
                "-vf",
                f"scale={W}:{H}:flags=lanczos,fps={FPS}",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                str(out_mp4),
            ],
            capture_output=True,
            check=True,
        )
        print(f"[OK] 生成动效参数卡: {out_mp4} ({duration_sec:.2f}s, {len(stages)} stages)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def compose_product_frame(img_path: Path, slide: dict[str, Any], out_png: Path) -> None:
    """用 PIL 生成 1080x1920 零形变真机展示画布（避坑框稳居 y < 1460）。"""
    canvas = Image.new("RGB", (W, H), (10, 22, 40))
    draw = ImageDraw.Draw(canvas)

    font_badge = load_font(30, bold=True)
    font_model = load_font(56, bold=True)
    font_key = load_font(34, bold=False)
    font_pitfall = load_font(34, bold=True)

    badge_text = f"选型避坑 · {slide['badge']}"
    draw_rounded_rect(draw, [64, 210, 560, 276], radius=33, fill=(14, 116, 144))
    draw.text((92, 224), badge_text, font=font_badge, fill=(224, 242, 254))

    draw.text((64, 305), slide["model"], font=font_model, fill=(255, 255, 255))

    box_x1, box_y1, box_x2, box_y2 = 64, 415, 1016, 1085
    draw_rounded_rect(draw, [box_x1, box_y1, box_x2, box_y2], radius=32, fill=(255, 255, 255))

    prod = Image.open(img_path).convert("RGBA")
    max_w = (box_x2 - box_x1) - 80
    max_h = (box_y2 - box_y1) - 80
    scale = min(max_w / prod.width, max_h / prod.height)
    new_w = max(1, int(round(prod.width * scale)))
    new_h = max(1, int(round(prod.height * scale)))
    prod_resized = prod.resize((new_w, new_h), Image.Resampling.LANCZOS)

    paste_x = box_x1 + ((box_x2 - box_x1) - new_w) // 2
    paste_y = box_y1 + ((box_y2 - box_y1) - new_h) // 2
    canvas.paste(prod_resized, (paste_x, paste_y), prod_resized)

    draw_rounded_rect(
        draw,
        [64, 1135, 1016, 1275],
        radius=24,
        fill=(19, 39, 68),
        outline=(56, 189, 248),
        width=2,
    )
    draw.text((96, 1162), "核心边界：", font=font_badge, fill=(125, 211, 252))
    draw.text((96, 1208), slide["key_line"], font=font_key, fill=(241, 245, 249))

    draw_rounded_rect(
        draw,
        [64, 1300, 1016, 1440],
        radius=24,
        fill=(55, 35, 16),
        outline=(251, 191, 36),
        width=2,
    )
    draw.text((96, 1327), "实操避坑：", font=font_badge, fill=(252, 211, 77))
    draw.text((96, 1373), slide["pitfall"], font=font_pitfall, fill=(254, 243, 199))

    canvas.save(out_png)


def render_product_clip(
    slides: list[dict[str, Any]], matched_images: dict[str, Any], duration_sec: float, out_mp4: Path
) -> None:
    """将真机图合成为零形变平滑推拉镜头 clips/product_clip.mp4。"""
    if not slides:
        raise ValueError("01_storyboard.json 中 ACT3 缺少 slides 数组")
    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_prod_"))
    try:
        slots = matched_images.get("slots", {})
        per_dur = duration_sec / len(slides)
        seg_files: list[Path] = []

        for idx, slide in enumerate(slides):
            slot_id = slide["slot_id"]
            if slot_id not in slots:
                raise KeyError(f"matched_images.json 缺少槽位: {slot_id}")
            img_path = Path(slots[slot_id]["abs_path"])
            frame_png = tmp_dir / f"slide_{idx:02d}.png"
            compose_product_frame(img_path, slide, frame_png)

            seg_mp4 = tmp_dir / f"slide_{idx:02d}.mp4"
            frames = max(30, int(round(per_dur * FPS)))
            vf = (
                f"scale=1440:2560:flags=lanczos,"
                f"zoompan=z='1+0.05*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s={W}x{H}:fps={FPS}"
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(frame_png),
                    "-vf",
                    vf,
                    "-t",
                    f"{per_dur:.3f}",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    str(seg_mp4),
                ],
                capture_output=True,
                check=True,
            )
            seg_files.append(seg_mp4)

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in seg_files),
            encoding="utf-8",
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-t",
                f"{duration_sec:.3f}",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                str(out_mp4),
            ],
            capture_output=True,
            check=True,
        )
        print(f"[OK] 生成真机推拉片段: {out_mp4} ({duration_sec:.2f}s, {len(slides)} slides)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def render_outro_clip(
    logo_path: Path, duration_sec: float, out_mp4: Path, entity: dict[str, Any], act4_cfg: dict[str, Any]
) -> None:
    """读取 glossary.json 与 ACT4 配置，生成瑞顶定版片尾留资卡 clips/outro_clip.mp4。"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_outro_"))
    try:
        canvas = Image.new("RGB", (W, H), (8, 19, 36))
        draw = ImageDraw.Draw(canvas)

        draw_rounded_rect(draw, [140, 360, 940, 660], radius=36, fill=(248, 250, 252))
        logo = Image.open(logo_path).convert("RGBA")
        scale = min(680 / logo.width, 220 / logo.height)
        lw, lh = int(round(logo.width * scale)), int(round(logo.height * scale))
        logo_resized = logo.resize((lw, lh), Image.Resampling.LANCZOS)
        canvas.paste(logo_resized, (140 + (800 - lw) // 2, 360 + (300 - lh) // 2), logo_resized)

        f_title = load_font(48, bold=True)
        f_sub = load_font(34, bold=False)
        f_cta = load_font(38, bold=True)
        f_info = load_font(32, bold=False)

        company = entity["company_name"]
        website = entity["website"]
        phone = entity["phone"]
        subtitle = act4_cfg.get("outro_subtitle", "国内授权代理商技术支持 · 选型 / 集成 / 校准")
        cta_title = act4_cfg.get("cta_title", "私信回复“选型”或点击左下角长文")
        cta_sub = act4_cfg.get("cta_sub", "领《中文选型速查表 + 原厂手册合集》")

        draw.text((540, 760), company, font=f_title, fill=(255, 255, 255), anchor="mm")
        draw.text((540, 825), subtitle, font=f_sub, fill=(148, 163, 184), anchor="mm")

        draw_rounded_rect(
            draw,
            [96, 920, 984, 1140],
            radius=28,
            fill=(14, 116, 144),
            outline=(103, 232, 249),
            width=3,
        )
        draw.text((540, 995), cta_title, font=f_cta, fill=(255, 255, 255), anchor="mm")
        draw.text((540, 1065), cta_sub, font=f_sub, fill=(224, 242, 254), anchor="mm")

        draw.text((540, 1245), f"官网：{website}", font=f_info, fill=(203, 213, 225), anchor="mm")
        draw.text((540, 1305), f"电话：{phone}", font=f_info, fill=(203, 213, 225), anchor="mm")

        outro_png = tmp_dir / "outro.png"
        canvas.save(outro_png)

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(outro_png),
                "-t",
                f"{duration_sec:.3f}",
                "-vf",
                f"fps={FPS},fade=t=in:st=0:d=0.35",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                str(out_mp4),
            ],
            capture_output=True,
            check=True,
        )
        print(f"[OK] 生成瑞顶定版片尾: {out_mp4} ({duration_sec:.2f}s)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="数据驱动渲染动效参数卡、真机推拉片段与瑞顶定版片尾")
    parser.add_argument("--sample-dir", required=True, help="样本根目录（包含 video/ 与 matched_images.json）")
    parser.add_argument("--glossary", default=str(DEFAULT_GLOSSARY), help="glossary.json 路径")
    parser.add_argument("--logo", default=str(DEFAULT_LOGO), help="透明 logo 路径")
    args = parser.parse_args()

    sample_dir = Path(args.sample_dir)
    video_dir = sample_dir / "video"
    clips_dir = video_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    sb = json.loads((video_dir / "01_storyboard.json").read_text(encoding="utf-8"))
    matched = json.loads((sample_dir / "matched_images.json").read_text(encoding="utf-8"))
    entity = json.loads(Path(args.glossary).read_text(encoding="utf-8"))["entity_standards"]

    acts_by_id = {a["act_id"]: a for a in sb["acts"]}
    act2 = acts_by_id["ACT2"]
    render_cards_clip(act2.get("stages", []), float(act2["duration_sec"]), clips_dir / "cards_clip.mp4")

    act3 = acts_by_id["ACT3"]
    render_product_clip(act3.get("slides", []), matched, float(act3["duration_sec"]), clips_dir / "product_clip.mp4")

    act4 = acts_by_id["ACT4"]
    render_outro_clip(Path(args.logo), float(act4["duration_sec"]), clips_dir / "outro_clip.mp4", entity, act4)


if __name__ == "__main__":
    main()
