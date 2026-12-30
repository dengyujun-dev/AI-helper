import asyncio
import json
import os
import re
import uuid
from typing import AsyncIterable, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from langchain.agents import AgentExecutor, create_react_agent
from langchain.prompts import ChatPromptTemplate, HumanMessagePromptTemplate, SystemMessagePromptTemplate
from langchain_openai import ChatOpenAI

from configs.prompt import PROMPT_TEMPLATES
from configs.setting import (
    ALLOWED_UPLOAD_EXT,
    MAX_UPLOAD_BYTES,
    TEMP_FILE_STORAGE_DIR,
    TIME_OUT,
    api_key,
    base_url,
    chat_model_name,
)
from db_server.base import session
from db_server.knowledge_base_repository import list_kb_from_db
from tools.code_interpreter import code_interpreter
from tools.tools_select import tools
from utils.callback import CustomAsyncIteratorCallbackHandler
from utils.load_docs import get_file_content

# 初始化 FastAPI 应用
chat_router = APIRouter(prefix="/chat", tags=["Chat 对话"])

SESSION_RE = re.compile(r"^[0-9A-Za-z_-]{1,64}$")


def safe_upload_name(filename: Optional[str]) -> str:
    """只保留文件名部分并校验扩展名，防止路径穿越。"""
    name = os.path.basename((filename or "").replace("\\", "/")).strip()
    if not name or name in (".", ".."):
        raise HTTPException(status_code=400, detail="文件名不合法")
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED_UPLOAD_EXT:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型：{ext or '无扩展名'}")
    return name


def parse_history(items: List[str]) -> List[dict]:
    """前端历史是 JSON 字符串列表；解析失败直接丢弃，避免 literal_eval 风险。"""
    parsed: List[dict] = []
    for item in items or []:
        try:
            msg = json.loads(item) if isinstance(item, str) else item
        except (json.JSONDecodeError, TypeError):
            continue
        if (isinstance(msg, dict) and msg.get("role") in ("user", "assistant")
                and isinstance(msg.get("content"), str)):
            parsed.append({"role": msg["role"], "content": msg["content"][:4000]})
    return parsed


def files_rag(files: Optional[List[UploadFile]], session_id: str) -> str:
    """把本次上传的文件保存到会话隔离目录并读取文本。"""
    if not files:
        return ""
    kb_file_storage_path = os.path.join(TEMP_FILE_STORAGE_DIR, session_id)
    os.makedirs(kb_file_storage_path, exist_ok=True)
    result = []
    for upload in files:
        filename = safe_upload_name(upload.filename)
        data = upload.file.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"文件 {filename} 超过上传大小限制")
        if not data:
            continue
        file_path = os.path.join(kb_file_storage_path, filename)
        with open(file_path, "wb") as f:
            f.write(data)
        content = get_file_content(file_path)
        result.append(f"document:.{file_path}\ncontent:{content}\n")
    return "".join(result)


@chat_router.post("/agent_chat")
async def agent_chat(
        files: List[UploadFile] = File(default=[]),
        query: str = Form(..., description="用户输入"),
        sys_prompt: str = Form("You are a helpful assistant.", description="系统提示"),
        history_len: int = Form(-1, description="保留历史消息的数量"),
        history: List[str] = Form(default=[], description="历史对话"),
        temperature: float = Form(0.5, description="LLM采样温度"),
        max_tokens: int = Form(1024, description="LLM最大token数配置"),
        session_id: Optional[str] = Form(None, description="会话标识"),
):
    session_id = (session_id or "").strip()
    if not SESSION_RE.fullmatch(session_id):
        session_id = uuid.uuid4().hex
    documents = files_rag(files, session_id)

    parsed = parse_history(history)
    if history_len > 0:
        parsed = parsed[-2 * history_len:]
    parsed = parsed[-40:]
    histories = "".join(f"{m['role']}:{m['content']}\n\n" for m in parsed)

    temperature = max(0.0, min(float(temperature), 2.0))
    max_tokens = max(64, min(int(max_tokens), 4096))
    sys_prompt = (sys_prompt or "You are a helpful assistant.")[:4000]

    async def agent_chat_iterator() -> AsyncIterable[bytes]:
        if not api_key:
            yield json.dumps({"answer": "未配置 SILICONFLOW_API_KEY，请在 .env 中填写后重启服务。"},
                             ensure_ascii=False).encode("utf-8")
            return

        callback = CustomAsyncIteratorCallbackHandler()
        chat_model = ChatOpenAI(
            model=chat_model_name,
            api_key=api_key,
            base_url=base_url,
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=True,
            callbacks=[callback],
        )
        system_prompt = SystemMessagePromptTemplate.from_template(sys_prompt)
        human_prompt = HumanMessagePromptTemplate.from_template(PROMPT_TEMPLATES["agent"])
        chat_prompt = ChatPromptTemplate.from_messages([system_prompt, human_prompt])

        agent = create_react_agent(chat_model, tools, chat_prompt, stop_sequence=["\nObserv"])
        agent_executor = AgentExecutor.from_agent_and_tools(
            agent=agent,
            tools=tools,
            verbose=False,
            handle_parsing_errors=True,
            max_iterations=6,
        )

        knowledgebases = list_kb_from_db(session)
        kbs = "".join(f"{kb['kb_name']} - {kb['kb_info']} \n" for kb in knowledgebases)
        code_interpreter.reset_outputs()

        task = asyncio.create_task(
            agent_executor.ainvoke(
                {"input": query, "history": histories, "knowledgebases": kbs,
                 "documents": documents}
            )
        )
        try:
            async for token in callback.aiter():
                yield json.dumps({"answer": token}, ensure_ascii=False).encode("utf-8")
            await asyncio.wait_for(task, timeout=TIME_OUT)
            output_files, output_codes = code_interpreter.get_outputs()
            if output_files:
                yield json.dumps(
                    {"answer": f"\n\n{output_files}\n\n![image]({output_files})"},
                    ensure_ascii=False,
                ).encode("utf-8")
            elif output_codes:
                yield json.dumps({"answer": f"\n\n{output_codes}"}, ensure_ascii=False).encode("utf-8")
        except asyncio.TimeoutError:
            task.cancel()
            yield json.dumps({"answer": "\n\n[超时] 模型响应超过限制时间。"},
                             ensure_ascii=False).encode("utf-8")
        except Exception as exc:
            yield json.dumps({"answer": f"\n\n[错误] {exc}"},
                             ensure_ascii=False).encode("utf-8")

    return StreamingResponse(agent_chat_iterator(), media_type="application/json")