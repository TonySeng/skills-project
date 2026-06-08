---
name: ai-agent-loop
description: Use when building any AI agent that calls tools (function calling) — covers the multi-round agent loop, tool registry pattern (schema + executor pairs), event streaming for real-time UI feedback, message history trimming, fallback wrap-up after max rounds, and how to share one agent across multiple entry points (chatbot/Web/scheduler). Activate when user says "做一个 AI agent"/"工具调用"/"function calling"/"agent loop"/"tool registry"/"Bot 接入 LLM" or similar.
---

# AI Agent Loop + Tool Registry 模式

一套被多端复用的 AI Agent 实现模式，源自 PM-Tools 飞书机器人。同一个 `run_agent()` 函数既被飞书 Bot 入口调用，也被 Web 端 WebSocket 聊天接口调用，还被定时任务的 AI 提醒（agent 模式）复用。

## 为什么这套模式值得沉淀

业内常见 Agent 实现的痛点：
- 工具定义和执行分散，新增工具改 N 个文件
- 没有事件流，前端无法实时显示「思考中→调用工具→工具完成→输出结果」
- LLM 偶尔不肯收尾（一直要调工具），消息无限增长
- 单点 LLM 故障让整个 Agent 不可用
- 不同入口（Bot / Web / 定时）各写一份，逻辑漂移

这套模式逐个解决：
1. **Tool Registry** —— schema 和 executor 配对集中注册，新增工具改一个文件
2. **Event Callback** —— `thought / tool_start / tool_end / final` 四种事件实时推送
3. **强制收尾** —— 跑满 MAX_TOOL_ROUNDS 还没出 final 时，关闭 tools 让模型用自然语言收尾
4. **Provider Chain Fallback** —— 复用 [[iflytek-cc-integration]] 里的容灾链
5. **单一 run_agent 入口** —— Bot/Web/Scheduler 全都调它，`on_event` 回调让不同入口注入自己的展示逻辑

## 1. 核心数据结构

### Tool Registry（工具注册表）

每个工具 = `(schema dict, executor async function)` 元组，集中在一个文件里登记：

```python
# tools/__init__.py
from app.services.feishu_bot.tools import projects, tasks, personal_todos, ...

ToolExecutor = Callable[[Any, Any, dict], Awaitable[dict]]

_REGISTRY: list[tuple[dict, ToolExecutor]] = [
    (projects.LIST_PROJECTS,     projects.list_projects),
    (tasks.CREATE_TASK,          tasks.create_task),
    (personal_todos.ADD_TODO,    personal_todos.add_todo),
    # 危险操作建议注释掉，强制走 Web 二次确认：
    # (project_admin.SOFT_DELETE_PROJECT, project_admin.soft_delete_project),
]

EXECUTORS = {schema["name"]: fn for schema, fn in _REGISTRY}

def get_openai_tools() -> list[dict]:
    return [{"type": "function", "function": schema} for schema, _ in _REGISTRY]
```

### 单个工具的写法

每个工具文件输出 schema 常量 + executor 函数：

```python
# tools/personal_todos.py
ADD_PERSONAL_TODO = {
    "name": "add_personal_todo",
    "description": "为当前用户新增一条个人待办。",
    "parameters": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "待办内容（必须）"},
            "due_at": {"type": "string", "description": "截止时间 ISO 格式"},
        },
        "required": ["title"],
    },
}

async def add_personal_todo(db, user, params: dict) -> dict:
    title = (params.get("title") or "").strip()
    if not title:
        return {"error": "缺少 title"}        # ← 标准错误返回
    # ... 业务逻辑 ...
    return {
        "ok": True,
        "id": str(todo.id),
        "title": todo.title,
        "edit_url": f"{base_url}/my-todos?id={todo.id}",  # ← 关键：edit_url 让 LLM 在回复中插入链接
    }
```

**Executor 契约**（必须遵守）：
- 签名 `async (db, user, params: dict) -> dict`
- 成功返回 dict，建议含 `ok: True` + 业务字段
- 失败返回 `{"error": "原因"}`，**不要 raise**（agent loop 会兜底，但返回 dict 更可控）
- 创建/更新类操作，**强烈建议返回 `edit_url`**，并在 system prompt 里要求 LLM 在回复中带上链接

## 2. Agent Loop 主循环

