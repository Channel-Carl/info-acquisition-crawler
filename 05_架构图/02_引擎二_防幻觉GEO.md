# 引擎二：防幻觉内容生产

图文和短视频共用同一份核对过的参数底稿。数值先从原厂资料抽出，缺的标成待核对，不在写作时补造。

## 图文

```mermaid
flowchart TD
    S0["人工输入 1 句话选题"] --> S1

    subgraph P1["阶段 1：确定性资料抽取"]
        S1["extract_facts.py\n读取产品资料与真机图"] --> S2["facts_whitelist.json\nmatched_images.json"]
    end

    S2 --> S3

    subgraph P2["阶段 2：写作与自动核源"]
        S3["只依据白名单和术语表写母稿\n缺失参数标成待核对"] --> S4["规则脚本反查数字、单位和型号"]
        S4 --> S5["输出 5 分钟人工核验单"]
    end

    S5 --> H1{"人工关卡\n只看标出的待核项"}
    H1 -- "有误或要补参数" --> S3
    H1 -- "通过，锁定为唯一底稿" --> S6

    subgraph P3["阶段 3：排版"]
        S6["render_wechat_html.py\n内联样式、配图和文末署名"] --> S7["可复制的图文 HTML\n标题、摘要和封面备选"]
    end

    S7 --> H2["人工预览后发布"]
    H1 -. "同一份底稿进入短视频" .-> V_LINK["进入下面的短视频流程"]
```

## 短视频

```mermaid
flowchart TD
    V0["使用已核对的母稿和真机图\n不再第二次核对参数"] --> V1
    V0 --> NB0

    subgraph VP1["阶段 1：分镜与口播"]
        V1["拆成竖屏四幕"] --> V2["分镜、口播稿、空镜提示词"]
    end

    V2 --> A1
    V2 --> A2
    V2 --> A3
    V2 --> M1

    subgraph VP2["阶段 2：素材"]
        A1["本地语音合成\n配音和字幕"]
        A2["信息卡页面录屏"]
        A3["真机图片做推拉镜头"]
        M1["按提示词生成环境空镜\n人工确认没有乱字"]
    end

    A1 --> V3
    A2 --> V3
    A3 --> V3
    M1 --> V3

    subgraph VP3["阶段 3：合成"]
        V3["assemble_short.py\n拼接、字幕、署名"] --> V4["竖屏成片、封面和发布文案"]
    end

    subgraph NBP["对照路线"]
        NB0["整理一份精简素材包"] --> NB1["生成对照短片"]
        NB1 --> NB2["补上统一片尾"]
    end

    V4 --> H3["人工对比两条成片后发布"]
    NB2 --> H3
```

对应脚本在 [geo_workflow_skill参考/scripts/](../02_方法论与基线诊断/geo_workflow_skill参考/scripts/)。
