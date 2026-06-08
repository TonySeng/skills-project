"""三种入口的 on_event 回调示例 —— 同一个 run_agent，不同入口注入不同副作用。

事件类型：
- thought:    LLM 调工具前的推理文字（让前端显示"正在思考..."）
- tool_start: 工具开始执行
- tool_end:   工具完成（带 ok / result）
- final:      最终回复
"""
import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════
# 入口 1：飞书 Bot —— 实时推送给群聊/私聊
# ════════════════════════════════════════════════════════════════

async def feishu_emit(event: dict, *, chat_id: str, send_text_fn) -> None:
    """飞书 Bot 入口的事件处理。

    把 thought 事件即时发到群里，让用户感知"AI 正在工作"。
    工具执行不发（防刷屏），final 不发（外层会发完整回复）。
    """
    etype = event["type"]

    if etype == "thought":
        # 把 LLM 的思路立即发出去（30 字以内）
        content = event.get("content", "").strip()
        if content:
            await send_text_fn(chat_id, content)

    elif etype == "tool_start":
        # 工具开始时发个简短状态（可选，避免刷屏）
        name = event["name"]
        if name.startswith(("list_", "get_")):  # 查询类不发
            return
        # 写操作发一下让用户感知
        await send_text_fn(chat_id, f"⚙ 正在执行：{name}")

    elif etype == "tool_end":
        # 工具失败时发个错误提示
        if not event.get("ok"):
            err = (event.get("result") or {}).get("error", "未知错误")
            await send_text_fn(chat_id, f"⚠ 操作失败：{err}")


# ════════════════════════════════════════════════════════════════
# 入口 2：Web Chat WebSocket —— 每个事件 push 给前端
# ════════════════════════════════════════════════════════════════

async def websocket_emit(event: dict, *, websocket) -> None:
    """WebSocket 入口的事件处理。

    所有事件都 push 给前端，前端渲染思维链气泡。
    """
    try:
        await websocket.send_json(event)
    except Exception:
        logger.exception("websocket emit failed for %s", event.get("type"))


# 前端示例（伪代码）：
"""
ws.onmessage = (msg) => {
    const event = JSON.parse(msg.data)
    switch (event.type) {
        case 'thought':
            renderThoughtBubble(event.content)
            break
        case 'tool_start':
            renderToolBadge(event.name, 'running')
            break
        case 'tool_end':
            renderToolBadge(event.name, event.ok ? 'success' : 'failed')
            if (event.result.edit_url) renderEditLink(event.result.edit_url)
            break
        case 'final':
            renderFinalReply(event.content)
            break
    }
}
"""


# ════════════════════════════════════════════════════════════════
# 入口 3：定时任务（AI 提醒 agent 模式） —— 不需要事件
# ════════════════════════════════════════════════════════════════

async def scheduler_run(db, user, prompt: str, run_agent_fn) -> str:
    """定时任务入口，不需要实时事件，只要最终结果。"""
    # 直接 on_event=None
    text, invoked = await run_agent_fn(db, user, prompt, on_event=None)

    # 但可以从 invoked 里拿到工具调用记录用于审计
    for tool_call in invoked:
        logger.info(
            "scheduled agent tool=%s ok=%s",
            tool_call["name"],
            tool_call["ok"],
        )

    return text


# ════════════════════════════════════════════════════════════════
# 入口 4：CLI / 测试 —— 打印事件到 stdout
# ════════════════════════════════════════════════════════════════

async def cli_emit(event: dict) -> None:
    """命令行/测试用的事件处理，直接打印。"""
    etype = event["type"]
    if etype == "thought":
        print(f"💭 [round {event['round']}] {event['content']}")
    elif etype == "tool_start":
        args_str = str(event["arguments"])[:80]
        print(f"⚙  [{event['name']}] start → {args_str}")
    elif etype == "tool_end":
        flag = "✓" if event["ok"] else "✗"
        result_str = str(event["result"])[:120]
        print(f"   [{event['name']}] {flag} → {result_str}")
    elif etype == "final":
        print(f"\n🤖 {event['content']}\n")


# ════════════════════════════════════════════════════════════════
# 完整使用示例
# ════════════════════════════════════════════════════════════════

async def example_usage(db, user, run_agent):
    # 例 1：CLI 测试
    text, invoked = await run_agent(
        db, user,
        "列出我今天的待办",
        on_event=cli_emit,
    )

    # 例 2：飞书 Bot
    async def feishu_send(chat_id, text):
        # 调用飞书 SDK 发消息
        pass

    await run_agent(
        db, user,
        "添加待办：买菜",
        on_event=lambda e: feishu_emit(e, chat_id="oc_xxx", send_text_fn=feishu_send),
    )

    # 例 3：Web Chat
    # async with websocket_endpoint as ws:
    #     await run_agent(db, user, text, on_event=lambda e: websocket_emit(e, websocket=ws))
