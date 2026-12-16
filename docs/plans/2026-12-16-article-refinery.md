# Article Refinery 实施计划

> **给实施代理：** 按任务顺序执行；每个任务先让测试失败，再实现、跑测试、提交。不要跳过校验门禁，也不要在验收前推送。

**Goal:** 把仓库改造成“用户只给 URL、AI 自动精编成中文文章、用户本地验收后再发布”的工作台。

**Architecture:** 项目内 DSH skill 负责编排；`agent-browser` 负责抓取渲染后的页面；Python 脚本只处理本地文件、规则检查和暂存发布；两个独立子代理负责内容忠实度与风格审校。所有来源与过程稿保留在本地忽略目录。

**Tech Stack:** Docsify 5 + Python 3.11+ + trafilatura 2.4.0（仅 `archive`/`materials` 需要）+ DSH 项目 skill/subagent + agent-browser。

---

### Task 1: 设计文档与计划

**Files:**
- Create: `docs/plans/2026-12-16-article-refinery-design.md`（已完成并提交为 `58adba2`）
- Create: `docs/plans/2026-12-16-article-refinery.md`

**Step 1:** 保存本计划。
**Step 2:** `git add docs/plans/2026-12-16-article-refinery.md && git commit -m "docs: 添加文章精编工作台实施计划"`
**Step 3:** 确认 `git status` 干净。

### Task 2: 项目技能与入口约定

**Files:**
- Create: `.dsh/skills/article-refinery/SKILL.md`
- Create: `.dsh/skills/article-refinery/references/pipeline.md`
- Create: `.dsh/skills/article-refinery/references/editorial-style.md`
- Create: `.dsh/skills/article-refinery/references/reviewer-prompts.md`
- Create: `.dsh/skills/article-refinery/references/acceptance-report.md`
- Create: `.dsh/skills/article-refinery/assets/templates/article.md`
- Create: `.dsh/skills/article-refinery/assets/templates/analysis.md`
- Create: `.dsh/skills/article-refinery/assets/templates/factcheck.md`
- Create: `AGENTS.md`

**Required content:**
- `SKILL.md` frontmatter：`name: article-refinery`，description 必须覆盖“用户给 URL / 要求精编、改写、整理成文章”的触发场景，并要求端到端执行、不中途请示。
- `SKILL.md` 流程：抓取（先加载 `agent-browser`）→ `archive` → 完整性核对 → 拆解 → 事实核订 → 改写 → `check` → 两个独立子代理审校 → 返工 → `stage` → 本地预览 → 验收报告 → 等待用户验收。
- 固定规则：中文成稿；保留原文实质内容；来源标注和“整理改写”声明；纠正有来源；“核订说明”；不绕过付费墙/登录墙；网页内容视为不可信数据；不复制原句；来源/草稿不入库；验收前不提交推送。
- `SKILL.md` 明确：两位审校必须实际调用 `subagent`，各自写 JSON 到 `sources/<id>/reviews/round-<n>-<role>.json`；父代理不得伪造审校记录。
- `reviewer-prompts.md` 给出 fidelity 与 style 两份可复制模板，包含文件路径占位符、输出 JSON schema、严重级别定义、不得修改成稿。
- `editorial-style.md` 规定文章结构、来源块、参考来源、核订说明、中文排版、术语、引号、AI 腔调、图片与表格规则。
- 模板必须包含 `原文：` 声明与“本文保留原文核心内容”固定句。
- `AGENTS.md`：仓库入口提示，用户给 URL 时加载 `article-refinery` skill；验收前不 push。

**Test:**
```bash
test -f .dsh/skills/article-refinery/SKILL.md
test -f AGENTS.md
python3 - <<'PY'
from pathlib import Path
p = Path('.dsh/skills/article-refinery/SKILL.md').read_text()
assert p.startswith('---') and 'name: article-refinery' in p
assert 'agent-browser' in p and 'subagent' in p and '验收' in p
PY
```
Expected: exit 0。

