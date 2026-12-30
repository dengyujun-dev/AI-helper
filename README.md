# AI-helper · 基于 LangChain 的私人 AI 助理

基于 LangChain ReAct Agent 的私人 AI 助理：多轮对话、本地知识库 RAG（BM25 + FAISS 混合检索）、天气查询、联网搜索、Python 代码执行，FastAPI 提供流式接口，Gradio 提供双页面前端。

![项目架构图](docs/架构图.png)

## 架构

```
Gradio 前端（webui.py）
        │ HTTP / 流式 JSON
        ▼
FastAPI（app_server.py）
        ├── /chat/agent_chat      对话 + 上传文件 + SSE 风格流式输出
        └── /knowledgebase/*      知识库创建 / 上传 / 删除 / 检索
                │
                ▼
LangChain ReAct Agent（chat/chat_routes.py）
        ├── 规则工具：knowledge search / web search / code interpreter
        └── MCP 工具：weather check / get time
                │ stdio JSON-RPC 2.0
                ▼
        mcp_server/server.py（tools/list、tools/call、initialize）
                │
                ▼
Qwen2.5-72B-Instruct（硅基流动，可换 Ollama/vLLM）
Embedding：bge-large-zh-v1.5（API 或本地 sentence-transformers）
存储：SQLite（知识库元数据）+ FAISS / BM25（检索）
```

## 功能

- **对话**：ReAct 循环、流式输出（`StreamingResponse` + 自定义 `AsyncCallbackHandler`）、历史消息与文件上传。
- **RAG**：`RecursiveCharacterTextSplitter` 默认 `chunk_size=128 / overlap=20`；BM25（jieba 分词）与 FAISS 向量检索各取 Top2，再用 0.5/0.5 权重融合。
- **MCP**：项目内置 `mcp_server`，通过 stdio JSON-RPC 提供 `weather`、`get_time` 两个工具，`tools/mcp_client.py` 负责握手与工具调用。
- **安全**：所有密钥从 `.env` 读取；上传文件名做路径穿越过滤与扩展名/大小限制；历史消息只接受 JSON 对象。

## 快速开始

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# 编辑 .env 填入 SILICONFLOW_API_KEY、XINZHI_WEATHER_API_KEY、SERPAPI_KEY

# 1) 启动后端（端口 6605）
python app_server.py

# 2) 另开终端启动 Gradio 前端
python webui.py
```

- 后端接口：http://127.0.0.1:6605/docs
- 前端页面：按 `webui.py` 输出地址访问
- 本地模型：把 `.env` 里的 `SILICONFLOW_BASE_URL` 改成 `http://127.0.0.1:11434/v1`（Ollama）或 vLLM 地址、`CHAT_MODEL` 改成对应模型名即可。

## 测试与评测

```powershell
# 基础回归：MCP 握手、路径安全、历史解析、缺密钥兜底
python -m unittest discover -s tests -v      # 6 个用例全部通过

# RAG 检索评测：BM25 / vector / hybrid_rrf
python eval/rag_eval.py                      # 生成 docs/rag_eval.md
```

当前检索评测（16 题，4 篇示例文档，23 个切块）：

| 模式 | Recall@1 | Recall@3 | Recall@5 | MRR |
|---|---|---|---|---|
| BM25 | 93.8% | 100% | 100% | 0.969 |
| vector（bge-large-zh-v1.5） | 100% | 100% | 100% | 1.000 |
| hybrid_rrf | 93.8% | 100% | 100% | 0.969 |

> 评测脚本优先调用硅基流动 embedding 接口；接口不可用时自动回退本地 bge 模型。完整明细见 `docs/rag_eval.md`。

## 目录

```
app_server.py          FastAPI 入口
webui.py               Gradio 双页面
chat/                  对话路由、流式输出、上传文件处理
knowledgebase_server/  FAISS 知识库、BM25 + 向量混合检索
mcp_server/            内置 MCP server（stdio JSON-RPC）
tools/                 工具封装 + MCP 客户端
configs/               env 配置、ReAct 提示词
db_server/             SQLAlchemy + SQLite 知识库元数据
eval/                  RAG 检索评测
tests/                 基础回归测试
examples/kb/           检索评测用示例语料与题库
docs/rag_eval.md       检索评测报告
```

## 已知不足与后续

- 仍使用 `create_react_agent` + `AgentExecutor`，后续可迁移到 LangGraph / 新版 tool-calling agent。
- `CodeInterpreter` 为全局单例，已加锁串行化，但高并发下仍建议改为按请求隔离。
- 上传临时文件未做定时清理；生产环境可加后台任务按 session_id 清理。
- 当前硅基流动密钥需在 `.env` 中替换为有效 Key；知识库 embedding 可先用本地模型运行。