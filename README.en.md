# Investment Agent Evaluation

[中文](README.md)

Investment Agent Evaluation is an offline evaluation toolkit for financial research multi-agent systems. It focuses on three stages of the research workflow: planning, search execution, and final report quality. The repository is useful for prompt iteration, agent regression testing, model comparison, and quality review of investment research deliverables.

## Core Features

- **PlanAgent evaluation**: checks whether the agent understands intent, decomposes tasks, covers key risks, and produces executable research plans.
- **SearchAgent evaluation**: reviews query construction, tool selection, evidence coverage, information quality, and result usefulness.
- **Report evaluation**: batch-scores `.docx` or JSON investment reports and produces detailed JSON, summary CSV, logs, and Markdown reports.
- **Sample data and historical outputs**: includes sample payloads, query maps, benchmark documents, and previous evaluation runs for reproducibility.

## Repository Structure

```text
Investment Agent Evaluation/
├── Plan&Search  V2/
│   ├── plan_agent V2/      # PlanAgent evaluator, prompt template, sample data
│   └── search_agent V2/    # SearchAgent evaluator, prompt template, sample data
├── Report_eval/            # Report evaluation script
├── Report analysis/        # Historical report evaluation outputs
├── Plan&Search Results/    # Historical plan/search evaluation outputs
├── 报告评测集/             # Report benchmark set
├── 评测集/                 # General evaluation set
└── *.md                    # Evaluation prompts and notes
```

## Setup

Python 3.10+ is recommended.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install openai jinja2 pandas python-docx
```

For OpenAI-compatible model calls, set:

```powershell
$env:OPENAI_API_KEY="your_api_key"
# Optional
$env:OPENAI_BASE_URL="https://api.example.com/v1"
$env:EVAL_MODEL="gpt-4.1"
```

## Quick Start

### Evaluate PlanAgent

```powershell
cd "Plan&Search  V2\plan_agent V2"
python eval_plan_agent.py -f eval_data\sample1.json
python eval_plan_agent.py -d eval_data -o eval_result
```

### Evaluate SearchAgent

```powershell
cd "Plan&Search  V2\search_agent V2"
python eval_search_agent.py -f eval_data\sample1.json
python eval_search_agent.py -d eval_data -o eval_result
```

### Evaluate Reports

```powershell
python Report_eval\eval_report.py -d Report_eval\eval_data -o "Report analysis"
python Report_eval\eval_report.py -d Report_eval\eval_data --query-map Report_eval\query_map.sample.csv
```

## Inputs and Outputs

Typical inputs:

- Agent run snapshot JSON
- Investment report `.docx`
- Query maps in `.csv`, `.json`, or `.jsonl`
- Prompt templates in `.md` or `.j2`

Typical outputs:

- Detailed evaluation JSON
- Summary score CSV
- Analysis log
- Markdown evaluation report

## Use Cases

- Prompt iteration for financial research agents
- Regression testing for planning and search workflows
- Quality review for investment research reports
- A/B testing across prompts, model versions, or agent implementations

## Disclaimer

This repository provides evaluation tooling and sample data only. It is not investment advice. Evaluation results depend on the input data, prompts, and selected model, and should be reviewed by humans before production use.
