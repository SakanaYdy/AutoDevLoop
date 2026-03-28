import os
import tempfile
import unittest
import json

from ..agent.code_agent import CodeAgent


class TestCodeAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agent = CodeAgent(llm=None, tools=[])
        cls.test_dir = os.path.dirname(__file__)
        cls.project_root = os.path.dirname(cls.test_dir)
        cls.plan_path = os.path.join(cls.test_dir, "test.json")
        cls.output_root = os.path.join(cls.project_root, "output")

        with open(cls.plan_path, "r", encoding="utf-8") as f:
            plan = json.load(f)

        # 从 test.json 读取完整任务，执行完整在线LLM测试。
        plan["plan_id"] = str(plan.get("plan_id", "test_snake_plan"))

        if cls.agent.langgraph_llm is None:
            raise RuntimeError("LLM 未配置成功：请先设置 QWEN_API_KEY / DASHSCOPE_API_KEY / OPENAI_API_KEY")

        cls.live_result = cls.agent.generate_code_plan(
            plan,
            workspace_snapshot={"root": "./sandbox"},
            iteration=1,
        )

    def setUp(self):
        self.agent = self.__class__.agent
        self.test_dir = self.__class__.test_dir
        self.project_root = self.__class__.project_root
        self.plan_path = self.__class__.plan_path
        self.output_root = self.__class__.output_root

    def _load_test_plan(self):
        with open(self.plan_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_generate_code_plan_from_test_json(self):
        result = self.__class__.live_result

        self.assertEqual(result["plan_id"], "test_snake_plan")
        self.assertEqual(result["iteration"], 1)
        self.assertTrue(result["change_set"])
        self.assertIn("artifacts", result)
        self.assertIn("requirement_trace", result["artifacts"])
        self.assertIn("impact_index", result["artifacts"])
        self.assertIn("self_check", result)
        self.assertIn("schema_valid", result["self_check"])

    def test_materialize_project_under_output(self):
        result = self.__class__.live_result
        write_result = self.agent.materialize_project(
            generation_result=result,
            output_root=self.output_root,
        )

        self.assertTrue(os.path.exists(self.output_root))
        self.assertTrue(os.path.exists(write_result["project_dir"]))
        self.assertGreater(write_result["file_count"], 0)
        self.assertTrue(write_result["created_files"])

    def test_persist_trace_artifacts(self):
        requirement_trace = [
            {
                "requirement_id": "R-LOGIN-001",
                "requirement_text": "支持用户登录",
                "code_chain": {
                    "files": ["src/pages/Login.tsx"],
                    "symbols": ["Login"],
                    "routes": ["POST /api/login"],
                    "ui_selectors": ["#email"],
                },
            }
        ]
        impact_index = {"src/pages/Login.tsx": ["R-LOGIN-001"]}

        with tempfile.TemporaryDirectory() as tmpdir:
            paths = self.agent.persist_trace_artifacts(
                root_dir=tmpdir,
                requirement_trace=requirement_trace,
                impact_index=impact_index,
                iteration=3,
            )

            self.assertTrue(os.path.exists(paths["requirements_trace_jsonl"]))
            self.assertTrue(os.path.exists(paths["trace_snapshot"]))
            self.assertTrue(os.path.exists(paths["impact_index"]))


if __name__ == "__main__":
    unittest.main()
