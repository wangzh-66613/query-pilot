# -*- coding: utf-8 -*-
"""
QueryPilot 后端主应用
=====================
一个"自然语言驱动 + 可导出"的数据库查询工具。

API 一览（与同事版接口路径刻意做出区分，体现自己的风格）:
    GET  /api/health                          健康检查
    GET  /api/schema                          获取表结构（供 NL2SQL 与前端展示）
    POST /api/query/run                       执行 SELECT 查询
    POST /api/query/export/csv                执行查询并导出 CSV
    POST /api/query/export/json               执行查询并导出 JSON
    POST /api/nl2sql                          自然语言转 SQL
    GET  /api/history                         查询历史
    GET  /api/settings                        NL2SQL 是否启用等前端配置

设计说明（我的风格）:
- 使用标准库 sqlite3，演示库零依赖；SQL 执行前做白名单校验，只允许 SELECT
- CSV 导出写入 UTF-8 BOM，保证 Excel 打开中文不乱码
- 查询历史写入 SQLite 同库的 _query_history 表，重启不丢失
- 通过 StaticFiles 直接托管 frontend/，单端口即可演示
"""
import csv
import io
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import closing

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import get_settings
from .nl2sql import build_schema_description, generate_sql

# --------------------------------------------------------------------------- #
# 基础设置
# --------------------------------------------------------------------------- #
settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
)
logger = logging.getLogger("querypilot")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_PATH = os.path.join(BASE_DIR, "data", "querypilot_demo.db")
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

app = FastAPI(title="QueryPilot", version="1.0.0", description="自然语言驱动的数据库查询与导出工具")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --------------------------------------------------------------------------- #
# SQL 安全校验
# --------------------------------------------------------------------------- #
# 只允许 SELECT / WITH ... SELECT；禁止任何写操作与危险关键字
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|detach|reindex|vacuum|pragma)\b",
    re.IGNORECASE,
)


def validate_select_sql(sql: str) -> None:
    """只放行 SELECT 查询，否则抛 400。"""
    stripped = sql.strip().rstrip(";").strip()
    if not stripped:
        raise HTTPException(status_code=400, detail="SQL 语句为空")
    if _FORBIDDEN.search(stripped):
        raise HTTPException(status_code=400, detail="出于安全考虑，只允许执行 SELECT 查询")
    head = stripped.split(None, 1)[0].lower()
    if head not in ("select", "with"):
        raise HTTPException(status_code=400, detail="只支持 SELECT 查询语句")


def ensure_limit(sql: str) -> str:
    """若用户未写 LIMIT，则自动追加，避免一次拉取过多数据。"""
    stripped = sql.strip().rstrip(";").strip()
    if re.search(r"\blimit\b", stripped, re.IGNORECASE):
        return stripped
    return f"{stripped}\nLIMIT {settings.max_rows}"


# --------------------------------------------------------------------------- #
# 数据库辅助
# --------------------------------------------------------------------------- #
def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_history_table() -> None:
    with closing(connect()) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS _query_history (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                sql_text    TEXT NOT NULL,
                row_count   INTEGER NOT NULL,
                elapsed_ms  INTEGER NOT NULL,
                created_at  TEXT NOT NULL
            )
            """
        )
        conn.commit()


init_history_table()


def record_history(sql_text: str, row_count: int, elapsed_ms: int) -> None:
    try:
        with closing(connect()) as conn:
            conn.execute(
                "INSERT INTO _query_history(sql_text, row_count, elapsed_ms, created_at) "
                "VALUES (?,?,?,datetime('now','localtime'))",
                (sql_text, row_count, elapsed_ms),
            )
            conn.commit()
    except Exception as exc:  # noqa: BLE001 - 历史记录失败不应影响主流程
        logger.warning("写入查询历史失败: %s", exc)


def execute_query(sql: str) -> dict:
    """执行 SELECT 并返回 {columns, rows, row_count, elapsed_ms}。"""
    validate_select_sql(sql)
    safe_sql = ensure_limit(sql)
    start = time.perf_counter()
    with closing(connect()) as conn:
        cur = conn.cursor()
        try:
            cur.execute(safe_sql)
            rows = cur.fetchall()
        except sqlite3.Error as exc:
            raise HTTPException(status_code=400, detail=f"SQL 执行错误: {exc}") from exc
        finally:
            cur.close()
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    columns = [d[0] for d in cur.description] if cur.description else []
    data = [list(r) for r in rows]
    record_history(safe_sql, len(data), elapsed_ms)
    return {
        "columns": columns,
        "rows": data,
        "row_count": len(data),
        "elapsed_ms": elapsed_ms,
        "sql": safe_sql,
    }


# --------------------------------------------------------------------------- #
# 请求模型
# --------------------------------------------------------------------------- #
class QueryRequest(BaseModel):
    sql: str = Field(..., description="要执行的 SELECT 语句")


class NL2SQLRequest(BaseModel):
    question: str = Field(..., description="自然语言查询意图")


# --------------------------------------------------------------------------- #
# 路由
# --------------------------------------------------------------------------- #
@app.get("/api/health")
def health():
    return {"status": "ok", "app": "QueryPilot", "db": os.path.exists(DB_PATH)}


@app.get("/api/schema")
def schema():
    """返回所有表的结构，供前端展示与 NL2SQL 使用。"""
    with closing(connect()) as conn:
        cur = conn.cursor()
        tables = [
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '\\_%' ESCAPE '\\' "
                "ORDER BY name"
            )
        ]
        result = {}
        for t in tables:
            cols = cur.execute(f'PRAGMA table_info("{t}")').fetchall()
            result[t] = [
                {"name": c[1], "type": c[2], "pk": bool(c[5])} for c in cols
            ]
        cur.close()
    return {"tables": result}


@app.post("/api/query/run")
def run_query(req: QueryRequest):
    return execute_query(req.sql)


@app.post("/api/query/export/csv")
def export_csv(req: QueryRequest):
    result = execute_query(req.sql)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(result["columns"])
    writer.writerows(result["rows"])
    # 写入 UTF-8 BOM，确保 Excel 正确识别中文
    payload = ("\ufeff" + buf.getvalue()).encode("utf-8")
    filename = f"querypilot_{int(time.time())}.csv"
    return Response(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/query/export/json")
def export_json(req: QueryRequest):
    result = execute_query(req.sql)
    records = [dict(zip(result["columns"], row)) for row in result["rows"]]
    payload = json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8")
    filename = f"querypilot_{int(time.time())}.json"
    return Response(
        content=payload,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/nl2sql")
def nl2sql(req: NL2SQLRequest):
    with closing(connect()) as conn:
        schema_text = build_schema_description(conn)
    return generate_sql(req.question, schema_text)


@app.get("/api/history")
def history(limit: int = 20):
    with closing(connect()) as conn:
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT sql_text, row_count, elapsed_ms, created_at FROM _query_history "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        cur.close()
    return {"items": [dict(r) for r in rows]}


@app.get("/api/settings")
def get_app_settings():
    return {
        "nl2sql_enabled": settings.nl2sql_enabled,
        "model": settings.openai_model or "",
        "large_dataset_threshold": settings.large_dataset_threshold,
    }


# --------------------------------------------------------------------------- #
# 静态前端
# --------------------------------------------------------------------------- #
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
