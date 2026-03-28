import json
import os
import tempfile
import unittest

from ..agent.build_agent import BuildAgent


class TestBuildAgent(unittest.TestCase):
    def setUp(self):
        self.runner_calls = []

        def fake_runner(command, cwd, timeout_sec):
            self.runner_calls.append({"command": command, "cwd": cwd, "timeout_sec": timeout_sec})
            joined = " ".join(command)
            if "npm run build" in joined:
                return {
                    "success": False,
                    "exit_code": 2,
                    "stdout": "",
                    "stderr": "Module not found: vite",
                    "duration_ms": 12.3,
                }
            return {
                "success": True,
                "exit_code": 0,
                "stdout": f"ok: {joined}",
                "stderr": "",
                "duration_ms": 10.5,
            }

        self.agent = BuildAgent(llm=None, tools=[], command_runner=fake_runner)

    def test_detect_project_profile_node_and_docker(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "package.json"), "w", encoding="utf-8") as f:
                f.write("{}")
            with open(os.path.join(tmpdir, "Dockerfile"), "w", encoding="utf-8") as f:
                f.write("FROM node:20")

            profile = self.agent.detect_project_profile(tmpdir)

            self.assertIn("node", profile["stack"])
            self.assertIn("docker", profile["stack"])
            self.assertTrue(profile["has_package_json"])
            self.assertTrue(profile["has_dockerfile"])

    def test_plan_build_stages_prefers_docker_when_required(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            profile = {
                "stack": ["node", "docker"],
                "has_package_json": True,
                "has_dockerfile": True,
                "has_requirements": False,
                "has_pyproject": False,
            }
            constraints = {"hard": ["必须可在Docker内构建运行"]}
            runtime = {"docker_image_tag": "demo-image"}

            stages = self.agent.plan_build_stages(
                project_dir=tmpdir,
                profile=profile,
                constraints=constraints,
                runtime=runtime,
                prefer_docker=False,
            )

            self.assertEqual(stages[0]["name"], "docker_build")
            self.assertEqual(stages[0]["command"][:3], ["docker", "build", "-t"])

    def test_build_stops_on_first_failure(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "package.json"), "w", encoding="utf-8") as f:
                f.write("{}")

            request = {
                "plan_id": "plan_1",
                "iteration": 2,
                "project_dir": tmpdir,
                "root_dir": tmpdir,
                "constraints": {"hard": []},
                "runtime": {"run_after_build": True},
            }

            result = self.agent.build(request)

            self.assertFalse(result["success"])
            self.assertEqual(result["summary"]["failed_stage"], "build")
            self.assertEqual(result["summary"]["error_category"], "missing_dependency")
            # install_dependencies + build, then stop (no run stage execution)
            self.assertEqual(len(result["stages"]), 2)
            self.assertEqual(len(self.runner_calls), 2)

    def test_persist_build_artifacts_writes_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            artifacts = self.agent.persist_build_artifacts(
                root_dir=tmpdir,
                plan_id="plan_x",
                iteration=1,
                profile={"stack": ["python"]},
                stage_results=[
                    {
                        "name": "python_run",
                        "command": ["python", "main.py"],
                        "success": True,
                        "exit_code": 0,
                        "duration_ms": 5,
                        "stdout": "ok",
                        "stderr": "",
                        "error_category": "none",
                    }
                ],
                success=True,
                summary={
                    "stage_count": 1,
                    "total_duration_ms": 5,
                    "failed_stage": None,
                    "error_category": "none",
                    "all_success": True,
                },
            )

            self.assertTrue(os.path.exists(artifacts["build_report"]))
            self.assertTrue(os.path.exists(artifacts["latest_build_report"]))

            with open(artifacts["latest_build_report"], "r", encoding="utf-8") as f:
                latest = json.load(f)
            self.assertEqual(latest["plan_id"], "plan_x")
            self.assertTrue(latest["success"])


if __name__ == "__main__":
    unittest.main()
