# 复利与沉思 · 站点与工作台维护

一个基于 **Docsify 5** 的零构建公开文章站，同时是一个 AI 文章精编工作台。用户只提供 URL；项目内的 `article-refinery` skill 负责用浏览器抓取、拆解、核订、改写、检查、审校和本地预览；用户验收后才提交、推送。

线上地址：<https://zhycn.github.io/compound-thoughts/>

---

## 一、目录结构

```text
/
├── index.html                     # Docsify 配置、标题钩子、可访问性补丁
├── assets/
│   ├── custom.css                 # “纸墨”主题，含深色模式
│   ├── favicon.svg / mark.svg / apple-touch-icon.png / og.png
│   └── articles/<id>/             # 成稿使用的公开本地图片
├── articles/                      # 公开成稿；当前为空，保留 .gitkeep
├── AGENTS.md                      # 仓库入口规则：文章任务先加载 article-refinery
├── .dsh/skills/article-refinery/  # 精编工作流 skill
│   ├── SKILL.md                   # 端到端流程与硬规则
│   ├── references/
│   │   ├── pipeline.md            # 抓取、存档、检查、暂存细节
│   │   ├── editorial-style.md     # 编辑规范
│   │   ├── reviewer-prompts.md    # 两个独立审校子代理的提示词
│   │   └── acceptance-report.md   # 验收报告模板
│   ├── assets/templates/          # 分析、核订、成稿模板
│   └── scripts/
│       ├── refinery.py            # 确定性工具脚本
│       ├── requirements.txt       # trafilatura==2.4.0
│       └── tests/                 # 单元测试、fixture
├── sources/                       # 本地私有：原文存档、拆解、核订、审校、检查（忽略，不入库）
├── _drafts/                       # 本地私有：过程稿（忽略，不入库）
├── docs/plans/                    # 设计与实施计划
├── README.md                      # 首页；最新文章标记区由 stage 维护
├── _coverpage.md                  # 封面
├── _sidebar.md                    # 侧边栏；文章列表标记区由 stage 维护
├── _404.md
├── SETUP.md                       # 本文档
├── about.md                       # 定位与编辑原则
├── LICENSE / .gitignore / .markdownlint.jsonc / .nojekyll
```

`sources/`、`_drafts/`、`.venv/`、`__pycache__/` 都在 `.gitignore` 里。不要在公开文章里写本地私有路径。

---

## 二、站点配置要点

1. **Docsify 5 的正式入口是 `dist/`**：
   - `docsify@5.1.0/dist/docsify.min.js`
   - `docsify@5.1.0/dist/themes/core.min.css`
   - `docsify@5.1.0/dist/plugins/search.min.js`
   - v5 的 `lib/docsify.min.js` 实际是 v4 遗留文件，不要用。
2. **社区插件**：`docsify-pagination@2.10.1` 和 `docsify-copy-code@3.0.2`，版本固定。复制代码按钮和上下篇都在用。
3. **所有 CDN 资源带 SRI**：`integrity` + `crossorigin="anonymous"`。升级版本时同时更新版本号和哈希（从新文件重新计算 sha384）。
4. **封面 `onlyCover: true`**：先看封面，点“开始阅读”进入首页；这是为了避免首屏导航被封面挤出屏幕。
5. **搜索和上下篇都只认侧边栏**：
   - `search.paths` 默认 `'auto'`，索引侧边栏链接到的页面；
   - `docsify-pagination` 也读取 `.sidebar-nav li a`。
   所以每篇公开文章都必须在 `_sidebar.md` 里；正常通过 `stage` 会自动维护。不要手动把旧文章从侧边栏移除。
