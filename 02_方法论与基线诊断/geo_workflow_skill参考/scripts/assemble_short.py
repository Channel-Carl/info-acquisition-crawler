#!/usr/bin/env python3
"""
assemble_short.py — 瑞顶短视频流水线 Step 3（全数据驱动版）
1. 统一 1080x1920 30fps yuv420p crf18 拼接四幕（ACT1 若缺 clips/veo_hook.mp4 自动生成占位钩子）
2. ffprobe 算绝对像素叠 logo_reading_bold.png（flags=lanczos），角落自然避让/遮挡 Veo 水印
3. 烧录 Microsoft YaHei 竖屏大字字幕，混入配音，输出 final_vertical.mp4
4. 读取 01_storyboard.json 顶层 cover 生成 cover_3x4.png 与 cover_9x16.png 双比例安全区封面
5. 若存在 clips/notebooklm_raw.mp4，按原始横/竖屏比例单次编码并追加瑞顶片尾输出 notebooklm_shorts_ready.mp4
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_LOGO = Path(r"d:\RD业务\视频\logo_reading_bold.png")
DEFAULT_GLOSSARY = Path(__file__).resolve().parent.parent / "assets" / "glossary.json"
W, H = 1080, 1920
FPS = 30
THEME_ACCENTS = {
    "amber": (252, 211, 77),
    "cyan": (103, 232, 249),
    "emerald": (110, 231, 183),
}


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


def probe_video_info(video_path: Path) -> tuple[int, int, float]:
    """使用 ffprobe 获取主视频真实宽、高与时长（秒）。"""
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height:format=duration",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(r.stdout)
    stream = info["streams"][0]
    dur = float(info.get("format", {}).get("duration", 0.0))
    return int(stream["width"]), int(stream["height"]), dur


def probe_width(video_path: Path) -> int:
    """复用 VIDEO_PIPELINE.md 规范：ffprobe 获取主视频真实宽度。"""
    w, _, _ = probe_video_info(video_path)
    return w


def has_audio_stream(video_path: Path) -> bool:
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    return bool(r.stdout.strip())


def make_placeholder_hook(duration_sec: float, title_text: str, tag_text: str, out_mp4: Path) -> None:
    """当 clips/veo_hook.mp4 不存在时，生成临时占位钩子视频用于脚本联调验证。"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_hook_"))
    try:
        canvas = Image.new("RGB", (W, H), (28, 22, 16))
        draw = ImageDraw.Draw(canvas)

        for y in range(0, H, 8):
            shade = int(24 + 14 * (y / H))
            draw.line([(0, y), (W, y)], fill=(shade + 12, shade + 4, shade - 6), width=8)

        f_tag = load_font(30, bold=True)
        f_title = load_font(76, bold=True)
        f_note = load_font(28, bold=False)

        draw.rounded_rectangle([140, 320, 940, 390], radius=35, fill=(180, 83, 9))
        draw.text((540, 355), tag_text, font=f_tag, fill=(254, 243, 199), anchor="mm")

        y_cursor = 640
        for line in title_text.splitlines():
            draw.text((540, y_cursor), line, font=f_title, fill=(255, 255, 255), anchor="mm")
            y_cursor += 108

        draw.text((540, 980), "（阶段 A 占位验证模式）", font=f_note, fill=(214, 211, 209), anchor="mm")

        png_path = tmp_dir / "hook_placeholder.png"
        canvas.save(png_path)

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(png_path),
                "-t",
                f"{duration_sec:.3f}",
                "-vf",
                f"fps={FPS},scale={W}:{H}:flags=lanczos",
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
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def normalize_hook_clip(
    raw_hook: Path, duration_sec: float, title_text: str, corner_badge: str, out_mp4: Path
) -> None:
    """将 Veo 9:16 空镜统一到 1080x1920 30fps，并叠加顶部痛点大字标题与右下角自然角标遮挡。"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_veo_norm_"))
    try:
        overlay_png = tmp_dir / "hook_overlay.png"
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(ov)

        draw.rounded_rectangle([64, 230, 1016, 520], radius=32, fill=(7, 16, 30, 175))
        f_title = load_font(74, bold=True)
        y_cursor = 325
        for line in title_text.splitlines():
            draw.text((540, y_cursor), line, font=f_title, fill=(255, 255, 255, 255), anchor="mm")
            y_cursor += 102

        draw.rounded_rectangle([740, 1825, 1052, 1892], radius=16, fill=(10, 22, 40, 215))
        f_badge = load_font(24, bold=False)
        draw.text((896, 1858), corner_badge, font=f_badge, fill=(203, 213, 225, 240), anchor="mm")

        ov.save(overlay_png)

        fc = (
            f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={W}:{H},fps={FPS}[bg];"
            f"[bg][1:v]overlay=0:0:format=auto[vo]"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-stream_loop",
                "-1",
                "-i",
                str(raw_hook),
                "-i",
                str(overlay_png),
                "-t",
                f"{duration_sec:.3f}",
                "-filter_complex",
                fc,
                "-map",
                "[vo]",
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
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def generate_covers(logo_path: Path, video_dir: Path, cover_cfg: dict[str, Any], entity: dict[str, Any]) -> None:
    """读取 01_storyboard.json 顶层 cover 配置，生成 9:16 与 3:4 双比例安全区封面。"""
    if not cover_cfg or not cover_cfg.get("headline_lines") or not cover_cfg.get("cards"):
        raise ValueError("01_storyboard.json 缺少顶层 cover 配置（需含 tag、headline_lines、cards）")

    c916 = Image.new("RGB", (W, H), (9, 22, 42))
    draw = ImageDraw.Draw(c916)

    # 3:4 安全区 y=240..1680，所有核心视觉要素均落在此区域内
    for y in range(240, 1680, 80):
        draw.line([(0, y), (W, y)], fill=(16, 36, 66), width=1)
    for x in range(0, W, 80):
        draw.line([(x, 240), (x, 1680)], fill=(16, 36, 66), width=1)

    logo = Image.open(logo_path).convert("RGBA")
    l_scale = min(420 / logo.width, 120 / logo.height)
    lw, lh = int(round(logo.width * l_scale)), int(round(logo.height * l_scale))
    logo_r = logo.resize((lw, lh), Image.Resampling.LANCZOS)
    draw.rounded_rectangle([80, 290, 80 + lw + 48, 290 + lh + 32], radius=24, fill=(248, 250, 252))
    c916.paste(logo_r, (104, 306), logo_r)

    f_tag = load_font(34, bold=True)
    f_h1 = load_font(78, bold=True)
    f_sub = load_font(40, bold=True)
    f_item = load_font(34, bold=False)

    tag_text = str(cover_cfg.get("tag", "")).strip()
    if tag_text:
        draw.rounded_rectangle([80, 480, 560, 550], radius=35, fill=(217, 119, 6))
        draw.text((320, 515), tag_text, font=f_tag, fill=(255, 255, 255), anchor="mm")

    headlines = cover_cfg["headline_lines"][:2]
    y_h1 = 600
    for idx, line in enumerate(headlines):
        color = (255, 255, 255) if idx == 0 else (103, 232, 249)
        draw.text((80, y_h1), str(line), font=f_h1, fill=color)
        y_h1 += 105

    cards = cover_cfg["cards"][:3]
    y_box = 870
    for card in cards:
        theme = str(card.get("theme", "cyan")).lower()
        accent = THEME_ACCENTS.get(theme, THEME_ACCENTS["cyan"])
        draw.rounded_rectangle(
            [80, y_box, 1000, y_box + 165],
            radius=24,
            fill=(15, 34, 62),
            outline=accent,
            width=3,
        )
        draw.text((120, y_box + 32), str(card["name"]), font=f_sub, fill=accent)
        draw.text((120, y_box + 95), str(card["desc"]), font=f_item, fill=(226, 232, 240))
        y_box += 195

    footer_text = str(cover_cfg.get("footer") or f"{entity['company_name']} · 科研选型指南")
    draw.text(
        (540, 1550),
        footer_text,
        font=load_font(30, bold=False),
        fill=(148, 163, 184),
        anchor="mm",
    )

    cover_916 = video_dir / "cover_9x16.png"
    cover_3x4 = video_dir / "cover_3x4.png"
    c916.save(cover_916)

    c34 = c916.crop((0, 240, 1080, 1680))
    c34.save(cover_3x4)
    print(f"[OK] 生成双比例封面: {cover_916} & {cover_3x4}")


def assemble_main_video(
    sample_dir: Path, logo_path: Path, sb: dict[str, Any], entity: dict[str, Any], placeholder: bool
) -> Path:
    video_dir = sample_dir / "video"
    clips_dir = video_dir / "clips"
    acts_by_id = {a["act_id"]: a for a in sb["acts"]}

    vo_mp3 = video_dir / "voiceover.mp3"
    subs_srt = video_dir / "subs.srt"
    if not vo_mp3.exists() or not subs_srt.exists():
        raise FileNotFoundError("缺少 voiceover.mp3 或 subs.srt，请先运行 generate_tts.py")

    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_asm_"))
    try:
        act1 = acts_by_id["ACT1"]
        act1_dur = float(act1["duration_sec"])
        veo_raw = clips_dir / "veo_hook.mp4"
        act1_norm = tmp_dir / "act1_norm.mp4"
        corner_badge = act1.get("corner_badge") or f"{entity.get('brand_alias', '瑞顶生态仪器')} · 科普示意"
        ph_tag = act1.get("placeholder_tag", "占位背景 · 待替换为 Veo 环境空镜")

        if veo_raw.exists() and not placeholder:
            print(f"[INFO] 检测到正式 Veo 空镜: {veo_raw}")
            normalize_hook_clip(veo_raw, act1_dur, act1["on_screen_title"], corner_badge, act1_norm)
        else:
            mode_label = "强制占位模式" if placeholder else "未检测到 clips/veo_hook.mp4，自动启用占位模式"
            print(f"[INFO] {mode_label}")
            make_placeholder_hook(act1_dur, act1["on_screen_title"], ph_tag, act1_norm)

        act2_clip = clips_dir / "cards_clip.mp4"
        act3_clip = clips_dir / "product_clip.mp4"
        act4_clip = clips_dir / "outro_clip.mp4"
        for p in (act2_clip, act3_clip, act4_clip):
            if not p.exists():
                raise FileNotFoundError(f"缺少片段: {p}，请先运行 render_cards_video.py")

        concat_list = tmp_dir / "concat_video.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in (act1_norm, act2_clip, act3_clip, act4_clip)),
            encoding="utf-8",
        )
        raw_merged = tmp_dir / "merged_silent.mp4"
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
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(FPS),
                str(raw_merged),
            ],
            capture_output=True,
            check=True,
        )

        vid_w = probe_width(raw_merged)
        logo_px = round(vid_w * 0.24)
        shutil.copyfile(subs_srt, tmp_dir / "s.srt")

        out_name = "final_vertical_placeholder.mp4" if (placeholder or not veo_raw.exists()) else "final_vertical.mp4"
        out_mp4 = video_dir / out_name

        fc = (
            f"[1:v]scale={logo_px}:-1:flags=lanczos[lg];"
            f"[0:v][lg]overlay=28:36:format=auto[v];"
            f"[v]subtitles=s.srt:force_style='FontName=Microsoft YaHei,FontSize=12,"
            f"PrimaryColour=&H00FFFFFF&,OutlineColour=&H00000000&,BorderStyle=1,"
            f"Outline=2,Shadow=1,Bold=1,MarginV=24'[vo]"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(raw_merged),
                "-i",
                str(logo_path),
                "-i",
                str(vo_mp3),
                "-filter_complex",
                fc,
                "-map",
                "[vo]",
                "-map",
                "2:a",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                str(out_mp4),
            ],
            cwd=str(tmp_dir),
            capture_output=True,
            check=True,
        )
        print(f"[OK] 主线成片输出: {out_mp4} (logo_px={logo_px})")
        return out_mp4
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def render_landscape_outro(
    logo_path: Path,
    width: int,
    height: int,
    duration_sec: float,
    fps: int,
    out_mp4: Path,
    entity: dict[str, Any],
    act4_cfg: dict[str, Any],
) -> None:
    """生成与横屏 NotebookLM 视频分辨率匹配的瑞顶定版片尾（含静音立体声音轨）。"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_loutro_"))
    try:
        canvas = Image.new("RGB", (width, height), (8, 19, 36))
        draw = ImageDraw.Draw(canvas)
        sx = width / 1280.0
        sy = height / 720.0

        card_x1, card_y1 = int(round(360 * sx)), int(round(56 * sy))
        card_x2, card_y2 = int(round(920 * sx)), int(round(206 * sy))
        draw.rounded_rectangle([card_x1, card_y1, card_x2, card_y2], radius=max(12, int(round(20 * sy))), fill=(248, 250, 252))

        logo = Image.open(logo_path).convert("RGBA")
        scale = min((card_x2 - card_x1 - 48 * sx) / logo.width, (card_y2 - card_y1 - 24 * sy) / logo.height)
        lw, lh = max(1, int(round(logo.width * scale))), max(1, int(round(logo.height * scale)))
        logo_r = logo.resize((lw, lh), Image.Resampling.LANCZOS)
        canvas.paste(
            logo_r,
            (card_x1 + ((card_x2 - card_x1) - lw) // 2, card_y1 + ((card_y2 - card_y1) - lh) // 2),
            logo_r,
        )

        f_title = load_font(max(20, int(round(38 * sy))), bold=True)
        f_sub = load_font(max(16, int(round(24 * sy))), bold=False)
        f_cta = load_font(max(18, int(round(28 * sy))), bold=True)
        f_info = load_font(max(16, int(round(23 * sy))), bold=False)

        cx = width // 2
        company = entity["company_name"]
        website = entity["website"]
        phone = entity["phone"]
        subtitle = act4_cfg.get("outro_subtitle", "国内授权代理商技术支持 · 选型 / 集成 / 校准")
        cta_title = act4_cfg.get("cta_title_landscape", "私信回复“选型”或点击下方长文")
        cta_sub = act4_cfg.get("cta_sub", "领《中文选型速查表 + 原厂手册合集》")

        draw.text((cx, int(round(256 * sy))), company, font=f_title, fill=(255, 255, 255), anchor="mm")
        draw.text((cx, int(round(304 * sy))), subtitle, font=f_sub, fill=(148, 163, 184), anchor="mm")

        pill_x1, pill_y1 = int(round(160 * sx)), int(round(355 * sy))
        pill_x2, pill_y2 = int(round(1120 * sx)), int(round(495 * sy))
        draw.rounded_rectangle(
            [pill_x1, pill_y1, pill_x2, pill_y2],
            radius=max(14, int(round(22 * sy))),
            fill=(14, 116, 144),
            outline=(103, 232, 249),
            width=max(2, int(round(3 * sy))),
        )
        draw.text((cx, int(round(402 * sy))), cta_title, font=f_cta, fill=(255, 255, 255), anchor="mm")
        draw.text((cx, int(round(452 * sy))), cta_sub, font=f_sub, fill=(224, 242, 254), anchor="mm")

        draw.text(
            (cx, int(round(568 * sy))),
            f"官网：{website}  ·  电话：{phone}",
            font=f_info,
            fill=(203, 213, 225),
            anchor="mm",
        )

        png_path = tmp_dir / "landscape_outro.png"
        canvas.save(png_path)

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(png_path),
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                f"{duration_sec:.3f}",
                "-vf",
                f"fps={fps},fade=t=in:st=0:d=0.35,setsar=1",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                str(out_mp4),
            ],
            capture_output=True,
            check=True,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def assemble_notebooklm_shorts(
    sample_dir: Path, logo_path: Path, sb: dict[str, Any], entity: dict[str, Any]
) -> Path | None:
    """若存在 clips/notebooklm_raw.mp4，按其原始横/竖屏比例单次编码并追加瑞顶定版片尾。"""
    video_dir = sample_dir / "video"
    clips_dir = video_dir / "clips"
    nb_raw = clips_dir / "notebooklm_raw.mp4"
    outro_clip = clips_dir / "outro_clip.mp4"
    act4_cfg = {a["act_id"]: a for a in sb["acts"]}.get("ACT4", {})

    if not nb_raw.exists():
        print(f"[SKIP] 未检测到 {nb_raw}，跳过 NotebookLM 对照成片合成")
        return None

    nb_w, nb_h, nb_dur = probe_video_info(nb_raw)
    is_vertical = nb_h >= nb_w
    if is_vertical:
        tw, th = W, H
        logo_px = round(tw * 0.24)
        ov_x, ov_y = 28, 36
        if not outro_clip.exists():
            raise FileNotFoundError(f"缺少竖屏片尾片段: {outro_clip}")
    else:
        tw, th = nb_w, nb_h
        logo_px = round(tw * 0.20)
        ov_x, ov_y = 24, 20

    print(
        f"[INFO] 检测到 NotebookLM 视频: {nb_w}x{nb_h}, 时长 {nb_dur:.2f}s -> "
        f"保留{'竖屏' if is_vertical else '横屏'}规格 {tw}x{th} (logo_px={logo_px})"
    )

    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_nb_"))
    try:
        outro_av = tmp_dir / "outro_av.mp4"
        if is_vertical:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(outro_clip),
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=44100:cl=stereo",
                    "-shortest",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    str(outro_av),
                ],
                capture_output=True,
                check=True,
            )
        else:
            render_landscape_outro(
                logo_path, tw, th, duration_sec=6.0, fps=FPS, out_mp4=outro_av, entity=entity, act4_cfg=act4_cfg
            )

        out_nb = video_dir / "notebooklm_shorts_ready.mp4"
        nb_has_audio = has_audio_stream(nb_raw)

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(nb_raw),
            "-i",
            str(outro_av),
            "-i",
            str(logo_path),
        ]
        v0_filter = (
            f"[0:v]scale={tw}:{th}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2:color=#081324,fps={FPS},setsar=1[nv];"
        )
        v1_filter = f"[1:v]fps={FPS},setsar=1[ov];"
        if nb_has_audio:
            a0_filter = "[0:a]aformat=sample_rates=44100:channel_layouts=stereo[na];"
        else:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
            a0_filter = f"[3:a]atrim=0:{nb_dur:.3f},asetpts=PTS-STARTPTS[na];"

        fc = (
            f"{v0_filter}{v1_filter}{a0_filter}"
            f"[nv][na][ov][1:a]concat=n=2:v=1:a=1[cv][ca];"
            f"[2:v]scale={logo_px}:-1:flags=lanczos[lg];"
            f"[cv][lg]overlay={ov_x}:{ov_y}:format=auto[vo]"
        )
        cmd += [
            "-filter_complex",
            fc,
            "-map",
            "[vo]",
            "-map",
            "[ca]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_nb),
        ]
        subprocess.run(cmd, capture_output=True, check=True)
        print(f"[OK] NotebookLM 对照版输出: {out_nb} ({tw}x{th}, logo_px={logo_px})")
        return out_nb
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="数据驱动合成为 9:16 微信视频号成片并输出双比例封面")
    parser.add_argument("--sample-dir", required=True, help="样本根目录（包含 video/ 子目录）")
    parser.add_argument("--glossary", default=str(DEFAULT_GLOSSARY), help="glossary.json 路径")
    parser.add_argument("--logo", default=str(DEFAULT_LOGO), help="透明 logo 路径")
    parser.add_argument("--placeholder", action="store_true", help="强制使用占位钩子进行联调")
    parser.add_argument("--only-main", action="store_true", help="仅合成主线视频与封面，跳过 NotebookLM 片段")
    args = parser.parse_args()

    sample_dir = Path(args.sample_dir)
    logo_path = Path(args.logo)
    video_dir = sample_dir / "video"
    sb = json.loads((video_dir / "01_storyboard.json").read_text(encoding="utf-8"))
    entity = json.loads(Path(args.glossary).read_text(encoding="utf-8"))["entity_standards"]

    assemble_main_video(sample_dir, logo_path, sb, entity, placeholder=args.placeholder)
    generate_covers(logo_path, video_dir, sb.get("cover", {}), entity)
    if not args.only_main:
        assemble_notebooklm_shorts(sample_dir, logo_path, sb, entity)


if __name__ == "__main__":
    main()
