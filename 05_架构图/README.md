# 架构图

这两份是 Mermaid 流程图，GitHub 打开后会直接渲染。

| 文件 | 内容 |
| :--- | :--- |
| [01_引擎一_公开情报ELT.md](01_引擎一_公开情报ELT.md) | 公开信息先原样保存，再离线解析；验证码和登录墙当天停止 |
| [02_引擎二_防幻觉GEO.md](02_引擎二_防幻觉GEO.md) | 参数白名单约束图文和竖屏短视频 |

可运行代码在 [geo_workflow_skill参考/scripts/](../02_方法论与基线诊断/geo_workflow_skill参考/scripts/)：`extract_facts.py`、`check_master.py`、`render_wechat_html.py`、`generate_tts.py`、`render_cards_video.py`、`assemble_short.py`。

公开情报采集的生产程序、站点配置和客户系统对接不在本仓库。
