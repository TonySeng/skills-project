"""Tool Registry 模板 + 单个工具的标准写法。

复制后修改：
1. 把 tools/ 目录下每个工具按本模板写
2. 在 tools/__init__.py 里集中注册
3. agent loop 通过 get_openai_tools() 和 EXECUTORS 调用
"""

# ════════════════════════════════════════════════════════════════
# 一、单个工具文件示例：tools/personal_todos.py
# ════════════════════════════════════════════════════════════════

from datetime import datetime
from sqlalchemy import select


# ─── Schema 定义（OpenAI Chat Completions tools 协议） ───
LIST_PERSONAL_TODOS = {
    "name": "list_personal_todos",
    "description": "列出当前用户的个人待办（不包含项目任务）。",
    "parameters": {
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "enum": ["todo", "done"],
                "description": "状态筛选，不传则返回全部",
            },
        },
        "required": [],
    },
}


# ─── Executor 实现 ───
async def list_personal_todos(db, user, params: dict) -> dict:
    """
    Executor 契约：
    - 签名：async (db, user, params: dict) -> dict
    - 成功：返回 dict（建议含 ok: True 或业务数据）
    - 失败：返回 {"error": "原因"}，不要 raise
    - 创建/更新：强烈建议返回 edit_url 让 LLM 在回复中插入链接
    """
    # 模型类未导入会报错，这里仅作示例
    from app.models.personal_todo import PersonalTodo

    stmt = select(PersonalTodo).where(PersonalTodo.user_id == user.id)
    status = params.get("status")
    if status:
        stmt = stmt.where(PersonalTodo.status == status)
    stmt = stmt.order_by(
        PersonalTodo.due_at.asc().nulls_last(),
        PersonalTodo.created_at.desc(),
    ).limit(50)
    result = await db.execute(stmt)
    todos = list(result.scalars().all())

    return {
        "count": len(todos),
        "todos": [
            {
                "id": str(t.id),
                "title": t.title,
                "due_at": t.due_at.isoformat() if t.due_at else None,
                "status": t.status,
            }
            for t in todos
        ],
    }


ADD_PERSONAL_TODO = {
    "name": "add_personal_todo",
    "description": "为当前用户新增一条个人待办。",
    "parameters": {
        "type": "object",
        "properties": {
            "title":       {"type": "string", "description": "待办内容（必须）"},
            "due_at":      {"type": "string", "description": "截止时间 ISO 格式 YYYY-MM-DDTHH:MM 或 YYYY-MM-DD"},
            "description": {"type": "string"},
        },
        "required": ["title"],
    },
}


async def add_personal_todo(db, user, params: dict) -> dict:
    from app.models.personal_todo import PersonalTodo

    title = (params.get("title") or "").strip()
    if not title:
        return {"error": "缺少 title"}      # ← 标准错误返回

    due_at = None
    raw_due = (params.get("due_at") or "").strip()
    if raw_due:
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                due_at = datetime.strptime(raw_due, fmt)
                break
            except ValueError:
                continue

    todo = PersonalTodo(
        user_id=user.id,
        title=title,
        description=params.get("description"),
        due_at=due_at,
        source="agent",
        status="todo",
    )
    db.add(todo)
    await db.commit()
    await db.refresh(todo)

    base_url = "https://your-frontend.example.com"  # 从配置读取
    return {
        "ok": True,
        "id": str(todo.id),
        "title": todo.title,
        "due_at": todo.due_at.isoformat() if todo.due_at else None,
        # ↓ 关键：edit_url 让 LLM 在回复里插入链接
        "edit_url": f"{base_url}/my-todos?id={todo.id}",
    }


# ════════════════════════════════════════════════════════════════
# 二、注册表汇总：tools/__init__.py
# ════════════════════════════════════════════════════════════════

# 实际使用时改成：
# from app.services.bot.tools import projects, tasks, personal_todos, ...

ToolExecutor = ...  # Callable[[Any, Any, dict], Awaitable[dict]]


_REGISTRY: list[tuple[dict, "ToolExecutor"]] = [
    # ─── 项目管理 ───
    # (projects.LIST_PROJECTS,        projects.list_projects),
    # (projects.GET_PROJECT_SUMMARY,  projects.get_project_summary),

    # ─── 任务 ───
    # (tasks.LIST_MY_TASKS,           tasks.list_my_tasks),
    # (tasks.CREATE_TASK,             tasks.create_task),
    # (tasks.UPDATE_TASK_STATUS,      tasks.update_task_status),

    # ─── 个人待办 ───
    (LIST_PERSONAL_TODOS,           list_personal_todos),
    (ADD_PERSONAL_TODO,             add_personal_todo),

    # ─── 危险操作：注释掉，强制走 Web 二次确认 ───
    # (project_admin.SOFT_DELETE_PROJECT, project_admin.soft_delete_project),
    # (team_manage.REMOVE_TEAM_MEMBER,    team_manage.remove_team_member),
    # (milestones.DELETE_MILESTONE,       milestones.delete_milestone),
]


EXECUTORS: dict[str, "ToolExecutor"] = {
    schema["name"]: fn for schema, fn in _REGISTRY
}


def get_openai_tools() -> list[dict]:
    """返回 OpenAI Chat Completions API 兼容的 tools 列表。"""
    return [
        {"type": "function", "function": schema}
        for schema, _ in _REGISTRY
    ]


def get_tool_names() -> list[str]:
    return [schema["name"] for schema, _ in _REGISTRY]


# ════════════════════════════════════════════════════════════════
# 三、最佳实践速查
# ════════════════════════════════════════════════════════════════
"""
1. 工具命名：动词_名词，全小写下划线
   ✓ list_projects / create_task / complete_personal_todo
   ✗ ProjectList / get / handleAdd

2. description 写给 LLM 看，要包含「什么时候用」
   ✓ "为当前用户新增一条个人待办（不是项目任务）"
   ✗ "Add todo"

3. parameters 字段 description 要写清单位/格式/枚举值
   ✓ "due_at": "截止时间 ISO 格式 YYYY-MM-DDTHH:MM"
   ✗ "due_at": "截止时间"

4. 模糊匹配场景，返回 matched_hint 让 LLM 二次确认
   return {"ok": True, "id": ..., "matched_hint": {
       "user_query": "前端项目",
       "matched": "前端重构项目 v2",
   }}
   配合 system prompt 第 10 条，让 LLM 把匹配结果暴露给用户

5. 危险操作不进 registry
   - 删项目 / 删用户 / 批量删除 / 转账 / 部署到生产
   - 这些必须走 Web UI 二次确认，不能让 LLM 一句话删库

6. 长结果摘要化
   - list_xxx 工具默认 limit 50，超过返回 has_more=True
   - 让 LLM 用「列表多于 5 条时给摘要」处理输出

7. 时间字段
   - 接受多种格式 (YYYY-MM-DD, YYYY-MM-DDTHH:MM 等)
   - 返回统一 ISO 格式
   - 服务器时区敏感（中国项目用 Asia/Shanghai）

8. 错误返回
   - {"error": "原因"} 而非 raise
   - error 文案要可读（"项目不存在" 而非 "ProjectNotFoundError"）
   - 多个候选时返回 candidates 让 LLM 二次询问用户
"""
