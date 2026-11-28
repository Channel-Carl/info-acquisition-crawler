---
name: ruiding-geo-content
description: >-
  Produces GEO-ready Chinese scientific instrument articles and 9:16 vertical
  short videos for Beijing Reading Environmental Technology (北京瑞顶环境科技).
  Use when asked to create or polish WeChat Official Account GEO articles
  (including inline-CSS scholarly styling, three-line tables, and 375px
  mobile first-screen checks) or WeChat Channels 9:16 short videos (with
  edge-tts voiceover, Playwright animated cards, Veo hook prompts, and
  NotebookLM comparison packaging) from product datasheets or verified masters.
---

# 瑞顶科研内容矩阵与 GEO 双线生产技能

## Overview

面向北京瑞顶环境科技有限公司（4 人精简团队、不出镜不实拍）的一体化 GEO 内容生产技能，包含两个可独立触发、共享同一份核验真源的子流程：

- **Stage 1 · 微信公众号图文（GEO 主阵地）**：基于产品原件抽取事实白名单 → 撰写 6 段式结构化母稿 → 规则审计与人工关卡 1 核源定稿 → 渲染科研青蓝 `#164E63` 内联 CSS 排版 HTML → `375px` 手机首屏审校。
- **Stage 2 · 微信视频号竖屏短视频（含 NotebookLM 对照）**：直接继承 Stage 1 已核验定稿 `01_geo_master.md` → 产出分镜 JSON、双轨口播稿、Veo 安全空镜 Prompt 与 NotebookLM 对照包 → 阶段 A 本地自动配音/录动效/推拉真机并占位联调 → 阶段 B 合入网页端生成的 Veo 空镜与 NotebookLM 视频并抽帧质检。

