# 引擎一：公开情报采集

主链路先把公开页面原样留下，再离线解析。异常按类型分流：没有验证码的页面可以补抓，遇到验证码、限流或登录墙当天就停止，不改用浏览器硬闯。

## 图 1A · 主链路

```mermaid
flowchart TD
    classDef done fill:#ecfdf5,stroke:#10b981,stroke-width:1.8px,color:#065f46
    classDef linknode fill:#ffffff,stroke:#94a3b8,stroke-width:1.2px,stroke-dasharray:3 3,color:#334155

    subgraph S1A["第一阶段 · 采集、追踪与额度控制"]
        Q["第0层输入\n核心词、重点采购人、发现词、项目追踪池"] --> C1["确定性采集 + 公开发现层\n按站点版本路由，站点之间隔离"]
        C1 --> COV["覆盖台账\n金丝雀词归零检测"]
        C1 --> U{"网址是否已经入库?"}
        U -- "已存在，且不是追踪更新" --> SKIPU["直接跳过\n不再请求"]
        U -- "新链接或追踪到变更" --> G{"极窄规则过滤?"}
        G -- "明确无关" --> SKIPL1["记入队列\n保留标题和规则版本"]
        G -- "放行，含笼统标题" --> D1["详情原样抓取\n唯一落盘"]
        D1 --> ATT{"正文内嵌文件与按需附件"}
    end

    D1 -- "原样入库" --> SSOT[("本地原始库\nSQLite + 只增不改的原始文件")]
    ATT -- "公开文件已下载" --> SSOT
    ATT -- "需要登录或没有直链" --> TO_FL("记入失败总账")
    ATT -- "下载失败" --> TO_T("进入失败分诊")
    C1 -. "列表或接口异常" .-> TO_T
    D1 -. "详情异常" .-> TO_T
    COV -. "金丝雀归零" .-> TO_T

    subgraph S2["第二阶段 · 离线解析"]
        SSOT --> PRE["确定性字段预抽\n抽不到就留空"]
        PRE --> PKG["按项目与分包归并"]
        PKG --> TRI["语义初筛\n只排除明确无关的公告"]
        TRI --> ATT2["按需读取附件并注入正文"]
        ATT2 --> J["对照产品目录做精判"]
        J -. "校正规则" .-> PRE
        J --> DOCX["定向复核与日报"]
    end

    subgraph S3["第三阶段 · 交给客户系统"]
        DOCX --> CRM["导出结构化结果\n人工审核后上传，脚本不自动写入"]
    end

    class Q,C1,COV,U,SKIPU,G,SKIPL1,D1,ATT,SSOT,PRE,PKG,TRI,ATT2,J,DOCX,CRM done
    class TO_FL,TO_T linknode
    style S1A fill:#f8fafc,stroke:#cbd5e1,color:#1e293b
    style S2 fill:#fffdf7,stroke:#fde68a,color:#78350f
    style S3 fill:#f8fafc,stroke:#cbd5e1,stroke-dasharray:5 5,color:#475569
```

## 图 1B · 失败分诊

```mermaid
flowchart LR
    classDef done fill:#ecfdf5,stroke:#10b981,stroke-width:1.8px,color:#065f46
    classDef partial fill:#eff6ff,stroke:#3b82f6,stroke-width:1.8px,color:#1e40af
    classDef shelved fill:#f8fafc,stroke:#94a3b8,stroke-width:1.6px,stroke-dasharray:5 5,color:#475569
    classDef linknode fill:#ffffff,stroke:#94a3b8,stroke-width:1.2px,stroke-dasharray:3 3,color:#334155

    E_IN("接图 1A 的异常\n列表、详情、金丝雀或附件失败") --> T{"失败分诊"}

    T -- "需要脚本渲染，且没有验证码" --> W1["短命浏览器补抓\n保存后即关闭"]
    T -- "限流、验证码或登录墙" --> STOP["当天停止该站\n不改用浏览器重试"]
    T -- "页面结构变了或新站还没有脚本" --> W2["当天先走浏览器兜底\n并记下待修脚本"]
    T -- "进程崩溃、超时或写库失败" --> FL

    W1 -- "抓回并原样保存" --> SSOT2[("回到本地原始库")]
    W2 -- "兜底抓回" --> SSOT2
    W1 -- "遇到验证码或仍被拦住" --> STOP
    W2 -- "兜底仍被拦住" --> STOP

    STOP --> FL[("失败总账\n相同待办只记一次")]
    W2 -. "修脚本待办" .-> FL

    FL --> RPT["当天结束后输出完成度与失败底账"]
    RPT --> CS["事后按站点修订脚本\n先写在隔离目录"]
    CS --> CC{"用已保存的原件做离线回归?"}
    CC -- "通过" --> PROM["只增加新版本\n下次运行改走新版本"]
    CC -- "失败" --> FL

    class T,W1,STOP,FL,RPT,SSOT2 done
    class PROM partial
    class W2,CS,CC shelved
    class E_IN linknode
```
