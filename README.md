# Triad Live Dashboard · 三端实时调度看板

一个**零第三方依赖、纯只读、可配置任意三家 AI** 的桌面实时进度看板（基于 Python 标准库 `tkinter`）。  
用来盯着多个协作工作区里的 Markdown 任务日志：谁正在接棒、哪条等人类拍板、哪条挂起了、哪条有新动态，一屏看清——**绝不修改你的日志，也绝不把冗长正文搬上屏幕。**

> 不绑定特定模型或工具：你可以在 `config.json` 里自由填上 **Claude / GPT / DeepSeek / Gemini / Qwen / Codex / 本地模型** 等任意三家（或更多）AI 的名字、配色、状态关键词和提醒文案。

## ✨ 核心特性

- **纯只读零侵入**：只扫描你指定的 Markdown 日志表头，绝不写入、锁定或展示日志正文。
- **任意三家 AI 自由配置**：角色名、匹配关键词、徽章颜色、提醒语气全部放在 `config.json`，无需改代码。
- **多工作区总览**：同时监控 1～N 个相互独立的工作区（独立归档目录与已闭环计数）。
- **克制的新动态光点**：仅在**新开单**或**工单换人/状态切换**时点亮光点并轻闪 Windows 任务栏；只改时间戳不会误闪。
- **点击即复制友好提醒**：左键点击任意任务行，自动复制你配置的提醒话术到剪贴板并标为已读。
- **开箱即用**：未创建 `config.json` 时自动加载 `sample_workspace/` 示例数据，双击就能看效果。
- **零第三方依赖**：运行仅需 Python 3.9+ 自带 `tkinter`（仅重绘 `icon.ico` 时可选 `Pillow`）。
- **高 DPI + 深色界面**：Windows 自动开启高 DPI 适配与深色标题栏，支持窗口置顶。

## 🚀 30 秒快速上手

```bash
git clone https://github.com/LINLONG-HUBS/triad-live-dashboard.git
cd triad-live-dashboard
python test_parser.py
python triad_dashboard.pyw
```

Windows 也可以直接双击 `launch.bat`（优先用 `pythonw` 无黑框启动）。

### 接入你自己的工作区与 AI 团队

1. 复制 `config.example.json` 为 `config.json`（已被 `.gitignore` 忽略，放心写本地路径）。
2. 按你的实际情况修改：
   - `agents`：自定义 3 个 AI 的显示名、匹配关键词 `keywords`、配色与点击复制模板 `copy_template`。
   - `workspaces`：填入各工作区的日志路径 `log_path`、归档目录 `archive_dir` 与文件名通配 `archive_glob`。
3. 重新启动看板即可！也可通过命令行指定配置：

```bash
python triad_dashboard.pyw --config /path/to/my-config.json
python triad_dashboard.pyw --self-test
```

## 📝 日志表头规范

看板仅识别 Markdown 的 `##` 标题行（自动跳过代码块围栏 ` ``` `）：

```markdown
## 002 ｜ backend/cache 异步缓存失效竞态复核 ｜ 状态：待Agent C ｜ 提出：Agent B ｜ 更新：2026-12-30T14:20+08:00
```

也支持英文分隔符/字段名，例如：

```markdown
## 004 | infra/ci wait for runner | status: HOLD | author: Agent A | updated: 2026-12-30T14:40+08:00
```

状态识别规则（大小写不敏感）：
- **闭环**：`闭环` / `已完成` / `已归档` / `DONE` / `CLOSED`
- **待拍板**：包含 `拍板` / `决策` / `人类` / `OWNER` / `HUMAN` / `DECISION`
- **挂起**：包含 `挂起` / `暂停` / `阻塞` / `搁置` / `卡点` / `HOLD` / `BLOCK` / `PAUSE` / `STALLED`
- **各家 AI**：按 `config.json` 中 `agents[].keywords` 依次匹配。

归档分卷目录下匹配 `archive_glob` 的文件会自动统计历史闭环总数，无需把旧日志堆在主文件里。

## ⚙️ 配置说明（`config.example.json`）

| 字段 | 含义 |
| --- | --- |
| `title` / `header_title` | 窗口标题 / 顶部大标题 |
| `refresh_ms` | 自动刷新间隔（毫秒，最小 1000） |
| `font_family` | 界面字体（macOS/Linux 可改为系统常见字体） |
| `agents[].key` | 唯一标识（如 `agent_a`） |
| `agents[].label` | 徽章与顶部 KPI 显示文字 |
| `agents[].keywords` | 匹配日志状态文本的关键词列表 |
| `agents[].copy_template` | 支持 `{prefix}` `{id}` `{topic}` `{label}` `{workspace}` |
| `workspaces[].log_path` | 工作区主日志路径（支持相对配置目录或绝对路径） |
| `workspaces[].archive_dir` | 归档分卷目录 |
| `workspaces[].archive_glob` | 归档文件通配符（如 `WORKSTATION_LOG-*.md`） |

## 🔒 隐私与边界

- 完全本地运行，无联网、无遥测、无 API Key。
- `config.json` 与 `unread_state.json` 已加入 `.gitignore`，不会把你的本地路径或工单记录提交进仓库。
- 只读取任务标题行，不会读取或显示正文隐私内容。

## 🎨 重绘图标（可选）

仓库已自带生成好的通用四星环 `icon.ico`。如需改配色重新生成：

```bash
pip install pillow
python make_icon.py
```

## 📄 License

[MIT](LICENSE)
