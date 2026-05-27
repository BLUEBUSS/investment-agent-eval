# 投研智能体评测

[English](README.en.md)

投研智能体评测是一套面向金融研究多智能体系统的离线评测工具集，用于检查计划、搜索和报告生成环节的质量。项目目前覆盖 PlanAgent、SearchAgent 和投研报告自动评测三类场景，适合用于提示词迭代、Agent 回归测试、投研交付质量审查和模型效果对比。

## 核心能力

- **PlanAgent 评测**：评估研究计划是否理解用户意图、拆解任务、覆盖关键风险并形成可执行步骤。
- **SearchAgent 评测**：评估搜索问句、工具选择、信息覆盖、证据质量和结果可用性。
- **报告自动评测**：对 `.docx` 或 JSON 格式投研报告进行批量评分，输出明细 JSON、汇总 CSV、分析日志和 Markdown 报告。
- **样例数据与结果**：保留了评测样例、查询映射、历史运行结果和报告评测集，便于复现实验和对比版本。

## 目录结构

```text
投研智能体评测/
├── Plan&Search  V2/
│   ├── plan_agent V2/      # PlanAgent 评测脚本、Prompt 模板和样例数据
│   └── search_agent V2/    # SearchAgent 评测脚本、Prompt 模板和样例数据
├── Report_eval/            # 投研报告自动评测脚本
├── Report analysis/        # 历史报告评测输出
├── Plan&Search Results/    # 历史计划/搜索评测输出
├── 报告评测集/             # 报告评测样本
├── 评测集/                 # 通用评测集
└── *.md                    # 评测 Prompt 与说明文档
```

## 环境准备

建议使用 Python 3.10+。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install openai jinja2 pandas python-docx
```

如需调用 OpenAI 兼容接口，请设置环境变量：

```powershell
$env:OPENAI_API_KEY="your_api_key"
# 可选
$env:OPENAI_BASE_URL="https://api.example.com/v1"
$env:EVAL_MODEL="gpt-4.1"
```

## 快速使用

### 评测 PlanAgent

```powershell
cd "Plan&Search  V2\plan_agent V2"
python eval_plan_agent.py -f eval_data\sample1.json
python eval_plan_agent.py -d eval_data -o eval_result
```

### 评测 SearchAgent

```powershell
cd "Plan&Search  V2\search_agent V2"
python eval_search_agent.py -f eval_data\sample1.json
python eval_search_agent.py -d eval_data -o eval_result
```

### 评测投研报告

```powershell
python Report_eval\eval_report.py -d Report_eval\eval_data -o "Report analysis"
python Report_eval\eval_report.py -d Report_eval\eval_data --query-map Report_eval\query_map.sample.csv
```

## 输入与输出

输入通常包括：

- Agent 运行快照 JSON
- 投研报告 `.docx`
- 报告查询映射 `.csv` / `.json` / `.jsonl`
- Prompt 模板 `.md` / `.j2`

输出通常包括：

- 逐条评测明细 JSON
- 汇总评分 CSV
- 分析日志
- Markdown 评测报告

## 适用场景

- 金融研究 Agent 的提示词迭代
- 多智能体链路的计划与搜索质量回归测试
- 投研报告事实性、引用、结构和专业度评估
- 不同模型或不同 Prompt 版本的 A/B 测试

## 注意事项

本项目只提供评测框架和样例，不构成投资建议。评测结果依赖输入数据、Prompt 和所选模型，正式使用前应结合人工复核。
