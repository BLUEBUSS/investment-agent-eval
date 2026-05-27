# SearchAgent 评测系统

用于评估投研多智能体系统中 **SearchAgent（搜索智能体）** 的搜索执行质量。

## 📁 文件说明

```
├── eval_search_agent.py      # 评测脚本
├── eval_search_agent.j2      # 评测Prompt模板
├── eval_data/                # 待评测数据目录 (需自行创建)
│   └── sample1.json          # 评测数据示例
└── eval_result/              # 评测结果输出目录 (自动创建)
    ├── search_eval_detail_*.json   # 详细评测结果
    ├── search_eval_summary_*.csv   # 评分汇总表
    └── search_eval_analysis_*.log  # 分析日志
```

## 🚀 快速开始

### 1. 环境准备

```bash
# 安装依赖
pip install openai jinja2
```

### 2. 数据格式说明

评测数据采用 sample1.json 格式：

```json
{
    "code": 1,
    "msg": "success",
    "data": {
        "runId": "xxx",
        "snapshotState": {
            "id": "xxx",
            "projectId": "ai_write",
            "userQuery": "分析一下寒武纪",
            "taskList": [
                {
                    "type": "todo_list_v2",
                    "planList": [
                        {
                            "plan": "1. 构建寒武纪(688256.SH)的投资分析框架...",
                            "steps": [
                                {"task": "1.1 检索寒武纪公司发展历程..."}
                            ]
                        }
                    ]
                },
                {
                    "type": "work_result",
                    "plan": "1. 构建寒武纪(688256.SH)的投资分析框架...",
                    "workResults": [
                        {
                            "tool": "think",
                            "data": [{"content": "我需要为寒武纪构建投资分析框架..."}]
                        },
                        {
                            "tool": "search",
                            "callId": "call_xxx",
                            "query": "寒武纪(688256.SH) 2023-2025年 公司基本资料",
                            "toolName": "fin_data_search",
                            "data": [...]
                        }
                    ]
                }
            ]
        }
    }
}
```

### 3. 工具名称说明

| 工具名称 (toolName) | 显示名称 | 类型标识 | 适用场景 |
|--------------------|---------|---------|---------|
| `fin_data_search` | iFinD基础信息 | fin_data | 财务数据、估值指标 |
| `general_research_search` | 搜索网页 | general_search | 新闻、公告、政策 |
| `research_transcript_search` | 纪要搜索 | transcript | 调研纪要、管理层观点 |
| `logic_research_search` | 研报逻辑检索 | logic | 分析师评级、投资逻辑 |

### 4. 运行评测

```bash
# 评测单个文件
python eval_search_agent.py -f eval_data/sample1.json

# 批量评测目录下所有JSON文件
python eval_search_agent.py -d eval_data/

# 指定输出目录
python eval_search_agent.py -d eval_data/ -o my_results/
```

## 📊 评测维度

系统基于 **5大维度、25项细分标准** 进行评测：

### 维度一：问句构造质量（权重 25%）
| 细分标准 | 描述 |
|---------|------|
| 子任务理解准确性 | 能否正确理解Plan的子任务 |
| 主体解析正确性 | 识别公司、Ticker、业务线是否正确 |
| 时间解析正确性 | 年度/季度/月度/FY识别是否正确 |
| 指标解析正确性 | 是否能拆解营收/净利/估值等指标 |
| 输入格式正确性 | 是否符合工具示例格式 |
| 语言简洁准确 | 是否避免冗长和模糊表述 |

### 维度二：工具选择正确性（权重 15%）
| 细分标准 | 描述 |
|---------|------|
| fin_data选择正确性 | 结构化数据查询是否正确使用fin_data |
| general_search选择正确性 | 公告/新闻是否正确使用general |
| transcript选择正确性 | 专项观点/产能动态是否用transcript |
| logic选择正确性 | 逻辑链/评级是否用logic |
| 工具混用错误率 | 是否用错工具 |
| 工具兜底逻辑正确性 | 无信息时是否fallback到general |

### 维度三：执行效率（权重 15%）
| 细分标准 | 描述 |
|---------|------|
| 工具调用数量合规 | 是否满足5条及以上 |
| 查询覆盖度 | 是否覆盖全部子任务 |
| 重复调用控制 | 是否避免完全相同的重复查询 |

