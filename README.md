# AutoDevLoop
An autonomous multi-agent system for code generation, execution, testing, and self-healing.

## LLM Integration (LangGraph + Qwen)

Planner now uses a LangGraph-based LLM caller in `tools/langgraph_qwen_client.py`.

### Dependencies

Install required packages:

```bash
pip install langgraph langchain-openai
```

### Environment Variables

Set one of the following API key variables before running:

- `QWEN_API_KEY` (recommended)
- `DASHSCOPE_API_KEY`
- `OPENAI_API_KEY`

Optional:

- `QWEN_BASE_URL` (default: `https://dashscope.aliyuncs.com/compatible-mode/v1`)

### Behavior

- `PlannerAgent` prefers LangGraph + Qwen for JSON responses.
- If LangGraph is unavailable, it falls back to the injected `llm` object methods (`generate_json`, `generate`, `chat`, `invoke`).
