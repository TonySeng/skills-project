# skills-project

个人维护的 Claude Code Skill 集合，覆盖 AI 工程、软件交付（产品/技术/项目）、开发日志等场景。每个子目录是一个独立 skill，可单独安装到 `~/.claude/skills/` 或 `.claude/skills/` 下使用。

## Skill 列表

| Skill | 作用 | 触发场景 |
|---|---|---|
| [ai-agent-loop](./ai-agent-loop) | 构建带工具调用的 AI Agent：多轮 agent loop、工具注册表、事件流、消息裁剪、多入口共享 | "做一个 AI agent"、"function calling"、"tool registry"、"Bot 接入 LLM" |
| [delivery-pm](./delivery-pm) | 软件集成交付项目经理：立项、WBS、周报/月报、风险与问题管理、启动会 | "立项"、"项目章程"、"WBS"、"周报"、"风险"、"kickoff" |
| [delivery-product](./delivery-product) | 软件集成交付产品经理：客户访谈、SRS、需求变更（CR）、用户故事 | "需求调研"、"SRS"、"需求规格说明书"、"需求变更"、"CR"、"用户故事" |
| [delivery-tech](./delivery-tech) | 软件集成交付技术经理：架构设计、技术选型、API 文档、第三方对接、技术风险（等保/性能/安全） | "架构设计"、"技术方案"、"API 接口文档"、"第三方对接"、"等保三级"、"性能压测" |
| [dev-journal](./dev-journal) | 从当前会话对话中提取并生成结构化的开发日志 | 用户请求"开发日志"、"今日总结"、"会话归档" |

## 目录结构

```
skills-project/
├── ai-agent-loop/
│   ├── SKILL.md              # skill 主文件，含 frontmatter
│   └── references/           # 模板、代码样例、checklist
├── delivery-pm/
├── delivery-product/
├── delivery-tech/
└── dev-journal/
```

每个 skill 由一份 `SKILL.md`（含 YAML frontmatter，定义 `name` / `description` / 触发关键词）加上 `references/` 下的模板与示例组成。

## 使用方式

### 方式一：整库克隆，单独软链到 skills 目录

```bash
git clone https://github.com/TonySeng/skills-project.git
# Linux / macOS
ln -s "$PWD/skills-project/delivery-pm" ~/.claude/skills/delivery-pm
# Windows (管理员 PowerShell)
# New-Item -ItemType SymbolicLink -Path "$env:USERPROFILE\.claude\skills\delivery-pm" -Target "$PWD\skills-project\delivery-pm"
```

### 方式二：直接拷贝某个 skill 目录到 `.claude/skills/` 下

```bash
cp -r delivery-pm ~/.claude/skills/
```

复制完成后，在 Claude Code 会话里通过对应触发词（见上表）即可激活。

## 约定

- 所有产出文档默认写入项目下的 `.delivery/` 档案库（PM/产品/技术 三个 skill 协同共享）
- 文档语言保持中文，术语对齐软件集成交付行业（政企 ToB / 等保 / SLA）
- 模板放在各 skill 的 `references/` 下，跟 `SKILL.md` 解耦，便于裁剪复用

## License

私有仓库，未对外授权。如需引用请联系作者。
