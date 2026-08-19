# QueryPilot · 数据库查询与导出工具

> 自然语言驱动的数据库查询工具，支持查询结果一键导出为 CSV / JSON。
> 本项目为 AI 实战作业独立完成版本，技术栈与界面风格均为自主设计。

## 一、作业要求对应关系

| 作业要求 | 本项目实现 | 对应代码 |
| --- | --- | --- |
| ① 点击 EXECUTE &amp; EXPORT 按钮，可选择 CSV/JSON 导出列表数据 | 编辑器右上角绿色下拉按钮，一键完成「执行查询 + 下载文件」 | 前端 `runAndExport()` + 后端 `/api/query/export/*` |
| ② 点击查询导出按钮，弹出对话框提示导出 CSV 或 JSON | 查询成功后弹出居中模态对话框 + 黄色 AI 建议卡片，二选一导出 | 前端 `openModal()` / `showAi()` |
| ③ 点击 NATURAL LANGUAGE，输入自然语言生成 SQL | 顶部自然语言输入框，调用大模型生成 SQL 填入编辑器供确认 | 前端 `nl2sql()` + 后端 `/api/nl2sql` |

## 二、技术栈（我的风格）

- **后端**：Python FastAPI + 标准库 sqlite3，零 ORM 依赖，启动快
- **前端**：单个 `index.html`（原生 JS + CSS），**无需 npm 构建**，深色数据库控制台主题
- **数据库**：SQLite 中文示例库（部门/员工/订单三表），开箱即用
- **NL2SQL**：OpenAI 兼容协议，多端点自动探测 + 多响应格式兼容

> 与参考实现的差异：参考版为 React + Refine 5 + TypeScript + PostgreSQL/MySQL；
> 本版为单文件前端 + SQLite + 标准库 HTTP，部署与演示成本显著更低。

## 三、目录结构

```
QueryPilot/
├── backend/
│   ├── app/
│   │   ├── main.py        # FastAPI 主应用（查询/导出/历史/schema）
│   │   ├── nl2sql.py      # 自然语言转 SQL 服务
│   │   └── config.py      # 配置加载（pydantic-settings）
│   ├── seed_data.py       # 生成示例数据库脚本
│   ├── requirements.txt   # 依赖清单
│   ├── .env.example       # 环境变量模板
│   └── .env               # 实际配置（需填自己的 Key，勿提交）
├── frontend/
│   └── index.html         # 单文件前端页面
└── data/
    └── querypilot_demo.db # SQLite 示例库（自动生成）
```

## 四、快速开始

### 1. 安装依赖
```bash
pip install -r backend/requirements.txt
```

### 2. 生成示例数据库（首次运行）
```bash
python backend/seed_data.py
```

### 3. 配置 NL2SQL（可选）
复制 `backend/.env.example` 为 `backend/.env`，填入自己的大模型网关信息：
```env
OPENAI_API_KEY=你的Key
OPENAI_API_BASE=http://网关地址:端口    # 不要带 /v1 后缀
OPENAI_MODEL=模型名称
```
> 不配置也能使用查询和导出功能，NL2SQL 会优雅降级提示。

### 4. 启动服务
```bash
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```
浏览器访问 <http://127.0.0.1:8010> 即可。

### 5. 命令行一键查询并导出（自动化流程）
```bash
cd backend
python export_cmd.py "SELECT emp_name, city, salary FROM employees LIMIT 10"            # 默认导出 CSV
python export_cmd.py "SELECT * FROM orders LIMIT 5" --format json -o orders.json        # 导出 JSON
python export_cmd.py "查询工资最高的 5 名员工" --nl                                       # 自然语言模式
```

## 五、结果截图

`screenshots/` 目录已附功能运行截图（提交用）：

| 文件 | 内容 |
| --- | --- |
| 01_主界面_查询与导出结果.png | 查询成功 + AI 建议卡片主动询问是否导出 |
| 02_导出确认对话框.png | "需要将它导出为 CSV 或 JSON 文件吗？"确认对话框 |
| 03_一键导出下拉菜单.png | EXECUTE &amp; EXPORT 下拉菜单（查询并导出 CSV/JSON） |
| 04_CLI命令导出结果.txt | 命令行一条命令完成查询+导出的运行记录 |

> 页面还支持演示模式：访问 `?demo=1/2/3` 可自动重现上述三种界面状态。

## 五、API 一览

| 方法 | 路径 | 功能 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查 |
| GET | `/api/schema` | 获取表结构 |
| POST | `/api/query/run` | 执行 SELECT 查询 |
| POST | `/api/query/export/csv` | 执行查询并导出 CSV（带 BOM，Excel 中文不乱码） |
| POST | `/api/query/export/json` | 执行查询并导出 JSON |
| POST | `/api/nl2sql` | 自然语言转 SQL |
| GET | `/api/history` | 查询历史 |
| GET | `/api/settings` | 前端配置（NL2SQL 是否启用等） |

## 六、安全与可靠性设计

- **只允许 SELECT**：SQL 执行前白名单校验，拦截 INSERT/UPDATE/DELETE/DROP 等写操作
- **强制 LIMIT**：未写 LIMIT 的查询自动追加上限（默认 1000 行）
- **CSV 带 BOM**：导出 CSV 写入 UTF-8 BOM，Excel 打开中文不乱码
- **大数据集确认**：导出超过阈值（默认 1 万行）前弹确认
- **历史持久化**：查询历史写入 SQLite，重启不丢失

## 七、非目标（Non-goals）

- 不做写操作（增删改），仅查询与导出
- 不做用户登录与权限管理（本地演示工具）
- 不做 MySQL/PostgreSQL 多数据源适配（聚焦 SQLite 演示）
- 不做分页/虚拟滚动等超大数据优化
