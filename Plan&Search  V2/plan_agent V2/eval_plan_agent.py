#!/usr/bin/env python3
"""
PlanAgent 评测脚本
用于评估投研多智能体系统中 PlanAgent 生成的研究计划质量
支持批量评测和单个评测，输出详细的评分报告

数据格式说明（sample1.json格式）：
- data.userQuery: 用户查询
- data.snapshotState.taskList: 任务列表
  - type="work_result" 中的 plan 字段: 计划列表
  - workResults 中 tool="think" 的 data[].content: thoughts（思考过程）
  - workResults 中 tool="search" 的相关信息: 搜索工具调用
"""

import os
import sys
import json
import re
import csv
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Union
from openai import OpenAI
from jinja2 import Template


# ============================================================
# 全局配置 / Global Configuration
# ============================================================

# OpenAI API配置
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

# 模型配置
MODEL_NAME = "deepseek-v3.2-exp-thinking"

# 生成参数
TEMPERATURE = 0.2
MAX_TOKENS = 16384

# 路径配置
DATA_DIR = "eval_data"           # 待评测数据目录
RESULT_DIR = "eval_result"       # 结果输出目录
PROMPT_TEMPLATE = "eval_plan_agent.j2"  # Prompt模板文件

# 评测维度权重
DIMENSION_WEIGHTS = {
    'task_understanding': 0.20,
    'time_planning': 0.15,
    'structural_planning': 0.20,
    'subtask_quality': 0.25,
    'compliance': 0.10,
    'overall_quality': 0.10
}

# ============================================================


