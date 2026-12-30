# 工具与 MCP 说明

## 内置工具
系统通过 LangChain Tool 注册五个工具：weather check、web search、knowledge search、get time、code interpreter。模型在 ReAct 循环中根据问题选择合适的工具并填写 Action Input。

## MCP 接入
weather check 和 get time 两个工具通过 MCP 协议调用。项目内置的 mcp_server 通过 stdio 传输接收 JSON-RPC 2.0 请求，支持 initialize、tools/list 和 tools/call 三种方法。

## 工具调用过程
客户端先启动 python -m mcp_server 子进程，发送 initialize 完成握手，再发送 tools/call 调用 weather 或 get_time，读取返回的 content 文本后作为工具 Observation 交还给模型。

## 代码解释器
code interpreter 使用 CodeBox 执行 Python 代码。如果执行结果包含图片，会保存到 temp/medias 目录并返回 markdown 图片链接。