默认样本目录约定：`d:\RD业务\宣传\geo_workflow\samples\<sample_id>\`（Stage 2 产物位于其 `video\` 子目录）。

---

## 自由度与不可退让硬门禁

### 高自由度（充分释放模型推理与编辑能力，不机械套模板）
- GEO 论述切入点、科研工程口吻润色、标题与摘要短句凝练、Q&A 追问设计；
- 50–75 秒短视频四幕叙事节奏、`edge-tts` 口播衔接词与术语读音标注、Veo 英文环境空镜构思。

### 低自由度（4 条硬门禁，严禁越界）
1. **硬件参数零幻觉**：写稿只允许引用 `facts_whitelist.json` 或人工在关卡 1 核定的原厂手册口径；任何缺失或冲突数值必须标 `[待人工核对原厂手册: 具体项]`，并**强制停在人工关卡 1 等用户拍板清零**后才锁真源。
2. **敏感信息零泄露**：严禁读取或外发 `01_数据/CRM数据/身份对照表/`、`01_数据/RD19-%利润/`、真实客户联系人/邮箱及内部底价；严禁写入错拼域名 `readinenviro.com`。
3. **确定性脚本不重写**：事实抽取、规则审计、微信内联 HTML 渲染、TTS 校准、动效录屏、合片与双比例封面，一律通过本技能 `scripts/` 目录下的绝对路径执行（保持用户工作区为 CWD）。
4. **交付前必做终端视觉核验**：公众号 HTML 必查 `375px` 手机首屏密度与三线表横向滚动；视频号成片必做 4 幕抽帧检查（真机避坑卡 `y < 1460`、字幕零遮挡、封面要素稳居 `3:4` 安全区）。

---

## Stage 1：微信公众号图文流水线

按需先读取 [wechat-html-design.md](references/wechat-html-design.md) 掌握完整视觉与首屏精修标准。

1. **确定性事实抽取**（调用 `scripts/extract_facts.py`）：
   - 传入 `--out-dir`、`--docx`（产品文案）、`--keywords`（型号词），自动生成 `facts_whitelist.json` 与 `matched_images.json`（只扫描 `assets/media/` 文件名）。
2. **撰写 6 段式 GEO 母稿**（输出 `<sample_dir>/01_geo_master.md`）：
   - 必须包含 YAML frontmatter（含 `sample_id`、`title`、`products`、`status: draft_pending_gate1`）+ 6 段正文：
     1. **H1 痛点问句标题**（中英文紧贴全角括号，如 `12（FDR）`，禁用多余空格与 Emoji）；
     2. **首屏摘要引用框**（**独立眉标**如 `> **选型速查结论**` + **3 条“场景加粗前置 + 1 个核心门槛 + 型号”短句**；禁止 180+ 字长段、禁止括号套括号）；
     3. **三线对比表**（`Markdown` 表格，紧接 `[[IMAGE_SLOT:...]]` 真机图槽位）；
     4. **实操避坑清单**（3–4 条编号项，讲清物理原因）；
     5. **高频真实 Q&A**（4–5 组 `**Q1：...**\n**答：...**`，首句先给明确边界结论）；
     6. **标准化实体署名与默认留资**（严格匹配 `assets/glossary.json` 的 `entity_standards`）。
3. **规则审计与人工关卡 1**（调用 `scripts/check_master.py`）：
   - 输出 `02_fact_check_report.md`（列出所有数值出处及待核项）与预览版 `03_wechat_ready.html` + `04_wechat_meta.json`（3 备选标题、摘要、封面建议）。
   - **在此暂停**：向用户汇报待核对冲突/缺失项；用户拍板后将占位清零、更新 `status: final_verified_gate1` 与 `video_inherit_ready: true`，再重跑 `check_master.py` 与 `render_wechat_html.py`。
4. **375px 首屏视觉精修**：
   - 使用浏览器或截图检查 `03_wechat_ready.html` 在 `375px` 宽度下的首屏呼吸感；若摘要区显得拥挤或符号过密，按 `references/wechat-html-design.md` 精简短句并保持引号/括号零嵌套。

---

## Stage 2：微信视频号 9:16 短视频流水线（含 NotebookLM 对照）

启动前读取 [video-production-spec.md](references/video-production-spec.md)，直接继承已通过关卡 1 的 `01_geo_master.md` 与 `matched_images.json`（**禁止修改技术参数口径**）。

### 阶段 A：本地物料与占位联调（完成后暂停等网页生成）
1. **产出 5 份导演物料**（写入 `<sample_dir>/video/`）：
   - `01_storyboard.json`：严格符合 `references/video-production-spec.md` 的数据契约，必须写全 `ACT2.stages`（HTML 动效卡内容）与顶层 `cover`（3:4/9:16 封面标题与摘要卡），杜绝任何脚本硬编码；
   - `02_voiceover.txt`：按 `[ACT1]..[ACT4]` 分段，支持 `屏幕显示字幕 | TTS 口播读音` 双轨（展开 `μS/cm`、`dS/m`、`TDR` 等读法）；
   - `03_veo_prompts.txt`：2 条 9:16 英文安全空镜 Prompt（**严禁生成真实仪器外观、探针、接口、读数或大段中文**）；
   - `04_notebooklm_source_pack.md`：供 NotebookLM Pro 生成简体中文 Video Overview 的精简核验源包；
   - `video_post_copy.txt`：视频号发布文案、科研标签与挂载公众号长文引导语。
2. **执行本地三步脚本**：
   - `generate_tts.py --sample-dir <sample_dir>` → 生成 `voiceover.mp3`、`subs.srt` 并自动回填校准 `01_storyboard.json` 各幕秒数；
   - `render_cards_video.py --sample-dir <sample_dir>` → Playwright 录制 `clips/cards_clip.mp4`，PIL+ffmpeg 生成零形变 `clips/product_clip.mp4` 与 `clips/outro_clip.mp4`；
   - `assemble_short.py --sample-dir <sample_dir> --placeholder --only-main` → 占位合片联调，输出 `final_vertical_placeholder.mp4` 与 `cover_3x4.png` / `cover_9x16.png`。
3. **暂停移交用户**：告知 `03_veo_prompts.txt` 与 `04_notebooklm_source_pack.md` 路径，请用户在网页端生成后分别存为 `video/clips/veo_hook.mp4` 与 `video/clips/notebooklm_raw.mp4`。

### 阶段 B：正式合成与抽帧质检
1. 用户提供素材后运行：`assemble_short.py --sample-dir <sample_dir>`（自动合并 Veo 空镜产出 `final_vertical.mp4`，并自适应 NotebookLM 横/竖屏比例追加瑞顶片尾产出 `notebooklm_shorts_ready.mp4`）。
2. **抽帧质检必做**：从 `final_vertical.mp4` 四幕各抽至少 1 帧（外加检查 `cover_3x4.png`），确认无文字截断、第 3 幕字幕与避坑卡片不重叠、Veo 角标融合自然、真机零形变。

---

## 打包脚本速查与环境依赖

所有脚本位于本技能 `scripts/` 目录（以下 `<SKILL_DIR>` 指本 `SKILL.md` 所在目录）：

| 脚本 | 核心用途 | 必传/常用参数 |
| :--- | :--- | :--- |
| `scripts/extract_facts.py` | 抽取 `.docx`、流式检索 `瑞顶产品.md`、匹配真机图 | `--out-dir <sample_dir> --docx <files...> --keywords <kw...>` |
| `scripts/check_master.py` | 占位/禁用词/广告词/敏感正则/6段结构/数字白名单审计 | `--master <01_geo_master.md> --whitelist ... --images ...` |
| `scripts/render_wechat_html.py` | 渲染科研青蓝内联 CSS 公众号预览与可复制 HTML | `--input <01_geo_master.md> --output <03_wechat_ready.html> --images ...` |
| `scripts/generate_tts.py` | `edge-tts` 配音（自动读系统代理）+ `subs.srt` + 分镜时长回填 | `--sample-dir <sample_dir>`（可选 `--voice`、`--rate`、`--proxy`） |
| `scripts/render_cards_video.py` | 数据驱动录制动效卡、真机推拉镜头与定版片尾 | `--sample-dir <sample_dir>`（默认读 `assets/glossary.json`） |
| `scripts/assemble_short.py` | 数据驱动生成双比例封面 + 主线/NotebookLM 自适应合片 | `--sample-dir <sample_dir>`（可选 `--placeholder`、`--only-main`） |

- **唯一术语与实体真源**：[glossary.json](assets/glossary.json)（25 条标准生态仪器术语、禁用词、广告违禁词、敏感信息正则、默认实体署名与留资话术）。
- **外部工具与 Python 依赖**：需本机安装 `ffmpeg` / `ffprobe`（已加入 PATH），以及 Python 包 `python-docx`、`mistune`、`beautifulsoup4`、`edge-tts`、`playwright`（含 Chromium）、`Pillow`；透明公司水印默认位于 `d:\RD业务\视频\logo_reading_bold.png`。