class PlanAgentEvaluator:
    """PlanAgent 研究计划评测器"""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        data_dir: Optional[str] = None,
        result_dir: Optional[str] = None,
        template_path: Optional[str] = None
    ):
        """
        初始化评测器
        
        Args:
            api_key: OpenAI API密钥
            base_url: API基础URL
            model: 使用的模型名称
            data_dir: 待评测数据目录
            result_dir: 结果输出目录
            template_path: Prompt模板路径
        """
        # API配置
        self.api_key = api_key or OPENAI_API_KEY
        self.base_url = base_url or OPENAI_BASE_URL
        self.model = model or MODEL_NAME
        
        if not self.api_key or self.api_key == 'your-api-key-here':
            raise ValueError("请设置 OPENAI_API_KEY 环境变量或在代码中配置API密钥")
        
        # 初始化 OpenAI 客户端
        client_kwargs = {"api_key": self.api_key}
        if self.base_url:
            client_kwargs["base_url"] = self.base_url
        self.client = OpenAI(**client_kwargs)
        
        # 路径配置
        self.script_dir = Path(__file__).parent
        self.data_dir = Path(data_dir) if data_dir else self.script_dir / DATA_DIR
        self.result_dir = Path(result_dir) if result_dir else self.script_dir / RESULT_DIR
        self.template_path = Path(template_path) if template_path else self.script_dir / PROMPT_TEMPLATE
        
        # 确保目录存在
        self.result_dir.mkdir(parents=True, exist_ok=True)
        
        # 加载Prompt模板
        self.template = self._load_template()
        
        # 打印配置信息
        self._print_config()
    
    def _print_config(self):
        """打印配置信息"""
        print("=" * 60)
        print("PlanAgent 评测工具 / PlanAgent Evaluator")
        print("=" * 60)
        print(f"配置信息:")
        print(f"  模型 / Model: {self.model}")
        print(f"  API端点 / API Endpoint: {self.base_url}")
        print(f"  数据目录 / Data Dir: {self.data_dir}")
        print(f"  结果目录 / Result Dir: {self.result_dir}")
        print(f"  模板路径 / Template: {self.template_path}")
        print()
    
    def _load_template(self) -> Template:
        """加载Jinja2模板"""
        if not self.template_path.exists():
            raise FileNotFoundError(f"模板文件不存在: {self.template_path}")
        
        with open(self.template_path, 'r', encoding='utf-8') as f:
            return Template(f.read())
    
    def load_eval_data(self, file_path: Union[str, Path]) -> Dict:
        """
        加载评测数据文件
        
        Args:
            file_path: JSON数据文件路径
            
        Returns:
            解析后的数据字典
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"数据文件不存在: {file_path}")
        
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 移除BOM
        content = content.lstrip('\ufeff')
        
        # 移除开头的注释行（以//开头的行）
        lines = content.split('\n')
        clean_lines = []
        for line in lines:
            stripped = line.strip()
            # 跳过纯注释行
            if stripped.startswith('//'):
                continue
            clean_lines.append(line)
        content = '\n'.join(clean_lines)
        
        # 使用 strict=False 允许字符串中的控制字符
        try:
            return json.loads(content, strict=False)
        except json.JSONDecodeError as e:
            print(f"  JSON解析失败(strict=False): {e}")
        
        # 如果还是失败，尝试移除所有不可见控制字符
        # 保留换行和制表符以维持JSON结构
        cleaned = []
        for char in content:
            code = ord(char)
            # 保留：换行(10)、回车(13)、制表符(9)、以及>=32的可打印字符
            if code == 9 or code == 10 or code == 13 or code >= 32:
                cleaned.append(char)
        content = ''.join(cleaned)
        
        return json.loads(content, strict=False)
    
    def _extract_plan_number(self, plan_text: str) -> int:
        """
        从计划文本中提取编号
        
        Args:
            plan_text: 计划文本，如 "1. 构建寒武纪..."
            
        Returns:
            计划编号，如 1
        """
        match = re.match(r'^(\d+)\.', plan_text.strip())
        if match:
            return int(match.group(1))
        return 0
    
    def extract_plan_info(self, data: Dict) -> Dict:
        """
        从评测数据中提取计划相关信息
        
        数据格式（sample1.json）：
        - data.userQuery: 用户查询
        - data.snapshotState.taskList: 任务列表
          - type="todo_list_v2" 中的 planList 字段: 完整的计划列表（含主任务plan和子任务steps）
          - type="work_result" 中的 plan 字段: 计划执行结果（备用）
          - workResults 中 tool="think" 的 data[].content 作为 thoughts
        
        Args:
            data: 原始数据字典
            
        Returns:
            包含query, plan, thoughts的字典
        """
        result = {
            'query': '',
            'plan': '',
            'thoughts': '',
            'metadata': {}
        }
        
        # 提取根级别的数据
        root_data = data.get('data', {})
        
        # 提取userQuery作为query
        result['query'] = root_data.get('userQuery', '')
        
        # 提取snapshotState中的数据
        snapshot_state = root_data.get('snapshotState', {})
        
        # 构建metadata
        result['metadata'] = {
            'runId': root_data.get('runId', ''),
            'projectId': snapshot_state.get('projectId', ''),
            'id': snapshot_state.get('id', ''),
            'query': result['query'],
            'runStatus': root_data.get('runStatus', '')
        }
        
        # 提取taskList
        task_list = snapshot_state.get('taskList', [])
        
        # 优先从 todo_list_v2 中提取完整的 planList（含层级结构）
        full_plan_list = []
        thoughts_dict = {}  # 使用字典按编号存储thoughts
        
        for task in task_list:
            task_type = task.get('type', '')
            
            # 优先从 todo_list_v2 类型中提取完整的 planList（含 plan 和 steps）
            if task_type == 'todo_list_v2':
                plan_list_data = task.get('planList', [])
                for plan_item in plan_list_data:
                    plan_text = plan_item.get('plan', '')
                    steps = plan_item.get('steps', [])
                    
                    if plan_text:
                        # 添加主任务
                        full_plan_list.append(plan_text)
                        
                        # 添加子任务（steps）
                        for step in steps:
                            step_task = step.get('task', '')
                            if step_task:
                                full_plan_list.append(f"  {step_task}")  # 缩进表示层级
            
            # 从 work_result 类型中提取 thoughts（思考链）
            elif task_type == 'work_result':
                plan_text = task.get('plan', '')
                if plan_text:
                    # 获取计划编号（从plan字段中提取，如"1. ..."中的1）
                    plan_number = self._extract_plan_number(plan_text)
                    
                    # 从 workResults 中提取 think 内容作为该计划对应的thoughts
                    work_results = task.get('workResults', [])
                    think_contents = []
                    for work_result in work_results:
                        if work_result.get('tool') == 'think':
                            think_data = work_result.get('data', [])
                            for item in think_data:
                                content = item.get('content', '')
                                if content:
                                    think_contents.append(content)
                    
                    if think_contents and plan_number > 0:
                        thoughts_dict[plan_number] = ' '.join(think_contents)
        
        # 如果从 todo_list_v2 中提取到了完整计划，则使用它
        # 否则回退到从 work_result 中提取（保持兼容性）
        if full_plan_list:
            result['plan'] = '\n'.join(full_plan_list)
        else:
            # 回退逻辑：从 work_result 中提取（仅顶层 plan）
            fallback_plan_list = []
            for task in task_list:
                if task.get('type', '') == 'work_result':
                    plan_text = task.get('plan', '')
                    if plan_text:
                        fallback_plan_list.append(plan_text)
            result['plan'] = '\n'.join(fallback_plan_list)
        
        # 组合thoughts
        thoughts_text = []
        for thought_id in sorted(thoughts_dict.keys()):
            thought_content = thoughts_dict[thought_id]
            # 移除工具调用标记，保留纯思考内容
            thought_content = re.sub(r'\{#toolid:\d+\}', '', thought_content).strip()
            if thought_content:
                thoughts_text.append(f"[Thought {thought_id}] {thought_content}")
        
        result['thoughts'] = '\n\n'.join(thoughts_text)
        
        return result
    
    def build_prompt(self, plan_info: Dict) -> str:
        """
        构建评测Prompt
        
        Args:
            plan_info: 计划信息字典
            
        Returns:
            渲染后的Prompt字符串
        """
        return self.template.render(
            query=plan_info['query'],
            plan=plan_info['plan'],
            thoughts=plan_info.get('thoughts', '')
        )
    
    def call_llm(self, prompt: str) -> str:
        """
        调用LLM进行评测
        
        Args:
            prompt: 评测Prompt
            
        Returns:
            LLM返回的评测结果
        """
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": "你是一位专业的投研系统评测专家，请严格按照评测标准进行评估。"
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=TEMPERATURE,
            max_tokens=MAX_TOKENS
        )
        
        return response.choices[0].message.content
    
    def extract_scores(self, content: str) -> Optional[Dict]:
        """
        从LLM返回结果中提取评分JSON
        
        Args:
            content: LLM返回的完整内容
            
        Returns:
            评分字典或None
        """
        # 尝试从 json 代码块中提取
        json_match = re.search(r'```json\s*\n(.*?)\n```', content, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError as e:
                print(f"  警告: JSON解析失败 - {e}")
        
        # 尝试直接从内容中提取 JSON
        try:
            start = content.find('{')
            end = content.rfind('}')
            if start != -1 and end != -1 and end > start:
                json_str = content[start:end+1]
                return json.loads(json_str)
        except json.JSONDecodeError:
            pass
        
        return None
    
    def extract_analysis(self, content: str) -> str:
        """
        从LLM返回结果中提取分析部分
        
        Args:
            content: LLM返回的完整内容
            
        Returns:
            分析部分文本
        """
        json_match = re.search(r'```json\s*\n', content)
        if json_match:
            return content[:json_match.start()].strip()
        return content.strip()
    
    def calculate_weighted_score(self, scores: Dict) -> float:
        """
        计算加权总分
        
        Args:
            scores: 评分字典
            
        Returns:
            加权总分
        """
        total = 0.0
        for dim, weight in DIMENSION_WEIGHTS.items():
            if dim in scores and 'dimension_score' in scores[dim]:
                total += scores[dim]['dimension_score'] * weight
        return round(total, 2)
    
    def get_grade(self, score: float) -> str:
        """
        根据分数返回等级
        
        Args:
            score: 加权总分
            
        Returns:
            等级字符串
        """
        if score >= 4.5:
            return 'A'
        elif score >= 4.0:
            return 'B'
        elif score >= 3.0:
            return 'C'
        elif score >= 2.0:
            return 'D'
        else:
            return 'E'
    
    def evaluate_single(self, data: Union[str, Path, Dict], verbose: bool = True) -> Dict:
        """
        评测单个计划
        
        Args:
            data: 数据文件路径或数据字典
            verbose: 是否打印详细信息
            
        Returns:
            评测结果字典
        """
        # 加载数据
        if isinstance(data, (str, Path)):
            if verbose:
                print(f"加载数据文件: {data}")
            data = self.load_eval_data(data)
        
        # 提取计划信息
        plan_info = self.extract_plan_info(data)
        
        if verbose:
            print(f"  查询: {plan_info['query'][:100]}...")
            print(f"  计划条目数: {len(plan_info['plan'].split(chr(10)))}")
        
        # 构建Prompt
        prompt = self.build_prompt(plan_info)
        
        # 调用LLM评测
        if verbose:
            print(f"  正在调用 {self.model} 进行评测...")
        
        llm_response = self.call_llm(prompt)
        
        # 提取评分和分析
        scores = self.extract_scores(llm_response)
        analysis = self.extract_analysis(llm_response)
        
        # 构建结果
        result = {
            'metadata': plan_info.get('metadata', {}),
            'query': plan_info['query'],
            'plan': plan_info['plan'],
            'analysis': analysis,
            'scores': scores,  # 可能为None
            'raw_response': llm_response
        }
        
        # 补充计算加权总分
        if scores:
            calculated_score = self.calculate_weighted_score(scores)
            result['calculated_weighted_score'] = calculated_score
            result['calculated_grade'] = self.get_grade(calculated_score)
            
            if verbose:
                print(f"  ✓ 评测完成")
                print(f"    加权总分: {calculated_score}")
                print(f"    等级: {result['calculated_grade']}")
                if 'summary' in scores:
                    print(f"    摘要: {scores['summary']}")
        else:
            # 当scores为None时，设置默认值，避免后续处理报错
            result['calculated_weighted_score'] = None
            result['calculated_grade'] = None
            if verbose:
                print("  ⚠ 警告: 无法提取评分JSON")
        
        return result
    
    def evaluate_batch(self, data_files: Optional[List[str]] = None) -> List[Dict]:
        """
        批量评测多个计划
        
        Args:
            data_files: 数据文件路径列表，为None时扫描data_dir
            
        Returns:
            评测结果列表
        """
        # 获取待评测文件
        if data_files is None:
            if not self.data_dir.exists():
                print(f"错误: 数据目录不存在 - {self.data_dir}")
                return []
            
            data_files = sorted(self.data_dir.glob("*.json"))
            if not data_files:
                print(f"错误: 数据目录中没有JSON文件 - {self.data_dir}")
                return []
        
        print(f"找到 {len(data_files)} 个待评测文件")
        print()
        
        results = []
        
        for i, file_path in enumerate(data_files, 1):
            print("-" * 40)
            print(f"正在评测 [{i}/{len(data_files)}]: {Path(file_path).name}")
            
            try:
                result = self.evaluate_single(file_path, verbose=True)
                result['file_path'] = str(file_path)
                results.append(result)
            except Exception as e:
                print(f"  ✗ 评测失败: {e}")
                import traceback
                traceback.print_exc()
                results.append({
                    'file_path': str(file_path),
                    'error': str(e)
                })
            
            print()
        
        return results
    
    def save_results(self, results: List[Dict], output_prefix: str = "eval"):
        """
        保存评测结果
        
        Args:
            results: 评测结果列表
            output_prefix: 输出文件前缀
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # 保存详细JSON结果
        json_path = self.result_dir / f"{output_prefix}_detail_{timestamp}.json"
        with open(json_path, 'w', encoding='utf-8') as f:
            # 移除raw_response以减小文件大小
            results_clean = []
            for r in results:
                r_clean = {k: v for k, v in r.items() if k != 'raw_response'}
                results_clean.append(r_clean)
            json.dump(results_clean, f, ensure_ascii=False, indent=2)
        print(f"详细结果已保存: {json_path}")
        
        # 保存CSV汇总
        csv_path = self.result_dir / f"{output_prefix}_summary_{timestamp}.csv"
        self._save_csv_summary(results, csv_path)
        print(f"汇总结果已保存: {csv_path}")
        
        # 保存分析日志
        log_path = self.result_dir / f"{output_prefix}_analysis_{timestamp}.log"
        self._save_analysis_log(results, log_path)
        print(f"分析日志已保存: {log_path}")
        
        return {
            'json_path': str(json_path),
            'csv_path': str(csv_path),
            'log_path': str(log_path)
        }
    
    def _save_csv_summary(self, results: List[Dict], csv_path: Path):
        """保存CSV汇总"""
        headers = [
            'file', 'query', 'weighted_score', 'grade',
            # 各维度得分
            'task_understanding', 'time_planning', 'structural_planning',
            'subtask_quality', 'compliance', 'overall_quality',
            # 详细子项（任务理解）
            'query_comprehension', 'time_intent_parsing', 'scope_identification',
            'implicit_requirement', 'risk_point_awareness',
            # 详细子项（时间规划）
            'disclosure_cycle', 'time_format_compliance', 'fiscal_year_handling',
            'time_window_rationality', 'multi_entity_alignment',
            # 详细子项（结构化规划）
            'hierarchy_clarity', 'search_task_allocation', 'multi_entity_decomposition',
            'data_processing_closure', 'writer_uniqueness',
            # 详细子项（子任务设计）
            'entity_annotation', 'ticker_accuracy', 'information_specificity',
            'time_constraint_clarity', 'executability', 'granularity', 'task_support',
            # 详细子项（合规性）
            'no_sensitive_words', 'numbering_format', 'json_structure', 'change_plan_judgment',
            # 详细子项（整体质量）
            'coverage', 'redundancy_control', 'analysis_depth', 'consistency',
            # 摘要
            'summary'
        ]
        
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            
            for r in results:
                if 'error' in r:
                    writer.writerow([r.get('file_path', 'N/A'), 'ERROR', 'N/A', 'N/A'] + ['N/A'] * (len(headers) - 4))
                    continue
                
                # 确保scores不为None，如果为None则使用空字典
                scores = r.get('scores') or {}
                
                # 安全获取各维度的字典，确保即使scores中没有该维度也不会报错
                task_understanding = scores.get('task_understanding') or {}
                time_planning = scores.get('time_planning') or {}
                structural_planning = scores.get('structural_planning') or {}
                subtask_quality = scores.get('subtask_quality') or {}
                compliance = scores.get('compliance') or {}
                overall_quality = scores.get('overall_quality') or {}
                
                row = [
                    Path(r.get('file_path', '')).name if r.get('file_path') else 'N/A',
                    r.get('query', '')[:100],
                    r.get('calculated_weighted_score', 'N/A'),
                    r.get('calculated_grade', 'N/A'),
                    # 各维度得分
                    task_understanding.get('dimension_score', 'N/A'),
                    time_planning.get('dimension_score', 'N/A'),
                    structural_planning.get('dimension_score', 'N/A'),
                    subtask_quality.get('dimension_score', 'N/A'),
                    compliance.get('dimension_score', 'N/A'),
                    overall_quality.get('dimension_score', 'N/A'),
                    # 任务理解子项
                    task_understanding.get('query_comprehension', 'N/A'),
                    task_understanding.get('time_intent_parsing', 'N/A'),
                    task_understanding.get('scope_identification', 'N/A'),
                    task_understanding.get('implicit_requirement', 'N/A'),
                    task_understanding.get('risk_point_awareness', 'N/A'),
                    # 时间规划子项
                    time_planning.get('disclosure_cycle', 'N/A'),
                    time_planning.get('time_format_compliance', 'N/A'),
                    time_planning.get('fiscal_year_handling', 'N/A'),
                    time_planning.get('time_window_rationality', 'N/A'),
                    time_planning.get('multi_entity_alignment', 'N/A'),
                    # 结构化规划子项
                    structural_planning.get('hierarchy_clarity', 'N/A'),
                    structural_planning.get('search_task_allocation', 'N/A'),
                    structural_planning.get('multi_entity_decomposition', 'N/A'),
                    structural_planning.get('data_processing_closure', 'N/A'),
                    structural_planning.get('writer_uniqueness', 'N/A'),
                    # 子任务设计子项
                    subtask_quality.get('entity_annotation', 'N/A'),
                    subtask_quality.get('ticker_accuracy', 'N/A'),
                    subtask_quality.get('information_specificity', 'N/A'),
                    subtask_quality.get('time_constraint_clarity', 'N/A'),
                    subtask_quality.get('executability', 'N/A'),
                    subtask_quality.get('granularity', 'N/A'),
                    subtask_quality.get('task_support', 'N/A'),
                    # 合规性子项
                    compliance.get('no_sensitive_words', 'N/A'),
                    compliance.get('numbering_format', 'N/A'),
                    compliance.get('json_structure', 'N/A'),
                    compliance.get('change_plan_judgment', 'N/A'),
                    # 整体质量子项
                    overall_quality.get('coverage', 'N/A'),
                    overall_quality.get('redundancy_control', 'N/A'),
                    overall_quality.get('analysis_depth', 'N/A'),
                    overall_quality.get('consistency', 'N/A'),
                    # 摘要
                    scores.get('summary', 'N/A')
                ]
                writer.writerow(row)
    
    def _save_analysis_log(self, results: List[Dict], log_path: Path):
        """保存分析日志"""
        with open(log_path, 'w', encoding='utf-8') as f:
            f.write(f"PlanAgent 评测报告\n")
            f.write(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"评测模型: {self.model}\n")
            f.write(f"评测数量: {len(results)}\n")
            f.write("=" * 80 + "\n\n")
            
            for i, r in enumerate(results, 1):
                f.write(f"{'='*80}\n")
                f.write(f"评测报告 #{i}\n")
                f.write(f"文件: {r.get('file_path', 'N/A')}\n")
                f.write(f"{'='*80}\n\n")
                
                if 'error' in r:
                    f.write(f"评测失败: {r['error']}\n\n")
                    continue
                
                f.write(f"【用户查询】\n{r.get('query', 'N/A')}\n\n")
                f.write(f"【研究计划】\n{r.get('plan', 'N/A')}\n\n")
                f.write(f"【评测分析】\n{r.get('analysis', 'N/A')}\n\n")
                
                # 确保scores不为None
                scores = r.get('scores') or {}
                f.write(f"【评测结果】\n")
                f.write(f"  加权总分: {r.get('calculated_weighted_score', 'N/A')}\n")
                f.write(f"  等级: {r.get('calculated_grade', 'N/A')}\n")
                f.write(f"  摘要: {scores.get('summary', 'N/A')}\n\n")
                
                if 'top_issues' in scores:
                    f.write(f"【主要问题】\n")
                    for issue in scores['top_issues']:
                        f.write(f"  - {issue}\n")
                    f.write("\n")
                
                if 'improvement_suggestions' in scores:
                    f.write(f"【改进建议】\n")
                    for suggestion in scores['improvement_suggestions']:
                        f.write(f"  - {suggestion}\n")
                    f.write("\n")
                
                f.write("\n")
    
    def run_evaluation(self, data_files: Optional[List[str]] = None):
        """
        运行完整评测流程
        
        Args:
            data_files: 可选的数据文件列表
        """
        # 批量评测
        results = self.evaluate_batch(data_files)
        
        if not results:
            print("没有评测结果")
            return
        
        # 保存结果
        print("-" * 40)
        output_paths = self.save_results(results)
        
        # 打印汇总统计
        print()
        print("=" * 60)
        print("评测汇总")
        print("=" * 60)
        
        # 过滤时也要检查calculated_weighted_score不为None
        valid_results = [r for r in results if 'error' not in r and r.get('calculated_weighted_score') is not None]
        if valid_results:
            scores = [r['calculated_weighted_score'] for r in valid_results]
            grades = [r['calculated_grade'] for r in valid_results]
            
            print(f"  成功评测: {len(valid_results)}/{len(results)}")
            print(f"  平均分: {sum(scores)/len(scores):.2f}")
            print(f"  最高分: {max(scores)}")
            print(f"  最低分: {min(scores)}")
            print(f"  等级分布: A={grades.count('A')}, B={grades.count('B')}, C={grades.count('C')}, D={grades.count('D')}, E={grades.count('E')}")
        else:
            # 当没有有效评测结果时给出提示
            print(f"  成功评测: 0/{len(results)}")
            print(f"  ⚠ 警告: 所有评测均未能成功提取评分JSON")
            print(f"  建议: 检查模型输出格式是否符合预期，或尝试更换模型")
        
        print()
        print("✓ 评测完成")
        
        return results


