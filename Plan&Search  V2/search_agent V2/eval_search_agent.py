#!/usr/bin/env python3
"""
SearchAgent 评测脚本
用于评估投研多智能体系统中 SearchAgent 的搜索执行质量
仅支持 sample1.json 数据格式

数据格式要求：
- data.userQuery: 用户查询
- data.snapshotState.taskList: 任务列表
  - type="todo_list_v2": 包含planList
  - type="work_result": 包含workResults (think/search)
"""

import os
import sys
import json
import re
import csv
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Union, Any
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
PROMPT_TEMPLATE = "eval_search_agent.j2"  # Prompt模板文件

# 评测维度权重
DIMENSION_WEIGHTS = {
    'query_construction': 0.25,
    'tool_selection': 0.15,
    'execution_efficiency': 0.15,
    'reflection_adjustment': 0.20,
    'overall_quality': 0.25
}

# 工具名称映射（新格式 -> 评测显示名称）
TOOL_NAME_MAPPING = {
    'fin_data_search': 'iFinD基础信息',
    'general_research_search': '搜索网页',
    'research_transcript_search': '纪要搜索',
    'logic_research_search': '研报逻辑检索',
}

# 反向映射（用于统计）
TOOL_TYPE_MAPPING = {
    'fin_data_search': 'fin_data',
    'general_research_search': 'general_search',
    'research_transcript_search': 'transcript',
    'logic_research_search': 'logic',
}

# ============================================================


