import asyncio
import json
import time
from functools import wraps
from inspect import signature
from typing import Any, Callable, Dict, Optional

from .log_manager import get_log_manager


def _truncate_text(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[:max_len] + "...<truncated>"


def _safe_dump(value: Any, max_len: int = 1000) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except TypeError:
        text = repr(value)
    return _truncate_text(text, max_len)


def log_execution(
    module_name: Optional[str] = None,
    *,
    root_dir: Optional[str] = None,
    capture_args: bool = True,
    capture_result: bool = False,
    max_payload_len: int = 1000,
) -> Callable:
    """Decorator for execution logs across sync/async methods."""

    def decorator(func: Callable) -> Callable:
        resolved_module = module_name or func.__module__
        action_name = f"{func.__qualname__}"

        if asyncio.iscoroutinefunction(func):

            @wraps(func)
            async def async_wrapper(*args, **kwargs):
                manager = get_log_manager(root_dir=root_dir)
                start = time.perf_counter()
                payload: Dict[str, Any] = {}
                if capture_args:
                    payload["args"] = _safe_dump(args, max_payload_len)
                    payload["kwargs"] = _safe_dump(kwargs, max_payload_len)

                manager.write_event(
                    event_type="call_start",
                    module=resolved_module,
                    action=action_name,
                    payload=payload,
                )

                try:
                    result = await func(*args, **kwargs)
                    done_payload = {
                        "duration_ms": round((time.perf_counter() - start) * 1000, 2)
                    }
                    if capture_result:
                        done_payload["result"] = _safe_dump(result, max_payload_len)
                    manager.write_event(
                        event_type="call_success",
                        module=resolved_module,
                        action=action_name,
                        payload=done_payload,
                    )
                    return result
                except Exception as exc:
                    manager.write_event(
                        event_type="call_error",
                        module=resolved_module,
                        action=action_name,
                        payload={
                            "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                        },
                        level="ERROR",
                    )
                    raise

            return async_wrapper

        @wraps(func)
        def wrapper(*args, **kwargs):
            manager = get_log_manager(root_dir=root_dir)
            start = time.perf_counter()
            payload: Dict[str, Any] = {}
            if capture_args:
                payload["args"] = _safe_dump(args, max_payload_len)
                payload["kwargs"] = _safe_dump(kwargs, max_payload_len)

            manager.write_event(
                event_type="call_start",
                module=resolved_module,
                action=action_name,
                payload=payload,
            )

            try:
                result = func(*args, **kwargs)
                done_payload = {"duration_ms": round((time.perf_counter() - start) * 1000, 2)}
                if capture_result:
                    done_payload["result"] = _safe_dump(result, max_payload_len)
                manager.write_event(
                    event_type="call_success",
                    module=resolved_module,
                    action=action_name,
                    payload=done_payload,
                )
                return result
            except Exception as exc:
                manager.write_event(
                    event_type="call_error",
                    module=resolved_module,
                    action=action_name,
                    payload={
                        "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    },
                    level="ERROR",
                )
                raise

        return wrapper

    return decorator


def record_dialog(
    *,
    module_name: Optional[str] = None,
    root_dir: Optional[str] = None,
    prompt_arg_name: str = "prompt",
    response_from_result: Optional[Callable[[Any], str]] = None,
    max_text_len: int = 3000,
) -> Callable:
    """Decorator to persist prompt/response history for LLM-style calls."""

    def decorator(func: Callable) -> Callable:
        resolved_module = module_name or func.__module__

        @wraps(func)
        def wrapper(*args, **kwargs):
            manager = get_log_manager(root_dir=root_dir)
            bound = signature(func).bind_partial(*args, **kwargs)
            prompt = str(bound.arguments.get(prompt_arg_name, ""))

            result = func(*args, **kwargs)

            if response_from_result is not None:
                response_text = response_from_result(result)
            else:
                response_text = _safe_dump(result, max_text_len)

            manager.record_conversation(
                module=resolved_module,
                prompt=_truncate_text(prompt, max_text_len),
                response=_truncate_text(str(response_text), max_text_len),
                metadata={"action": func.__qualname__},
            )
            return result

        return wrapper

    return decorator


def auto_log_methods(
    *,
    include_private: bool = False,
    exclude: Optional[set] = None,
    module_name: Optional[str] = None,
    root_dir: Optional[str] = None,
) -> Callable:
    """Class decorator to apply execution logging to all methods."""

    exclude = exclude or set()

    def class_decorator(cls):
        for name, attr in list(cls.__dict__.items()):
            if name in exclude:
                continue
            if name.startswith("__") and name.endswith("__"):
                continue
            if not include_private and name.startswith("_"):
                continue
            if callable(attr):
                setattr(
                    cls,
                    name,
                    log_execution(module_name=module_name, root_dir=root_dir)(attr),
                )
        return cls

    return class_decorator
