# -*- coding: utf-8 -*-
"""
QueryPilot 配置模块
===================
使用 pydantic-settings 从 backend/.env 加载配置。

我的风格:
- 配置项集中声明、带默认值，缺省也能跑（NL2SQL 未配置时优雅降级）
- 敏感信息（API Key）只从 .env 读取，绝不写入代码仓库
"""
import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.path.join(BACKEND_DIR, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- NL2SQL 大模型网关配置 ----
    # 注意: OPENAI_API_BASE 只填到 host:port, 不要带 /v1 后缀（代码会自动探测端点）
    openai_api_key: str = ""
    openai_api_base: str = ""
    openai_model: str = ""

    # ---- 查询保护 ----
    max_rows: int = 1000          # NL2SQL 强制 LIMIT 上限
    large_dataset_threshold: int = 10000  # 超过该行数导出前弹确认
    query_timeout_seconds: int = 30

    # ---- 服务 ----
    host: str = "127.0.0.1"
    port: int = 8010
    cors_origins: str = "*"
    log_level: str = "INFO"

    @property
    def nl2sql_enabled(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_base and self.openai_model)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
