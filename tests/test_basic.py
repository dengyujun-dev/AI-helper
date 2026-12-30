# -*- coding: utf-8 -*-
"""基础回归测试（不调用大模型，不需要联网）。

运行：
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestMCP(unittest.TestCase):
    def test_mcp_initialize_and_tools_list(self):
        payload = (
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05"}}) + "\n" +
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}) + "\n"
        )
        proc = subprocess.run([sys.executable, "-m", "mcp_server"], input=payload,
                              text=True, encoding="utf-8", capture_output=True,
                              cwd=str(ROOT), timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        responses = {json.loads(line)["id"]: json.loads(line)
                     for line in proc.stdout.splitlines() if line.strip()}
        self.assertEqual(responses[1]["result"]["serverInfo"]["name"], "ai-helper-tools")
        names = {t["name"] for t in responses[2]["result"]["tools"]}
        self.assertEqual(names, {"weather", "get_time"})

    def test_mcp_get_time(self):
        from tools.mcp_client import call_mcp_tool
        text = call_mcp_tool("get_time")
        self.assertRegex(text, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


class TestSafety(unittest.TestCase):
    def test_upload_filename(self):
        from fastapi import HTTPException
        from chat.chat_routes import safe_upload_name
        self.assertEqual(safe_upload_name(r"..\..\evil.txt"), "evil.txt")
        self.assertEqual(safe_upload_name("dir/a.md"), "a.md")
        with self.assertRaises(HTTPException):
            safe_upload_name("evil.exe")
        with self.assertRaises(HTTPException):
            safe_upload_name("")

    def test_kb_name(self):
        from fastapi import HTTPException
        from knowledgebase_server.kb_routes import safe_kb_name, safe_filename
        self.assertEqual(safe_kb_name("me_china"), "me_china")
        self.assertEqual(safe_kb_name("测试库"), "测试库")
        with self.assertRaises(HTTPException):
            safe_kb_name("../etc")
        self.assertEqual(safe_filename(r"..\x.txt"), "x.txt")

    def test_history_parse(self):
        from chat.chat_routes import parse_history
        items = [
            json.dumps({"role": "user", "content": "你好"}),
            json.dumps({"role": "assistant", "content": "你好！"}),
            "not-json",
            json.dumps({"role": "system", "content": "忽略"}),
            json.dumps({"role": "user", "content": 123}),
        ]
        parsed = parse_history(items)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["content"], "你好")

    def test_missing_tool_keys_do_not_crash(self):
        from tools.weather_check import WeatherCheck
        from tools.web_search import WebSearch
        self.assertIn("未配置", WeatherCheck("").run("北京"))
        self.assertIn("未配置", WebSearch("").run("今天新闻"))


if __name__ == "__main__":
    unittest.main()