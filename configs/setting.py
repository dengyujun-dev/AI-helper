# -*- coding: utf-8 -*-
"""统一配置：优先读环境变量，其次读项目根目录 .env。

所有密钥只从 .env / 环境变量读取，禁止写进源码。
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # 没装 python-dotenv 时仍可从系统环境变量读取
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"
if load_dotenv is not None:
    load_dotenv(dotenv_path=ENV_FILE, override=False)


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


# LLM（OpenAI 兼容接口：硅基流动 / Ollama / vLLM 都可）
chat_model_name = _env("CHAT_MODEL", "Qwen/Qwen2.5-72B-Instruct")
api_key = _env("SILICONFLOW_API_KEY")
base_url = _env("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1")

# Embedding（知识库）
embedding_backend = _env("EMBEDDING_BACKEND", "api").lower()  # api 或 local
embedding_model_name = _env("EMBEDDING_MODEL", "BAAI/bge-large-zh-v1.5")
embedding_model_path = _env(
    "EMBEDDING_MODEL_PATH",
    str(BASE_DIR / "models" / "AI-ModelScope" / "bge-large-zh-v1___5"),
)

# 外部工具密钥
weather_api_key = _env("XINZHI_WEATHER_API_KEY")
serpapi_key = _env("SERPAPI_KEY")
serpapi_proxy = _env("SERPAPI_PROXY")

# 目录
KB_DIR = _env("KB_DIR", str(BASE_DIR / "knowledgebases"))
TEMP_KB_DIR = _env("TEMP_KB_DIR", str(BASE_DIR / "temp" / "knowledgebases"))
FILE_STORAGE_DIR = _env("FILE_STORAGE_DIR", str(BASE_DIR / "data"))
TEMP_FILE_STORAGE_DIR = _env("TEMP_FILE_STORAGE_DIR", str(BASE_DIR / "temp" / "data"))
MEDIA_DIR = _env("MEDIA_DIR", str(BASE_DIR / "temp" / "medias"))
SQLALCHEMY_DATABASE = _env("SQLALCHEMY_DATABASE", str(BASE_DIR / "db_server" / "data"))
SQLALCHEMY_DATABASE_URI = _env(
    "SQLALCHEMY_DATABASE_URI",
    "sqlite:///" + (Path(SQLALCHEMY_DATABASE) / "info.db").as_posix(),
)

for _d in (KB_DIR, TEMP_KB_DIR, FILE_STORAGE_DIR, TEMP_FILE_STORAGE_DIR,
           MEDIA_DIR, SQLALCHEMY_DATABASE):
    os.makedirs(_d, exist_ok=True)

# 超时与上传限制
TIME_OUT = int(_env("TIME_OUT", "60"))
MAX_UPLOAD_BYTES = int(_env("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))
ALLOWED_UPLOAD_EXT = {".txt", ".md", ".pdf", ".csv"}