### 维度四：结果反思调整能力（权重 20%）
| 细分标准 | 描述 |
|---------|------|
| 结果筛选正确性 | 能否过滤掉无效结果 |
| 信息质量判断 | 是否识别权威来源 |
| 信息缺口识别 | 能否发现缺失信息 |
| OODA调整能力 | 是否执行观察-调整-决策-行动 |
| 动态修正能力 | 结果不足时能否调整策略 |
| 纵向规划能力 | 是否能识别步骤依赖关系 |

### 维度五：搜索整体质量（权重 25%）
| 细分标准 | 描述 |
|---------|------|
| 覆盖性 | 覆盖必要信息的程度 |
| 相关性 | 搜索结果相关性 |
| 任务满足度 | 能否支撑后续DataAgent工作 |
| 时效性 | 是否主动搜索最新信息 |

## 📈 评分标准

### 分数含义
- **1分**：完全不符合/严重缺陷
- **2分**：基本不符合/存在明显问题
- **3分**：部分符合/有待改进
- **4分**：基本符合/小瑕疵
- **5分**：完全符合/表现优秀

### 等级划分
| 等级 | 分数范围 | 说明 |
|-----|---------|------|
| A | 4.5-5.0 | 优秀，搜索策略完善，信息获取全面 |
| B | 4.0-4.4 | 良好，搜索基本到位，小幅改进即可 |
| C | 3.0-3.9 | 合格，存在明显不足，需要较多改进 |
| D | 2.0-2.9 | 不合格，搜索策略有问题 |
| E | 1.0-1.9 | 严重不合格，无法支撑后续工作 |

### 加权计算公式
```
加权总分 = 问句构造×0.25 + 工具选择×0.15 + 执行效率×0.15 
         + 反思调整×0.20 + 整体质量×0.25
```

## 📝 输出结果说明

### 1. search_eval_detail_*.json
包含完整的评测详情：
- 原始查询和工具调用
- 工具调用统计（按类型、按步骤）
- 详细分析文本
- 各维度各子项评分
- 各Step单独评分

### 2. search_eval_summary_*.csv
便于数据分析的汇总表：
- 每行一条评测记录
- 包含所有25项评分
- 可直接导入Excel进行分析

### 3. search_eval_analysis_*.log
人类可读的分析报告：
- 工具调用统计
- 完整的评测分析
- 各维度和各Step评分
- 问题和建议汇总

## ⚙️ 高级配置

### 修改评测维度权重
编辑 `eval_search_agent.py` 中的 `DIMENSION_WEIGHTS` 变量：

```python
DIMENSION_WEIGHTS = {
    'query_construction': 0.25,
    'tool_selection': 0.15,
    'execution_efficiency': 0.15,
    'reflection_adjustment': 0.20,
    'overall_quality': 0.25
}
```

### 修改工具名称映射
编辑 `eval_search_agent.py` 中的 `TOOL_NAME_MAPPING` 变量：

```python
TOOL_NAME_MAPPING = {
    'fin_data_search': 'iFinD基础信息',
    'general_research_search': '搜索网页',
    'research_transcript_search': '纪要搜索',
    'logic_research_search': '研报逻辑检索',
}
```

## 🔧 常见问题

### Q: 数据格式不对怎么办？
A: 脚本只支持 sample1.json 格式的数据，即包含 `data.snapshotState.taskList` 结构的JSON文件。如果数据格式不对，会抛出明确的错误提示。

### Q: tool_id 是如何生成的？
A: 由于数据格式没有显式的tool_id，脚本会自动生成：`tool_id = plan_id * 100 + 序号`。例如Plan 1的第3个工具调用，tool_id为103。

### Q: 如何只评测特定步骤？
A: 当前版本评测整个搜索执行过程。如需按步骤评测，可以修改数据文件，只保留特定步骤的 `work_result` 类型task。

### Q: 评测结果中step_scores为空？
A: 如果LLM无法从数据中识别出明确的步骤划分，step_scores可能为空。确保数据中有清晰的步骤标记。

## 📄 License

MIT License
