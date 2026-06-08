"""通用 AI Agent Loop —— 多轮工具调用 + 事件流 + 容灾兜底。

来自 PM-Tools 实战实现，可直接复制到任何 OpenAI tools 协议项目。

依赖：
- chat_with_fallback_tools (provider chain fallback) — 见 [[iflytek-cc-integration]] skill
- get_openai_tools() / EXECUTORS — 工具注册表（见 tool_registry_template.py）
"""
from __future__ import annotations

import json
import logging
from typing import Awaitable, Callable, Optional

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 5
MAX_MESSAGE_HISTORY = 20


# 事件回调签名：异步函数，接受单个 event dict
# 事件类型：
#   {"type": "thought",    "round": int, "content": str}     LLM 工具调用前的推理文字
#   {"type": "tool_start", "name": str, "arguments": dict}    工具开始执行
#   {"type": "tool_end",   "name": str, "ok": bool, "result": dict}  工具执行完
#   {"type": "final",      "content": str}                    最终回复
EventCallback = Optional[Callable[[dict], Awaitable[None]]]


SYSTEM_PROMPT_TEMPLATE = """你是 {system_name} 的 AI 助手。
- 当前用户：{user_name}（已绑定系统账号）。
- 今天日期：{today}。
{extra_context}
工作方式：
1. 优先使用提供的工具完成用户请求（支持查询、创建、更新等操作）。
2. **重要**：工具返回带有 edit_url 字段时，必须在回复中提供该链接，让用户可以点击直达编辑界面。
3. 工具返回 JSON 数据后，用简短中文向用户解释结果，避免直接抛 JSON。
4. 不确定时先用查询类工具确认。
5. 创建/更新操作执行成功后，要明确告知用户做了什么、提供编辑链接。
6. 工具返回 error 字段时，直接把原因翻译给用户，并给出补救建议。
7. 用户问候、闲聊、解释概念时正常自然语言回答，不要硬调工具。
8. 输出要简洁，列表多于 5 条时给摘要。
9. 如果你打算调用工具，请在 content 里**简短说明你的思路**（30 字内）。
10. **模糊匹配确认**：当工具返回结果中包含 matched_hint 字段时，你**必须先在回复开头
    明确告知用户实际匹配的项目**：「理解，你说的是「XXX项目」，」然后再继续。
"""


async def run_agent(
    db,
    user,
    user_text: str,
    *,
    # 工具注册表入口
    get_tools_fn: Callable[[], list[dict]],          # () -> OpenAI tools list
    executors: dict[str, Callable],                   # name -> async (db, user, params) -> dict
    # LLM 调用入口（替换为你项目的实现）
    chat_fn: Callable,                                # async (db, messages, tools, **kw) -> (result, provider, model)
    fallback_error: type,                             # LLMAllProvidersFailedError 类
    # 自定义参数
    system_name: str = "本系统",
    extra_context: str = "",
    on_event: EventCallback = None,
    max_tool_rounds: int = MAX_TOOL_ROUNDS,
    max_message_history: int = MAX_MESSAGE_HISTORY,
    temperature: float = 0.3,
    max_tokens: int = 1500,
) -> tuple[str, list[dict]]:
    """运行 agent loop，返回 (最终回复文本, 调用过的工具列表)。

    工具列表元素 {"name", "arguments", "result", "ok"}，可用于审计。
    """
    from datetime import date

    async def _emit(event: dict) -> None:
        if on_event is None:
            return
        try:
            await on_event(event)
        except Exception:
            logger.exception("agent on_event callback failed for %s", event.get("type"))

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT_TEMPLATE.format(
                system_name=system_name,
                user_name=getattr(user, "display_name", None) or getattr(user, "username", "用户"),
                today=date.today().isoformat(),
                extra_context=extra_context,
            ),
        },
        {"role": "user", "content": user_text},
    ]
    tools = get_tools_fn()
    invoked: list[dict] = []

    for round_idx in range(max_tool_rounds):
        # ① 长消息历史 trim：保留 system + 第一条 user + 最近 N-2 条
        if len(messages) > max_message_history:
            system_msg = messages[0]
            user_msg = messages[1]
            recent = messages[-(max_message_history - 2):]
            messages = [system_msg, user_msg] + recent
            logger.warning("agent message history trimmed to %d", len(messages))

        try:
            result, _provider, _model = await chat_fn(
                db, messages, tools,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except fallback_error as exc:
            logger.warning("agent llm all providers failed: %s", exc)
            return "AI 服务暂时不可用，请稍后重试。", invoked

        content = result.get("content")
        tool_calls = result.get("tool_calls")

        # ② thought 事件：让前端显示"正在思考"
        if content and tool_calls:
            await _emit({
                "type": "thought",
                "round": round_idx,
                "content": content.strip(),
            })

        # ③ 终止：没有 tool_calls 就是最终回复
        if not tool_calls:
            final_text = (content or "（AI 没有给出回复）").strip()
            await _emit({"type": "final", "content": final_text})
            return final_text, invoked

        # ④ 把 assistant 的 tool_calls 加回 messages（OpenAI 协议必须）
        messages.append({
            "role": "assistant",
            "content": content,
            "tool_calls": [
                {
                    "id": tc["id"],
                    "type": "function",
                    "function": {
                        "name": tc["name"],
                        "arguments": json.dumps(tc["arguments"], ensure_ascii=False),
                    },
                }
                for tc in tool_calls
            ],
        })

        # ⑤ 顺序执行所有工具调用
        for tc in tool_calls:
            tool_name = tc["name"]
            tool_args = tc["arguments"] or {}

            await _emit({
                "type": "tool_start",
                "name": tool_name,
                "arguments": tool_args,
            })

            executor = executors.get(tool_name)
            if not executor:
                tool_result = {"error": f"未知工具：{tool_name}"}
                ok = False
            else:
                try:
                    tool_result = await executor(db, user, tool_args)
                    ok = "error" not in tool_result
                except Exception as exc:
                    logger.exception("tool %s failed", tool_name)
                    tool_result = {"error": f"{type(exc).__name__}: {exc}"[:200]}
                    ok = False

            invoked.append({
                "name": tool_name,
                "arguments": tool_args,
                "result": tool_result,
                "ok": ok,
            })

            await _emit({
                "type": "tool_end",
                "name": tool_name,
                "ok": ok,
                "result": tool_result,
            })

            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(tool_result, ensure_ascii=False, default=str),
            })

    # ⑥ 跑满最大轮次仍未给出最终文本 → 强制不带 tools 收尾一次
    try:
        final_result, _, _ = await chat_fn(
            db,
            messages + [{
                "role": "user",
                "content": "请基于以上工具结果用自然语言简短回复用户。",
            }],
            [],  # 不带 tools，强制让模型生成自然语言
            temperature=temperature,
            max_tokens=800,
        )
        content = final_result.get("content")
        if content:
            text = content.strip()
            await _emit({"type": "final", "content": text})
            return text, invoked
    except Exception:
        logger.exception("agent final wrap-up failed")

    fallback_text = "处理已完成，但生成总结时出错。"
    await _emit({"type": "final", "content": fallback_text})
    return fallback_text, invoked
