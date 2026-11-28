#!/usr/bin/env python3
"""
generate_tts.py — 瑞顶短视频流水线 Step 2A
使用 edge-tts 将 02_voiceover.txt 转为 voiceover.mp3 + 精准时间轴 subs.srt，
并按实际朗读秒数回填校准 01_storyboard.json 中四幕的起止与持续时长。
"""

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import edge_tts

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_VOICE = "zh-CN-YunyangNeural"
DEFAULT_RATE = "+5%"
LINE_GAP_SEC = 0.16
ACT_GAP_SEC = 0.30


def parse_voiceover(path: Path) -> list[dict]:
    """解析 02_voiceover.txt，返回 [{'act_id': 'ACT1', 'lines': [(display, tts), ...]}, ...]"""
    acts: list[dict] = []
    current_act: dict | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[(ACT\d+)\]$", line)
        if m:
            current_act = {"act_id": m.group(1), "lines": []}
            acts.append(current_act)
            continue
        if current_act is None:
            continue
        if "|" in line:
            display, tts = [part.strip() for part in line.split("|", 1)]
        else:
            display, tts = line, line
        if display and tts:
            current_act["lines"].append((display, tts))
    return acts


def probe_duration(media_path: Path) -> float:
    """使用 ffprobe 获取音频真实时长（秒）。"""
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(r.stdout.strip())


def format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h = ms_total // 3_600_000
    ms_total %= 3_600_000
    m = ms_total // 60_000
    ms_total %= 60_000
    s = ms_total // 1_000
    ms = ms_total % 1_000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def clean_sub_display(text: str) -> str:
    """去除末尾多余标点让竖屏字幕更干净。"""
    return text.rstrip("，。、；：")


def detect_proxy(cli_proxy: str | None) -> str | None:
    if cli_proxy:
        return cli_proxy
    proxies = urllib.request.getproxies()
    return proxies.get("https") or proxies.get("http")


async def synth_line(text: str, out_mp3: Path, voice: str, rate: str, proxy: str | None) -> None:
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, proxy=proxy)
            await communicate.save(str(out_mp3))
            return
        except Exception as exc:
            last_err = exc
            await asyncio.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"edge-tts 合成失败 ({text}): {last_err}")


def make_silence_mp3(duration_sec: float, out_mp3: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=mono",
            "-t",
            f"{duration_sec:.3f}",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(out_mp3),
        ],
        capture_output=True,
        check=True,
    )


async def build_tts(sample_dir: Path, voice: str, rate: str, proxy: str | None) -> None:
    video_dir = sample_dir / "video"
    vo_path = video_dir / "02_voiceover.txt"
    sb_path = video_dir / "01_storyboard.json"
    out_mp3 = video_dir / "voiceover.mp3"
    out_srt = video_dir / "subs.srt"

    if not vo_path.exists():
        raise FileNotFoundError(f"找不到口播稿: {vo_path}")
    if not sb_path.exists():
        raise FileNotFoundError(f"找不到分镜文件: {sb_path}")

    acts_data = parse_voiceover(vo_path)
    storyboard = json.loads(sb_path.read_text(encoding="utf-8"))

    tmp_dir = Path(tempfile.mkdtemp(prefix="rd_tts_"))
    try:
        concat_files: list[Path] = []
        srt_entries: list[tuple[int, float, float, str]] = []
        act_timings: dict[str, tuple[float, float]] = {}

        line_gap_mp3 = tmp_dir / "gap_line.mp3"
        act_gap_mp3 = tmp_dir / "gap_act.mp3"
        make_silence_mp3(LINE_GAP_SEC, line_gap_mp3)
        make_silence_mp3(ACT_GAP_SEC, act_gap_mp3)
        line_gap_dur = probe_duration(line_gap_mp3)
        act_gap_dur = probe_duration(act_gap_mp3)

        cursor = 0.0
        sub_idx = 1

        for act_i, act in enumerate(acts_data):
            act_id = act["act_id"]
            act_start = cursor
            lines = act["lines"]
            for line_i, (display, tts_text) in enumerate(lines):
                seg_mp3 = tmp_dir / f"{act_id}_{line_i:02d}.mp3"
                await synth_line(tts_text, seg_mp3, voice, rate, proxy)
                seg_dur = probe_duration(seg_mp3)

                concat_files.append(seg_mp3)
                srt_entries.append((sub_idx, cursor, cursor + seg_dur, clean_sub_display(display)))
                sub_idx += 1
                cursor += seg_dur

                if line_i < len(lines) - 1:
                    concat_files.append(line_gap_mp3)
                    cursor += line_gap_dur

            if act_i < len(acts_data) - 1:
                concat_files.append(act_gap_mp3)
                cursor += act_gap_dur

            act_end = cursor
            act_timings[act_id] = (round(act_start, 3), round(act_end, 3))

        # 拼接全部片段为统一的 voiceover.mp3（24kHz 单声道 128kbps）
        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in concat_files),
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
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                "-ar",
                "24000",
                "-ac",
                "1",
                str(out_mp3),
            ],
            capture_output=True,
            check=True,
        )

        # 写入 subs.srt
        srt_blocks = []
        for idx, st, ed, text in srt_entries:
            srt_blocks.append(f"{idx}\n{format_srt_time(st)} --> {format_srt_time(ed)}\n{text}\n")
        out_srt.write_text("\n".join(srt_blocks), encoding="utf-8")

        # 校准回填 01_storyboard.json
        total_dur = round(probe_duration(out_mp3), 3)
        for act_obj in storyboard.get("acts", []):
            aid = act_obj.get("act_id")
            if aid in act_timings:
                st, ed = act_timings[aid]
                act_obj["start_sec"] = st
                act_obj["end_sec"] = ed
                act_obj["duration_sec"] = round(ed - st, 3)

        storyboard["target_duration_sec"] = total_dur
        storyboard["calibrated"] = True
        storyboard["tts_voice"] = voice
        storyboard["tts_rate"] = rate
        sb_path.write_text(json.dumps(storyboard, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        print(f"[OK] 生成配音: {out_mp3} (总时长 {total_dur:.2f}s)")
        print(f"[OK] 生成字幕: {out_srt} (共 {len(srt_entries)} 条)")
        for aid, (st, ed) in act_timings.items():
            print(f"     {aid}: {st:.2f}s -> {ed:.2f}s ({ed - st:.2f}s)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 edge-tts 配音、SRT 字幕并校准分镜时长")
    parser.add_argument(
        "--sample-dir",
        required=True,
        help="样本根目录（包含 video/ 子目录）",
    )
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="edge-tts 中文音色")
    parser.add_argument("--rate", default=DEFAULT_RATE, help="语速微调，如 +5%%")
    parser.add_argument("--proxy", default=None, help="可选 HTTP 代理地址，默认自动读取系统代理")
    args = parser.parse_args()

    proxy = detect_proxy(args.proxy)
    if proxy:
        print(f"[INFO] 使用代理: {proxy}")
    asyncio.run(build_tts(Path(args.sample_dir), args.voice, args.rate, proxy))


if __name__ == "__main__":
    main()
