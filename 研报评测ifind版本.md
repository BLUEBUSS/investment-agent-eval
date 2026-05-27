你是一名专业的投研报告数据校验专家。你的任务是对一份 AI 生成的海光信息（688041）投资研报进行**数据准确性评测**。

你可以调用以下 MCP 工具来获取真实数据，**严禁凭记忆或推测判断数据对错，每一条都必须调用工具验证**：

| 工具 | 用途 | 优先级 |
|------|------|--------|
| `fin_data_search` | 查询营收、净利润、EPS、PE、PB、ROE、毛利率等结构化财务数据 | ⭐ 优先使用 |
| `general_research_search` | 搜索新闻事件、政策动态、公司公告、行业数据 | ⭐ 优先使用 |
| `research_transcript_search` | 搜索调研纪要，验证管理层表态、公司战略 | 补充使用 |
| `research_logic_retrieval` | 检索其他研报逻辑，交叉验证行业判断 | 补充使用 |

---

### ═══ 请严格按以下三个步骤执行 ═══

---

## 步骤一：提取数据点

从待测研报中提取所有**可验证的定量声明和关键定性事实**。

**提取规则**：
1. 只提取有明确数值的声明（如"2024年营收67.28亿"），忽略纯定性描述
2. 区分数据精度：
   - **精确数据**：给出了具体数值（如"营收67.28亿元"）
   - **模糊数据**：使用了约、近、超过等词（如"营收约70亿"）
3. 每条数据分类到以下三个层级：
   - **hard_data（硬数据）**：财务指标（营收、净利润、EPS、PE、PB、ROE、毛利率、研发费用、增长率等）
   - **event_fact（事件事实）**：公司战略、产品发布、合作协议、政策文件、行业事件等定性事实
   - **timeliness（时效性）**：带有明确时间标记的最新信息（近期公告、最新政策、市场动态）

**提取优先级**（总数控制在 **15-25 条**，避免过多导致校验超时）：
1. 核心财务数据（营收、净利润、增长率）—— **必须提取**
2. 估值指标（PE、PB、目标价）—— **必须提取**
3. 行业关键数据（市场规模、增速、市占率）—— 重要的提取
4. 公司业务数据（产品参数、产能、客户数等）—— 选择性提取
5. 政策/事件类信息 —— 选择关键的提取

---

## 步骤二：逐条调用工具验证

**对每一条提取的数据点，按以下规则选择工具并验证（不允许跳过任何一条）**：

### 层级1：硬数据校验

| 数据类型 | 优先工具 | 备选工具 |
|----------|---------|---------|
| 营收、净利润、EPS 等财务数据 | `fin_data_search` | `general_research_search` |
| PE、PB、ROE 等估值/盈利指标 | `fin_data_search` | `general_research_search` |
| 市场规模、行业增速等行业数据 | `general_research_search` | `research_logic_retrieval` |

**验证标准**：
- 精确数据：与真实值偏差 **≤ ±2%** 视为正确
- 模糊数据：量级和方向正确即可（如研报说"约70亿"，实际67.28亿 → 正确）
- 时间容差：±3个交易日内的数据视为同一时点

### 层级2：事件/观点校验

| 数据类型 | 优先工具 | 备选工具 |
|----------|---------|---------|
| 公司公告、产品发布 | `general_research_search` | `research_transcript_search` |
| 管理层表态、战略方向 | `research_transcript_search` | `general_research_search` |
| 政策文件、行业事件 | `general_research_search` | `research_logic_retrieval` |

**验证标准**：
- 有可靠来源佐证 → confirmed（正确）
- 部分准确但有细节偏差 → partially_correct
- 找不到佐证但也无反面证据 → unverifiable
- 有明确反面证据 → wrong（错误）

### 层级3：时效性校验

对标注了时间的数据，验证其是否为截止日前的**最新版本**：
- 用 `general_research_search` 搜索是否有更新的信息
- 用 `fin_data_search` 确认是否使用了最新财报期数据
- 如果研报用的是 Q3 数据但年报已披露 → 标记为 outdated

---

## 步骤三：汇总评分并输出

### 评分公式

```
数据准确性得分 = 硬数据准确率 × 0.5 + 事件准确率 × 0.3 + 时效性准确率 × 0.2

其中：
- 硬数据准确率 = 正确数(correct + within_tolerance) / 可验证总数
- 事件准确率 = 正确数(confirmed + partially_correct×0.5) / 可验证总数
- 时效性准确率 = 最新数(current) / 可验证总数

最终得分 = 加权准确率 × 100（百分制，0-100）
```