6. **侧边栏/首页标记区**：`_sidebar.md` 的 `<!-- articles:start -->` / `<!-- articles:end -->` 和 `README.md` 的 `<!-- latest:start -->` / `<!-- latest:end -->` 由 `refinery.py stage` 写入。**不要删除标记**，否则无法暂存。
7. **页面标题**：v5 没有 `documentTitle` 配置，使用 `hook.doneEach` 把当前文章 H1 写进 `document.title`。
8. **可访问性补丁**：`hook.ready` 给封面补 `role="main"`、把 GitHub 角标包进 `<aside aria-label="仓库链接">`；进度条加 `aria-hidden` 并带 MutationObserver 兜底。已知仍有三条 Docsify 上游问题（`<main role="presentation">` 的 role 冲突、侧边栏按钮里嵌套可交互元素、`#__sidebar` 的 `role="none"` 与 `tabindex` 冲突），暂不修。
9. **`.nojekyll` 必需**：GitHub Pages 默认 Jekyll 会忽略下划线开头的文件，`_sidebar.md`、`_coverpage.md` 就 404。不要删。
10. **`executeScript: false`**：只阻断 Markdown 里的 `<script>`；不会清理 HTML 或内联事件。文章由本仓库工作流产出，不要粘贴来路不明的 HTML。
11. **封面背景**：v5 未指定时每次刷新随机生成 oklch 渐变；本仓库在 `custom.css` 里固定了 `--cover-bg`。
12. **`.docsifyignore` 不是 Docsify 功能**：要排除某页只能不链接它（搜索依赖侧边栏）或给链接加 `data-nosearch`。

其他配置：`loadSidebar`、`subMaxLevel: 2`、`maxLevel: 3`、`auto2top`、`notFoundPage`、`skipLink`、`noCompileLinks`、`alias`、`coverpage`、`onlyCover`。本地是 Hash 路由；部署在仓库根目录。

---

## 三、环境

站点预览只需要 Python 或 docsify-cli，不需要 Node 构建。文章工作台需要：

- Python 3.11+
- `agent-browser`（抓取原网页必须用浏览器自动化，不用简单 HTTP 抓取代替）
- 固定版本 `trafilatura==2.4.0`（只在 `archive` 和 `materials` 时需要）

第一次准备：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r .dsh/skills/article-refinery/scripts/requirements.txt
```

环境有 `uv` 时也可以用 `uv venv .venv` 和 `uv pip install --python .venv/bin/python -r ...`。`.venv/` 不提交。

---

## 四、精编工作流（用户视角）

用户在 DSH 会话里发来 URL 即可。`AGENTS.md` 会让 agent 加载 `article-refinery` skill；skill 会要求：

1. 用 `agent-browser` 打开 URL、等待加载、处理遮挡、展开/滚动，保存全页截图和渲染后的 HTML；
2. `refinery.py archive` 建立 `sources/<id>/`，抽取 `original.md` 并写元数据；
3. agent 对照截图核对完整性和章节；
4. 写 `analysis.md`、`factcheck.md`（可联网核订）；
5. 写 `_drafts/<id>.md`；
6. 运行 `refinery.py check --source <id> --online`；
7. 启动两个独立 `subagent` 审校，分别写 `sources/<id>/reviews/round-<n>-fidelity.json` 和 `round-<n>-style.json`；有 blocker/major 就返工重审；
8. 检查与双审校通过后 `refinery.py stage --source <id>`，进入 `articles/` 并更新侧边栏、首页最新；
9. 本地预览、截图、写 `sources/<id>/acceptance.md`，等待用户验收；
10. **用户明确验收后才 `git commit` / `git push`**，然后开 PR 合入受保护的 `main`。

工作流的完整规则在 `.dsh/skills/article-refinery/SKILL.md`，不要绕过 skill 的检查和审校直接手写文章。

### 用户提供的 URL 验收前的产物

- `sources/<id>/page.html`、`screenshot.png`、`meta.json`、`original.md`
- `sources/<id>/analysis.md`、`factcheck.md`
- `sources/<id>/reviews/round-*-*.json`
- `sources/<id>/checks.json`
- `sources/<id>/acceptance.md`、`preview.png`
- 公开待提交文件：`articles/<id>.md`、`assets/articles/<id>/`、`_sidebar.md`、`README.md`

---

## 五、手动命令

```bash
REFINERY=".venv/bin/python .dsh/skills/article-refinery/scripts/refinery.py"

