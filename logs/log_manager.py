import json
import logging
import os
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import RLock
from typing import Any, Dict, Optional, Tuple


class LogManager:
    """Centralized logging manager for runtime events and conversation history."""

    def __init__(self, log_dir: Optional[str] = None, root_dir: Optional[str] = None) -> None:
        base_dir = Path(log_dir) if log_dir else Path(__file__).resolve().parent
        base_dir.mkdir(parents=True, exist_ok=True)

        root_name = root_dir or os.getenv("AUTO_DEVLOOP_LOG_ROOT", "main")
        self.root_dir_name = self._safe_path_name(root_name)
        self.log_dir = base_dir / self.root_dir_name
        self.log_dir.mkdir(parents=True, exist_ok=True)

        self.session_id = os.getenv("AUTO_DEVLOOP_SESSION_ID", self._default_session_id())
        self._configured_loggers = set()
        self._lock = RLock()

    def get_logger(self, name: str) -> logging.Logger:
        logger_name = f"autodevloop.{self.root_dir_name}.{name}"
        logger = logging.getLogger(logger_name)
        if logger_name in self._configured_loggers:
            return logger

        logger.setLevel(logging.INFO)
        logger.propagate = False

        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        runtime_log_file = self._module_dir(name) / "runtime.log"
        file_handler = RotatingFileHandler(
            runtime_log_file,
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)

        logger.addHandler(file_handler)
        self._configured_loggers.add(logger_name)
        return logger

    def write_event(
        self,
        *,
        event_type: str,
        module: str,
        action: str,
        payload: Optional[Dict[str, Any]] = None,
        level: str = "INFO",
    ) -> None:
        event = {
            "timestamp": self._utc_now(),
            "session_id": self.session_id,
            "event_type": event_type,
            "module": module,
            "action": action,
            "level": level,
            "payload": payload or {},
        }

        self._append_jsonl(self.log_dir / "events.jsonl", event)
        self._append_jsonl(self._module_dir(module) / "events.jsonl", event)

        logger = self.get_logger(module)
        log_line = f"{action} | {json.dumps(payload or {}, ensure_ascii=False)}"
        if level.upper() == "ERROR":
            logger.error(log_line)
        else:
            logger.info(log_line)

    def record_conversation(
        self,
        *,
        module: str,
        prompt: str,
        response: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        record = {
            "timestamp": self._utc_now(),
            "session_id": self.session_id,
            "module": module,
            "prompt": prompt,
            "response": response,
            "metadata": metadata or {},
        }
        self._append_jsonl(self.log_dir / "conversation_history.jsonl", record)
        self._append_jsonl(self.log_dir / f"conversation_{self.session_id}.jsonl", record)
        self._append_jsonl(self._module_dir(module) / "conversation_history.jsonl", record)
        self._append_jsonl(
            self._module_dir(module) / f"conversation_{self.session_id}.jsonl", record
        )

    def _append_jsonl(self, file_path: Path, data: Dict[str, Any]) -> None:
        with self._lock:
            file_path.parent.mkdir(parents=True, exist_ok=True)
            with file_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(data, ensure_ascii=False) + "\n")

    def _module_dir(self, module: str) -> Path:
        module_path = Path(*[self._safe_path_name(part) for part in module.split(".")])
        target = self.log_dir / module_path
        target.mkdir(parents=True, exist_ok=True)
        return target

    @staticmethod
    def _safe_path_name(name: str) -> str:
        cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", str(name))
        return cleaned.strip("_") or "default"

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _default_session_id() -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


_managers: Dict[Tuple[str, str], LogManager] = {}


def get_log_manager(log_dir: Optional[str] = None, root_dir: Optional[str] = None) -> LogManager:
    base = str(Path(log_dir).resolve()) if log_dir else str(Path(__file__).resolve().parent)
    root = root_dir or os.getenv("AUTO_DEVLOOP_LOG_ROOT", "main")
    key = (base, root)
    if key not in _managers:
        _managers[key] = LogManager(log_dir=base, root_dir=root)
    return _managers[key]