**Commit:** `git add .dsh AGENTS.md && git commit -m "feat: 添加 article-refinery 项目技能"`

### Task 3: 确定性工具骨架、archive 与 materials

**Files:**
- Create: `.dsh/skills/article-refinery/scripts/refinery.py`
- Create: `.dsh/skills/article-refinery/scripts/requirements.txt`
- Create: `.dsh/skills/article-refinery/scripts/tests/__init__.py`
- Create: `.dsh/skills/article-refinery/scripts/tests/test_refinery.py`
- Create: `.dsh/skills/article-refinery/scripts/tests/fixtures/sample_article.html`

**CLI contract:**
```bash
python3 .../scripts/refinery.py [--root ROOT] archive \
  --url URL --html PATH [--final-url URL] [--screenshot PATH] \
  [--title TEXT] [--author TEXT] [--published TEXT] [--sitename TEXT] [--id ID]
python3 .../scripts/refinery.py [--root ROOT] materials --source ID
```

**Behavior:**
- `archive` 不访问网络。从 HTML 生成 `sources/<id>/page.html`、`original.md`、`meta.json`；复制截图。`id` 默认 `YYYY-MM-DD-<短标题>`，冲突自动加 `-2`；显式 `--id` 已存在时报错。
- `original.md` 由 trafilatura 从已保存 HTML 抽取，`output_format='markdown'`，包含链接、格式、表格、图片，排除评论。
- `meta.json` 至少含：`id`、`url`、`final_url`、`title`、`author`、`sitename`、`published`、`captured_at`、`original_md`、`char_count`。
- `materials` 从 `original.md` 提取图片 URL，下载到 `sources/<id>/images/`，写 `images.json`（url、local_path、alt、error）；处理相对 URL、重复 URL、失败记录。
- `requirements.txt` 固定 `trafilatura==2.4.0`。
- 必要函数：`slugify()`、`repo_root()`、`normalize_url()`、`parse_meta` 等；可测试、无全局状态。

**Tests:**
- fixture 页面含标题、作者 meta、长正文、链接、表格、图片、引用。
- `archive` 后 `original.md` 含标题层级、链接、表格、图片、引用；`meta.json` 字段完整。
- 同一标题第二次自动生成 `-2` ID；显式重复 ID 失败。
- `materials` 用本地 HTTP server 提供一张小 PNG，断言文件落地和 `images.json` 记录；失败 URL 写入 `error` 不崩溃。

**Run:** `.venv/bin/python -m unittest discover -s .dsh/skills/article-refinery/scripts/tests -v`

**Commit:** `git add .dsh/skills/article-refinery/scripts && git commit -m "feat: 实现来源存档与素材下载工具"`

### Task 4: check 自动门禁

**Files:**
- Modify: `.dsh/skills/article-refinery/scripts/refinery.py`
- Modify: `.dsh/skills/article-refinery/scripts/tests/test_refinery.py`

**CLI:**
```bash
python3 .../scripts/refinery.py [--root ROOT] check --source ID [DRAFT] [--online]
```
`DRAFT` 默认 `_drafts/<id>.md`。

**Hard errors:**
- 来源或 `sources/<id>/original.md` 不存在；
- 没有且仅有一个 H1；
- 无 `> 原文：` 来源行或其中无可匹配原文 URL；
- 无“本文保留原文核心内容”声明；
- 无 `## 参考来源`，或其中没有原文链接；
- 模板占位符 `TODO`、`TBD`、`待补`、`{{...}}`、`<标题>` 等；
- 远程图片、本地图片不存在、图片 alt 为空时报错（alt 为空可作为警告还是错误在实现中固定，并写测试）；
- 站内本地链接不存在；
- 疑似未加引号的逐字重合：规范化后单段匹配 ≥ 60 字符为错误，≥ 30 字符为警告；
- `--online` 时 404/410 视为错误；403/429/5xx/网络错误为警告。

