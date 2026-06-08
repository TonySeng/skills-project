---
name: dev-journal
description: Use when user requests end-of-session development summary, daily coding recap, or conversation extraction for documentation - generates structured development log from current session's dialogue
---

# Development Journal Generator

## Overview

Automatically generate structured development logs by analyzing the current coding session's conversation history. Extracts requirements, problems, solutions, and insights into a reusable content format.

## When to Use

Use when:
- User asks to "summarize today's work"
- User requests "generate dev log" or "create development summary"
- End of coding session and user wants documentation
- User invokes `/dev-journal` command

Don't use for:
- Real-time progress tracking (use TaskList instead)
- Git commit messages (follow git commit workflow)
- Code review summaries (use code-review skill)

## Core Pattern

**Input:** Current conversation history  
**Output:** Structured Markdown log file

**Key principle:** Extract facts, not opinions. Focus on what was attempted, what worked, what didn't, and why.

## Log Structure

```markdown
# 开发日志 - YYYY-MM-DD

> 项目: [自动检测或询问]
> 开发时长: [根据对话推测，如"约2-3小时"]

## 今天完成的需求

### ✅ [需求标题]
- **描述**: [简短描述需求内容]
- **实现方式**: [采用的技术方案]
- **关键代码**: [文件路径或核心逻辑]
- **验证状态**: 已测试通过 / 待验证

## 未完成的需求

### ⏸️ [需求标题]
- **描述**: [需求内容]
- **进度**: [完成了哪些部分]
- **阻塞原因**: [为什么没完成]
- **下一步**: [继续的方向]

## 遇到的问题

### 🐛 问题1: [问题简述]
- **现象**: [具体表现]
- **根本原因**: [技术原因分析]
- **解决方案**: [怎么解决的]
- **AI贡献**: [AI帮了什么/没帮上什么]
- **参考资源**: [文档链接/相关讨论]

### ⚠️ 问题2: [未解决问题]
- **现象**: [具体表现]
- **已尝试**: [尝试了哪些方法]
- **为什么没解决**: [技术限制/时间不足/需要更多信息]
- **临时方案**: [Workaround]

## AI协作记录

### Claude Code的作用
- **自动完成**: [AI直接生成的代码/配置]
- **辅助调试**: [AI帮助定位的问题]
- **代码重构**: [AI优化的部分]

### AI的局限性
- **需要人工介入**: [哪些地方AI做不好]
- **错误修正**: [AI生成的错误及修复]

## 收获与思考

### 技术收获
- [新学到的技术点]
- [验证的最佳实践]

### 经验教训
- [踩坑经验]
- [下次可以改进的地方]

### 可复用的内容素材
- [ ] [可以写成文章的话题1]
- [ ] [可以写成文章的话题2]

## 明天的计划

- [ ] [待办事项1]
- [ ] [待办事项2]
```

## Implementation Steps

1. **分析对话历史**
   - 扫描所有tool calls（Read/Edit/Write/Bash）
   - 识别用户请求 vs 实现动作
   - 提取错误信息和解决过程

2. **分类信息**
   - 需求：用户明确要求实现的功能
   - 问题：报错、bug、预期外行为
   - 方案：技术选型、架构决策
   - AI作用：哪些是AI生成的、哪些需要人工修正

3. **结构化输出**
   - 使用上述模板
   - 填充具体内容（避免空section）
   - 标记待验证项

4. **保存位置**
   - 默认：`./dev-logs/YYYY-MM-DD.md`
   - 如果项目有docs目录：`./docs/dev-logs/YYYY-MM-DD.md`
   - 询问用户是否需要自定义路径

## Extraction Rules

### 识别"需求"
- 用户说"实现X"、"添加Y功能"、"修复Z bug"
- 用户提供的feature描述
- 用户确认的技术方案

### 识别"问题"
- 工具调用返回error
- 用户说"不对"、"有bug"、"报错了"
- 测试失败、运行失败

### 识别"解决方案"
- 问题出现后的成功操作
- 用户说"好了"、"解决了"、"可以了"
- 测试通过、功能验证成功

### 识别"AI的作用"
- 使用了Edit/Write工具的代码块 → AI生成
- 用户说"改一下这里"、"这段不对" → AI生成但需修正
- 用户直接提供代码 → 用户编写

## Common Mistakes

❌ **只列标题不写内容**  
✅ 每个section必须有具体描述

❌ **把所有对话都搬进去**  
✅ 提取关键事实，省略重复调试过程

❌ **用AI的视角写（"我帮用户..."）**  
✅ 用开发者视角写（"我今天实现了..."）

❌ **遗漏"为什么"**  
✅ 技术决策、问题原因、未解决原因都要写清楚

❌ **不标记待验证项**  
✅ 明确哪些是"写了但没测"

## Output Example

```markdown
# 开发日志 - 2026-06-04

> 项目: PM-Tools
> 开发时长: 约2小时

## 今天完成的需求

### ✅ 批量导入任务功能
- **描述**: 支持从CSV文件批量导入任务到系统
- **实现方式**: 前端Vue3 upload组件 + 后端FastAPI + Pandas解析
- **关键代码**: `backend/api/tasks.py:import_csv()`, `frontend/TaskImport.vue`
- **验证状态**: 已测试通过

## 遇到的问题

### 🐛 问题1: CSV中文乱码
- **现象**: 导入后任务名称显示乱码
- **根本原因**: Windows导出的CSV默认GBK编码，代码默认UTF-8
- **解决方案**: 使用chardet库自动检测编码
- **AI贡献**: AI生成了基础解析代码，但没考虑编码问题，人工加入chardet
- **参考资源**: chardet文档

### 🐛 问题2: 飞书API限流
- **现象**: 批量同步100条任务时报429错误
- **根本原因**: 飞书API有QPS限制，短时间请求过多
- **解决方案**: 实现指数退避重试机制（1s, 2s, 4s...）
- **AI贡献**: AI根据提示生成了重试逻辑

## AI协作记录

### Claude Code的作用
- **自动完成**: CSV解析基础逻辑、Vue upload组件、API endpoint
- **代码重构**: 简化了200行的同步逻辑到80行

### AI的局限性
- **需要人工介入**: 编码问题需要明确告诉AI用chardet
- **错误修正**: AI生成的重试逻辑初版没有指数退避

## 收获与思考

### 技术收获
- 学会用chardet自动检测文件编码
- 理解了API限流的处理模式（指数退避）

### 经验教训
- 外部API集成必须一开始就考虑限流+重试
- AI生成的代码要验证边界情况（编码、空值、异常）

### 可复用的内容素材
- [x] 《批量导入功能的3个坑：编码/限流/事务》
- [ ] 《AI编程的边界：什么能自动化，什么需要人来补充》

## 明天的计划

- [ ] 添加导入进度显示
- [ ] 处理导入失败的错误日志
```

## User Workflow

1. User types `/dev-journal` or says "生成今天的开发日志"
2. You analyze the conversation
3. You generate the log following the structure above
4. You ask: "日志已生成到 `./dev-logs/2026-06-04.md`，是否需要调整格式或路径？"

## Integration with Content Creation

This log format directly supports the content creation workflow:

**从日志到文章的映射：**
- "遇到的问题" → 踩坑实录型文章
- "AI协作记录" → AI编程体验文章
- "技术收获" + "问题" → 教程型文章
- 多个日志的"经验教训" → 知识总结型文章

每周末可以回顾本周的dev-logs，选择2-3个最有价值的话题进行扩展。
