# -*- coding: utf-8 -*-
"""
QueryPilot 示例数据库生成脚本
=============================
生成一个包含中文业务数据的 SQLite 示例库 data/querypilot_demo.db，
包含三张互相关联的表：departments(部门)、employees(员工)、orders(订单)。

用法:
    python seed_data.py [--force]

设计说明（我的风格）:
- 数据全部为贴近真实办公场景的中文内容，便于演示中文导出不乱码
- 使用参数化 SQL 插入，避免注入
- 随机种子固定(42)，保证每次生成的数据一致，方便复现演示
"""
import argparse
import os
import random
import sqlite3
from datetime import date, timedelta

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "data", "querypilot_demo.db")

DEPARTMENTS = [
    ("D01", "研发部", "张建国"),
    ("D02", "市场部", "李秀兰"),
    ("D03", "财务部", "王志强"),
    ("D04", "人力资源部", "赵敏"),
    ("D05", "运维部", "陈国栋"),
]

EMPLOYEE_NAMES = [
    ("刘晓芳", "女"), ("宋子豪", "男"), ("唐雨薇", "女"), ("韩立群", "男"),
    ("冯雅琴", "女"), ("董文博", "男"), ("萧红", "女"), ("程光辉", "男"),
    ("曹丽娟", "女"), ("袁浩然", "男"), ("邓晓燕", "女"), ("许文强", "男"),
    ("傅彩云", "女"), ("沈括", "男"), ("曾红梅", "女"), ("吕正阳", "男"),
    ("苏婉婷", "女"), ("卢俊义", "男"), ("蒋欣怡", "女"), ("蔡国华", "男"),
    ("贾迎春", "女"), ("丁一凡", "男"), ("魏子萱", "女"), ("薛仁贵", "男"),
    ("叶知秋", "女"), ("阎锡山", "男"), ("余巧云", "女"), ("潘冬子", "男"),
    ("杜若曦", "女"), ("戴安邦", "男"), ("夏梦琪", "女"), ("钟跃民", "男"),
    ("汪明荃", "女"), ("田家乐", "男"), ("任盈盈", "女"), ("姜大伟", "男"),
    ("范晓萱", "女"), ("方正贤", "男"), ("石慧敏", "女"), ("姚广孝", "男"),
]

CITIES = ["北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "西安", "南京", "重庆"]
PRODUCTS = [
    ("智能门禁终端", 3200.00),
    ("数据查询一体机", 12800.00),
    ("网络安全审计设备", 8600.00),
    ("服务器托管年费", 5400.00),
    ("等保测评服务", 15000.00),
    ("数据恢复服务", 2600.00),
    ("安全培训套餐", 4800.00),
    ("防火墙策略优化", 6900.00),
]
ORDER_STATUS = ["已完成", "进行中", "已取消", "待支付"]


def build_db(force: bool = False) -> None:
    if os.path.exists(DB_PATH):
        if not force:
            print(f"数据库已存在: {DB_PATH} (加 --force 可重建)")
            return
        os.remove(DB_PATH)

    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    random.seed(42)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE departments (
            dept_id     TEXT PRIMARY KEY,
            dept_name   TEXT NOT NULL,
            manager     TEXT NOT NULL
        );

        CREATE TABLE employees (
            emp_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            emp_name    TEXT NOT NULL,
            gender      TEXT NOT NULL,
            dept_id     TEXT NOT NULL REFERENCES departments(dept_id),
            city        TEXT NOT NULL,
            salary      REAL NOT NULL,
            hire_date   TEXT NOT NULL
        );

        CREATE TABLE orders (
            order_id    TEXT PRIMARY KEY,
            product     TEXT NOT NULL,
            amount      REAL NOT NULL,
            status      TEXT NOT NULL,
            emp_id      INTEGER NOT NULL REFERENCES employees(emp_id),
            order_date  TEXT NOT NULL
        );

        CREATE INDEX idx_emp_dept  ON employees(dept_id);
        CREATE INDEX idx_ord_emp   ON orders(emp_id);
        CREATE INDEX idx_ord_date  ON orders(order_date);
        """
    )

    cur.executemany(
        "INSERT INTO departments(dept_id, dept_name, manager) VALUES (?,?,?)",
        DEPARTMENTS,
    )

    emp_rows = []
    for i, (name, gender) in enumerate(EMPLOYEE_NAMES, start=1):
        dept = DEPARTMENTS[(i - 1) % len(DEPARTMENTS)][0]
        city = random.choice(CITIES)
        salary = round(random.uniform(8000, 32000), 2)
        hire = date(2015, 1, 1) + timedelta(days=random.randint(0, 4000))
        emp_rows.append((name, gender, dept, city, salary, hire.isoformat()))
    cur.executemany(
        "INSERT INTO employees(emp_name, gender, dept_id, city, salary, hire_date) "
        "VALUES (?,?,?,?,?,?)",
        emp_rows,
    )

    ord_rows = []
    start = date(2025, 1, 1)
    for i in range(1, 121):
        product, price = random.choice(PRODUCTS)
        qty = random.randint(1, 5)
        status = random.choice(ORDER_STATUS)
        emp_id = random.randint(1, len(EMPLOYEE_NAMES))
        odate = start + timedelta(days=random.randint(0, 560))
        ord_rows.append(
            (f"SO-2026-{i:04d}", product, round(price * qty, 2), status, emp_id, odate.isoformat())
        )
    cur.executemany(
        "INSERT INTO orders(order_id, product, amount, status, emp_id, order_date) "
        "VALUES (?,?,?,?,?,?)",
        ord_rows,
    )

    conn.commit()
    counts = {}
    for t in ("departments", "employees", "orders"):
        counts[t] = cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    conn.close()
    print(f"示例数据库生成完成: {DB_PATH}")
    for t, c in counts.items():
        print(f"  - {t}: {c} 行")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成 QueryPilot 示例数据库")
    parser.add_argument("--force", action="store_true", help="覆盖已有数据库")
    args = parser.parse_args()
    build_db(force=args.force)
