---
name: dev-journal
description: 从当前会话对话中提取并生成结构化的开发日志(需求/问题/解决方案/AI 贡献/收获)。Use when user requests end-of-session development summary, daily coding recap, or conversation extraction for documentation. 触发词:开发日志/今日总结/会话归档/dev-journal/开发总结/sessionrecap。
---

# 开发日志生成器

通过分析当前会话的对话历史,自动产出结构化的 Markdown 开发日志,可直接归档或作为内容素材库。

## 何时使用

激活条件:
- 用户要求"生成今天的开发日志"、"总结一下今天的工作"、"归档这次会话"
- 用户调用 `/dev-journal` 命令
- 一次较长的编码会话即将结束

不要使用:
- 实时进度跟踪 → 用 TaskList
- Git commit message → 走 git commit 流程
- Code review 总结 → 用 code-review skill

## 核心原则

**输入**:当前会话历史(用户消息 + tool calls + assistant 回复)
**输出**:符合既定结构的 Markdown 日志文件

**关键准则**:提取事实,不写观点。聚焦"做了什么、什么生效了、什么没生效、为什么"。

## 工作流

### Step 1 — 扫描会话

按时间顺序扫描会话:
- **用户请求**:用户提出的功能要求、bug 报告、设计意图
- **AI 动作**:Edit / Write / Bash 等 tool calls
- **错误信号**:tool 返回 error、用户说"不对/有 bug/报错了"、测试失败
- **解决信号**:错误后的成功操作、用户说"好了/解决了/可以了"、验证通过

### Step 2 — 信息分类

| 类别 | 识别规则 |
|---|---|
| 需求 | 用户说"实现 X"、"添加 Y"、"修复 Z" / 用户提供的 feature 描述 |
| 问题 | tool 报错 / 用户表示不对 / 测试失败 |
| 解决方案 | 问题之后的成功操作 + 用户确认 |
| AI 贡献 | Edit/Write 工具产出 = AI 生成;用户提供完整代码 = 用户编写;用户说"改一下" = AI 生成但需修正 |

### Step 3 — 生成日志

按 `references/log-template.md` 中的结构填充。完整示例见 `references/example-output.md`。

填充规则:
- 每个 section 必须有具体内容,**禁止只列标题不写内容**
- 本次会话不涉及的 section 整段省略,不要留空
- 用**开发者第一人称**写("我今天实现了..."),不要用 AI 视角("我帮用户...")
- 必须写"为什么":技术决策、问题根因、未解决原因
- 标记待验证项:明确哪些是"写了但没测"

### Step 4 — 保存与确认

默认路径优先级:
1. 项目已有 `docs/dev-logs/` → 写入 `docs/dev-logs/YYYY-MM-DD.md`
2. 项目根有 `dev-logs/` → 写入 `dev-logs/YYYY-MM-DD.md`
3. 都没有 → 在项目根创建 `dev-logs/YYYY-MM-DD.md`

写入后输出:
> "日志已生成到 `<相对路径>`,是否需要调整格式或路径?"

如果同名文件已存在(同一天多次生成),追加 `_v2`、`_v3` 后缀,不覆盖。

## 常见错误

| ❌ 错误做法 | ✅ 正确做法 |
|---|---|
| 只列标题不写内容 | 每个 section 必须有具体描述,无内容则整段省略 |
| 把所有对话都搬进去 | 提取关键事实,省略重复调试过程 |
| 用 AI 视角写("我帮用户...") | 用开发者视角写("我今天实现了...") |
| 遗漏"为什么" | 技术决策、问题原因、未解决原因都要写清楚 |
| 不标记待验证项 | 明确哪些是"写了但没测" |

## 与内容创作的衔接

日志的 section 直接映射到不同类型文章:

| 日志 section | 适合的文章类型 |
|---|---|
| 遇到的问题 | 踩坑实录 |
| AI 协作记录 | AI 编程体验 |
| 技术收获 + 问题 | 教程 |
| 多份日志的"经验教训"汇总 | 知识总结 |

每周末回顾本周 dev-logs,挑 2-3 个最有价值的话题扩展成文章。

## 配套参考

- `references/log-template.md` — 日志结构模板,生成时复制并填充
- `references/example-output.md` — 完整真实案例,展示填充粒度