class SearchAgentEvaluator:
    """SearchAgent 搜索执行评测器 V2 版本"""
    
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
        print("SearchAgent 评测工具 / SearchAgent Evaluator")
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
        cleaned = []
        for char in content:
            code = ord(char)
            if code == 9 or code == 10 or code == 13 or code >= 32:
                cleaned.append(char)
        content = ''.join(cleaned)
        
        return json.loads(content, strict=False)
    
    def _validate_data_format(self, data: Dict) -> bool:
        """
        验证数据格式是否为 sample1.json 格式
        
        Args:
            data: 原始数据字典
            
        Returns:
            True 表示格式正确，否则抛出异常
        """
        # 检查必要的数据结构: data.snapshotState.taskList
        if 'data' not in data or not isinstance(data.get('data'), dict):
            raise ValueError("无效的数据格式：缺少 'data' 字段。请确保使用 sample1.json 格式的数据文件。")
        
        snapshot = data['data'].get('snapshotState')
        if not snapshot or 'taskList' not in snapshot:
            raise ValueError("无效的数据格式：缺少 'data.snapshotState.taskList' 结构。请确保使用 sample1.json 格式的数据文件。")
        
        return True
    
    def _extract_plan_id(self, plan_text: str) -> int:
        """
        从plan文本中提取ID
        
        Args:
            plan_text: 如 "1. 构建寒武纪(688256.SH)的投资分析框架..."
            
        Returns:
            提取的ID数字，如 1
        """
        match = re.match(r'^(\d+)\.', plan_text.strip())
        if match:
            return int(match.group(1))
        return 0
    
    def _get_tool_display_name(self, tool_name: str) -> str:
        """
        获取工具的显示名称
        
        Args:
            tool_name: 工具名称（如 fin_data_search）
            
        Returns:
            显示名称（如 iFinD基础信息）
        """
        return TOOL_NAME_MAPPING.get(tool_name, tool_name)
    
    def _get_tool_type(self, tool_name: str) -> str:
        """
        获取工具类型
        
        Args:
            tool_name: 工具名称（如 fin_data_search）
            
        Returns:
            工具类型（如 fin_data）
        """
        return TOOL_TYPE_MAPPING.get(tool_name, 'unknown')
    
    def _extract_fin_data_rows(self, raw_data: List) -> List:
        """
        从 fin_data_search 的原始数据中深入提取纯数据行。
        
        sample1格式的嵌套结构为:
          raw_data[0]                           ← {data, query, tool}
            .data[]                             ← [{traceData: ...}, ...]
              .traceData[]                      ← [{tabName, description, source, table}]
                .table[]                        ← [{jumpType, data, data_markdown, columns, ...}]
                  .data[]                       ← ✅ 纯数据行 [{字段:值}, ...]
        
        本方法会递归深入到最底层的 data 行，丢弃 data_markdown、columns 等冗余字段
        
        如果数据已经是扁平格式（无 traceData 包装），则按原有逻辑直接返回。
        
        Args:
            raw_data: fin_data_search 工具返回的原始 data 列表
            
        Returns:
            提取后的纯数据行列表
        """
        search_data = []
        
        for item in raw_data:
            if not isinstance(item, dict):
                search_data.append(item)
                continue
            
            if 'data' in item:
                sub_items = item.get('data', [])
                if not isinstance(sub_items, list):
                    search_data.append(item)
                    continue
                
                for sub in sub_items:
                    if not isinstance(sub, dict):
                        search_data.append(sub)
                        continue
                    
                    if 'traceData' in sub:
                        # 嵌套格式: 深入 traceData → table → data
                        trace_list = sub.get('traceData', [])
                        if not isinstance(trace_list, list):
                            continue
                        for trace_item in trace_list:
                            if not isinstance(trace_item, dict) or 'table' not in trace_item:
                                continue
                            table_list = trace_item.get('table', [])
                            if not isinstance(table_list, list):
                                continue
                            for table_row in table_list:
                                if not isinstance(table_row, dict):
                                    continue
                                # 取最底层的 data 字段（纯数据行）
                                row_data = table_row.get('data', [])
                                if isinstance(row_data, list):
                                    search_data.extend(row_data)
                                else:
                                    search_data.append(row_data)
                    else:
                        # 扁平格式: sub 本身就是数据行
                        search_data.append(sub)
            
            elif 'traceData' in item:
                # 某些情况下 raw_data 直接包含 traceData
                trace_list = item.get('traceData', [])
                if not isinstance(trace_list, list):
                    search_data.append(item)
                    continue
                for trace_item in trace_list:
                    if not isinstance(trace_item, dict) or 'table' not in trace_item:
                        continue
                    table_list = trace_item.get('table', [])
                    if not isinstance(table_list, list):
                        continue
                    for table_row in table_list:
                        if not isinstance(table_row, dict):
                            continue
                        row_data = table_row.get('data', [])
                        if isinstance(row_data, list):
                            search_data.extend(row_data)
                        else:
                            search_data.append(row_data)
            else:
                # 兜底: 直接保留
                search_data.append(item)
        
        return search_data
    
    def extract_search_info(self, data: Dict) -> Dict:
        """
        从 sample1.json 格式数据中提取搜索相关信息
        
        Args:
            data: 原始数据字典
            
        Returns:
            包含query, plan, thoughts, tool_calls, search_details的字典
        """
        # 验证数据格式
        self._validate_data_format(data)
        
        result = {
            'query': '',
            'plan': '',
            'thoughts': '',
            'tool_calls': [],
            'search_details': [],
            'metadata': {}
        }
        
        # 获取snapshotState
        snapshot = data.get('data', {}).get('snapshotState', {})
        
        # 提取userQuery
        result['query'] = data.get('data', {}).get('userQuery', '') or snapshot.get('userQuery', '')
        
        # 提取metadata
        result['metadata'] = {
            'runId': data.get('data', {}).get('runId', ''),
            'projectId': snapshot.get('projectId', ''),
            'query': result['query'],
        }
        
        # 获取taskList
        task_list = snapshot.get('taskList', [])
        
        # 提取planList（从todo_list_v2类型的task中）
        plan_texts = []
        plan_list = []
        for task in task_list:
            if task.get('type') == 'todo_list_v2':
                plan_list = task.get('planList', [])
                for plan_item in plan_list:
                    plan_text = plan_item.get('plan', '')
                    if plan_text:
                        plan_texts.append(plan_text)
                        # 添加steps
                        steps = plan_item.get('steps', [])
                        for step in steps:
                            step_task = step.get('task', '')
                            if step_task:
                                plan_texts.append(f"  {step_task}")
                break
        
        result['plan'] = '\n'.join(plan_texts)
        
        # 提取thoughts和tool_calls（从work_result类型的task中）
        thoughts_list = []
        tool_calls = []
        search_details = []
        tool_id_counter = {}  # 用于生成工具ID
        
        for task in task_list:
            if task.get('type') == 'work_result':
                plan_text = task.get('plan', '')
                plan_id = self._extract_plan_id(plan_text)
                
                # 初始化该plan的工具计数器
                if plan_id not in tool_id_counter:
                    tool_id_counter[plan_id] = 0
                
                work_results = task.get('workResults', [])
                
                # 收集该step的thoughts和tool_calls
                step_thoughts = []
                step_tool_refs = []
                
                for work_item in work_results:
                    tool_type = work_item.get('tool', '')
                    
                    if tool_type == 'think':
                        # 提取思考内容
                        think_data = work_item.get('data', [])
                        for item in think_data:
                            content = item.get('content', '')
                            if content:
                                step_thoughts.append(content)
                    
                    elif tool_type == 'search':
                        # 提取搜索工具调用
                        tool_id_counter[plan_id] += 1
                        tool_id = plan_id * 100 + tool_id_counter[plan_id]
                        
                        tool_name = work_item.get('toolName', '')
                        query = work_item.get('query', '')
                        call_id = work_item.get('callId', '')
                        raw_data = work_item.get('data', [])
                        
                        # 根据工具类型处理 data 结构
                        # fin_data_search 的结构可能是:
                        #   嵌套格式: data[0].data[].traceData[].table[].data[] (需深入提取)
                        #   扁平格式: data[0].data[] 直接就是数据行
                        # 其他工具（general_research_search, research_transcript_search, logic_research_search）
                        # 的结构是 data[] 直接就是搜索结果
                        if tool_name == 'fin_data_search' and raw_data:
                            # fin_data_search: 深入提取纯数据行，去除冗余包装
                            search_data = self._extract_fin_data_rows(raw_data)
                        else:
                            # 其他工具: data 直接就是搜索结果列表
                            search_data = raw_data
                        
                        # 添加到tool_calls
                        tool_call = {
                            'tool_id': tool_id,
                            'tool': self._get_tool_display_name(tool_name),
                            'tool_name_raw': tool_name,
                            'sub_query': query,
                            'call_id': call_id,
                            'plan_id': plan_id,
                        }
                        tool_calls.append(tool_call)
                        step_tool_refs.append(f"{{#toolid:{tool_id}}}")
                        
                        # 添加到search_details
                        search_detail = {
                            'tool_id': tool_id,
                            'tool': self._get_tool_display_name(tool_name),
                            'tool_name_raw': tool_name,
                            'sub_query': query,
                            'content': search_data,
                        }
                        search_details.append(search_detail)
                
                # 组装该step的thought
                if step_thoughts or step_tool_refs:
                    thought_text = '\n'.join(step_thoughts)
                    if step_tool_refs:
                        thought_text += ' ' + ' '.join(step_tool_refs)
                    thoughts_list.append({
                        'id': plan_id,
                        'text': thought_text
                    })
        
        # 格式化thoughts
        if thoughts_list:
            thoughts_text = []
            for t in thoughts_list:
                thought_id = t.get('id', '')
                thought_text = t.get('text', '')
                if thought_text:
                    thoughts_text.append(f"[Step {thought_id}]\n{thought_text}")
            result['thoughts'] = '\n\n' + '='*50 + '\n\n'.join(thoughts_text)
        
        result['tool_calls'] = tool_calls
        result['search_details'] = search_details
        
        return result
    
    def build_prompt(self, search_info: Dict) -> str:
        """
        构建评测Prompt
        
        Args:
            search_info: 搜索信息字典
            
        Returns:
            渲染后的Prompt字符串
        """
        # 格式化tool_calls为JSON字符串
        # 转换为评测所需的格式
        tool_calls_for_prompt = []
        for tc in search_info['tool_calls']:
            tool_calls_for_prompt.append({
                'tool_id': tc.get('tool_id'),
                'tool': tc.get('tool'),
                'sub_query': tc.get('sub_query'),
            })
        tool_calls_str = json.dumps(tool_calls_for_prompt, ensure_ascii=False, indent=2)
        
        # 格式化search_details（直接传递完整内容，与旧版本保持一致）
        search_details_str = ''
        if search_info.get('search_details'):
            search_details_str = json.dumps(search_info['search_details'], ensure_ascii=False, indent=2)
        
        return self.template.render(
            query=search_info['query'],
            plan=search_info['plan'],
            thoughts=search_info.get('thoughts', ''),
            tool_calls=tool_calls_str,
            search_details=search_details_str if search_details_str else None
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
    
    def _fix_json_string(self, json_str: str) -> str:
        """
        修复常见的JSON格式错误
        
        Args:
            json_str: 可能有格式问题的JSON字符串
            
        Returns:
            修复后的JSON字符串
        """
        # 移除可能的BOM
        json_str = json_str.lstrip('\ufeff')
        
        # 移除尾部逗号（对象和数组中的）
        # 匹配 , 后面紧跟 } 或 ] 的情况（中间可能有空白字符）
        json_str = re.sub(r',(\s*[}\]])', r'\1', json_str)
        
        # 尝试修复没有双引号的键名（简单情况）
        # 匹配 { 或 , 后面紧跟非引号开头的键名
        json_str = re.sub(r'([{,]\s*)([a-zA-Z_][a-zA-Z0-9_]*)(\s*:)', r'\1"\2"\3', json_str)
        
        # 移除注释（// 开头的单行注释）
        json_str = re.sub(r'//.*$', '', json_str, flags=re.MULTILINE)
        
        # 移除注释（/* */ 多行注释）
        json_str = re.sub(r'/\*.*?\*/', '', json_str, flags=re.DOTALL)
        
        return json_str
    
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
            json_str = json_match.group(1)
            # 首先尝试直接解析
            try:
                return json.loads(json_str)
            except json.JSONDecodeError as e:
                print(f"  警告: JSON解析失败，尝试修复 - {e}")
                # 尝试修复后解析
                try:
                    fixed_json = self._fix_json_string(json_str)
                    return json.loads(fixed_json)
                except json.JSONDecodeError as e2:
                    print(f"  警告: JSON修复后仍然解析失败 - {e2}")
        
        # 尝试直接从内容中提取 JSON
        try:
            start = content.find('{')
            end = content.rfind('}')
            if start != -1 and end != -1 and end > start:
                json_str = content[start:end+1]
                # 首先尝试直接解析
                try:
                    return json.loads(json_str)
                except json.JSONDecodeError:
                    # 尝试修复后解析
                    fixed_json = self._fix_json_string(json_str)
                    return json.loads(fixed_json)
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
        评测单个搜索执行
        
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
        
        # 提取搜索信息
        search_info = self.extract_search_info(data)
        
        if verbose:
            print(f"  查询: {search_info['query'][:100]}...")
            print(f"  搜索工具调用数: {len(search_info['tool_calls'])}")
            if search_info.get('search_details'):
                print(f"  搜索结果详情数: {len(search_info['search_details'])}")
        
        # 构建Prompt
        prompt = self.build_prompt(search_info)
        
        # 调用LLM评测
        if verbose:
            print(f"  正在调用 {self.model} 进行评测...")
        
        llm_response = self.call_llm(prompt)
        
        # 提取评分和分析
        scores = self.extract_scores(llm_response)
        analysis = self.extract_analysis(llm_response)
        
        # 构建结果
        result = {
            'metadata': search_info.get('metadata', {}),
            'query': search_info['query'],
            'tool_calls_count': len(search_info['tool_calls']),
            'tool_calls_summary': self._summarize_tool_calls(search_info['tool_calls']),
            'analysis': analysis,
            'scores': scores,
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
            if verbose:
                print("  ⚠ 警告: 无法提取评分JSON")
        
        return result
    
    def _summarize_tool_calls(self, tool_calls: List[Dict]) -> Dict:
        """
        汇总工具调用统计
        
        Args:
            tool_calls: 工具调用列表
            
        Returns:
            工具调用统计字典
        """
        summary = {
            'total': len(tool_calls),
            'by_tool': {},
            'by_tool_type': {},
            'by_step': {}
        }
        
        for tc in tool_calls:
            tool_name = tc.get('tool', 'unknown')
            tool_name_raw = tc.get('tool_name_raw', '')
            tool_id = tc.get('tool_id', 0)
            plan_id = tc.get('plan_id', 0)
            
            # 统计每种工具的调用次数（显示名称）
            if tool_name not in summary['by_tool']:
                summary['by_tool'][tool_name] = 0
            summary['by_tool'][tool_name] += 1
            
            # 统计每种工具类型的调用次数
            tool_type = self._get_tool_type(tool_name_raw) if tool_name_raw else 'unknown'
            if tool_type not in summary['by_tool_type']:
                summary['by_tool_type'][tool_type] = 0
            summary['by_tool_type'][tool_type] += 1
            
            # 统计每个步骤（根据plan_id或tool_id的百位数判断）
            step_id = plan_id if plan_id else (tool_id // 100)
            if step_id not in summary['by_step']:
                summary['by_step'][step_id] = 0
            summary['by_step'][step_id] += 1
        
        return summary
    
    def evaluate_batch(self, data_files: Optional[List[str]] = None) -> List[Dict]:
        """
        批量评测多个搜索执行
        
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
    
    def save_results(self, results: List[Dict], output_prefix: str = "search_eval"):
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
            'file', 'query', 'tool_calls_count', 'weighted_score', 'grade',
            # 各维度得分
            'query_construction', 'tool_selection', 'execution_efficiency',
            'reflection_adjustment', 'overall_quality',
            # 问句构造子项
            'subtask_understanding', 'entity_parsing', 'time_parsing',
            'indicator_parsing', 'format_correctness', 'language_conciseness',
            # 工具选择子项
            'fin_data_correctness', 'general_search_correctness', 'transcript_correctness',
            'logic_correctness', 'tool_misuse_rate', 'fallback_logic',
            # 执行效率子项
            'call_quantity', 'query_coverage', 'redundancy_control',
            # 反思调整子项
            'result_filtering', 'source_quality_judgment', 'gap_identification',
            'ooda_capability', 'dynamic_correction', 'vertical_planning',
            # 整体质量子项
            'recall', 'precision', 'task_satisfaction', 'timeliness',
            # 摘要
            'summary'
        ]
        
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            
            for r in results:
                if 'error' in r:
                    writer.writerow([r.get('file_path', 'N/A'), 'ERROR', 'N/A', 'N/A', 'N/A'] + ['N/A'] * (len(headers) - 5))
                    continue
                
                # 处理scores为None的情况
                scores = r.get('scores')
                if scores is None:
                    scores = {}
                    
                row = [
                    Path(r.get('file_path', '')).name if r.get('file_path') else 'N/A',
                    r.get('query', '')[:100],
                    r.get('tool_calls_count', 'N/A'),
                    r.get('calculated_weighted_score', 'N/A'),
                    r.get('calculated_grade', 'N/A'),
                    # 各维度得分
                    scores.get('query_construction', {}).get('dimension_score', 'N/A') if scores.get('query_construction') else 'N/A',
                    scores.get('tool_selection', {}).get('dimension_score', 'N/A') if scores.get('tool_selection') else 'N/A',
                    scores.get('execution_efficiency', {}).get('dimension_score', 'N/A') if scores.get('execution_efficiency') else 'N/A',
                    scores.get('reflection_adjustment', {}).get('dimension_score', 'N/A') if scores.get('reflection_adjustment') else 'N/A',
                    scores.get('overall_quality', {}).get('dimension_score', 'N/A') if scores.get('overall_quality') else 'N/A',
                    # 问句构造子项
                    scores.get('query_construction', {}).get('subtask_understanding', 'N/A') if scores.get('query_construction') else 'N/A',
                    scores.get('query_construction', {}).get('entity_parsing', 'N/A') if scores.get('query_construction') else 'N/A',
                    scores.get('query_construction', {}).get('time_parsing', 'N/A') if scores.get('query_construction') else 'N/A',
                    scores.get('query_construction', {}).get('indicator_parsing', 'N/A') if scores.get('query_construction') else 'N/A',
                    scores.get('query_construction', {}).get('format_correctness', 'N/A') if scores.get('query_construction') else 'N/A',
                    scores.get('query_construction', {}).get('language_conciseness', 'N/A') if scores.get('query_construction') else 'N/A',
                    # 工具选择子项
                    scores.get('tool_selection', {}).get('fin_data_correctness', 'N/A') if scores.get('tool_selection') else 'N/A',
                    scores.get('tool_selection', {}).get('general_search_correctness', 'N/A') if scores.get('tool_selection') else 'N/A',
                    scores.get('tool_selection', {}).get('transcript_correctness', 'N/A') if scores.get('tool_selection') else 'N/A',
                    scores.get('tool_selection', {}).get('logic_correctness', 'N/A') if scores.get('tool_selection') else 'N/A',
                    scores.get('tool_selection', {}).get('tool_misuse_rate', 'N/A') if scores.get('tool_selection') else 'N/A',
                    scores.get('tool_selection', {}).get('fallback_logic', 'N/A') if scores.get('tool_selection') else 'N/A',
                    # 执行效率子项
                    scores.get('execution_efficiency', {}).get('call_quantity', 'N/A') if scores.get('execution_efficiency') else 'N/A',
                    scores.get('execution_efficiency', {}).get('query_coverage', 'N/A') if scores.get('execution_efficiency') else 'N/A',
                    scores.get('execution_efficiency', {}).get('redundancy_control', 'N/A') if scores.get('execution_efficiency') else 'N/A',
                    # 反思调整子项
                    scores.get('reflection_adjustment', {}).get('result_filtering', 'N/A') if scores.get('reflection_adjustment') else 'N/A',
                    scores.get('reflection_adjustment', {}).get('source_quality_judgment', 'N/A') if scores.get('reflection_adjustment') else 'N/A',
                    scores.get('reflection_adjustment', {}).get('gap_identification', 'N/A') if scores.get('reflection_adjustment') else 'N/A',
                    scores.get('reflection_adjustment', {}).get('ooda_capability', 'N/A') if scores.get('reflection_adjustment') else 'N/A',
                    scores.get('reflection_adjustment', {}).get('dynamic_correction', 'N/A') if scores.get('reflection_adjustment') else 'N/A',
                    scores.get('reflection_adjustment', {}).get('vertical_planning', 'N/A') if scores.get('reflection_adjustment') else 'N/A',
                    # 整体质量子项
                    scores.get('overall_quality', {}).get('coverage', 'N/A') if scores.get('overall_quality') else 'N/A',
                    scores.get('overall_quality', {}).get('relevance', 'N/A') if scores.get('overall_quality') else 'N/A',
                    scores.get('overall_quality', {}).get('task_satisfaction', 'N/A') if scores.get('overall_quality') else 'N/A',
                    scores.get('overall_quality', {}).get('timeliness', 'N/A') if scores.get('overall_quality') else 'N/A',
                    # 摘要
                    scores.get('summary', 'N/A') if scores else 'N/A'
                ]
                writer.writerow(row)
    
    def _save_analysis_log(self, results: List[Dict], log_path: Path):
        """保存分析日志"""
        with open(log_path, 'w', encoding='utf-8') as f:
            f.write(f"SearchAgent 评测报告\n")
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
                
                # 工具调用统计
                summary = r.get('tool_calls_summary', {})
                f.write(f"【搜索工具调用统计】\n")
                f.write(f"  总调用数: {summary.get('total', 0)}\n")
                f.write(f"  按工具类型:\n")
                for tool, count in summary.get('by_tool', {}).items():
                    f.write(f"    - {tool}: {count}次\n")
                f.write(f"  按步骤:\n")
                for step, count in summary.get('by_step', {}).items():
                    f.write(f"    - Step {step}: {count}次调用\n")
                f.write("\n")
                
                f.write(f"【评测分析】\n{r.get('analysis', 'N/A')}\n\n")
                
                # 处理scores为None的情况
                scores = r.get('scores')
                if scores is None:
                    scores = {}
                    
                f.write(f"【评测结果】\n")
                f.write(f"  加权总分: {r.get('calculated_weighted_score', 'N/A')}\n")
                f.write(f"  等级: {r.get('calculated_grade', 'N/A')}\n")
                f.write(f"  摘要: {scores.get('summary', 'N/A') if scores else 'N/A'}\n\n")
                
                # 各维度得分
                f.write(f"【各维度得分】\n")
                for dim_key, dim_name in [
                    ('query_construction', '问句构造质量'),
                    ('tool_selection', '工具选择正确性'),
                    ('execution_efficiency', '执行效率'),
                    ('reflection_adjustment', '结果反思调整能力'),
                    ('overall_quality', '搜索整体质量')
                ]:
                    dim = scores.get(dim_key, {}) if scores else {}
                    f.write(f"  {dim_name}: {dim.get('dimension_score', 'N/A') if dim else 'N/A'}\n")
                    if dim and dim.get('reason'):
                        f.write(f"    理由: {dim['reason']}\n")
                f.write("\n")
                
                # Step评分
                if scores and 'step_scores' in scores:
                    f.write(f"【各Step评分】\n")
                    for step in scores['step_scores']:
                        f.write(f"  Step {step.get('step_id', '?')}: {step.get('step_name', '')}\n")
                        f.write(f"    工具调用数: {step.get('tool_calls_count', 'N/A')}\n")
                        f.write(f"    问句质量: {step.get('query_quality', 'N/A')}\n")
                        f.write(f"    工具选择: {step.get('tool_selection', 'N/A')}\n")
                        f.write(f"    覆盖度: {step.get('coverage', 'N/A')}\n")
                        if step.get('reason'):
                            f.write(f"    理由: {step['reason']}\n")
                    f.write("\n")
                
                if scores and 'top_issues' in scores:
                    f.write(f"【主要问题】\n")
                    for issue in scores['top_issues']:
                        f.write(f"  - {issue}\n")
                    f.write("\n")
                
                if scores and 'improvement_suggestions' in scores:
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
        
        valid_results = [r for r in results if 'error' not in r and r.get('calculated_weighted_score')]
        if valid_results:
            scores = [r['calculated_weighted_score'] for r in valid_results]
            grades = [r['calculated_grade'] for r in valid_results]
            
            # 统计工具调用
            total_tool_calls = sum(r.get('tool_calls_count', 0) for r in valid_results)
            
            print(f"  成功评测: {len(valid_results)}/{len(results)}")
            print(f"  平均分: {sum(scores)/len(scores):.2f}")
            print(f"  最高分: {max(scores)}")
            print(f"  最低分: {min(scores)}")
            print(f"  等级分布: A={grades.count('A')}, B={grades.count('B')}, C={grades.count('C')}, D={grades.count('D')}, E={grades.count('E')}")
            print(f"  总工具调用数: {total_tool_calls}")
            print(f"  平均每次评测工具调用: {total_tool_calls/len(valid_results):.1f}")
        
        print()
        print("✓ 评测完成")
        
        return results


def main():
    """主入口"""
    parser = argparse.ArgumentParser(
        description="SearchAgent 搜索执行评测工具（仅支持 sample1.json 格式）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 评测单个文件
  python eval_search_agent.py -f eval_data/sample1.json
  
  # 批量评测目录下所有文件
  python eval_search_agent.py -d eval_data/
  
  # 指定模型和API
  python eval_search_agent.py -d eval_data/ --model gpt-4o --api-key YOUR_KEY
  
  # 使用环境变量配置
  export OPENAI_API_KEY=your-key
  export OPENAI_BASE_URL=https://api.openai.com/v1
  export EVAL_MODEL=gpt-4o
  python eval_search_agent.py -d eval_data/

数据文件格式 (sample1.json):
  评测数据为嵌套JSON格式，包含以下结构：
  - data.userQuery: 用户查询
  - data.snapshotState.taskList: 任务列表
    - type="todo_list_v2": 包含planList
    - type="work_result": 包含workResults (think/search)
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
        help='评测使用的模型 (默认: 从环境变量EVAL_MODEL读取或deepseek-v3.2-exp-thinking)'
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
        evaluator = SearchAgentEvaluator(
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
            evaluator.save_results([result], output_prefix="search_eval_single")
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
