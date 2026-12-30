# -*- coding: utf-8 -*-
"""心知天气工具（兼容旧调用；Agent 主链路通过 MCP server 的 weather 工具）。"""
import requests

from configs.setting import TIME_OUT, weather_api_key


class WeatherCheck:
    def __init__(self, api_key: str):
        self.api_key = api_key

    def run(self, city: str) -> str:
        city = (city or "").split("\n")[0].strip()
        if not city:
            return "错误：缺少城市名"
        if not self.api_key:
            return "错误：未配置 XINZHI_WEATHER_API_KEY"
        try:
            response = requests.get(
                "https://api.seniverse.com/v3/weather/now.json",
                params={"key": self.api_key, "location": city,
                        "language": "zh-Hans", "unit": "c"},
                timeout=min(TIME_OUT, 15),
            )
            if response.status_code == 200:
                data = response.json()["results"][0]["now"]
                return f"{city}的天气是{data['text']}，温度为{data['temperature']}°C"
            return f"错误码: {response.status_code}, 无法获取{city}的天气信息"
        except Exception as exc:
            return f"查询天气失败：{exc}"


weather_check = WeatherCheck(weather_api_key)