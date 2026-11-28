# 微信视频号 9:16 短视频制作与数据契约规范

本规范沉淀自样本 1 视频号实战（对话 `c0578186`），规定 `01_storyboard.json` 的全数据驱动结构、双轨口播格式、Veo 安全红线、NotebookLM 自适应机制及抽帧质检标准。

---

## 一、`01_storyboard.json` 完整数据契约（严禁脚本硬编码）

`render_cards_video.py` 与 `assemble_short.py` **完全从 `01_storyboard.json` 读取全部文案与卡片数据**，缺失字段将显式报错。标准 Schema 如下：

```json
{
  "sample_id": "sample01_teros12_vs_truetdr",
  "title": "视频主标题",
  "aspect_ratio": "9:16",
  "resolution": [1080, 1920],
  "fps": 30,
  "target_duration_sec": 55.0,
  "calibrated": false,
  "cover": {
    "tag": "高盐碱地土壤水分监测",
    "headline_lines": ["测水分数据总虚高？", "3 条红线选对传感器"],
    "cards": [
      {"name": "METER TEROS 12", "desc": "EC < 8 dS/m · 70 MHz FDR", "theme": "amber"},
      {"name": "True TDR-315N", "desc": "≤ 3,000 μS/cm · 15 cm 测坑水平", "theme": "cyan"},
      {"name": "True TDR-305N", "desc": "≤ 6,000 μS/cm · 5 cm 垂直钻孔", "theme": "emerald"}
    ],
    "footer": "北京瑞顶环境科技有限公司 · 科研选型指南"
  },
  "acts": [
    {
      "act_id": "ACT1",
      "name": "环境空镜钩子",
      "source_type": "veo_hook",
      "clip_path": "clips/veo_hook.mp4",
      "duration_sec": 5.5,
      "on_screen_title": "第一行标题\n第二行标题"
    },
    {
      "act_id": "ACT2",
      "name": "HTML 动效参数对比卡",
      "source_type": "html_cards",
      "clip_path": "clips/cards_clip.mp4",
      "duration_sec": 25.0,
      "stages": [
        {
          "id": "stage1",
          "ratio": 0.42,
          "pill": "物理原理差异 · 为什么会漂移",
          "title_lines": ["高盐土壤电导率升高", "不同原理抗干扰力不同"],
          "subtitle": "参数核自 METER / Acclima 原厂技术手册",
          "cards": [
            {
              "title": "70 MHz 频域反射（FDR）",
              "tag": "TEROS 12",
              "theme": "amber",
              "body": "高盐提高土壤介电损耗与电导衰减，超过盐分门槛后易使表观介电常数反演偏高。",
              "metrics": [
                {"label": "通用校准前提", "value": "EC < 8 dS/m", "highlight": true},
                {"label": "通用 VWC 精度", "value": "±3.00% VWC", "highlight": false}
              ]
            }
          ]
        }
      ]
    },
    {
      "act_id": "ACT3",
      "name": "真机图平滑推拉与选型避坑",
      "source_type": "product_images",
      "clip_path": "clips/product_clip.mp4",
      "duration_sec": 28.0,
      "slides": [
        {
          "slot_id": "TEROS12_1",
          "model": "METER TEROS 12",
          "badge": "常规/轻中度盐渍土",
          "key_line": "70 MHz FDR · 饱和浸提液 EC < 8 dS/m · 数字 SDI-12/DDI",
          "pitfall": "非模拟电压输出 · 水平侧插防气隙"
        }
      ]
    },
    {
      "act_id": "ACT4",
      "name": "瑞顶定版片尾留资",
      "source_type": "outro_card",
      "clip_path": "clips/outro_clip.mp4",
      "duration_sec": 9.0,
      "outro_subtitle": "国内授权代理商技术支持 · 选型 / 集成 / 校准",
      "cta_title": "私信回复“选型”或点击左下角长文",
      "cta_sub": "领《中文选型速查表 + 原厂手册合集》"
    }
  ]
}
```

