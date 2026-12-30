# -*- coding: utf-8 -*-
"""轻量 MCP stdio 客户端：通过 JSON-RPC 调用 mcp_server 中的工具。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def call_mcp_tool(name: str, arguments: dict[str, Any] | None = None,
                  timeout: int = 30) -> str:
    """调用 MCP server 的一个工具，返回文本结果；失败时返回可读错误信息。"""
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "ai-helper", "version": "1.0.0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": name, "arguments": arguments or {}}},
    ]
    payload = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in messages)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "mcp_server"],
            input=payload, text=True, encoding="utf-8",
            capture_output=True, cwd=str(ROOT), env=env, timeout=timeout,
        )
    except Exception as exc:
        return f"MCP 调用失败：{exc}"
    if proc.returncode != 0:
        return f"MCP 进程异常退出（{proc.returncode}）：{proc.stderr[-300:]}"
    for line in reversed((proc.stdout or "").splitlines()):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("id") != 2:
            continue
        if "error" in obj:
            return f"MCP 错误：{obj['error'].get('message')}"
        result = obj.get("result") or {}
        parts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
        text = "\n".join(parts).strip()
        if result.get("isError"):
            return f"工具执行失败：{text}"
        return text or "（MCP 工具返回空结果）"
    return "MCP 未返回 tools/call 响应"