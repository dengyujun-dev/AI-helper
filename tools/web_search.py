# -*- coding: utf-8 -*-
"""SerpAPI 网络搜索工具。"""
import requests

from configs.setting import TIME_OUT, serpapi_key, serpapi_proxy


class WebSearch:
    def __init__(self, api_key: str, proxy: str = ""):
        self.api_key = api_key
        self.proxy = proxy

    def run(self, query: str) -> str:
        if not self.api_key:
            return "错误：未配置 SERPAPI_KEY"
        params = {
            "q": query,
            "api_key": self.api_key,
            "engine": "baidu",
            "rn": 5,
        }
        if self.proxy:
            params["proxy"] = self.proxy
        try:
            response = requests.get("https://serpapi.com/search", params=params,
                                    timeout=TIME_OUT)
            if response.status_code != 200:
                return f"无法获取{query}的信息（HTTP {response.status_code}）"
            data = response.json()
            results = data.get("organic_results") or []
            if not results:
                return f"没有搜索到与 {query} 相关的结果"
            first = results[0]
            items = first.get("related_news") or results
            return "".join(
                f"titles:\n{r.get('title', '')} \nlinks:\n{r.get('link', '')}\n"
                f"snippets:\n{r.get('snippet', '')}\n"
                for r in items
            )
        except Exception as exc:
            return f"搜索失败：{exc}"


web_search = WebSearch(serpapi_key, serpapi_proxy)