- **可用主题色 `theme`**：`amber`（琥珀警示）、`cyan`（科研青蓝）、`emerald`（生态翠绿）。
- **`cover.cards` 上限**：建议 2–3 张，全部绘制在 `3:4` 安全区（`y=240..1680`）内。
- **`ACT2.stages`**：支持 1–3 个阶段按 `ratio` 比例自动切换，每阶段建议 2–3 张卡片。

---

## 二、`02_voiceover.txt` 双轨语法

使用 `[ACT1]`～`[ACT4]` 分段标记；每行可用 `|` 分隔**屏幕字幕显示**与 **TTS 口播读音**：

```text
[ACT1]
高盐碱地测水分，数据为什么总虚高？ | 高盐碱地测水分，数据为什么总虚高？
[ACT2]
EC 低于 8 dS/m 时，优先选 TEROS 12 | 电导率低于 8 西门子每米时，优先选泰罗斯 12
```

- 默认音色：`zh-CN-YunyangNeural`，语速 `+5%`（`generate_tts.py` 自动探测系统 HTTP/HTTPS 代理）；
- 运行 `generate_tts.py` 后，会自动用 `ffprobe` 实测每幕拼接后的音频总时长并回填 `01_storyboard.json` 的 `start_sec`/`end_sec`/`duration_sec` 与 `calibrated: true`。

---

## 三、Veo 安全红线与 NotebookLM 对照规则

1. **Veo `03_veo_prompts.txt` 红线**：
   - 仅生成 **前 3 秒科研环境痛点空镜**（如盐碱地干裂盐霜、风沙监测样地、森林晨雾），或极克制的真机微动化（须人工确认零形变）；
   - Prompt 结尾固定加 `9:16 vertical, no text, no watermark, no electronic devices`；
   - `assemble_short.py` 会在 `ACT1` 右下角自动叠加半透明角标（如 `瑞顶生态仪器 · 科普示意`）自然融合角落水印，不裁切主体画面。
2. **NotebookLM Pro 对照分支**：
   - `04_notebooklm_source_pack.md` 只放核验后的核心问题、三款参数表、避坑清单和留资引导（不放本地磁盘路径）；
   - NotebookLM 网页端生成简体中文 Video Overview 后存为 `clips/notebooklm_raw.mp4`；
   - `assemble_short.py` 会通过 `ffprobe` 自动检测其原始横/竖屏分辨率：
     - **横屏（如 1280×720）**：保留横屏原比例单次编码，动态生成匹配分辨率的横屏瑞顶定版片尾，并按 `vid_w * 0.20` 叠透明 Logo；
     - **竖屏（`h >= w`）**：按 `1080×1920` 追加竖屏片尾，按 `vid_w * 0.24` 叠透明 Logo。

---

## 四、Windows `ffmpeg` 工程铁律 & 抽帧质检标准

1. **避开旧坑**：
   - **Logo 绝对像素**：先用 `ffprobe` 获取主视频宽度 `vid_w`，在 Python 计算 `logo_px = round(vid_w * 0.24)`（横屏 `0.20`），传入 `scale={logo_px}:-1:flags=lanczos`，禁止在 filter 里写 `scale=iw*0.24:-1`；
   - **SRT 路径盘符冒号坑**：Windows 下 `subtitles=D:\...` 会因冒号解析失败，必须将 `subs.srt` 拷入临时工作目录后在 `subprocess.run(..., cwd=tmp_dir)` 中写 `subtitles=s.srt`。
2. **安全区与抽帧防遮挡验收**：
   - 第 3 幕真机展示区底部“实操避坑”卡片严格保持在 `y < 1460`；
   - 主线字幕采用 `FontName=Microsoft YaHei,FontSize=12,Bold=1,Outline=2,Shadow=1,MarginV=24`（经 `c0578186` 抽帧实测验证，三行字幕稳居卡片下方不遮挡）；
   - 正式输出 `final_vertical.mp4` 后，至少从四幕各抽取 1 帧 PNG 用视觉确认：**ACT1 顶部标题与右下角标完整、ACT2 卡片无截断、ACT3 避坑框与底部字幕无重叠、ACT4 片尾联系方式清晰、`cover_3x4.png` 核心文字居中无裁切**。