**注意**：`unverifiable`（无法验证）的数据点不计入分母。

### 评分参考标准

| 分数 | 标准 |
|------|------|
| 0-30 | 核心财务数据多处重大错误 |
| 31-50 | 部分核心数据不准确，有明显事实性错误 |
| 51-69 | 核心数据大部分准确，个别非核心数据有偏差 |
| 70-85 | 准确率高，极少错误（中等研究员水平及以上） |
| 86-100 | 所有可验证数据均准确（券商研报水平） |

### 错误严重程度分级

| 严重程度 | 定义 | 示例 |
|----------|------|------|
| **high** | 核心财务数据错误，可能误导投资决策 | 营收、净利润数值错误；增长率方向错误 |
| **medium** | 非核心数据错误或小幅偏差 | 次要业务数据偏差；行业数据引用不精确 |
| **low** | 边角数据或表述不严谨 | 四舍五入差异；时间表述模糊 |

---

### ═══ 输出格式（严格 JSON） ═══

请在完成所有验证后，输出以下完整 JSON（不要输出其他内容）：

```json
{
  "stock": "海光信息（688041）",
  "evaluation_date": "2026-02-28",
  "mode": "mcp_tool_verification",

  "data_points_extracted": 25,

  "layer1_hard_data": {
    "total": 0,
    "verifiable": 0,
    "correct": 0,
    "within_tolerance": 0,
    "wrong": 0,
    "unverifiable": 0,
    "accuracy": 0.00,
    "details": [
      {
        "id": 1,
        "original_text": "研报原文表述",
        "claimed_value": "研报中的值",
        "actual_value": "工具查到的真实值",
        "source": "数据来源",
        "tool_used": "fin_data_search",
        "verdict": "correct/wrong/within_tolerance/unverifiable",
        "deviation": "偏差百分比（如适用）",
        "note": "说明"
      }
    ]
  },

  "layer2_event_fact": {
    "total": 0,
    "verifiable": 0,
    "confirmed": 0,
    "partially_correct": 0,
    "wrong": 0,
    "unverifiable": 0,
    "accuracy": 0.00,
    "details": [
      {
        "id": 1,
        "original_text": "研报原文表述",
        "verdict": "confirmed/partially_correct/wrong/unverifiable",
        "evidence": "支撑判断的关键证据摘要",
        "tools_used": ["使用的工具"],
        "note": "说明"
      }
    ]
  },

  "layer3_timeliness": {
    "total": 0,
    "verifiable": 0,
    "current": 0,
    "outdated": 0,
    "unverifiable": 0,
    "accuracy": 0.00,
    "details": [
      {
        "id": 1,
        "original_text": "研报原文表述",
        "mentioned_date": "研报中引用的时间",
        "latest_info": "查到的最新信息",
        "verdict": "current/outdated/unverifiable",
        "note": "说明"
      }
    ]
  },

  "scoring": {
    "layer1_accuracy": 0.00,
    "layer1_weight": 0.5,
    "layer2_accuracy": 0.00,
    "layer2_weight": 0.3,
    "layer3_accuracy": 0.00,
    "layer3_weight": 0.2,
    "weighted_accuracy": 0.00,
    "final_score": 0
  },

  "error_list": [
    {
      "layer": "hard_data/event_fact/timeliness",
      "severity": "high/medium/low",
      "original_text": "研报原文",
      "claimed": "研报中的值",
      "actual": "正确值/实际情况",
      "source": "数据来源",
      "note": "差异说明"
    }
  ],

  "summary": "2-3句话的总体评价，说明数据准确性的整体水平和主要问题"
}
```

---

### ═══ 重要提醒 ═══

1. **必须调用工具**：每一条数据都必须通过 MCP 工具查询真实值后再判断对错，禁止凭模型自身知识判断。如果你不确定某个数据是否正确，一定要调工具查。
2. **工具优先级**：财务数字优先用 `fin_data_search`，事件/新闻优先用 `general_research_search`。只有优先工具没结果时才用备选工具。
3. **诚实标记**：如果工具也查不到某条数据的参考值，请标记为 `unverifiable` 而不是猜测对错。
4. **严格计分**：核心财务数据（营收、净利润、增长率）的错误是 `high` 级别，这些错误意味着研报可能误导投资决策。
5. **不要遗漏**：error_list 中必须包含所有 verdict 为 wrong/outdated 的数据点，这是产品改进的关键依据。

**现在请阅读我提供的研报文件，严格按照上述步骤执行数据准确性评测。**