# 待办清单（全栈版）

Flask + SQLite 全栈待办应用：后端提供 REST API，前端调用 API，数据存在 SQLite 数据库里。

## 技术栈

- 后端：Python 3 + Flask（仅此一个依赖）+ 标准库 `sqlite3`
- 前端：HTML + CSS + JavaScript（`static/` 下已拆分为 `index.html` / `style.css` / `app.js`）
- 数据库：SQLite，文件在 `data/todo.db`（已加入 `.gitignore`，不入库）

## 功能

- 添加 / 删除 / 勾选完成待办事项
- 分类：工作 / 生活 / 其他；优先级：高 / 中 / 低
- 截止日期，过期自动标红提示“已逾期”
- **子任务**：每个任务可加多个子任务，单独勾选、删除
- **标签**：任务可打多个标签，按标签筛选、按标签搜索
- **重复任务**：每天 / 每周重复，完成后自动生成下一期
- **搜索与排序**：按标题、标签搜索；按创建时间、截止日期、优先级、标题排序
- **统计面板**：全部、未完成、本周完成、已逾期数量
- 筛选：全部 / 未完成 / 已完成；一键清除已完成
- **导入 / 导出 JSON**：整库导出、从 JSON 文件导入
- 离线回退：后端连不上时，前端自动切换到浏览器 localStorage 模式

## 运行

```bash
pip install -r requirements.txt
python app.py
# 打开 http://127.0.0.1:5000
```

指定数据库文件：`TODO_DB=/path/to/todo.db python app.py`

## 测试

```bash
python -m unittest discover -s tests -v
```

测试用 Flask 测试客户端，覆盖创建、校验、更新、子任务、搜索筛选、统计、重复任务、导入导出、清除已完成。

## API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/tasks` | 列表，支持 `q` `status` `category` `priority` `tag` `sort` `order` |
| POST | `/api/tasks` | 新建任务 |
| GET / PUT / DELETE | `/api/tasks/<id>` | 查询 / 修改 / 删除 |
| POST | `/api/tasks/<id>/toggle` | 勾选完成（重复任务自动生成下一期） |
| DELETE | `/api/tasks/completed` | 清除已完成 |
| POST | `/api/tasks/<id>/subtasks` | 添加子任务 |
| PUT / DELETE | `/api/subtasks/<id>` | 修改 / 删除子任务 |
| GET | `/api/tags` | 标签列表及数量 |
| GET | `/api/stats` | 统计数据 |
| GET | `/api/tasks/export` | 导出全部任务 JSON |
| POST | `/api/tasks/import` | 导入任务数组 |

## 项目结构

```
todo-app/
├── app.py              # Flask 应用 + REST API + SQLite
├── requirements.txt    # Flask
├── static/
│   ├── index.html      # 页面结构
│   ├── style.css       # 样式
│   └── app.js          # 前端逻辑（API 调用 + localStorage 回退）
├── tests/
│   └── test_app.py     # 单元测试
└── data/               # SQLite 数据库（运行时生成，不入库）
```

## 作者

Terry — X: [@skyxxzam](https://x.com/skyxxzam) — skyxxzam@gmail.com