def main():
    """主入口"""
    parser = argparse.ArgumentParser(
        description="PlanAgent 研究计划评测工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 评测单个文件
  python eval_plan_agent.py -f eval_data/sample1.json
  
  # 批量评测目录下所有文件
  python eval_plan_agent.py -d eval_data/
  
  # 指定模型和API
  python eval_plan_agent.py -d eval_data/ --model gpt-4o --api-key YOUR_KEY
  
  # 使用环境变量配置
  export OPENAI_API_KEY=your-key
  export OPENAI_BASE_URL=https://api.openai.com/v1
  export EVAL_MODEL=gpt-4o
  python eval_plan_agent.py -d eval_data/

数据文件格式 (sample1.json):
  {
    "data": {
      "userQuery": "分析一下寒武纪",
      "snapshotState": {
        "taskList": [
          {
            "type": "work_result",
            "plan": "1. 构建寒武纪(688256.SH)的投资分析框架...",
            "workResults": [
              {"tool": "think", "data": [{"content": "思考内容..."}]},
              {"tool": "search", "toolName": "fin_data_search", "data": [...]}
            ]
          }
        ]
      }
    }
  }
        """
    )
    
    parser.add_argument(
        '-f', '--file',
        type=str,
        help='单个评测数据文件路径'
    )
    
    parser.add_argument(
        '-d', '--data-dir',
        type=str,
        default=DATA_DIR,
        help=f'评测数据目录 (默认: {DATA_DIR})'
    )
    
    parser.add_argument(
        '-o', '--output-dir',
        type=str,
        default=RESULT_DIR,
        help=f'结果输出目录 (默认: {RESULT_DIR})'
    )
    
    parser.add_argument(
        '-t', '--template',
        type=str,
        default=PROMPT_TEMPLATE,
        help=f'Prompt模板文件路径 (默认: {PROMPT_TEMPLATE})'
    )
    
    parser.add_argument(
        '--model',
        type=str,
        default=None,
        help='评测使用的模型 (默认: 从环境变量EVAL_MODEL读取或gpt-4o)'
    )
    
    parser.add_argument(
        '--api-key',
        type=str,
        default=None,
        help='OpenAI API密钥 (默认: 从环境变量OPENAI_API_KEY读取)'
    )
    
    parser.add_argument(
        '--base-url',
        type=str,
        default=None,
        help='API基础URL (默认: 从环境变量OPENAI_BASE_URL读取)'
    )
    
    args = parser.parse_args()
    
    try:
        # 初始化评测器
        evaluator = PlanAgentEvaluator(
            api_key=args.api_key,
            base_url=args.base_url,
            model=args.model,
            data_dir=args.data_dir,
            result_dir=args.output_dir,
            template_path=args.template
        )
        
        # 运行评测
        if args.file:
            # 评测单个文件
            result = evaluator.evaluate_single(args.file, verbose=True)
            # 保存单个结果
            evaluator.save_results([result], output_prefix="eval_single")
        else:
            # 批量评测
            evaluator.run_evaluation()
        
    except KeyboardInterrupt:
        print("\n\n用户中断")
        sys.exit(1)
    except Exception as e:
        print(f"\n错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
