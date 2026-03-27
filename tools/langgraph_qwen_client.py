import json
import os
from typing import Any, Dict, TypedDict

from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
try:
    from ..logs.decorators import log_execution, record_dialog
except ImportError:
    # Fallback for direct script execution outside package mode.
    from logs.decorators import log_execution, record_dialog


class _GraphState(TypedDict):
    prompt: str
    response_text: str


class LangGraphQwenClient:
    """LangGraph-based JSON caller for Qwen (Tongyi) models."""

    def __init__(
        self,
        model: str = "qwen-plus",
        temperature: float = 0.0,
        timeout: int = 60,
    ) -> None:
        self.model = model
        self.temperature = temperature
        self.timeout = timeout
        self.api_key = self._read_api_key_from_env()
        self.base_url = os.getenv(
            "QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
        )
        self._app = self._build_graph()

    @record_dialog(
        module_name="tools.langgraph_qwen",
        prompt_arg_name="prompt",
        response_from_result=lambda result: json.dumps(result, ensure_ascii=False),
    )
    @log_execution(module_name="tools.langgraph_qwen", capture_args=False, capture_result=False)
    def invoke_json(self, prompt: str) -> Dict[str, Any]:
        """Run prompt through LangGraph pipeline and parse response into JSON dict."""
        result = self._app.invoke({"prompt": prompt, "response_text": ""})
        return self._safe_parse_json(result.get("response_text", ""))

    @record_dialog(module_name="tools.langgraph_qwen", prompt_arg_name="prompt")
    @log_execution(module_name="tools.langgraph_qwen", capture_args=False, capture_result=False)
    def chat(self, prompt: str) -> str:
        """Run a normal text chat through the LangGraph pipeline and return plain text."""
        result = self._app.invoke({"prompt": prompt, "response_text": ""})
        return str(result.get("response_text", ""))

    def read_api_key_from_env(self) -> str:
        """Public accessor kept for backward compatibility."""
        return self._read_api_key_from_env()

    def _build_graph(self):
        graph = StateGraph(_GraphState)
        graph.add_node("call_qwen", self._call_qwen)
        graph.add_edge(START, "call_qwen")
        graph.add_edge("call_qwen", END)
        return graph.compile()

    def _call_qwen(self, state: _GraphState) -> _GraphState:
        # Allow accidental direct call with string input in tests.
        if isinstance(state, str):
            state = {"prompt": state, "response_text": ""}

        llm = ChatOpenAI(
            model=self.model,
            api_key=self.api_key,
            base_url=self.base_url,
            temperature=self.temperature,
            timeout=self.timeout,
        )
        response = llm.invoke(state["prompt"])
        return {
            "prompt": state["prompt"],
            "response_text": getattr(response, "content", "") or "",
        }

    @staticmethod
    def _safe_parse_json(content: Any) -> Dict[str, Any]:
        if isinstance(content, dict):
            return content

        text = str(content or "").strip()
        if not text:
            return {}

        text = text.replace("```json", "").replace("```", "").strip()
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}

    @staticmethod
    def _read_api_key_from_env() -> str:
        for key in ("QWEN_API_KEY", "DASHSCOPE_API_KEY", "OPENAI_API_KEY"):
            value = os.getenv(key)
            if value:
                return value
        raise EnvironmentError(
            "Qwen API key not found. Set one of: QWEN_API_KEY, DASHSCOPE_API_KEY, OPENAI_API_KEY"
        )


# Backward compatible alias for existing imports.
LLMClient = LangGraphQwenClient
