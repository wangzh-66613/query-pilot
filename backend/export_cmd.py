# -*- coding: utf-8 -*-
"""
QueryPilot 导出命令行工具（作业"自动化流程"要求的命令触发方式）
================================================================
一条命令完成「执行查询 + 导出文件」，无需打开浏览器。

用法:
    python export_cmd.py "SELECT emp_name, city, salary FROM employees LIMIT 10"
    python export_cmd.py "SELECT * FROM orders LIMIT 5" --format json
    python export_cmd.py "SELECT COUNT(*) FROM employees" --format csv -o out.csv
    python export_cmd.py "查询工资最高的员工" --nl          # 自然语言模式(需配置.env)

对应作业要求:
    "设计一个自动化步骤，使得执行查询和导出结果可以一键完成
     或通过一个简单的命令触发"
"""
import argparse
import json
import sys
import urllib.error
import urllib.request

BASE_URL = "http://127.0.0.1:8010"


def api_post(path: str, payload: dict) -> tuple[int, bytes, dict]:
    req = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            headers = dict(resp.headers)
            return resp.status, resp.read(), headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {}
    except urllib.error.URLError as e:
        print(f"[错误] 无法连接后端服务 {BASE_URL}: {e.reason}", file=sys.stderr)
        print("请先启动服务: cd backend && python -m uvicorn app.main:app --port 8010", file=sys.stderr)
        sys.exit(2)


def natural_to_sql(question: str) -> str:
    code, body, _ = api_post("/api/nl2sql", {"question": question})
    data = json.loads(body.decode("utf-8", errors="replace"))
    if code != 200 or not data.get("ok"):
        print(f"[错误] 自然语言转 SQL 失败: {data.get('note', body.decode('utf-8', errors='replace'))}", file=sys.stderr)
        sys.exit(1)
    print(f"[NL2SQL] 生成的 SQL:\n  {data['sql']}\n")
    return data["sql"]


def extract_filename(headers: dict, fallback: str) -> str:
    cd = headers.get("Content-Disposition", "")
    if 'filename="' in cd:
        return cd.split('filename="')[1].split('"')[0]
    return fallback


def main():
    parser = argparse.ArgumentParser(description="QueryPilot 一条命令查询并导出")
    parser.add_argument("query", help="SQL 语句；配合 --nl 时传自然语言描述")
    parser.add_argument("--format", "-f", choices=["csv", "json"], default="csv", help="导出格式，默认 csv")
    parser.add_argument("--output", "-o", help="输出文件路径（默认用服务端生成的文件名存到当前目录）")
    parser.add_argument("--nl", action="store_true", help="把 query 当作自然语言，先转成 SQL 再导出")
    args = parser.parse_args()

    sql = natural_to_sql(args.query) if args.nl else args.query

    print(f"[执行] {sql}")
    code, body, headers = api_post(f"/api/query/export/{args.format}", {"sql": sql})
    if code != 200:
        print(f"[错误] HTTP {code}: {body.decode('utf-8', errors='replace')}", file=sys.stderr)
        sys.exit(1)

    filename = args.output or extract_filename(headers, f"querypilot_export.{args.format}")
    with open(filename, "wb") as f:
        f.write(body)
    print(f"[完成] 已导出 {args.format.upper()} 文件: {filename} ({len(body)} 字节)")


if __name__ == "__main__":
    main()
