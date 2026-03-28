import json
import sys
from typing import Any, Callable, Dict, List, Optional

try:
    from ..logs.decorators import log_execution, record_dialog
    from ..client.langgraph_qwen_client import LangGraphQwenClient
except ImportError:
    # Fallback for direct script execution outside package mode.
    from logs.decorators import log_execution, record_dialog
    from client.langgraph_qwen_client import LangGraphQwenClient


class PlannerAgent:
    def __init__(self, llm, tools):
        self.llm = llm
        self.tools = tools
        self.langgraph_llm = None
        try:
            self.langgraph_llm = LangGraphQwenClient()
        except Exception:
            # 环境变量或依赖未就绪时，延迟到调用阶段再回退。
            self.langgraph_llm = None

    @log_execution(module_name="agent.planner", capture_args=False, capture_result=False)
    def clear_user_intent(
        self,
        user_requirement: str,
        answer_provider: Optional[Callable[[List[str]], List[str]]] = None,
        max_rounds: int = 2,
        interactive_if_no_provider: bool = True,
    ) -> Dict[str, Any]:
        """
        由LLM判断用户意图是否明确；若不明确则自动生成澄清问题。

        参数:
            user_requirement: 用户原始需求
            answer_provider: 可选回调，接收问题列表并返回对应回答列表
            max_rounds: 最多澄清轮数
            interactive_if_no_provider: 未传answer_provider时，是否启用终端交互提问

        返回:
            {
                "is_clear": bool,
                "final_requirement": str,
                "reason": str,
                "missing_info": list[str],
                "questions": list[str],
                "qa_history": [{"question": str, "answer": str}]
            }
        """
        refined_requirement = user_requirement.strip()
        qa_history: List[Dict[str, str]] = []  # QA历史记录，用于后续整合需求
        last_questions: List[str] = []

        for _ in range(max_rounds + 1):
            clarity = self.is_intent_clear(refined_requirement)

            if clarity["is_clear"]:
                return {
                    "is_clear": True,
                    "final_requirement": refined_requirement,
                    "reason": clarity["reason"],
                    "missing_info": [],
                    "questions": [],
                    "qa_history": qa_history,
                }

            missing_info = clarity.get("missing_info", [])
            last_questions = self.ask_clarifying_questions(refined_requirement, missing_info)

            # 没有外部回调时，默认进入终端交互提问；可通过参数关闭。
            if answer_provider is None:
                if interactive_if_no_provider:
                    answers = self._interactive_answer_provider(last_questions)
                else:
                    return {
                        "is_clear": False,
                        "final_requirement": refined_requirement,
                        "reason": clarity["reason"],
                        "missing_info": missing_info,
                        "questions": last_questions,
                        "qa_history": qa_history,
                    }
            else:
                answers = answer_provider(last_questions)

            answers = answers or []

            # 用户没有提供任何有效补充时，避免空转。
            if not any(str(ans).strip() for ans in answers):
                return {
                    "is_clear": False,
                    "final_requirement": refined_requirement,
                    "reason": "用户未提供澄清回答，暂无法继续细化需求",
                    "missing_info": missing_info,
                    "questions": last_questions,
                    "qa_history": qa_history,
                }

            for idx, question in enumerate(last_questions):
                answer = answers[idx].strip() if idx < len(answers) and answers[idx] else ""
                qa_history.append({"question": question, "answer": answer})

            refined_requirement = self._merge_answers_into_requirement(
                original_requirement=refined_requirement,
                qa_pairs=qa_history,
            )

        final_clarity = self.is_intent_clear(refined_requirement)
        return {
            "is_clear": final_clarity["is_clear"],
            "final_requirement": refined_requirement,
            "reason": final_clarity["reason"],
            "missing_info": final_clarity.get("missing_info", []),
            "questions": [] if final_clarity["is_clear"] else last_questions,
            "qa_history": qa_history,
        }

    @log_execution(module_name="agent.planner", capture_args=False, capture_result=False)
    def _interactive_answer_provider(self, questions: List[str]) -> List[str]:
        """在终端逐条询问澄清问题并收集用户回答。"""
        if not questions:
            return []

        # 非交互输入源时，不阻塞流程。
        if not sys.stdin or not sys.stdin.isatty():
            return []

        print("\n[Planner] 需求还不够明确，请补充以下问题：")
        answers: List[str] = []
        for idx, question in enumerate(questions, start=1):
            print(f"\n{idx}. {question}")
            try:
                answer = input("> ").strip()
            except EOFError:
                answer = ""
            answers.append(answer)
        return answers

    @log_execution(module_name="agent.planner", capture_args=False, capture_result=True)
    def is_intent_clear(self, user_requirement: str) -> Dict[str, Any]:
        """由LLM判断需求是否足够明确并给出缺失信息。"""
        prompt = f"""
            你是需求分析助手。请判断下面的软件需求是否足够明确到可以直接进入编码阶段。

            需求：
            {user_requirement}

            请仅输出JSON，格式如下：
            {{
            "is_clear": true/false,
            "reason": "一句话说明判断原因",
            "missing_info": ["缺失信息1", "缺失信息2"]
            }}

            判断标准：
            - 目标是否明确
            - 关键约束是否明确（技术栈/环境/功能边界）
            - 验收标准是否可测试
            """
        result = self._ask_llm_for_json(prompt)
        return {
            "is_clear": bool(result.get("is_clear", False)),
            "reason": str(result.get("reason", "需求信息不足，需澄清")),
            "missing_info": self._ensure_str_list(result.get("missing_info", [])),
        }

    @log_execution(module_name="agent.planner", capture_args=False, capture_result=True)
    def ask_clarifying_questions(
        self, user_requirement: str, missing_info: Optional[List[str]] = None
    ) -> List[str]:
        """由LLM基于缺失信息生成最小必要澄清问题。"""
        missing_info = missing_info or []
        prompt = f"""
            你是需求澄清助手。请基于下述需求和缺失项，生成最少且高价值的澄清问题。

            需求：
            {user_requirement}

            缺失信息：
            {json.dumps(missing_info, ensure_ascii=False)}

            请仅输出JSON：
            {{
            "questions": ["问题1", "问题2", "问题3"]
            }}

            要求：
            - 问题必须具体，可直接回答
            - 优先提问会影响架构或测试的事项
            - 最多5个问题
            """
        result = self._ask_llm_for_json(prompt)
        questions = self._ensure_str_list(result.get("questions", []))
        return questions[:5]

    @log_execution(module_name="agent.planner", capture_args=False, capture_result=False)
    def _merge_answers_into_requirement(
        self, original_requirement: str, qa_pairs: List[Dict[str, str]]
    ) -> str:
        """将问答结果合并为更完整的需求文本，供后续再次判定。"""
        prompt = f"""
            你是需求整理助手。请把原始需求与澄清问答整合成一份更完整、可执行的需求描述。

            原始需求：
            {original_requirement}

            澄清问答：
            {json.dumps(qa_pairs, ensure_ascii=False, indent=2)}

            请仅输出JSON：
            {{
            "refined_requirement": "整合后的需求文本"
            }}
            """
        result = self._ask_llm_for_json(prompt)
        refined = str(result.get("refined_requirement", "")).strip()
        return refined if refined else original_requirement

    @record_dialog(
        module_name="agent.planner",
        prompt_arg_name="prompt",
        response_from_result=lambda result: json.dumps(result, ensure_ascii=False),
    )
    @log_execution(module_name="agent.planner", capture_args=False, capture_result=False)
    def _ask_llm_for_json(self, prompt: str) -> Dict[str, Any]:
        """
        默认通过LangGraph + 通义千问调用并返回JSON字典。
        若LangGraph调用不可用，则退化到注入的llm接口。
        """
        try:
            if self.langgraph_llm is not None:
                return self.langgraph_llm.invoke_json(prompt)
        except Exception:
            # 回退到已有llm接口，避免初始化阶段因环境变量缺失直接失败。
            pass

        if self.llm is None:
            return {}

        if hasattr(self.llm, "generate_json"):
            response = self.llm.generate_json(prompt)
            if isinstance(response, dict):
                return response

        if hasattr(self.llm, "generate"):
            response = self.llm.generate(prompt)
            return self._safe_parse_json(response)

        if hasattr(self.llm, "chat"):
            response = self.llm.chat(prompt)
            return self._safe_parse_json(response)

        if hasattr(self.llm, "invoke"):
            response = self.llm.invoke(prompt)
            return self._safe_parse_json(response)

        return {}

    @staticmethod
    def _safe_parse_json(content: Any) -> Dict[str, Any]:
        if isinstance(content, dict):
            return content

        text = str(content or "").strip()
        if not text:
            return {}

        # 兼容被```json包裹的返回格式。
        text = text.replace("```json", "").replace("```", "").strip()
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}

    @staticmethod
    def _ensure_str_list(value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return [str(v).strip() for v in value if str(v).strip()]

    @log_execution(module_name="agent.planner", capture_args=False, capture_result=True)
    def plan(self, task):
        # 优先兼容已有的计划接口。
        if self.llm is not None and hasattr(self.llm, "generate_plan"):
            return self.llm.generate_plan(task, self.tools)

        # 若未提供generate_plan，则走统一的LangGraph JSON调用链。
        prompt = f"""
            你是任务规划助手。请根据输入任务和可用工具生成结构化执行计划。

            任务：
            {task}

            可用工具：
            {json.dumps(self.tools, ensure_ascii=False, default=str)}

            请仅输出JSON：
            {{
                "objective": "核心目标",
                "tasks": [
                    {{
                        "id": "T1",
                        "name": "子任务名称",
                        "depends_on": [],
                        "done_definition": ["可验证标准"]
                    }}
                ]
            }}
            """
        return self._ask_llm_for_json(prompt)