# 从 agent-browser 保存的页面建立来源存档（不访问网络）
$REFINERY archive --url "https://..." --html "/tmp/capture/page.html" \
  --screenshot "/tmp/capture/screenshot.png" --final-url "https://..."

# 下载原文中引用的图片到 sources/<id>/images/
$REFINERY materials --source <id>

# 检查 _drafts/<id>.md，写 sources/<id>/checks.json
$REFINERY check --source <id> --online

# 检查 + 两份独立审校都通过后，复制到 articles/ 并更新导航
$REFINERY stage --source <id>
```

脚本以 git 根目录为工作区，也可用全局 `--root <dir>` 指定（`--root` 写在子命令前）。`stage` 会核对 `checks.json` 的成稿 SHA-256 与两份审校记录，还会要求 `sources/<id>/` 中有非空的 `original.md`、`analysis.md`、`factcheck.md` 和 `screenshot.png`；任何一项不满足就拒绝。

### 审校记录门禁

`stage` 要求 `sources/<id>/reviews/` 里每个角色取最大轮次：

- `role` 为 `fidelity` 和 `style`；
- `reviewed_draft_sha256` 等于当前成稿 SHA-256；
- `verdict` 为 `pass`；
- `issues` 中没有 `blocker` / `major`。

父代理不能伪造审校 JSON；格式见 skill 的 `references/reviewer-prompts.md`。

---

## 六、公开与隐私

- **会公开**：`articles/*.md`、`assets/articles/<id>/`、`_sidebar.md`、`README.md` 的公开改动、站点文件。
- **不会公开**：`sources/`、`_drafts/`、`.venv/`；它们被 `.gitignore` 忽略。
- 本地 `python3 -m http.server` 会直接服务仓库文件，但本地预览不对外；不要把 `sources/` 加到侧边栏或链接进公开页。
- 原文和图片版权属于原作者；公开成稿保留来源、声明是整理改写、直接引用加引号，不隐去出处、不冒充原创。不能确认使用边界的内容留在本地，不发布。

---

## 七、本地预览

```bash
python3 -m http.server 3000 --bind 127.0.0.1
# 或
npx docsify-cli serve . --port 3000
```

然后访问 <http://127.0.0.1:3000/>。必须走 HTTP，直接双击 `index.html`（`file://`）读不到 Markdown。

文章页路由：`http://127.0.0.1:3000/#/articles/<id>`。验收前由 skill 用 `agent-browser` 实际打开并截图。

---

## 八、部署与回滚

1. 在功能分支提交并推送，然后开 PR 合入 `main`（`main` 有分支保护，不能直接 push）。
2. GitHub Pages：Settings → Pages → Source 选 **Deploy from a branch**，Branch `main`，Folder `/`。
3. 不需要 Actions 或构建。
4. 回滚：revert 对应提交并 push；或用 `gh api repos/zhycn/compound-thoughts/pages` 查配置、`gh api repos/zhycn/compound-thoughts/pages/builds/latest` 查构建。

推送前确认没有 `sources/`、`_drafts/` 或未验收文章；只有用户验收通过后才提交并开 PR。

---

## 九、测试

```bash
.venv/bin/python -m unittest discover -s .dsh/skills/article-refinery/scripts/tests -v
```

测试覆盖：浏览器存档后的 Markdown 抽取、自动 ID 冲突、图片下载、检查门禁（来源/声明/图片/逐字重合/外链）、审校记录校验、stage 幂等与侧边栏/首页排序。测试中的样式 fixture 在 `scripts/tests/fixtures/`。

---

## 十、主题与文档

- 主题 CSS 只覆盖 Docsify core 变量和少量排版；不要 fork 整个 core。深色模式在 `custom.css` 的 `prefers-color-scheme: dark` 中切同一组变量，不加载 `core-dark`。
- 旧 Docsify 教程里的“4/5 个内置主题”“搜索 `paths` 写目录”“`.docsifyignore`”“v5 `lib/` 入口”等都不要照抄；当前配置以本文件和 `index.html` 为准。
- 主题链接、插件版本、SRI 在 `index.html` 顶部；升级时同步版本与哈希并本地预览。
