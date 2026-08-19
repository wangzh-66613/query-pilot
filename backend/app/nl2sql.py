# -*- coding: utf-8 -*-
"""
QueryPilot NL2SQL 服务
======================
把用户的自然语言描述转换成 SQL 语句。

实现要点（我的风格）:
- 仅用标准库 urllib 发起 HTTP 请求，不引入第三方 HTTP 依赖，便于部署
- 自动探测多个 OpenAI 兼容端点，兼容不同代理网关的路径差异
- 兼容多种响应结构（标准 choices / content / result / text / 纯文本）
- 在 system prompt 中注入真实表结构(schema)，并要求只生成 SELECT + LIMIT
- 清理模型输出中的 markdown 代码块标记，保证返回纯净 SQL
"""
import json
import logging
import re
import urllib.request
from typing import Optional

from .config import get_settings

logger = logging.getLogger("querypilot.nl2sql")

# 依次探测的 OpenAI 兼容端点（相对 OPENAI_API_BASE）
CANDIDATE_ENDPOINTS = [
    "/v1/chat/completions",
    "/chat/completions",
    "/v1/completions",
]

REQUEST_TIMEOUT = 60

SYSTEM_PROMPT_TEMPLATE = """你是一个严谨的数据库专家，负责把用户的自然语言需求转换成 SQLite SQL。

数据库 schema 如下：
{schema}

严格遵守以下规则：
1. 只能生成 SELECT 查询语句，禁止 INSERT/UPDATE/DELETE/DROP/ALTER 等任何写操作。
2. 必须在末尾加上 LIMIT 子句，最多 {max_rows} 行。
3. 只输出 SQL 语句本身，不要任何解释、前缀、markdown 代码块标记。
4. 列名和表名如果包含中文或关键字，用双引号包裹。
5. 如果无法根据 schema 生成合理 SQL，只输出一行: --CANNOT_GENERATE--
"""


def build_schema_description(conn) -> str:
    """从 SQLite 连接读取真实表结构，作为 prompt 上下文。"""
    cur = conn.cursor()
    tables = [
        r[0]
        for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    lines = []
    for table in tables:
        cols = cur.execute(f'PRAGMA table_info("{table}")').fetchall()
        col_desc = ", ".join(
            f'"{c[1]}" {c[2]}' + (" PRIMARY KEY" if c[5] else "") for c in cols
        )
        lines.append(f"表 {table}: {col_desc}")
    cur.close()
    return "\n".join(lines) if lines else "(数据库为空)"


def _clean_sql(text: str) -> str:
    """去掉模型可能输出的 markdown 代码块标记和多余空白。"""
    text = text.strip()
    # 移除 ```sql ... ``` 围栏
    fence = re.match(r"^```(?:sql)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    # 移除行首的 "SQL:" 之类前缀
    text = re.sub(r"^(?:sql|查询语句|SQL 语句)\s*[:：]\s*", "", text, flags=re.IGNORECASE)
    return text.strip()


def _extract_content(raw) -> str:
    """兼容多种 API 响应格式，抽取生成的文本。"""
    if isinstance(raw, dict):
        if "choices" in raw and raw["choices"]:
            msg = raw["choices"][0].get("message") or {}
            return msg.get("content") or raw["choices"][0].get("text") or ""
        if "content" in raw:
            return str(raw["content"] or "")
        if "result" in raw:
            return str(raw["result"] or "")
        if "text" in raw:
            return str(raw["text"] or "")
        return json.dumps(raw, ensure_ascii=False)
    if isinstance(raw, str):
        return raw.strip()
    return str(raw).strip()


def _post_json(url: str, payload: dict, api_key: str) -> Optional[str]:
    """向单个端点发起请求；成功返回文本内容，否则返回 None。"""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            logger.debug("endpoint=%s status=%s", url, resp.status)
            try:
                raw = json.loads(body)
            except json.JSONDecodeError:
                raw = body  # 纯文本响应
            return _extract_content(raw)
    except Exception as exc:  # noqa: BLE001 - 需要探测下一个端点
        logger.info("endpoint %s 调用失败: %s", url, exc)
        return None


def generate_sql(natural_language: str, schema_text: str) -> dict:
    """
    入口函数：自然语言 -> SQL。
    返回 {"sql": str, "note": str, "ok": bool}
    """
    settings = get_settings()
    if not settings.nl2sql_enabled:
        return {
            "ok": False,
            "sql": "",
            "note": "NL2SQL 未启用：请在 backend/.env 配置 OPENAI_API_KEY / OPENAI_API_BASE / OPENAI_MODEL",
        }

    base = settings.openai_api_base.rstrip("/")
    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
        schema=schema_text, max_rows=settings.max_rows
    )

    payload = {
        "model": settings.openai_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": natural_language},
        ],
        "temperature": 0.0,
        "max_tokens": 512,
    }

    generated: Optional[str] = None
    for endpoint in CANDIDATE_ENDPOINTS:
        result = _post_json(base + endpoint, payload, settings.openai_api_key)
        if result is not None:
            generated = result
            logger.info("NL2SQL 使用端点: %s", base + endpoint)
            break

    if generated is None:
        return {
            "ok": False,
            "sql": "",
            "note": "调用大模型失败：所有候选端点均不可达，请检查 OPENAI_API_BASE 配置",
        }

    sql = _clean_sql(generated)
    if not sql or "--CANNOT_GENERATE--" in sql:
        return {
            "ok": False,
            "sql": "",
            "note": "模型无法根据当前描述生成合理的 SQL，请尝试更明确的描述",
        }

    return {"ok": True, "sql": sql, "note": "已生成 SQL，请确认后执行"}