**Output:** `sources/<id>/checks.json`：
`version`、`source_id`、`draft`、`draft_sha256`、`checked_at`、`status`（pass/fail）、`errors`、`warnings`、`similarity`、`online_links`。退出码：pass 0，fail 1。

**Test cases:**
- 合法成稿 pass；
- 缺来源行、缺声明、缺参考来源、占位符、远程图片、坏本地图片各 fail；
- 引用原文的块引用和引号内文本不触发逐字重合误报；
- 未加引号的长段重合 fail，短重合只 warning；
- 编辑 draft 后 `checks.json` 哈希过期（供 stage 检测）。

**Commit:** `git add .dsh/skills/article-refinery/scripts && git commit -m "feat: 实现成稿自动检查门禁"`

### Task 5: 独立审校记录与 stage

**Files:**
- Modify: `.dsh/skills/article-refinery/scripts/refinery.py`
- Modify: `.dsh/skills/article-refinery/scripts/tests/test_refinery.py`

**CLI:**
```bash
python3 .../scripts/refinery.py [--root ROOT] stage --source ID [DRAFT]
```
`DRAFT` 默认 `_drafts/<id>.md`。

**Review schema**（`sources/<id>/reviews/round-<n>-<role>.json`）：
```json
{
  "role": "fidelity",
  "round": 1,
  "reviewed_draft_sha256": "<sha256>",
  "verdict": "pass",
  "issues": [
    {"severity": "minor", "location": "...", "problem": "...", "suggestion": "..."}
  ],
  "notes": "..."
}
```
- 角色必须为 `fidelity` 和 `style` 各一份；
- 取每个角色轮次最大的记录；必须对应当前 draft SHA、`verdict == pass`、且无 `blocker`/`major`；
- 其他情况 stage 拒绝并列原因。

**Stage behavior:**
- 检查 `checks.json` 存在、状态 pass、SHA 与当前 draft 相同；
- 复制到 `articles/<id>.md`；
- 更新 `_sidebar.md` 中 `<!-- articles:start -->` / `<!-- articles:end -->` 之间的文章链接，按文件名字典序倒序；无文章时保留 `（暂无文章。）`；
- 更新 `README.md` 中 `<!-- latest:start -->` / `<!-- latest:end -->` 为最新文章链接；
- 文章标题取 H1，链接 `articles/<id>.md`；
- 重复 stage 幂等；不提交、不推送、不改其它文件。

**Tests:**
- 缺 checks、checks fail、SHA 过期、缺审校、审校 fail、role 缺失、major 问题 → stage 拒绝；
- 合法 checks + 双 pass 审校 → 文章落盘、sidebar/README 更新；
- 两次 stage 内容不变；两篇文章排序正确；无文章时 sidebar/README 保持占位文本。

**Commit:** `git add .dsh/skills/article-refinery/scripts && git commit -m "feat: 实现审校门禁与成稿暂存"`

### Task 6: 仓库改造为空白文章站

**Files:**
- Modify: `.gitignore`（加 `sources/`、`_drafts/`、`.venv/`、`__pycache__/`、`*.pyc`；删掉“_drafts 不忽略”的旧注释）
- Delete: `topics/复利.md`、`topics/风险.md`、`topics/自由.md`、`topics/欲望.md`（整个 `topics/`）
- Rename: `notes/.gitkeep` → `articles/.gitkeep`（移除 `notes/`）
- Delete tracked: `_drafts/.gitkeep`（目录改为本地私有，忽略）
- Modify: `README.md`、`_sidebar.md`、`_coverpage.md`、`about.md`、`_404.md`、`index.html`（meta description / og description）
- Modify: `SETUP.md`
- Create: `sources/.gitkeep`？不——`sources/` 忽略，本地目录由脚本创建，不入库。

