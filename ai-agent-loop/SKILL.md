---
name: ai-agent-loop
description: Use when building any AI agent that calls tools (function calling) — covers the multi-round agent loop, tool registry pattern (schema + executor pairs), event streaming for real-time UI feedback, message history trimming, fallback wrap-up after max rounds, and how to share one agent across multiple entry points (chatbot/Web/scheduler). Activate when user says "做一个 AI agent"/"工具调用"/"function calling"/"agent loop"/"tool registry"/"Bot 接入 LLM" or similar.
---

# AI Agent Loop + Tool Registry 模式

一套被多端复用的 AI Agent 实现模式,源自 PM-Tools 飞书机器人。同一个 `run_agent()` 函数同时被飞书 Bot、Web WebSocket 聊天接口、定时任务的 AI 提醒(agent 模式)调用。

## 业内常见痛点 → 本模式如何解决

| 痛点 | 本模式的解法 |
|---|---|
| 工具定义和执行分散,新增工具改 N 个文件 | **Tool Registry**:schema + executor 配对集中注册,新增改一个文件 |
| 没有事件流,前端无法实时显示"思考中→调工具→输出结果" | **Event Callback**:`thought / tool_start / tool_end / final` 四类事件实时推送 |
| LLM 偶尔不肯收尾(一直调工具),消息无限增长 | **强制收尾**:跑满 `MAX_TOOL_ROUNDS` 还没出 final 时,关闭 tools 让模型用自然语言收尾 |
| 单点 LLM 故障让整个 Agent 不可用 | **Provider Chain Fallback**:复用 [[iflytek-cc-integration]] 里的容灾链 |
| 不同入口(Bot/Web/定时)各写一份,逻辑漂移 | **单一 run_agent 入口**:`on_event` 回调让不同入口注入自己的展示逻辑 |

## 1. Tool Registry —— 工具注册表

每个工具 = `(schema dict, executor async function)` 元组,集中在一个文件登记。完整模板见 `references/tool_registry_template.py`。

**Executor 契约(必守)**:
- 签名:`async (db, user, params: dict) -> dict`
- 成功返回 dict,建议含 `ok: True` + 业务字段
- 失败返回 `{"error": "原因"}`,**不要 raise**(agent loop 会兜底,但返回 dict 更可控)
- 创建/更新类操作**强烈建议返回 `edit_url`**,并在 system prompt 里要求 LLM 在回复中带上链接

**安全约束**:
- 危险操作(删项目/删成员/批量删)**不进 Registry**,强制走 Web UI 二次确认
- 每个工具内部 verify ownership,`user` 是当前调用者
- 每次调用记 operation_log,完整审计链
- schema 不暴露 raw user_id,让用户报项目名,工具内部 fuzzy match 后通过 `matched_hint` 字段返回让 LLM 二次确认

## 2. Agent Loop 主循环

完整可复制实现见 `references/agent_loop.py`,这里只列**七个关键设计**:

| # | 设计点 | 解决的问题 |
|---|---|---|
| ① | `_trim_history(messages)` 保留 system + 第一条 user + 最近 N 条 | 长对话不会因 ctx 超限报错 |
| ② | `LLMAllProvidersFailedError` → 友好提示 | LLM 全断电时 Agent 不抛异常 |
| ③ | LLM 调工具前 content 非空时,触发 `thought` 事件 | 前端显示"正在查询任务列表…"让用户跟得上 |
| ④ | `not tool_calls` 是**唯一终止条件** | 不依赖 finish_reason(不同模型语义不同) |
| ⑤ | tool_calls **必须以 OpenAI 格式回写 messages** | 否则下一轮 LLM 看不到自己上轮的调用记录 |
| ⑥ | 单工具异常包成 `{"error": ...}`,不中断其他工具 | 单点失败不影响多工具结果 |
| ⑦ | 跑满 N 轮强制收尾时 `tools=[]` | 防止 LLM 死循环调工具不输出 |

默认参数:`MAX_TOOL_ROUNDS = 5`、`MAX_MESSAGE_HISTORY = 20`。

## 3. Event Callback —— 实时事件流(最被低估的特性)

`on_event` 是异步回调,在 4 个关键节点推送事件:

```python
{"type": "thought",    "round": int, "content": str}                # LLM 这一轮的思考文本
{"type": "tool_start", "name": str, "arguments": dict}              # 工具开始执行
{"type": "tool_end",   "name": str, "ok": bool, "result": dict}     # 工具完成
{"type": "final",      "content": str}                              # 最终回复
```

不同入口(Bot 立即推群、Web push WebSocket、定时只取 final)注入不同的副作用。三种入口的 `on_event` 完整实现见 `references/event_handlers_examples.py`。

## 4. System Prompt 设计要点

完整模板见 `references/system_prompt_template.txt`。提示词里**必须包含的 4 条**:

1. **edit_url 强制提示** —— "工具返回带 edit_url 字段时,必须在回复中提供该链接",否则 LLM 经常丢链接
2. **先查后做原则** —— "不确定时先用查询类工具确认(比如先 list_projects 再操作)",防止用错误项目名直接 create
3. **调工具前先说思路** —— "如果你打算调用工具,请在 content 里简短说明思路(30 字内)",配合 `thought` 事件让 UI 流畅
4. **模糊匹配确认** —— "当工具返回中含 `matched_hint` 字段时,必须先在回复开头明确告知用户实际匹配的项目",让语义匹配结果暴露给用户确认

## 5. 复用模式 —— 一个 Agent 多个入口

`run_agent` 设计成纯函数:
- 依赖通过参数传入(db / user)
- 副作用(发消息、写 WebSocket)通过 `on_event` 回调注入
- 工具执行不依赖入口(personal_todo 工具不关心是 Bot 还是 Web 调它)

PM-Tools 实战中三个入口共享同一个 `run_agent`:
- 飞书 Bot 收到群消息 → `on_event=feishu_emit`(把 thought 立即发群里)
- Web Chat WebSocket → `on_event=lambda e: ws.send_json(e)`(每个事件 push 给前端)
- 定时 AI 提醒 → `on_event=None`(只用 final 结果)

具体三种入口的 emit 代码见 `references/event_handlers_examples.py`。

## 配套参考实现

| 文件 | 内容 |
|---|---|
| `references/agent_loop.py` | 完整 `run_agent` 实现,直接可用 |
| `references/tool_registry_template.py` | Tool Registry + 单个工具的标准写法 |
| `references/system_prompt_template.txt` | System prompt 完整模板 |
| `references/event_handlers_examples.py` | Bot / Web / Scheduler 三种入口的 on_event 示例 |

## 验证清单

接入完成后必跑:
- [ ] 简单问候("你好") → 直接回复,不调工具
- [ ] 查询类("列出我的待办") → 调一次工具,正确解释结果
- [ ] 创建类("添加待办:买菜") → 调工具 + 回复中含 `edit_url`
- [ ] 多步骤("创建项目 X 并添加任务 Y") → 两轮工具调用
- [ ] 工具失败(故意传错参数) → LLM 把 error 字段翻译给用户
- [ ] 长对话(>20 条消息) → 自动 trim 不报 ctx 超限
- [ ] LLM 全断电 → 返回友好提示,不抛异常
- [ ] 死循环防护(构造一个 LLM 总想调工具的 prompt) → 5 轮后强制收尾
