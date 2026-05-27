# PlanAgent 评测系统

用于评估投研多智能体系统中 **PlanAgent（计划智能体）** 生成的研究计划质量。

## 📁 文件说明

```
├── eval_plan_agent.py      # 评测脚本
├── eval_plan_agent.j2      # 评测Prompt模板
├── eval_data/              # 待评测数据目录 (需自行创建)
│   └── sample1.json        # 评测数据示例
└── eval_result/            # 评测结果输出目录 (自动创建)
    ├── eval_detail_*.json  # 详细评测结果
    ├── eval_summary_*.csv  # 评分汇总表
    └── eval_analysis_*.log # 分析日志
```

## 🚀 快速开始

### 1. 环境准备

```bash
# 安装依赖
pip install openai jinja2
```

### 2. 准备评测数据

评测数据为JSON格式，参考以下结构：

```json
{
    "code": 1,
    "swTraceId": "xxx",
    "threadId": "xxx",
    "用户查询": "分析一下寒武纪",
    "用户ID": "xxx",
    "请求时间": "xxx",
    "msg": "success",
    "data": {
        "runId": "xxx",
        "userQuery": "分析一下寒武纪",
        "snapshotState": {
            "id": "xxx",
            "projectId": "ai_write",
            "taskList": [
                {
                    "type": "work_result",
                    "plan": "1. 构建寒武纪(688256.SH)的投资分析框架并搜集核心经营与技术信息【对象：寒武纪】",
                    "status": "finished",
                    "workResults": [
                        {
                            "tool": "think",
                            "data": [
                                {
                                    "content": "我需要为寒武纪(688256.SH)构建投资分析框架..."
                                }
                            ]
                        },
                        {
                            "tool": "search",
                            "toolName": "fin_data_search",
                            "query": "寒武纪(688256.SH) 2020-2024年 年度 营业收入...",
                            "data": [...]
                        }
                    ]
                },
                {
                    "type": "work_result",
                    "plan": "2. 深度收集寒武纪(688256.SH)的财务表现、估值数据及市场观点【对象：寒武纪】",
                    "workResults": [...]
                }
            ]
        },
        "runStatus": "FINISHED"
    }
}
```

### 数据字段映射说明

| 字段路径 | 说明 |
|---------|------|
| `data.userQuery` | 用户原始查询 |
| `data.snapshotState.taskList` | 任务列表 |
| `taskList[].type` | 任务类型，`work_result` 表示计划执行结果 |
| `taskList[].plan` | 计划文本（对应planList） |
| `workResults[].tool="think"` | 思考过程（对应thoughts） |
| `workResults[].tool="search"` | 搜索工具调用 |
| `workResults[].toolName` | 具体工具名称 |
| `workResults[].data` | 工具返回的数据（对应search_details） |

将待评测的JSON文件放入 `eval_data/` 目录。

### 3. 运行评测

```bash
# 评测单个文件
python eval_plan_agent.py -f eval_data/sample1.json

# 批量评测目录下所有JSON文件
python eval_plan_agent.py -d eval_data/

# 指定输出目录
python eval_plan_agent.py -d eval_data/ -o my_results/
```

## 📊 评测维度

系统基于 **6大维度、30项细分标准** 进行评测：

### 维度一：任务理解与意图解析（权重 20%）
| 细分标准 | 描述 |
|---------|------|
| 用户问题理解正确性 | 能否准确理解用户核心需求与拆解要点 |
| 时间意图解析准确性 | 对季度/年度/FY/相对时间解析是否正确 |
| 任务范围识别 | 识别单主体/多主体/行业类 |
| 隐含要求识别 | 识别对比/预测/行业链条等隐含需求 |
| 关键风险点识别 | 是否关注政策变化、估值逻辑、行业风险等 |

### 维度二：时间规划正确性（权重 15%）
| 细分标准 | 描述 |
|---------|------|
| 最新披露周期判断 | 是否遵守披露节奏规范 |
| 时间范围格式化合规 | 时间表述是否规范清晰 |
| 财年差异判断 | 美股FY、中国自然季度的识别 |
| 历史/未来窗口合理性 | 是否符合行业研究时间范围标准 |
| 多主体时间对齐 | 各主体是否使用对应披露节奏 |

