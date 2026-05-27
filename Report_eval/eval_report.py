#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Report (article) evaluator - LLM-as-Judge

Input:
  - Preferred: .docx files + user query
  - Optional backward-compatible: .json with user_instruction/article_text

For .docx, query source priority:
  1) query map (--query-map)
  2) sidecar file: <same_stem>.query.txt
  3) --default-query

Output (per run, under result root directory):
  - report_eval_detail_<ts>.json
  - report_eval_summary_<ts>.csv
  - report_eval_report_<ts>.md
  - report_eval_analysis_<ts>.log
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

try:
    from openai import OpenAI
except Exception as e:  # pragma: no cover
    OpenAI = None  # type: ignore[assignment]
    _OPENAI_IMPORT_ERROR = e
else:
    _OPENAI_IMPORT_ERROR = None


DEFAULT_MODEL = os.getenv("EVAL_MODEL", "gpt-4o")
DEFAULT_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")


def _now_ts() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _safe_float(x: Any) -> Optional[float]:
    try:
        if x is None:
            return None
        return float(x)
    except Exception:
        return None


def _extract_json_from_text(content: str) -> Optional[Dict[str, Any]]:
    """
    Extract a JSON object from model output.
    Supports:
      - ```json ... ```
      - first {...last} block
    """
    fenced = re.search(r"```json\s*\n(.*?)\n```", content, re.DOTALL | re.IGNORECASE)
    if fenced:
        try:
            return json.loads(fenced.group(1))
        except json.JSONDecodeError:
            pass

    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = content[start : end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            return None
    return None


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _strip_urls(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"www\.\S+", "", text, flags=re.IGNORECASE)
    return _normalize_text(text)


def _xml_local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def extract_docx_text(path: Path, *, strip_urls: bool = True) -> str:
    """
    Extract human-readable text from .docx without external dependencies.
    This includes paragraphs and table rows, while skipping media binaries.
    """
    try:
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
    except Exception as e:
        raise ValueError(f"failed to read docx body: {path}: {e}") from e

    try:
        root = ET.fromstring(xml_bytes)
    except Exception as e:
        raise ValueError(f"invalid document.xml in docx: {path}: {e}") from e

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    body = root.find("w:body", ns)
    if body is None:
        return ""

    lines: List[str] = []
    for child in body:
        local = _xml_local_name(child.tag)
        if local == "p":
            parts = [t.text for t in child.findall(".//w:t", ns) if t.text]
            line = _normalize_text("".join(parts))
            if line:
                lines.append(line)
        elif local == "tbl":
            for tr in child.findall(".//w:tr", ns):
                cells: List[str] = []
                for tc in tr.findall("./w:tc", ns):
                    parts = [t.text for t in tc.findall(".//w:t", ns) if t.text]
                    cell_text = _normalize_text("".join(parts))
                    if cell_text:
                        cells.append(cell_text)
                if cells:
                    lines.append(" | ".join(cells))

    cleaned: List[str] = []
    prev = ""
    for line in lines:
        text = _strip_urls(line) if strip_urls else _normalize_text(line)
        if not text:
            continue
        if text == prev:
            continue
        cleaned.append(text)
        prev = text
    return "\n".join(cleaned).strip()


def build_structured_input(payload: Dict[str, Any]) -> str:
    user_instruction = (payload.get("user_instruction") or "").strip()
    article_text = (payload.get("article_text") or "").strip()
    task_background = (payload.get("task_background") or "").strip()
    key_data_points = payload.get("key_data_points")

    if not user_instruction:
        raise ValueError("missing required field: user_instruction")
    if not article_text:
        raise ValueError("missing required field: article_text")

    blocks: List[str] = []
    blocks.append("【用户指令】\n" + user_instruction)

    if task_background:
        blocks.append("【任务背景】\n" + task_background)

    if key_data_points:
        if isinstance(key_data_points, list):
            lines = "\n".join(f"- {str(x).strip()}" for x in key_data_points if str(x).strip())
        else:
            lines = str(key_data_points).strip()
        if lines:
            blocks.append("【关键数据要点】\n" + lines)

    blocks.append("【评测范围约束】\n本次自动评测仅基于可提取文本，不评估图片/图表视觉质量（该部分由人工评估）。")
    blocks.append("【投研智能体文章输出】\n" + article_text)
    return "\n\n".join(blocks).strip() + "\n"


def load_json_input(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(_read_text(path))
    except Exception as e:
        raise ValueError(f"invalid json: {path}: {e}") from e

    if not isinstance(data, dict):
        raise ValueError(f"json root must be an object: {path}")
    return data


def load_query_map(path: Optional[Path]) -> Dict[str, str]:
    """
    Support query-map in .json / .jsonl / .csv.
    Key can be either file name (a.docx) or stem (a).
    """
    if path is None:
        return {}
    if not path.exists():
        raise ValueError(f"query map not found: {path}")

    mapping: Dict[str, str] = {}

    def put_key(key: str, value: str) -> None:
        v = value.strip()
        if not key or not v:
            return
        k = key.strip().lower()
        mapping[k] = v
        mapping[Path(k).stem] = v

    suffix = path.suffix.lower()
    if suffix == ".json":
        obj = json.loads(_read_text(path))
        if not isinstance(obj, dict):
            raise ValueError("query map .json must be an object")
        for k, v in obj.items():
            put_key(str(k), str(v))
        return mapping

    if suffix == ".jsonl":
        for line in _read_text(path).splitlines():
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                continue
            key = row.get("file") or row.get("filename") or row.get("name")
            query = row.get("query") or row.get("user_query") or row.get("user_instruction")
            if key and query:
                put_key(str(key), str(query))
        return mapping

    if suffix == ".csv":
        with path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                key = row.get("file") or row.get("filename") or row.get("name")
                query = row.get("query") or row.get("user_query") or row.get("user_instruction")
                if key and query:
                    put_key(str(key), str(query))
        return mapping

    raise ValueError("query map must be one of: .json/.jsonl/.csv")


def _read_sidecar_query(docx_path: Path) -> Optional[str]:
    sidecar = docx_path.with_suffix(".query.txt")
    if not sidecar.exists():
        return None
    text = _read_text(sidecar).strip()
    return text if text else None


def _resolve_query_for_docx(
    docx_path: Path, *, query_map: Dict[str, str], default_query: Optional[str]
) -> str:
    k_name = docx_path.name.lower()
    k_stem = docx_path.stem.lower()
    if k_name in query_map:
        return query_map[k_name]
    if k_stem in query_map:
        return query_map[k_stem]

    sidecar = _read_sidecar_query(docx_path)
    if sidecar:
        return sidecar

    if default_query and default_query.strip():
        return default_query.strip()

    raise ValueError(
        f"missing user query for {docx_path.name}. "
        "Provide <same_stem>.query.txt, or --query-map, or --default-query."
    )


def build_payload_from_docx(
    path: Path, *, query_map: Dict[str, str], default_query: Optional[str], strip_urls: bool
) -> Dict[str, Any]:
    user_instruction = _resolve_query_for_docx(path, query_map=query_map, default_query=default_query)
    article_text = extract_docx_text(path, strip_urls=strip_urls)
    if not article_text:
        raise ValueError(f"docx extracted empty text: {path.name}")
    return {
        "user_instruction": user_instruction,
        "article_text": article_text,
    }


@dataclass
class EvalResult:
    file_path: str
    input_payload: Dict[str, Any]
    prompt_chars: int
    raw_response: Optional[str]
    parsed_json: Optional[Dict[str, Any]]
    error: Optional[str]

    @property
    def overall_score(self) -> Optional[float]:
        if not self.parsed_json:
            return None
        return _safe_float((self.parsed_json.get("overall_evaluation") or {}).get("overall_score"))

    @property
    def overall_level(self) -> str:
        if not self.parsed_json:
            return "N/A"
        return str((self.parsed_json.get("overall_evaluation") or {}).get("overall_level") or "N/A")

    @property
    def is_satisfied(self) -> Optional[bool]:
        if not self.parsed_json:
            return None
        v = (self.parsed_json.get("overall_evaluation") or {}).get("is_user_need_satisfied")
        if isinstance(v, bool):
            return v
        return None


class ReportEvaluator:
    def __init__(
        self,
        *,
        api_key: Optional[str],
        base_url: str,
        model: str,
        prompt_path: Path,
        temperature: float,
        max_tokens: int,
    ):
        if OpenAI is None:  # pragma: no cover
            raise RuntimeError(f"openai sdk import failed: {_OPENAI_IMPORT_ERROR}")

        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise ValueError("missing API key: set OPENAI_API_KEY or pass --api-key")

        self.base_url = base_url
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.prompt_template = _read_text(prompt_path)

        client_kwargs: Dict[str, Any] = {"api_key": self.api_key}
        if self.base_url:
            client_kwargs["base_url"] = self.base_url
        self.client = OpenAI(**client_kwargs)

    def build_prompt(self, payload: Dict[str, Any]) -> str:
        structured_input = build_structured_input(payload)
        # Keep prompt file as-is; append the structured input expected by the prompt.
        return (self.prompt_template.rstrip() + "\n\n" + structured_input).strip() + "\n"

    def call_llm(self, prompt: str) -> str:
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": "请用中文完成评测分析，并严格只输出一个JSON对象（JSON外不要有任何文字）。",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        return resp.choices[0].message.content or ""

    def evaluate_one(self, source_path: Path, payload: Dict[str, Any]) -> EvalResult:
        try:
            prompt = self.build_prompt(payload)
            raw = self.call_llm(prompt)
            parsed = _extract_json_from_text(raw)
            err = None if parsed else "failed_to_extract_json"
            return EvalResult(
                file_path=str(source_path),
                input_payload=payload,
                prompt_chars=len(prompt),
                raw_response=raw,
                parsed_json=parsed,
                error=err,
            )
        except Exception as e:
            return EvalResult(
                file_path=str(source_path),
                input_payload=payload,
                prompt_chars=0,
                raw_response=None,
                parsed_json=None,
                error=str(e),
            )


def _dim_score(parsed: Optional[Dict[str, Any]], key: str) -> Optional[float]:
    if not parsed:
        return None
    dim = (parsed.get("dimension_scores") or {}).get(key) or {}
    return _safe_float(dim.get("score"))


def _sort_key(r: EvalResult) -> Tuple[int, float, str]:
    score = r.overall_score
    if score is None:
        return (1, -1.0, r.file_path)
    return (0, -score, r.file_path)


def write_detail_json(results: List[EvalResult], out_path: Path) -> None:
    payload = []
    for r in results:
        payload.append(
            {
                "file_path": r.file_path,
                "prompt_chars": r.prompt_chars,
                "error": r.error,
                "input": r.input_payload,
                "parsed": r.parsed_json,
                "raw_response": r.raw_response,
            }
        )
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_summary_csv(results: List[EvalResult], out_path: Path) -> None:
    headers = [
        "rank",
        "file",
        "overall_score",
        "overall_level",
        "is_user_need_satisfied",
        "task_alignment",
        "data_quality",
        "citation_traceability",
        "structure_logic",
        "coverage_depth",
        "risk_analysis",
        "style_professionalism",
        "plan_consistency",
        "english_native_friendliness",
        "error",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        for idx, r in enumerate(sorted(results, key=_sort_key), 1):
            parsed = r.parsed_json
            w.writerow(
                [
                    idx,
                    Path(r.file_path).name,
                    r.overall_score if r.overall_score is not None else "",
                    r.overall_level,
                    r.is_satisfied if r.is_satisfied is not None else "",
                    _dim_score(parsed, "task_alignment") or "",
                    _dim_score(parsed, "data_quality") or "",
                    _dim_score(parsed, "citation_traceability") or "",
                    _dim_score(parsed, "structure_logic") or "",
                    _dim_score(parsed, "coverage_depth") or "",
                    _dim_score(parsed, "risk_analysis") or "",
                    _dim_score(parsed, "style_professionalism") or "",
                    _dim_score(parsed, "plan_consistency") or "",
                    _dim_score(parsed, "english_native_friendliness") or "",
                    r.error or "",
                ]
            )


def write_analysis_log(results: List[EvalResult], out_path: Path) -> None:
    lines: List[str] = []
    lines.append("Report 评测报告")
    lines.append(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"评测数量: {len(results)}")
    lines.append("=" * 80)
    lines.append("")

    for i, r in enumerate(sorted(results, key=_sort_key), 1):
        lines.append("=" * 80)
        lines.append(f"#{i} 文件: {Path(r.file_path).name}")
        lines.append("=" * 80)

        user_instruction = (r.input_payload.get("user_instruction") or "").strip()
        lines.append("【用户指令】")
        lines.append(user_instruction if user_instruction else "N/A")
        lines.append("")

        if r.error:
            lines.append(f"【错误】{r.error}")
            lines.append("")
            continue

        parsed = r.parsed_json or {}
        overall = parsed.get("overall_evaluation") or {}
        lines.append("【整体质量】")
        lines.append(f"- overall_score: {overall.get('overall_score', 'N/A')}")
        lines.append(f"- overall_level: {overall.get('overall_level', 'N/A')}")
        lines.append(f"- is_user_need_satisfied: {overall.get('is_user_need_satisfied', 'N/A')}")
        lines.append(f"- overall_comment: {overall.get('overall_comment', 'N/A')}")
        lines.append("")

        pros = overall.get("main_pros") or []
        cons = overall.get("main_cons") or []
        if pros:
            lines.append("【主要优点】")
            for x in pros[:8]:
                lines.append(f"- {x}")
            lines.append("")
        if cons:
            lines.append("【主要问题】")
            for x in cons[:12]:
                lines.append(f"- {x}")
            lines.append("")

        dim = parsed.get("dimension_scores") or {}
        if dim:
            lines.append("【维度评分】")
            for k in [
                "task_alignment",
                "data_quality",
                "citation_traceability",
                "structure_logic",
                "coverage_depth",
                "risk_analysis",
                "style_professionalism",
                "plan_consistency",
                "english_native_friendliness",
            ]:
                d = dim.get(k) or {}
                if not d:
                    continue
                lines.append(f"- {k}: {d.get('score', 'N/A')} | {d.get('comment', '')}")
            lines.append("")

        hall = parsed.get("hallucination_signals") or {}
        if hall:
            lines.append("【幻觉/高风险信号】")
            lines.append(f"- has_potential_hallucination: {hall.get('has_potential_hallucination', 'N/A')}")
            for s in (hall.get("signals") or [])[:10]:
                lines.append(f"- {s.get('risk_level', 'N/A')} | {s.get('type', 'N/A')}: {s.get('description', '')}")
            lines.append("")

        stability = parsed.get("scoring_stability") or {}
        if stability:
            lines.append("【评分稳定性】")
            lines.append(f"- confidence_level: {stability.get('confidence_level', 'N/A')}")
            for item in (stability.get("insufficient_information") or [])[:10]:
                lines.append(f"- insufficient_information: {item}")
            for item in (stability.get("score_caps_applied") or [])[:10]:
                lines.append(f"- score_caps_applied: {item}")
            lines.append("")

        sugg = parsed.get("actionable_rewrite_suggestions") or []
        if sugg:
            lines.append("【可执行优化建议】")
            for x in sugg[:20]:
                lines.append(f"- {x}")
            lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_report_md(results: List[EvalResult], out_path: Path) -> None:
    rows = sorted(results, key=_sort_key)
    lines: List[str] = []
    lines.append("# Report analysis（自动评测汇总）")
    lines.append("")
    lines.append(f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 总数：{len(results)}")
    lines.append("")
    lines.append("## 排名表")
    lines.append("")
    lines.append("| Rank | File | Overall | Level | Satisfied | Error |")
    lines.append("|---:|---|---:|---|---:|---|")
    for idx, r in enumerate(rows, 1):
        satisfied = "" if r.is_satisfied is None else ("Y" if r.is_satisfied else "N")
        overall = "" if r.overall_score is None else f"{r.overall_score:.1f}"
        lines.append(
            f"| {idx} | {Path(r.file_path).name} | {overall} | {r.overall_level} | {satisfied} | {r.error or ''} |"
        )

    lines.append("")
    lines.append("## 详细要点（Top）")
    lines.append("")
    for idx, r in enumerate(rows[:10], 1):
        lines.append(f"### #{idx} {Path(r.file_path).name}")
        if r.error:
            lines.append(f"- 错误：{r.error}")
            lines.append("")
            continue
        parsed = r.parsed_json or {}
        overall = parsed.get("overall_evaluation") or {}
        lines.append(f"- overall_score：{overall.get('overall_score', 'N/A')}")
        lines.append(f"- overall_level：{overall.get('overall_level', 'N/A')}")
        cons = overall.get("main_cons") or []
        if cons:
            lines.append("- main_cons：")
            for x in cons[:5]:
                lines.append(f"  - {x}")
        sugg = parsed.get("actionable_rewrite_suggestions") or []
        if sugg:
            lines.append("- actionable_rewrite_suggestions：")
            for x in sugg[:5]:
                lines.append(f"  - {x}")
        lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _resolve_repo_root() -> Path:
    # repo root is parent of this script's directory
    return Path(__file__).resolve().parents[1]


def _collect_input_files(data_dir: Path, input_format: str) -> List[Path]:
    if input_format == "docx":
        return sorted(data_dir.glob("*.docx"))
    if input_format == "json":
        return sorted(data_dir.glob("*.json"))

    # auto
    files = sorted(data_dir.glob("*.docx")) + sorted(data_dir.glob("*.json"))
    return sorted(files, key=lambda p: p.name.lower())


def main() -> int:
    parser = argparse.ArgumentParser(
        description="投研报告自动评测（LLM-as-Judge）。支持 docx（推荐）和 json。"
    )
    parser.add_argument(
        "-d",
        "--data-dir",
        type=str,
        default=str(_resolve_repo_root() / "report_eval" / "eval_data"),
        help="待评测数据目录（默认: report_eval/eval_data）",
    )
    parser.add_argument(
        "-o",
        "--output-root",
        type=str,
        default=str(_resolve_repo_root() / "Report analysis"),
        help='结果根目录（默认: "Report analysis"）',
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default=str(_resolve_repo_root() / "报告评测prompt.md"),
        help="评测 Prompt 文件路径（默认: 仓库根目录/报告评测prompt.md）",
    )
    parser.add_argument(
        "--input-format",
        choices=["docx", "json", "auto"],
        default="auto",
        help="输入格式（默认: auto）",
    )
    parser.add_argument(
        "--query-map",
        type=str,
        default=None,
        help="query 映射文件路径（.json/.jsonl/.csv）",
    )
    parser.add_argument(
        "--default-query",
        type=str,
        default=None,
        help="当单篇缺少 query 时使用的默认 query",
    )
    parser.add_argument(
        "--keep-urls",
        action="store_true",
        help="保留 docx 文本中的 URL（默认会去掉URL降噪）",
    )
    parser.add_argument("--model", type=str, default=DEFAULT_MODEL, help=f"评测模型（默认: {DEFAULT_MODEL}）")
    parser.add_argument(
        "--api-key",
        type=str,
        default=None,
        help="API Key（默认: 读取环境变量 OPENAI_API_KEY）",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=DEFAULT_BASE_URL,
        help=f"Base URL（默认: {DEFAULT_BASE_URL}；亦可用环境变量 OPENAI_BASE_URL）",
    )
    parser.add_argument("--temperature", type=float, default=0.2, help="采样温度（默认: 0.2）")
    parser.add_argument("--max-tokens", type=int, default=16384, help="max_tokens（默认: 16384）")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    prompt_path = Path(args.prompt)
    output_root = Path(args.output_root)

    if not data_dir.exists():
        print(f"错误: 数据目录不存在: {data_dir}")
        return 2
    if not prompt_path.exists():
        print(f"错误: Prompt 文件不存在: {prompt_path}")
        return 2

    input_files = _collect_input_files(data_dir, args.input_format)
    if not input_files:
        print(f"错误: 数据目录中没有可评测文件（format={args.input_format}）: {data_dir}")
        return 2

    query_map: Dict[str, str] = {}
    try:
        query_map = load_query_map(Path(args.query_map)) if args.query_map else {}
    except Exception as e:
        print(f"错误: query-map 读取失败: {e}")
        return 2

    ts = _now_ts()
    run_dir = output_root / f"run_{ts}"
    run_dir.mkdir(parents=True, exist_ok=True)

    detail_path = run_dir / f"report_eval_detail_{ts}.json"
    summary_path = run_dir / f"report_eval_summary_{ts}.csv"
    report_path = run_dir / f"report_eval_report_{ts}.md"
    log_path = run_dir / f"report_eval_analysis_{ts}.log"

    evaluator = ReportEvaluator(
        api_key=args.api_key,
        base_url=args.base_url,
        model=args.model,
        prompt_path=prompt_path,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
    )

    print("=" * 60)
    print("Report Evaluator")
    print("=" * 60)
    print(f"数据目录: {data_dir}")
    print(f"Prompt: {prompt_path}")
    print(f"输出目录: {run_dir}")
    print(f"模型: {args.model}")
    print(f"Base URL: {args.base_url}")
    print(f"输入格式: {args.input_format}")
    print(f"URL去噪: {not args.keep_urls}")
    print()
    print(f"待评测文件数: {len(input_files)}")
    print()

    results: List[EvalResult] = []
    for i, fp in enumerate(input_files, 1):
        print("-" * 40)
        print(f"[{i}/{len(input_files)}] {fp.name}")
        try:
            if fp.suffix.lower() == ".docx":
                payload = build_payload_from_docx(
                    fp,
                    query_map=query_map,
                    default_query=args.default_query,
                    strip_urls=not args.keep_urls,
                )
            elif fp.suffix.lower() == ".json":
                payload = load_json_input(fp)
            else:
                payload = {}
                raise ValueError(f"unsupported file type: {fp.suffix}")
        except Exception as e:
            res = EvalResult(
                file_path=str(fp),
                input_payload={},
                prompt_chars=0,
                raw_response=None,
                parsed_json=None,
                error=str(e),
            )
            results.append(res)
            print(f"  ✗ error: {res.error}")
            continue

        res = evaluator.evaluate_one(fp, payload)
        results.append(res)
        if res.error:
            print(f"  ✗ error: {res.error}")
        else:
            print(f"  ✓ overall_score: {res.overall_score}")

    write_detail_json(results, detail_path)
    write_summary_csv(results, summary_path)
    write_report_md(results, report_path)
    write_analysis_log(results, log_path)

    ok = sum(1 for r in results if not r.error)
    print()
    print("✓ 完成")
    print(f"- 成功: {ok}/{len(results)}")
    print(f"- detail: {detail_path}")
    print(f"- summary: {summary_path}")
    print(f"- report: {report_path}")
    print(f"- log: {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