完整可复制的实现见 `references/agent_loop.py`，这里讲设计要点：

```python
MAX_TOOL_ROUNDS = 5         # 最多 5 轮 tool 调用
MAX_MESSAGE_HISTORY = 20    # 超过 20 条消息触发 trim

async def run_agent(db, user, user_text, *, on_event=None, **kw):
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT.format(...)},
        {"role": "user",   "content": user_text},
    ]
    invoked: list[dict] = []

    for round_idx in range(MAX_TOOL_ROUNDS):
        _trim_history(messages)              # ① 防上下文爆炸
        try:
            result, _, _ = await chat_with_fallback_tools(
                db, messages, get_openai_tools(),
                temperature=0.3, max_tokens=1500,
            )
        except LLMAllProvidersFailedError:
            return "AI 服务暂时不可用，请稍后重试。", invoked  # ② 友好降级

        content, tool_calls = result["content"], result["tool_calls"]

        # ③ thought 事件：LLM 调工具前的 30 字思路
        if content and tool_calls:
            await _emit({"type": "thought", "round": round_idx, "content": content})

        # ④ 终止条件：没有 tool_calls 就是最终答案
        if not tool_calls:
            await _emit({"type": "final", "content": content})
            return content, invoked

        # ⑤ 把 assistant 的 tool_calls 加回 messages，必须！
        messages.append({"role": "assistant", "content": content,
                         "tool_calls": [...]})

        # ⑥ 顺序执行所有工具调用
        for tc in tool_calls:
            await _emit({"type": "tool_start", "name": tc["name"], "arguments": tc["arguments"]})
            result = await _safe_execute(tc, db, user)   # 包裹 try，失败转 {"error": ...}
            await _emit({"type": "tool_end", ...})
            invoked.append(...)
            messages.append({"role": "tool", "tool_call_id": tc["id"],
                             "content": json.dumps(result, ensure_ascii=False)})

    # ⑦ 跑满最大轮次还没收尾 → 强制不带 tools 收尾一次
    return await _force_wrap_up(db, messages, _emit, invoked)
```

### 七个关键设计

| # | 设计点 | 解决的问题 |
|---|---|---|
| ① | trim 时保留 system + 第一条 user + 最近 N 条 | 长对话不会因 ctx 超限报错 |
| ② | LLMAllProvidersFailedError → 友好提示 | LLM 全断电时 Agent 不抛异常 |
| ③ | LLM 调工具前若有 content，触发 thought 事件 | 前端可显示「正在查询任务列表…」让用户跟得上节奏 |
| ④ | `not tool_calls` 是唯一终止条件 | 不依赖 finish_reason（不同模型语义不同） |
| ⑤ | tool_calls 必须以 OpenAI 格式回写 messages | 否则下一轮 LLM 看不到自己上轮的调用记录 |
| ⑥ | 单工具异常包成 `{"error": ...}`，不中断其他工具 | 单点失败不影响多工具并行调用结果 |
| ⑦ | 跑满 N 轮强制收尾时 `tools=[]` | 防止 LLM 死循环调工具不输出 |

## 3. Event Callback —— 实时事件流

这是最被低估的特性。`on_event` 是异步回调，在 4 个关键节点推送事件：

```python
# 事件类型
{"type": "thought",    "round": int, "content": str}      # LLM 这一轮的思考文本
{"type": "tool_start", "name": str, "arguments": dict}     # 工具开始执行
{"type": "tool_end",   "name": str, "ok": bool, "result": dict}  # 工具完成
{"type": "final",      "content": str}                     # 最终回复
```

不同入口注入不同处理逻辑：

```python
# 飞书 Bot：把 thought 立即发到群里，让用户感知"AI 正在工作"
async def feishu_emit(event):
    if event["type"] == "thought":
        await feishu_send_text(chat_id, event["content"])
    elif event["type"] == "tool_start":
        await feishu_send_text(chat_id, f"正在执行：{event['name']}...")

# Web Chat WebSocket：每个事件 push 给前端
async def ws_emit(event):
    await websocket.send_json(event)

# 定时任务：只用最终结果，事件忽略
result, _ = await run_agent(db, user, prompt, on_event=None)
```

## 4. System Prompt 设计要点

PM-Tools 实战的 system prompt 模板（部分关键条款）：