### 维度三：结构化规划能力（权重 20%）
| 细分标准 | 描述 |
|---------|------|
| 层次结构清晰性 | 是否正确采用层级结构 |
| SearchAgent任务分配合理性 | 复杂度对应正确搜索次数 |
| 多主体拆解策略正确性 | 遵守逐个深挖或先整体后重点原则 |
| 数据处理闭环性 | Data任务是否基于Search获得的数据 |
| WriterAgent唯一性 | 报告撰写任务应在最后且仅一次 |

### 维度四：子任务设计质量（权重 25%）
| 细分标准 | 描述 |
|---------|------|
| 主体标注完整性 | 每个子任务是否明确主体 |
| 交易所Ticker正确性 | 财务类任务是否标注股票代码 |
| 信息对象明确性 | 是否避免模糊表达 |
| 时间约束明确性 | 时间是否精准具体 |
| 可执行性 | 子任务是否能被SearchAgent执行 |
| 任务拆解颗粒度 | 子任务是否拆分细致、逻辑清晰 |
| 子任务对主任务支撑 | 所有子任务是否均紧密围绕主任务目标 |

### 维度五：合规性检查（权重 10%）
| 细分标准 | 描述 |
|---------|------|
| 无敏感词 | 不得出现Agent或工具名称 |
| 编号格式正确性 | 任务与子任务编号是否合规 |
| JSON结构合法 | thought/steps/is_change_plan结构正确 |
| is_change_plan判断正确 | 依据上下文判断是否为true/false |

### 维度六：整体质量（权重 10%）
| 细分标准 | 描述 |
|---------|------|
| 计划覆盖度 | 是否覆盖所有必要研究维度 |
| 冗余度控制 | 是否避免不必要任务 |
| 分析深度 | 是否符合投研深度要求 |
| 整体一致性 | 逻辑链是否贯通 |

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
| A | 4.5-5.0 | 优秀，可直接使用 |
| B | 4.0-4.4 | 良好，小幅修改后可用 |
| C | 3.0-3.9 | 合格，需要较多修改 |
| D | 2.0-2.9 | 不合格，需要重新生成 |
| E | 1.0-1.9 | 严重不合格，存在根本性问题 |

### 加权计算公式
```
加权总分 = 任务理解×0.20 + 时间规划×0.15 + 结构化规划×0.20 
         + 子任务设计×0.25 + 合规性×0.10 + 整体质量×0.10
```

## 📝 输出结果说明

### 1. eval_detail_*.json
包含完整的评测详情：
- 原始查询和计划
- 详细分析文本
- 各维度各子项评分
- 主要问题和改进建议

### 2. eval_summary_*.csv
便于数据分析的汇总表：
- 每行一条评测记录
- 包含所有30项评分
- 可直接导入Excel进行分析

### 3. eval_analysis_*.log
可读性强的分析报告：
- 完整的评测分析
- 问题和建议汇总
- 便于快速审阅

## ⚙️ 高级配置

### 修改评测维度权重
编辑 `eval_plan_agent.py` 中的 `DIMENSION_WEIGHTS` 变量：

```python
DIMENSION_WEIGHTS = {
    'task_understanding': 0.20,
    'time_planning': 0.15,
    'structural_planning': 0.20,
    'subtask_quality': 0.25,
    'compliance': 0.10,
    'overall_quality': 0.10
}
```

### 修改评测Prompt
编辑 `eval_plan_agent.j2` 模板文件，可以：
- 调整评分标准描述
- 添加/删除评测维度
- 修改输出JSON格式

## 🔧 常见问题

### Q: 评测结果中JSON解析失败
A: 可能是模型输出格式不标准，可以：
1. 尝试更换模型（推荐GPT-4o）
2. 调低temperature参数
3. 检查eval_plan_agent.j2模板中的JSON格式要求

### Q: 评测时间过长
A: 每次评测需要调用LLM，耗时取决于：
1. 模型响应速度
2. 研究计划长度
3. 网络延迟

建议分批评测，或使用更快的模型。

### Q: 如何批量对比多个版本的PlanAgent
A: 可以：
1. 为不同版本创建不同的数据目录
2. 分别运行评测
3. 对比CSV汇总结果

## 📄 License

MIT License
