# Report Auto Evaluation v1.1

Goal: batch evaluate investment reports with LLM and generate ranked scoring + Chinese analysis.

## 1. Input

Preferred input is `.docx` in `report_eval/eval_data/`.

Each docx needs a user query. Query resolution priority:

1. `--query-map` file (`.json` / `.jsonl` / `.csv`)
2. Sidecar file with same stem: `xxx.query.txt`
3. `--default-query` (applies to all files missing query)

Example sidecar:

```text
Analyze NVIDIA's moat, earnings quality, valuation and risks.
```

Backward compatible: `.json` input is still supported:

```json
{
  "user_instruction": "....",
  "article_text": "...."
}
```

## 2. Run

Set `OPENAI_API_KEY` first (optional `OPENAI_BASE_URL`, `EVAL_MODEL`).

Default (auto mode, will scan `.docx` and `.json`):

```bash
python report_eval/eval_report.py -d report_eval/eval_data -o "Report analysis"
```

With query map:

```bash
python report_eval/eval_report.py -d report_eval/eval_data --query-map report_eval/query_map.sample.csv
```

With default query:

```bash
python report_eval/eval_report.py -d report_eval/eval_data --default-query "Analyze this report quality."
```

Keep URLs from docx text (disabled by default to reduce noisy links):

```bash
python report_eval/eval_report.py -d report_eval/eval_data --keep-urls
```

## 3. Output

Each run writes to `Report analysis/run_<timestamp>/`:

- `report_eval_detail_<ts>.json`
- `report_eval_summary_<ts>.csv`
- `report_eval_report_<ts>.md`
- `report_eval_analysis_<ts>.log`

The summary file is sorted by `overall_score` descending.

## 4. Notes

- Image/chart visual quality is intentionally excluded from auto scoring.
- The evaluator adds a scope note in prompt: text-only assessment, visual assets handled manually.
- Prompt file is still configurable via `--prompt` (default: `报告评测prompt.md`).
