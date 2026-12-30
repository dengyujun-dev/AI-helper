# -*- coding: utf-8 -*-
"""知识库检索评测：BM25 / 向量 / RRF 混合。

题库：examples/kb/questions.jsonl；语料：examples/kb/*.md。
不调用对话模型，只测检索层：
    - bm25       : jieba 中文分词的 BM25
    - vector     : bge-large-zh-v1.5（硅基流动 embedding 接口）+ 余弦相似度
    - hybrid_rrf : BM25 与 vector 的 RRF（k=60）融合

用法：
    python eval/rag_eval.py
    python eval/rag_eval.py --out docs/rag_eval.md
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import jieba  # noqa: E402
import numpy as np  # noqa: E402
import requests  # noqa: E402
from langchain_community.retrievers import BM25Retriever  # noqa: E402
from langchain_core.documents import Document  # noqa: E402
from langchain_text_splitters import RecursiveCharacterTextSplitter  # noqa: E402

from configs.setting import api_key, base_url, embedding_model_name, embedding_model_path  # noqa: E402

CHUNK_SIZE = 128
CHUNK_OVERLAP = 20
EMBED_BACKEND = ""


def load_chunks() -> list[Document]:
    docs = []
    for path in sorted((ROOT / "examples" / "kb").glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        docs.append(Document(page_content=raw, metadata={"source": path.name}))
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", "。", "，", " ", ""],
    )
    return splitter.split_documents(docs)


def embed_texts(texts: list[str]) -> list[list[float]]:
    global EMBED_BACKEND
    if api_key and EMBED_BACKEND != "local":
        try:
            resp = requests.post(
                base_url.rstrip("/") + "/embeddings",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": embedding_model_name, "input": texts},
                timeout=60,
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            EMBED_BACKEND = "api:" + embedding_model_name
            return [item["embedding"] for item in data]
        except Exception:
            EMBED_BACKEND = "local"

    # 本地模型兜底：embedding_model_path 或同级 PythonProject1/models 下的 bge 模型
    from sentence_transformers import SentenceTransformer
    candidates = [
        Path(embedding_model_path),
        ROOT.parent / "models" / "AI-ModelScope" / "bge-large-zh-v1___5",
        ROOT.parent / "models" / "AI-ModelScope" / "bge-large-zh-v1.5",
        ROOT.parents[1].parent / "models" / "AI-ModelScope" / "bge-large-zh-v1___5",
        ROOT.parents[1].parent / "models" / "AI-ModelScope" / "bge-large-zh-v1.5",
    ]
    model_path = next((p for p in candidates if p.exists()), None)
    if model_path is None:
        raise RuntimeError("未找到本地 bge 模型，且 embedding API 不可用")
    model = SentenceTransformer(str(model_path), device="cpu")
    vecs = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    EMBED_BACKEND = "local:" + model_path.name
    return [v.tolist() for v in vecs]


def rrf_merge(lists: list[list[Document]], k: int = 60, limit: int = 5) -> list[Document]:
    scores: dict[str, float] = {}
    docs: dict[str, Document] = {}
    for ranked in lists:
        for rank, doc in enumerate(ranked, 1):
            key = doc.page_content
            docs[key] = doc
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    keys = sorted(scores, key=lambda x: scores[x], reverse=True)[:limit]
    return [docs[k] for k in keys]


def rank_of(hits: list[Document], expected: str) -> int:
    for i, d in enumerate(hits, 1):
        if d.metadata.get("source") == expected:
            return i
    return 0


def summarize(mode: str, cases: list[dict], rows: list[dict], elapsed_ms: int) -> dict:
    n = len(cases)
    return {
        "mode": mode,
        "recall@1": sum(1 for r in rows if r["rank"] == 1) / n,
        "recall@3": sum(1 for r in rows if 0 < r["rank"] <= 3) / n,
        "recall@5": sum(1 for r in rows if 0 < r["rank"] <= 5) / n,
        "mrr": sum(1.0 / r["rank"] for r in rows if r["rank"]) / n,
        "avg_ms": int(elapsed_ms / n),
        "rows": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--out", default=str(ROOT / "docs" / "rag_eval.md"))
    args = ap.parse_args()
    top_k = args.top_k

    chunks = load_chunks()
    cases = [json.loads(line) for line in
             (ROOT / "examples" / "kb" / "questions.jsonl").read_text(encoding="utf-8").splitlines()
             if line.strip()]

    bm25 = BM25Retriever.from_documents(chunks, preprocess_func=jieba.lcut_for_search)
    bm25.k = top_k

    results = []
    started = time.time()
    bm25_rows = []
    for c in cases:
        hits = bm25.invoke(c["q"])[:top_k]
        bm25_rows.append({"rank": rank_of(hits, c["expected_doc"]),
                          "top": [h.metadata.get("source") for h in hits[:3]]})
    results.append(summarize("bm25", cases, bm25_rows, int((time.time() - started) * 1000)))

    vector_ok = False
    note = ""
    try:
        started = time.time()
        doc_vecs = np.array(embed_texts([c.page_content for c in chunks]), dtype=float)
        doc_vecs /= np.linalg.norm(doc_vecs, axis=1, keepdims=True) + 1e-12
        query_vecs = np.array(embed_texts([c["q"] for c in cases]), dtype=float)
        query_vecs /= np.linalg.norm(query_vecs, axis=1, keepdims=True) + 1e-12
        sims = query_vecs @ doc_vecs.T
        vec_rows, hybrid_rows = [], []
        for i, c in enumerate(cases):
            order = np.argsort(-sims[i])[:top_k]
            vhits = [chunks[j] for j in order]
            bhits = bm25.invoke(c["q"])[:top_k]
            hhits = rrf_merge([bhits, vhits], limit=top_k)
            vec_rows.append({"rank": rank_of(vhits, c["expected_doc"]),
                             "top": [h.metadata.get("source") for h in vhits[:3]]})
            hybrid_rows.append({"rank": rank_of(hhits, c["expected_doc"]),
                                "top": [h.metadata.get("source") for h in hhits[:3]]})
        vec_elapsed = int((time.time() - started) * 1000 / 2)
        results.append(summarize("vector", cases, vec_rows, vec_elapsed))
        results.append(summarize("hybrid_rrf", cases, hybrid_rows, vec_elapsed))
        vector_ok = True
    except Exception as exc:
        note = f"vector / hybrid_rrf 未运行：{exc}"

    lines = [
        "# RAG 检索评测",
        "",
        f"- 时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- 语料：`examples/kb/*.md`，切块 chunk_size={CHUNK_SIZE}、chunk_overlap={CHUNK_OVERLAP}，共 {len(chunks)} 块",
        f"- 题库：{len(cases)} 题；命中判定：返回块 source 文档名等于 expected_doc",
        f"- 向量模型：{embedding_model_name}（运行后端：{EMBED_BACKEND or '未运行'}）",
        "",
        "| 模式 | Recall@1 | Recall@3 | Recall@5 | MRR | 平均耗时 |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['mode']} | {r['recall@1']:.1%} | {r['recall@3']:.1%} | "
                     f"{r['recall@5']:.1%} | {r['mrr']:.3f} | {r['avg_ms']} ms |")
    if note:
        lines += ["", f"> {note}"]
    lines += ["", "## 分题明细（BM25）", "", "| # | 问题 | 期望文档 | 命中排名 | Top3 |", "|---|---|---|---|---|"]
    for c, row in zip(cases, bm25_rows):
        lines.append(f"| {c['id']} | {c['q']} | {c['expected_doc']} | "
                     f"{row['rank'] or '未命中'} | {' / '.join(row['top']) or '-'} |")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    for r in results:
        print(f"{r['mode']:>10}: R@1={r['recall@1']:.1%} R@3={r['recall@3']:.1%} "
              f"R@5={r['recall@5']:.1%} MRR={r['mrr']:.3f} avg={r['avg_ms']}ms")
    if note:
        print(note)
    print("报告写入", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())