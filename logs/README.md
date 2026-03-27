# 日志系统

本目录提供一套可复用的日志系统，可接入所有模块。

## 设计说明

- 基于装饰器的埋点能力（`logs/decorators.py`）
- 集中式日志管理器（`logs/log_manager.py`）
- 面向 LLM 调用的对话历史记录
- 支持日志根目录（`root_dir`）与模块分目录存储

## 目录结构

默认根目录为 `logs/main`，可通过 `root_dir` 或环境变量覆盖。

示例结构：

```text
logs/
    main/
        events.jsonl
        conversation_history.jsonl
        conversation_<session_id>.jsonl
        agent/
            planner/
                runtime.log
                events.jsonl
                conversation_history.jsonl
                conversation_<session_id>.jsonl
        tools/
            langgraph_qwen/
                runtime.log
                events.jsonl
```

## 输出文件

- `logs/<root_dir>/events.jsonl`：根目录级结构化执行事件
- `logs/<root_dir>/conversation_history.jsonl`：根目录级完整对话历史
- `logs/<root_dir>/conversation_<session_id>.jsonl`：根目录级会话对话历史
- `logs/<root_dir>/<module_path>/runtime.log`：模块级可读运行日志
- `logs/<root_dir>/<module_path>/events.jsonl`：模块级执行事件
- `logs/<root_dir>/<module_path>/conversation_history.jsonl`：模块级对话历史

## 在任意模块中的使用方式

```python
from logs.decorators import log_execution, record_dialog

@log_execution(module_name="agent.code", root_dir="run_20260327")
def build_project(config):
    ...

@record_dialog(module_name="agent.code", root_dir="run_20260327", prompt_arg_name="prompt")
def ask_llm(prompt: str):
    ...
```

## 类级别自动埋点

```python
from logs.decorators import auto_log_methods

@auto_log_methods(module_name="agent.debug", root_dir="run_20260327", include_private=False)
class DebugAgent:
    ...
```

## 会话控制

可通过设置 `AUTO_DEVLOOP_SESSION_ID` 手动控制会话分组。
若未设置，将自动使用 UTC 时间戳生成会话 ID。

可通过设置 `AUTO_DEVLOOP_LOG_ROOT` 设置默认日志根目录（默认值：`main`）。
