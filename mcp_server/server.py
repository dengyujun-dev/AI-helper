# -*- coding: utf-8 -*-
"""项目内置 MCP server（stdio JSON-RPC）。

对外提供两个工具：
    - weather  : 查询城市实时天气（心知天气 API）
    - get_time : 获取当前时间

启动方式（通常由 tools/mcp_client.py 以子进程拉起）：
    python -m mcp_server

协议：MCP stdio transport，newline-delimited JSON-RPC 2.0。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from typing import Any

import requests

from configs.setting import TIME_OUT, weather_api_key

PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "weather",
        "description": "获取指定城市的实时天气（心知天气）",
        "inputSchema": {
            "type": "object",
            "properties": {"city": {"type": "string", "description": "城市名，如 北京"}},
            "required": ["city"],
        },
    },
    {
        "name": "get_time",
        "description": "获取当前本地时间，格式 YYYY-MM-DD HH:MM:SS",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def tool_weather(args: dict[str, Any]) -> tuple[str, bool]:
    city = str(args.get("city") or "").strip().split("\n")[0]
    if not city:
        return "错误：缺少城市名 city", True
    if not weather_api_key:
        return "错误：未配置 XINZHI_WEATHER_API_KEY", True
    try:
        resp = requests.get(
            "https://api.seniverse.com/v3/weather/now.json",
            params={"key": weather_api_key, "location": city,
                    "language": "zh-Hans", "unit": "c"},
            timeout=min(TIME_OUT, 15),
        )
        if resp.status_code != 200:
            return f"无法获取 {city} 的天气（HTTP {resp.status_code}）", True
        data = resp.json()["results"][0]["now"]
        return f"{city}的天气是{data['text']}，温度为{data['temperature']}°C", False
    except Exception as exc:
        return f"查询 {city} 天气失败：{exc}", True


def tool_get_time(_args: dict[str, Any]) -> tuple[str, bool]:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S"), False


HANDLERS = {"weather": tool_weather, "get_time": tool_get_time}


def handle(msg: dict[str, Any]) -> dict[str, Any] | None:
    if "id" not in msg:  # notification，不需要回包
        return None
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}

    if method == "initialize":
        result = {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "ai-helper-tools", "version": "1.0.0"},
        }
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        handler = HANDLERS.get(name)
        if handler is None:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32602, "message": f"unknown tool: {name}"}}
        text, is_error = handler(args)
        return {"jsonrpc": "2.0", "id": mid,
                "result": {"content": [{"type": "text", "text": text}], "isError": is_error}}

    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": -32601, "message": f"method not found: {method}"}}


def main() -> None:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()