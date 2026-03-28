import json
import os
from typing import Any, Dict, List, Optional

try:
	from ..client.langgraph_qwen_client import LangGraphQwenClient
	from ..logs.decorators import log_execution, record_dialog
except ImportError:
	# Fallback for direct script execution outside package mode.
	from client.langgraph_qwen_client import LangGraphQwenClient
	from logs.decorators import log_execution, record_dialog


class CodeAgent:
	"""初始版代码生成智能体。

	目标：
	- 消费 Planner 产出的结构化计划
	- 生成可追踪的 change_set
	- 同步产出 requirement_trace 与 impact_index，供动态测试选测
	"""

	def __init__(self, llm, tools):
		self.llm = llm
		self.tools = tools
		self.langgraph_llm = None
		try:
			self.langgraph_llm = LangGraphQwenClient()
		except Exception:
			# 环境变量或依赖未就绪时，调用阶段自动回退到注入的llm。
			self.langgraph_llm = None

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def generate_code_plan(
		self,
		planner_plan: Dict[str, Any],
		workspace_snapshot: Optional[Dict[str, Any]] = None,
		iteration: int = 1,
	) -> Dict[str, Any]:
		"""根据 Planner 计划生成结构化代码变更方案。"""
		plan = planner_plan or {}
		workspace_snapshot = workspace_snapshot or {}
		project_name = self._derive_project_name(plan)
		tasks = self._normalize_tasks(plan.get("tasks", []))
		constraints = self._safe_dict(plan.get("constraints", {}))
		requirements = self._normalize_requirements(plan)

		change_set: List[Dict[str, Any]] = []
		for task in tasks:
			change_set.extend(self.plan_changes(task, constraints, workspace_snapshot))

		self_check = self.validate_change_set(change_set, constraints, tasks)
		task_trace = self.summarize_task_trace(change_set)
		requirement_trace_delta = self.link_requirement_to_changes(requirements, tasks, change_set)
		requirement_trace = self.extract_code_chain(requirement_trace_delta, change_set)
		impact_index = self.update_impact_index(requirement_trace)

		return {
			"plan_id": str(plan.get("plan_id", "plan_unknown")),
			"project_name": project_name,
			"iteration": int(iteration),
			"change_set": change_set,
			"artifacts": {
				"file_tree": sorted(list({str(item.get("path", "")) for item in change_set if item.get("path")})),
				"trace": task_trace,
				"requirement_trace": requirement_trace,
				"impact_index": impact_index,
			},
			"self_check": self_check,
		}

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def materialize_project(
		self,
		generation_result: Dict[str, Any],
		output_root: str,
		project_name: Optional[str] = None,
	) -> Dict[str, Any]:
		"""将 change_set 落地到 output 下的项目目录。"""
		project_name = project_name or str(generation_result.get("project_name", "autodev_project"))
		safe_project_name = self._slugify(project_name)
		project_dir = os.path.join(output_root, safe_project_name)
		os.makedirs(project_dir, exist_ok=True)

		created_files: List[str] = []
		change_set = generation_result.get("change_set", [])
		if not isinstance(change_set, list):
			change_set = []

		for item in change_set:
			if not isinstance(item, dict):
				continue
			rel_path = self._normalize_relative_path(str(item.get("path", "")).strip())
			if not rel_path:
				continue

			target_path = os.path.join(project_dir, rel_path)
			os.makedirs(os.path.dirname(target_path), exist_ok=True)

			op = str(item.get("op", "write_file")).strip().lower()
			content = str(item.get("content", ""))
			patch = str(item.get("patch", ""))

			if op == "patch" and patch:
				# 初版仅保留patch文本，便于后续接入真实patch应用流程。
				content_to_write = patch
			elif content:
				content_to_write = content
			else:
				reason = str(item.get("reason", "")).strip()
				content_to_write = f"# Auto-generated placeholder\n# reason: {reason}\n"

			with open(target_path, "w", encoding="utf-8") as f:
				f.write(content_to_write)

			created_files.append(os.path.relpath(target_path, output_root).replace("\\", "/"))

		return {
			"output_root": output_root,
			"project_dir": project_dir,
			"project_name": safe_project_name,
			"created_files": sorted(created_files),
			"file_count": len(created_files),
		}

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def scan_workspace(
		self,
		root_path: str,
		ignore_patterns: Optional[List[str]] = None,
	) -> Dict[str, Any]:
		"""扫描目录树并返回基础索引。"""
		ignore_patterns = ignore_patterns or [".git", "node_modules", "__pycache__"]
		file_tree: List[str] = []
		key_files: List[str] = []

		for current_root, dirs, files in os.walk(root_path):
			dirs[:] = [
				d
				for d in dirs
				if not self._path_matches_any(os.path.join(current_root, d), ignore_patterns)
			]
			for filename in files:
				abs_path = os.path.join(current_root, filename)
				if self._path_matches_any(abs_path, ignore_patterns):
					continue
				rel_path = os.path.relpath(abs_path, root_path).replace("\\", "/")
				file_tree.append(rel_path)
				if filename in {"package.json", "requirements.txt", "pyproject.toml", "Dockerfile"}:
					key_files.append(rel_path)

		return {
			"file_tree": sorted(file_tree),
			"tech_stack_hint": self._detect_tech_stack(file_tree),
			"key_files": sorted(key_files),
		}

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def read_files_batch(self, paths: List[str], max_chars: int = 8000) -> List[Dict[str, Any]]:
		"""读取文件内容并在超长时截断，避免上下文过载。"""
		result: List[Dict[str, Any]] = []
		for path in paths:
			try:
				with open(path, "r", encoding="utf-8") as f:
					content = f.read()
				truncated = len(content) > max_chars
				result.append(
					{
						"path": path,
						"content": content[:max_chars],
						"truncated": truncated,
					}
				)
			except (OSError, UnicodeDecodeError) as exc:
				result.append(
					{
						"path": path,
						"content": "",
						"truncated": False,
						"error": f"{type(exc).__name__}: {exc}",
					}
				)
		return result

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def plan_changes(
		self,
		task: Dict[str, Any],
		constraints: Dict[str, Any],
		workspace_index: Optional[Dict[str, Any]] = None,
	) -> List[Dict[str, Any]]:
		"""将任务转换为文件级变更计划。"""
		workspace_index = workspace_index or {}
		prompt = f"""
			你是代码生成规划助手。请把任务转换成文件级变更列表。

			任务：{json.dumps(task, ensure_ascii=False)}
			约束：{json.dumps(constraints, ensure_ascii=False)}
			工作区索引：{json.dumps(workspace_index, ensure_ascii=False)}

			仅输出JSON：
			{{
			  "planned_changes": [
				{{
				  "task_id": "T1",
				  "op": "create|update",
				  "path": "src/example.ts",
				  "reason": "一句话说明",
				  "content": "可选，文件内容"
				}}
			  ]
			}}
			"""

		llm_result = self._ask_llm_for_json(prompt)
		planned = llm_result.get("planned_changes", []) if isinstance(llm_result, dict) else []
		normalized = self._normalize_change_items(planned, fallback_task_id=str(task.get("id", "T")))

		if normalized:
			return normalized

		# 无LLM或LLM返回不可靠时的兜底策略：至少产出一条可追踪变更。
		task_id = str(task.get("id", "T"))
		task_name = str(task.get("name", "unnamed_task"))
		safe_name = self._slugify(task_name)
		return [
			{
				"task_id": task_id,
				"op": "write_file",
				"path": f"autogen/{task_id.lower()}_{safe_name}.md",
				"reason": "初始化任务实现占位文件",
				"content": (
					f"# {task_name}\n\n"
					f"- task_id: {task_id}\n"
					f"- done_definition: {json.dumps(task.get('done_definition', []), ensure_ascii=False)}\n"
				),
			}
		]

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def validate_change_set(
		self,
		change_set: List[Dict[str, Any]],
		constraints: Dict[str, Any],
		tasks: List[Dict[str, Any]],
	) -> Dict[str, Any]:
		"""基础静态校验，确保变更可被后续Agent消费。"""
		constraint_violations: List[str] = []
		risk_notes: List[str] = []
		task_ids = {str(task.get("id", "")) for task in tasks}

		if not change_set:
			constraint_violations.append("change_set为空")

		for item in change_set:
			task_id = str(item.get("task_id", "")).strip()
			if not task_id:
				constraint_violations.append("存在未绑定task_id的变更")
			elif task_ids and task_id not in task_ids:
				constraint_violations.append(f"变更绑定了未知task_id: {task_id}")

			path = str(item.get("path", "")).strip()
			if not path:
				constraint_violations.append(f"task {task_id} 缺少path")

		hard_constraints = self._ensure_str_list(constraints.get("hard", []))
		if hard_constraints and len(change_set) > 20:
			risk_notes.append("本轮变更文件较多，可能违反最小修改原则")

		return {
			"schema_valid": len(constraint_violations) == 0,
			"constraint_violations": sorted(list(set(constraint_violations))),
			"risk_notes": sorted(list(set(risk_notes))),
		}

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def summarize_task_trace(self, change_set: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
		"""按任务聚合改动文件，用于后续Debug/Fix回溯。"""
		mapping: Dict[str, List[str]] = {}
		for item in change_set:
			task_id = str(item.get("task_id", "")).strip() or "UNKNOWN"
			path = str(item.get("path", "")).strip()
			if not path:
				continue
			mapping.setdefault(task_id, [])
			if path not in mapping[task_id]:
				mapping[task_id].append(path)

		return [{"task_id": task_id, "files": sorted(files)} for task_id, files in sorted(mapping.items())]

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def link_requirement_to_changes(
		self,
		requirements: List[Dict[str, Any]],
		tasks: List[Dict[str, Any]],
		change_set: List[Dict[str, Any]],
	) -> List[Dict[str, Any]]:
		"""将需求ID与代码变更建立映射。"""
		task_to_req: Dict[str, List[str]] = {}
		req_text_by_id: Dict[str, str] = {}

		for req in requirements:
			req_id = str(req.get("id", "")).strip()
			if not req_id:
				continue
			req_text_by_id[req_id] = str(req.get("text", "")).strip()
			for task_id in self._ensure_str_list(req.get("task_ids", [])):
				task_to_req.setdefault(task_id, [])
				if req_id not in task_to_req[task_id]:
					task_to_req[task_id].append(req_id)

		# 若Planner未显式提供需求映射，自动以task生成默认requirement。
		if not task_to_req:
			for task in tasks:
				task_id = str(task.get("id", "")).strip()
				if not task_id:
					continue
				req_id = f"R-{task_id}"
				req_text_by_id[req_id] = str(task.get("name", "")).strip() or task_id
				task_to_req[task_id] = [req_id]

		req_to_files: Dict[str, List[str]] = {}
		for item in change_set:
			task_id = str(item.get("task_id", "")).strip()
			path = str(item.get("path", "")).strip()
			if not task_id or not path:
				continue
			req_ids = task_to_req.get(task_id, [])
			for req_id in req_ids:
				req_to_files.setdefault(req_id, [])
				if path not in req_to_files[req_id]:
					req_to_files[req_id].append(path)

		deltas: List[Dict[str, Any]] = []
		for req_id, files in sorted(req_to_files.items()):
			deltas.append(
				{
					"requirement_id": req_id,
					"requirement_text": req_text_by_id.get(req_id, ""),
					"changed_files": sorted(files),
				}
			)
		return deltas

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def extract_code_chain(
		self,
		requirement_trace_delta: List[Dict[str, Any]],
		change_set: List[Dict[str, Any]],
	) -> List[Dict[str, Any]]:
		"""提取初始版 code chain（文件+路由+UI选择器占位）。"""
		symbol_map = self._extract_symbols_from_changes(change_set)
		route_map = self._extract_route_hints(change_set)
		selector_map = self._extract_ui_selector_hints(change_set)

		trace: List[Dict[str, Any]] = []
		for item in requirement_trace_delta:
			req_id = str(item.get("requirement_id", "")).strip()
			files = self._ensure_str_list(item.get("changed_files", []))
			trace.append(
				{
					"requirement_id": req_id,
					"requirement_text": str(item.get("requirement_text", "")).strip(),
					"code_chain": {
						"files": files,
						"symbols": sorted(symbol_map.get(req_id, [])),
						"routes": sorted(route_map.get(req_id, [])),
						"ui_selectors": sorted(selector_map.get(req_id, [])),
					},
				}
			)
		return trace

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def update_impact_index(self, requirement_trace: List[Dict[str, Any]]) -> Dict[str, List[str]]:
		"""生成 file -> requirement_ids 反向索引。"""
		impact_index: Dict[str, List[str]] = {}
		for item in requirement_trace:
			req_id = str(item.get("requirement_id", "")).strip()
			files = self._ensure_str_list(item.get("code_chain", {}).get("files", []))
			for path in files:
				impact_index.setdefault(path, [])
				if req_id and req_id not in impact_index[path]:
					impact_index[path].append(req_id)

		for path in list(impact_index.keys()):
			impact_index[path] = sorted(impact_index[path])
		return dict(sorted(impact_index.items()))

	@log_execution(module_name="agent.code", capture_args=False, capture_result=True)
	def persist_trace_artifacts(
		self,
		root_dir: str,
		requirement_trace: List[Dict[str, Any]],
		impact_index: Dict[str, List[str]],
		iteration: int,
	) -> Dict[str, str]:
		"""将追踪产物落盘，供 Test Agent 按影响面选测。"""
		trace_dir = os.path.join(root_dir, "logs", "main", "trace")
		os.makedirs(trace_dir, exist_ok=True)

		jsonl_path = os.path.join(trace_dir, "requirements_trace.jsonl")
		snapshot_path = os.path.join(trace_dir, "current_trace_snapshot.json")
		impact_path = os.path.join(trace_dir, "impact_index.json")

		event = {
			"iteration": int(iteration),
			"requirement_trace": requirement_trace,
		}
		with open(jsonl_path, "a", encoding="utf-8") as f:
			f.write(json.dumps(event, ensure_ascii=False) + "\n")

		with open(snapshot_path, "w", encoding="utf-8") as f:
			json.dump({"iteration": int(iteration), "requirements": requirement_trace}, f, ensure_ascii=False, indent=2)

		with open(impact_path, "w", encoding="utf-8") as f:
			json.dump({"iteration": int(iteration), "impact_index": impact_index}, f, ensure_ascii=False, indent=2)

		return {
			"requirements_trace_jsonl": jsonl_path,
			"trace_snapshot": snapshot_path,
			"impact_index": impact_path,
		}

	@record_dialog(
		module_name="agent.code",
		prompt_arg_name="prompt",
		response_from_result=lambda result: json.dumps(result, ensure_ascii=False),
	)
	@log_execution(module_name="agent.code", capture_args=False, capture_result=False)
	def _ask_llm_for_json(self, prompt: str) -> Dict[str, Any]:
		try:
			if self.langgraph_llm is not None:
				return self.langgraph_llm.invoke_json(prompt)
		except Exception:
			pass

		if self.llm is None:
			return {}

		if hasattr(self.llm, "generate_json"):
			response = self.llm.generate_json(prompt)
			if isinstance(response, dict):
				return response

		if hasattr(self.llm, "generate"):
			return self._safe_parse_json(self.llm.generate(prompt))

		if hasattr(self.llm, "chat"):
			return self._safe_parse_json(self.llm.chat(prompt))

		if hasattr(self.llm, "invoke"):
			return self._safe_parse_json(self.llm.invoke(prompt))

		return {}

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
	def _safe_dict(value: Any) -> Dict[str, Any]:
		return value if isinstance(value, dict) else {}

	@staticmethod
	def _ensure_str_list(value: Any) -> List[str]:
		if not isinstance(value, list):
			return []
		return [str(v).strip() for v in value if str(v).strip()]

	@staticmethod
	def _slugify(text: str) -> str:
		chars = []
		for c in text.lower().strip():
			if c.isalnum():
				chars.append(c)
			elif c in {" ", "-", "_"}:
				chars.append("_")
		slug = "".join(chars).strip("_")
		while "__" in slug:
			slug = slug.replace("__", "_")
		return slug or "task"

	@staticmethod
	def _path_matches_any(path: str, patterns: List[str]) -> bool:
		norm = path.replace("\\", "/")
		for p in patterns:
			token = str(p).replace("\\", "/").strip()
			if not token:
				continue
			if token in norm:
				return True
		return False

	@staticmethod
	def _normalize_relative_path(path: str) -> str:
		clean = path.replace("\\", "/").strip().lstrip("/")
		if not clean:
			return ""

		parts = [p for p in clean.split("/") if p and p not in {".", ".."}]
		if not parts:
			return ""
		return "/".join(parts)

	def _derive_project_name(self, plan: Dict[str, Any]) -> str:
		plan_id = str(plan.get("plan_id", "")).strip()
		if plan_id:
			return plan_id

		objective = str(plan.get("objective", "")).strip()
		if objective:
			return objective[:40]

		return "autodev_project"

	def _normalize_tasks(self, tasks: Any) -> List[Dict[str, Any]]:
		if not isinstance(tasks, list):
			return []
		normalized: List[Dict[str, Any]] = []
		for idx, task in enumerate(tasks, start=1):
			if not isinstance(task, dict):
				continue
			task_id = str(task.get("id", f"T{idx}")).strip() or f"T{idx}"
			normalized.append(
				{
					"id": task_id,
					"name": str(task.get("name", f"task_{idx}")).strip() or f"task_{idx}",
					"depends_on": self._ensure_str_list(task.get("depends_on", [])),
					"done_definition": self._ensure_str_list(task.get("done_definition", [])),
				}
			)
		return normalized

	def _normalize_requirements(self, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
		requirements = plan.get("requirements", [])
		if not isinstance(requirements, list):
			return []

		normalized: List[Dict[str, Any]] = []
		for idx, req in enumerate(requirements, start=1):
			if not isinstance(req, dict):
				continue
			req_id = str(req.get("id", f"R{idx}")).strip() or f"R{idx}"
			normalized.append(
				{
					"id": req_id,
					"text": str(req.get("text", req.get("name", ""))).strip(),
					"task_ids": self._ensure_str_list(req.get("task_ids", [])),
					"priority": str(req.get("priority", "P2")).strip() or "P2",
				}
			)
		return normalized

	def _normalize_change_items(self, planned: Any, fallback_task_id: str) -> List[Dict[str, Any]]:
		if not isinstance(planned, list):
			return []
		normalized: List[Dict[str, Any]] = []
		for item in planned:
			if not isinstance(item, dict):
				continue
			task_id = str(item.get("task_id", fallback_task_id)).strip() or fallback_task_id
			op = str(item.get("op", "write_file")).strip() or "write_file"
			path = str(item.get("path", "")).strip()
			if not path:
				continue
			normalized.append(
				{
					"task_id": task_id,
					"op": op,
					"path": path.replace("\\", "/"),
					"reason": str(item.get("reason", "")).strip(),
					"content": str(item.get("content", "")).strip(),
					"patch": str(item.get("patch", "")).strip(),
				}
			)
		return normalized

	@staticmethod
	def _detect_tech_stack(file_tree: List[str]) -> List[str]:
		hints = set()
		for path in file_tree:
			if path.endswith((".ts", ".tsx")):
				hints.add("typescript")
			if path.endswith((".js", ".jsx")):
				hints.add("javascript")
			if path.endswith(".py"):
				hints.add("python")
			if path.endswith("package.json"):
				hints.add("node")
			if path.endswith("requirements.txt") or path.endswith("pyproject.toml"):
				hints.add("python_env")
		return sorted(hints)

	@staticmethod
	def _extract_symbols_from_changes(change_set: List[Dict[str, Any]]) -> Dict[str, List[str]]:
		result: Dict[str, List[str]] = {}
		for item in change_set:
			req_id = f"R-{str(item.get('task_id', '')).strip()}"
			path = str(item.get("path", "")).strip()
			if not path:
				continue
			symbol = os.path.basename(path).split(".")[0]
			if not symbol:
				continue
			result.setdefault(req_id, [])
			if symbol not in result[req_id]:
				result[req_id].append(symbol)
		return result

	@staticmethod
	def _extract_route_hints(change_set: List[Dict[str, Any]]) -> Dict[str, List[str]]:
		result: Dict[str, List[str]] = {}
		for item in change_set:
			req_id = f"R-{str(item.get('task_id', '')).strip()}"
			path = str(item.get("path", "")).lower()
			if "route" in path or "api" in path:
				result.setdefault(req_id, [])
				hint = f"AUTO {path}"
				if hint not in result[req_id]:
					result[req_id].append(hint)
		return result

	@staticmethod
	def _extract_ui_selector_hints(change_set: List[Dict[str, Any]]) -> Dict[str, List[str]]:
		result: Dict[str, List[str]] = {}
		for item in change_set:
			req_id = f"R-{str(item.get('task_id', '')).strip()}"
			path = str(item.get("path", "")).lower()
			if path.endswith((".tsx", ".jsx", ".vue", ".html")):
				result.setdefault(req_id, [])
				selector = f"[data-autogen-task='{str(item.get('task_id', '')).strip()}']"
				if selector not in result[req_id]:
					result[req_id].append(selector)
		return result