```text
你是 XXX 系统的 AI 助手。
- 当前用户：{user_name}（已绑定系统账号）。
- 今天日期：{today}。
{project_context}

工作方式：
1. 优先使用提供的工具完成用户请求（支持查询、创建、更新等操作）。
2. **重要**：工具返回带有 edit_url 字段时，必须在回复中提供该链接。
   格式："✓ 已添加待办「XXX」，点击查看/编辑：http://..."
3. 工具返回 JSON 数据后，用简短中文向用户解释结果，避免直接抛 JSON。
4. 不确定时先用查询类工具确认（比如先 list_projects 再操作）。
5. 工具返回 error 字段时，把原因翻译给用户，并给出补救建议。
6. 用户问候、闲聊、解释概念时正常自然语言回答，不要硬调工具。
7. 输出要简洁，列表多于 5 条时给摘要。
8. 如果你打算调用工具，请在 content 里**简短说明你的思路**（30 字内），
   让用户能跟上你的节奏。
9. **模糊匹配确认**：当工具返回结果中包含 matched_hint 字段时（说明用了模糊
   匹配），你**必须先在回复开头明确告知用户实际匹配的项目**。
```

要点：
- **edit_url 强制提示** —— 没这一条，LLM 回复里经常丢链接
- **「先查后做」原则** —— 防止 LLM 用错误的项目名直接 create
- **「调工具前先说思路」** —— 配合 thought 事件让 UI 流畅
- **模糊匹配确认** —— 让 LLM 把工具内部的语义匹配结果暴露给用户确认

## 5. 复用模式 —— 一个 Agent 多个入口

PM-Tools 的 `run_agent` 被三个入口共享：

```python
# 入口 1：飞书 Bot 收到群消息
async def on_feishu_message(msg):
    text, invoked = await run_agent(db, user, msg.text, on_event=feishu_emit)
    await feishu_send_text(msg.chat_id, text)

# 入口 2：Web Chat WebSocket
@router.websocket("/chat/ws/{conv_id}")
async def chat_ws(ws, conv_id):
    while True:
        text = await ws.receive_text()
        await run_agent(db, user, text, on_event=lambda e: ws.send_json(e))

# 入口 3：定时 AI 提醒（agent 模式）
async def dispatch_ai_reminder(reminder):
    if reminder.mode == "agent":
        text, _ = await run_agent(db, user, reminder.content)  # 不需要事件
        await send_to_targets(reminder.targets, text)
```

复用关键：
- 把 `run_agent` 设计成纯函数，依赖通过参数传入（db / user）
- 副作用（发消息、写 WebSocket）通过 `on_event` 回调注入
- 工具的执行不依赖入口（personal_todo 工具不关心是 Bot 还是 Web 调它）

## 6. 安全与权限设计

- **危险操作不进 Registry** —— 删项目、删成员、批量删除等一律注释掉，强制走 Web UI 二次确认
- **每个工具内部检查权限** —— `executor(db, user, params)` 的 `user` 是当前调用者，工具内部要 verify ownership
- **每次工具调用记 operation_log** —— 完整审计链
- **不要把 schema 暴露 raw user_id 字段** —— 让用户报项目名，工具内部 fuzzy match → 返回 matched_hint 让 LLM 二次确认

## 7. 配套参考实现

- `references/agent_loop.py` — 完整的 run_agent 实现（直接可用）
- `references/tool_registry_template.py` — Tool Registry 模板 + 单个工具的标准写法
- `references/system_prompt_template.txt` — System prompt 模板
- `references/event_handlers_examples.py` — Bot/Web/Scheduler 三种入口的 on_event 示例

## 8. 验证清单

接入完成后必跑：
- [ ] 简单问候（"你好"）→ 直接回复，不调工具
- [ ] 查询类（"列出我的待办"）→ 调一次工具，正确解释结果
- [ ] 创建类（"添加一个待办：买菜"）→ 调工具 + 回复中含 edit_url
- [ ] 多步骤（"创建项目 X 并添加任务 Y"）→ 两轮工具调用
- [ ] 工具失败（故意传错参数）→ LLM 把 error 字段翻译给用户
- [ ] 长对话（>20 条消息）→ 自动 trim 不报 ctx 超限
- [ ] LLM 全断电 → 返回友好提示，不抛异常
- [ ] 死循环防护（构造一个 LLM 总想调工具的 prompt）→ 5 轮后强制收尾