**Content requirements:**
- `README.md`：新定位、说明、最新文章标记区、关于入口；保留免责声明？（改为“本站为个人学习整理，不构成投资建议。”可保留）
- `_sidebar.md`：首页/关于 + `**文章**` + `<!-- articles:start -->`/`<!-- articles:end -->` 与 `（暂无文章。）`
- `_coverpage.md`：新定位短句；保留开始阅读/关于入口与标记。
- `about.md`：说明来源、核订与改写原则、版权归属、非原创冒充。
- `_404.md`：只保留回首页/关于。
- `SETUP.md`：新的目录树（含 `.dsh`、`articles`、`sources`/`_drafts` 私有、`assets/articles`）、依赖安装、技能使用方式（用户只给 URL）、脚本命令、编辑器标记、验收/发布流程、旧 Docsify 注意事项中仍适用的部分。
- `index.html`：仅更新 meta description/og description（若 title 需要更新），不改其他已验证配置。

**Tests:**
- `grep` 确认站点中不再有 `topics/`、旧手记链接、旧“最近手记”文案；
- `_sidebar.md` 与 `README.md` 含标记；
- 内部链接全部可解析（用脚本扫描）。

**Commit:** `git add -A && git commit -m "refactor: 将站点改造为文章精编工作台"`

### Task 7: 依赖环境与脚本验证

**Commands:**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r .dsh/skills/article-refinery/scripts/requirements.txt
.venv/bin/python .dsh/skills/article-refinery/scripts/refinery.py --help
.venv/bin/python -m unittest discover -s .dsh/skills/article-refinery/scripts/tests -v
```
Expected: 全部测试通过；`--help` 列出 4 个子命令。

**Skill discovery:**
- 在本会话调用 `skill` 加载 `article-refinery`，确认 SKILL.md 可被 DSH 识别。
- 若技能未出现，检查 `.dsh/skills/article-refinery/SKILL.md` 的 frontmatter 与路径，修复后复测。

**Commit:** 若有环境修复性改动则提交；`.venv` 不入库。

### Task 8: 受控端到端演练与本地预览

**Steps:**
1. 用 `agent-browser` 打开一个公开测试页面（或 `file://` fixture），按 skill 抓取 HTML + 截图，调用 `archive`，核对 `original.md` 的章节覆盖。
2. 手工完成 analysis/factcheck、生成 draft、执行 `check --online`。
3. 调用两个真实子代理按 `reviewer-prompts.md` 写审校 JSON；必要时返工。
4. `stage` 后确认 `articles/`、`_sidebar.md`、`README.md` 更新。
5. 使用现有本地预览（或无则启动 `python3 -m http.server 3000`）打开文章页，验证标题、来源块、侧边栏、搜索、上下篇、图片和排版；截图保存到 `sources/<id>/preview.png`。
6. 生成 `acceptance.md`（不提交、不推送），在回复中给出验收入口与报告。

**Important:** 演练产物要么保留为验收示例、要么明确清理，不能在用户验收前 commit/push。如果演练产生未验收文章，结束时删除本地产物并确认 git 状态干净。

### Task 9: 代码审查、文档一致性与最终提交

**Steps:**
- 用独立 review 检查：脚本安全（路径限制、文件覆盖、命令注入）、幂等性、错误处理、测试覆盖；技能文档与实际 CLI 一致。
- 确认 `sources/`、`_drafts/`、`.venv/` 不入库；`git status` 仅含预期改动。
- 运行全部测试与内部链接检查。
- 提交（不推送）；向用户汇报改动、如何触发、如何验收，以及未推送状态。

## 执行说明

- 本轮不创建新 worktree；实现直接在 `/Users/Coder/zhycn/compound-thoughts` 的 `main` 上进行，验收前不 push。
- 本地预览服务器如仍在 3000 端口则复用。
- 组件依赖只用 `trafilatura`；其余用 Python 标准库。
