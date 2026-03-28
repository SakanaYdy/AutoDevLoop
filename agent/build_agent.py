import json
import os
import re
import shlex
import subprocess
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

try:
    from ..logs.decorators import log_execution
except ImportError:
    # Fallback for direct script execution outside package mode.
    from logs.decorators import log_execution


class BuildAgent:
    """Build Agent: consume code output, execute build/run stages, and emit structured logs."""

    def __init__(self, llm, tools, command_runner: Optional[Callable[..., Dict[str, Any]]] = None):
        self.llm = llm
        self.tools = tools
        self.command_runner = command_runner or self._default_command_runner

    @log_execution(module_name="agent.build", capture_args=False, capture_result=True)
    def build(
        self,
        build_request: Dict[str, Any],
        max_stage_timeout_sec: int = 180,
    ) -> Dict[str, Any]:
        """Execute build pipeline and return structured result for Test/Debug/Fix agents."""
        request = build_request if isinstance(build_request, dict) else {}
        project_dir = str(request.get("project_dir", "")).strip()
        if not project_dir:
            return self._error_result("missing_project_dir", "build_request.project_dir is required")
        if not os.path.isdir(project_dir):
            return self._error_result("invalid_project_dir", f"project_dir does not exist: {project_dir}")

        constraints = self._safe_dict(request.get("constraints", {}))
        runtime = self._safe_dict(request.get("runtime", {}))
        prefer_docker = bool(request.get("prefer_docker", False))
        iteration = int(request.get("iteration", 1))
        plan_id = str(request.get("plan_id", "plan_unknown"))

        profile = self.detect_project_profile(project_dir)
        planned_stages = self.plan_build_stages(
            project_dir=project_dir,
            profile=profile,
            constraints=constraints,
            runtime=runtime,
            prefer_docker=prefer_docker,
        )

        stage_results: List[Dict[str, Any]] = []
        pipeline_success = True

        for stage in planned_stages:
            timeout_sec = int(stage.get("timeout_sec", max_stage_timeout_sec))
            result = self.execute_stage(project_dir=project_dir, stage=stage, timeout_sec=timeout_sec)
            stage_results.append(result)
            if not result.get("success", False):
                pipeline_success = False
                break

        summary = self.summarize_build(stage_results)
        artifact_paths = self.persist_build_artifacts(
            root_dir=request.get("root_dir", os.getcwd()),
            plan_id=plan_id,
            iteration=iteration,
            profile=profile,
            stage_results=stage_results,
            success=pipeline_success,
            summary=summary,
        )

        return {
            "plan_id": plan_id,
            "iteration": iteration,
            "project_dir": project_dir,
            "profile": profile,
            "success": pipeline_success,
            "stages": stage_results,
            "summary": summary,
            "artifacts": artifact_paths,
        }

    @log_execution(module_name="agent.build", capture_args=False, capture_result=True)
    def detect_project_profile(self, project_dir: str) -> Dict[str, Any]:
        """Detect build profile based on key project files."""
        files = set(os.listdir(project_dir)) if os.path.isdir(project_dir) else set()

        has_package_json = "package.json" in files
        has_requirements = "requirements.txt" in files
        has_pyproject = "pyproject.toml" in files
        has_dockerfile = "Dockerfile" in files

        stack: List[str] = []
        if has_package_json:
            stack.append("node")
        if has_requirements or has_pyproject:
            stack.append("python")
        if has_dockerfile:
            stack.append("docker")

        if not stack:
            stack.append("unknown")

        return {
            "stack": stack,
            "has_package_json": has_package_json,
            "has_requirements": has_requirements,
            "has_pyproject": has_pyproject,
            "has_dockerfile": has_dockerfile,
        }

    @log_execution(module_name="agent.build", capture_args=False, capture_result=True)
    def plan_build_stages(
        self,
        project_dir: str,
        profile: Dict[str, Any],
        constraints: Dict[str, Any],
        runtime: Dict[str, Any],
        prefer_docker: bool = False,
    ) -> List[Dict[str, Any]]:
        """Plan stage sequence from profile + constraints."""
        hard_constraints = self._ensure_str_list(constraints.get("hard", []))
        docker_required = any("docker" in c.lower() for c in hard_constraints)
        use_docker = bool(profile.get("has_dockerfile", False) and (prefer_docker or docker_required))

        stages: List[Dict[str, Any]] = []
        if use_docker:
            image_tag = self._safe_image_tag(runtime.get("docker_image_tag", "autodevloop-build"))
            run_cmd = str(runtime.get("docker_run_command", "")).strip()

            stages.append(
                {
                    "name": "docker_build",
                    "command": ["docker", "build", "-t", image_tag, "."],
                    "timeout_sec": int(runtime.get("docker_build_timeout_sec", 600)),
                    "critical": True,
                }
            )

            if run_cmd:
                run_tokens = ["docker", "run", "--rm", image_tag] + shlex.split(run_cmd)
                stages.append(
                    {
                        "name": "docker_run",
                        "command": run_tokens,
                        "timeout_sec": int(runtime.get("docker_run_timeout_sec", 300)),
                        "critical": True,
                    }
                )
            return stages

        if bool(profile.get("has_package_json", False)):
            install_cmd = ["npm", "install"]
            build_cmd = ["npm", "run", "build"]
            run_cmd = ["npm", "run", "start"]

            stages.extend(
                [
                    {
                        "name": "install_dependencies",
                        "command": install_cmd,
                        "timeout_sec": int(runtime.get("install_timeout_sec", 240)),
                        "critical": True,
                    },
                    {
                        "name": "build",
                        "command": build_cmd,
                        "timeout_sec": int(runtime.get("build_timeout_sec", 240)),
                        "critical": True,
                    },
                ]
            )

            if bool(runtime.get("run_after_build", False)):
                stages.append(
                    {
                        "name": "run",
                        "command": runtime.get("run_command", run_cmd),
                        "timeout_sec": int(runtime.get("run_timeout_sec", 120)),
                        "critical": False,
                    }
                )

        if bool(profile.get("has_requirements", False)):
            stages.append(
                {
                    "name": "install_python_dependencies",
                    "command": ["python", "-m", "pip", "install", "-r", "requirements.txt"],
                    "timeout_sec": int(runtime.get("pip_install_timeout_sec", 240)),
                    "critical": True,
                }
            )

        if bool(profile.get("has_pyproject", False)):
            stages.append(
                {
                    "name": "install_python_project",
                    "command": ["python", "-m", "pip", "install", "."],
                    "timeout_sec": int(runtime.get("pip_project_timeout_sec", 240)),
                    "critical": True,
                }
            )

        py_entry = str(runtime.get("python_entry", "")).strip()
        if py_entry:
            stages.append(
                {
                    "name": "python_run",
                    "command": ["python", py_entry],
                    "timeout_sec": int(runtime.get("python_run_timeout_sec", 120)),
                    "critical": False,
                }
            )

        if not stages:
            # Keep a deterministic no-op stage for unknown stacks.
            stages.append(
                {
                    "name": "noop",
                    "command": ["python", "-c", "print('No build steps planned')"],
                    "timeout_sec": 30,
                    "critical": False,
                }
            )

        return stages

    @log_execution(module_name="agent.build", capture_args=False, capture_result=True)
    def execute_stage(
        self,
        project_dir: str,
        stage: Dict[str, Any],
        timeout_sec: int,
    ) -> Dict[str, Any]:
        """Execute one stage and return normalized result."""
        stage_name = str(stage.get("name", "unnamed_stage"))
        command = stage.get("command", [])
        if isinstance(command, str):
            command = shlex.split(command)
        if not isinstance(command, list) or not command:
            return {
                "name": stage_name,
                "command": command,
                "success": False,
                "exit_code": -1,
                "duration_ms": 0.0,
                "stdout": "",
                "stderr": "invalid stage command",
                "error_category": "invalid_command",
            }

        run_result = self.command_runner(command=command, cwd=project_dir, timeout_sec=timeout_sec)
        stdout = str(run_result.get("stdout", ""))
        stderr = str(run_result.get("stderr", ""))
        exit_code = int(run_result.get("exit_code", -1))
        success = bool(run_result.get("success", False))
        duration_ms = float(run_result.get("duration_ms", 0.0))

        return {
            "name": stage_name,
            "command": command,
            "success": success,
            "exit_code": exit_code,
            "duration_ms": duration_ms,
            "stdout": self._truncate(stdout),
            "stderr": self._truncate(stderr),
            "error_category": self.classify_error(stdout=stdout, stderr=stderr, exit_code=exit_code),
        }

    @log_execution(module_name="agent.build", capture_args=False, capture_result=True)
    def classify_error(self, stdout: str, stderr: str, exit_code: int) -> str:
        """Classify common build failures for downstream Debug/Fix routing."""
        if exit_code == 0:
            return "none"

        merged = f"{stdout}\n{stderr}".lower()
        patterns = [
            (r"(enoent|not found|command not found)", "missing_command_or_file"),
            (r"(module not found|cannot find module|no module named)", "missing_dependency"),
            (r"(syntaxerror|syntax error|ts\d{3,5})", "syntax_or_type_error"),
            (r"(permission denied|eacces)", "permission_error"),
            (r"(timed out|timeout)", "timeout"),
            (r"(docker.+cannot connect|is the docker daemon running)", "docker_unavailable"),
        ]

        for pattern, label in patterns:
            if re.search(pattern, merged):
                return label
        return "unknown"

    @log_execution(module_name="agent.build", capture_args=False, capture_result=True)
    def summarize_build(self, stage_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        total_ms = sum(float(item.get("duration_ms", 0.0)) for item in stage_results)
        failed_stage = next((s for s in stage_results if not s.get("success", False)), None)

        return {
            "stage_count": len(stage_results),
            "total_duration_ms": round(total_ms, 2),
            "failed_stage": failed_stage.get("name") if failed_stage else None,
            "error_category": failed_stage.get("error_category") if failed_stage else "none",
            "all_success": failed_stage is None,
        }

    @log_execution(module_name="agent.build", capture_args=False, capture_result=True)
    def persist_build_artifacts(
        self,
        root_dir: str,
        plan_id: str,
        iteration: int,
        profile: Dict[str, Any],
        stage_results: List[Dict[str, Any]],
        success: bool,
        summary: Dict[str, Any],
    ) -> Dict[str, str]:
        build_dir = os.path.join(str(root_dir), "logs", "main", "build")
        os.makedirs(build_dir, exist_ok=True)

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        report_name = f"build_report_{self._safe_filename(plan_id)}_iter{int(iteration)}_{timestamp}.json"
        report_path = os.path.join(build_dir, report_name)

        report = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "plan_id": plan_id,
            "iteration": int(iteration),
            "success": bool(success),
            "profile": profile,
            "summary": summary,
            "stages": stage_results,
        }

        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        latest_path = os.path.join(build_dir, "latest_build_report.json")
        with open(latest_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        return {
            "build_report": report_path,
            "latest_build_report": latest_path,
        }

    @staticmethod
    def _default_command_runner(command: List[str], cwd: str, timeout_sec: int) -> Dict[str, Any]:
        start = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
                check=False,
            )
            return {
                "success": completed.returncode == 0,
                "exit_code": int(completed.returncode),
                "stdout": completed.stdout or "",
                "stderr": completed.stderr or "",
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            }
        except subprocess.TimeoutExpired as exc:
            return {
                "success": False,
                "exit_code": -2,
                "stdout": str(exc.stdout or ""),
                "stderr": f"command timeout after {timeout_sec}s",
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "success": False,
                "exit_code": -3,
                "stdout": "",
                "stderr": f"{type(exc).__name__}: {exc}",
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            }

    @staticmethod
    def _truncate(text: str, max_len: int = 4000) -> str:
        if len(text) <= max_len:
            return text
        return text[:max_len] + "...<truncated>"

    @staticmethod
    def _safe_dict(value: Any) -> Dict[str, Any]:
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _ensure_str_list(value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return [str(v).strip() for v in value if str(v).strip()]

    @staticmethod
    def _safe_image_tag(tag: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9_.-]", "-", str(tag).strip())
        return clean or "autodevloop-build"

    @staticmethod
    def _safe_filename(value: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9_.-]", "_", str(value).strip())
        return clean or "plan"

    @staticmethod
    def _error_result(code: str, message: str) -> Dict[str, Any]:
        return {
            "plan_id": "plan_unknown",
            "iteration": 0,
            "project_dir": "",
            "profile": {"stack": ["unknown"]},
            "success": False,
            "stages": [],
            "summary": {
                "stage_count": 0,
                "total_duration_ms": 0,
                "failed_stage": None,
                "error_category": code,
                "all_success": False,
                "message": message,
            },
            "artifacts": {},
        }
