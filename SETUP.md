# 复利与沉思 · 站点搭建与维护

一个基于 **Docsify 5** 的零构建公开写作站：没有构建步骤、没有 GitHub Actions，`git push` 之后就更新。

线上地址：<https://zhycn.github.io/compound-thoughts/>

本文档记录的是**已经在本仓库里跑通并逐项验证过**的配置，不是从旧教程抄来的模板。第十一节列出了照抄旧教程最容易踩的坑。

---

## 一、目录结构

```text
/
├── index.html               # 站点入口：配置、标题钩子、容错都在这
├── assets/
│   ├── custom.css           # “纸墨”主题：覆盖 v5 变量 + 排版，含深色模式
│   ├── favicon.svg          # 站点图标
│   ├── mark.svg             # 封面上的“复利曲线”标记
│   ├── apple-touch-icon.png # iOS 添加到主屏的图标（180×180）
│   └── og.png               # 分享卡片图（1200×630）
├── README.md                # 首页正文（点封面“开始阅读”进入）
├── _coverpage.md            # 封面页
├── _sidebar.md              # 侧边栏（主题索引；新笔记加入后再加“全部手记”分组）
├── _404.md                  # 找不到页面时的中文提示
├── .nojekyll                # 必须：空文件，防止 GitHub Pages 的 Jekyll 忽略下划线文件
├── .gitignore               # 忽略 .DS_Store、node_modules、IDE 配置等；_drafts 故意不忽略
├── .markdownlint.jsonc      # markdownlint 规则（MD013 / MD041 / MD036 按本项目的约定关掉）
├── LICENSE                  # MIT
├── SETUP.md                 # 本文档：搭建与维护说明
├── about.md                 # 关于这本手记
├── topics/                  # 主题索引页
│   ├── 复利.md
│   ├── 风险.md
│   ├── 自由.md
│   └── 欲望.md
├── notes/                   # 手记正文目录（当前为空），文件名 YYYY-MM-DD-标题.md
│   └── .gitkeep             # 让 Git 保留空目录
└── _drafts/                 # 草稿：不链接、不进侧边栏，就不出现在导航和搜索里
    └── .gitkeep             # 让 Git 保留空目录；放入的草稿仍会被 Pages 发布，见第六节
```

---

## 二、版本（2026-11-27 核实）

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| `docsify` | **5.1.0** | 5.0.0 于 2026-07-23 发布，5.1.0 于 2026-10-30 发布，**已经是正式稳定版**，不再是 RC |
| `docsify-cli` | 5.0.0 | 本地预览用，`serve` 默认端口 3000，Node ≥ 20.11 |
| `docsify-pagination` | 2.10.1 | 社区插件，v5 未内置；**最后发版 2022-06**，能用但要留意长期风险 |
| `docsify-copy-code` | 3.0.2 | 社区插件，v5 未内置；已引入，`SETUP.md` 里的命令块会渲染出“复制”按钮（正文手记目前没有代码块） |
| 官方主题 | `docsify@5.1.0/dist/themes/core.min.css` | v5 自带主题，替代了 v4 的 `vue` / `buble` 等内置主题（`docsify-themeable` 是第三方，见第九节） |

站内 CDN 全部写死版本号（`docsify@5.1.0`），并用 `https://` 而不是协议相对的 `//`——后者在 http 下会多一次跳转。所有 CDN 资源另带 `integrity`（SRI）与 `crossorigin="anonymous"`；升级时同一处改版本号，并用新文件重新计算哈希。

---

## 三、`index.html` 关键点

1. **运行时用 `dist/`，不是 `lib/`**

   ```html
   <script src="https://cdn.jsdelivr.net/npm/docsify@5.1.0/dist/docsify.min.js"></script>
   ```

   v5 包里还留着一个 `lib/docsify.min.js`，返回 200，但内容其实是 **v4.13.1**，只在控制台打一行弃用警告。别用它。

2. **官方插件也在 `dist/plugins/` 下**。v5 内置：`search`、`zoom-image`、`front-matter`、`emoji`、`external-script`、`disqus`、`ga`、`gtag`、`matomo`、`gitalk`。本仓库只用了 `search`；等正文里真出现图片，再加 `zoom-image`（它只放大图片，和代码块无关）。

3. **`pagination` / `copy-code` 不在 v5 包里**，用社区包并锁版本：

   ```html
   <script src="https://cdn.jsdelivr.net/npm/docsify-pagination@2.10.1/dist/docsify-pagination.min.js"></script>
   <script src="https://cdn.jsdelivr.net/npm/docsify-copy-code@3.0.2/dist/docsify-copy-code.min.js"></script>
   ```

4. **封面用 `onlyCover: true`**：先只看封面，点“开始阅读”进入正文。这不是审美选择，是版面问题——`onlyCover: false` 时封面占满第一屏，而 v5 把侧边栏和搜索框放在 `<main>` 里、封面之后，于是**首屏看不到任何导航**（桌面端要滚一屏，手机端连汉堡按钮都在屏幕外）。

5. **深链少发 404**：`alias: { '/.*/_sidebar.md': '/_sidebar.md' }`。否则从 `notes/xxx` 进入时 docsify 会去找 `notes/_sidebar.md`，404 之后才回退到根目录（本地实测：少这一次 404）。不要改成 `loadSidebar: '/_sidebar.md'`——它会被拼在当前页目录后面（`notes//_sidebar.md`），请求失败后侧边栏是空的；本项目现在能正常显示，是因为上面的 `alias` 把它重定向回了根目录。

6. **每页标题**：v5 没有 `documentTitle` 之类的配置项（那是 v4 教程的残留）。本仓库用一个插件钩子把页面 `<title>` 改成“当前文章名 · 复利与沉思”。

7. **容错**：`#app` 为空时，`docsify.min.js` 的 `onerror` 会显示“脚本没加载成功 + GitHub 原文链接”；另有一份 `<noscript>` 兜底。

8. **`executeScript: false`**：它只阻断 Markdown 里 `<script>` 标签的执行，**不会清理 HTML，也不会拦内联事件**（`<img onerror>` 仍然会跑）。手记里贴来源不明的 HTML 时要自己看一眼。

9. **可访问性补丁**：`hook.ready` 给封面补 `role="main"`、把 GitHub 角标包进 `<aside aria-label="仓库链接">`、`hook.doneEach` + `MutationObserver` 给顶部进度条补 `aria-hidden`。这三处都是 Docsify 自己生成的结构问题，用最小 DOM 改动修掉。axe-core 跑下来，封面页 0 违规，正文页只剩三条 Docsify 上游问题：`<main role="presentation">` 的 role 冲突、侧边栏按钮里嵌套了可交互元素、`#__sidebar` 的 `role="none"` 与 `tabindex` 冲突——改它们要重写 Docsify 的侧边栏交互，收益不值，先留着。

其他配置：`loadSidebar` + `subMaxLevel: 2`（侧边栏展开当前页的二级标题）、`auto2top`、`notFoundPage` + `_404.md`、`skipLink: '跳到正文'`、`noCompileLinks`（外链不被内部路由改写）。

---

## 四、`.nojekyll`（不要删）

GitHub Pages 用 `Deploy from a branch` 部署时，默认会走 Jekyll 处理；Jekyll 会**忽略所有以 `_` 开头的文件和目录**，于是 `_sidebar.md`、`_coverpage.md` 直接 404，站点看起来像“侧边栏和封面都坏了”。

根目录放一个空的 `.nojekyll`（提交进仓库）就能关掉 Jekyll。如果以后把站点挪到 `/docs` 子目录，`.nojekyll` 要跟着放进 `/docs`。

---

## 五、搜索是怎么索引的（v5 行为变了）

- `search.paths` 默认是 `'auto'`：**索引侧边栏（`.sidebar-nav`）里链接到的所有页面**。
- 如果写成数组，v5 会把数组里的每一项当成**一个要抓取的 Markdown 文件路径**。旧教程里 `paths: ['/', '/notes/', '/topics/']` 的写法在 v5 下只会抓到首页 + 两个 404 目录，结果就是“搜索什么都只出首页”。
  > 这一点在本仓库里实测过：显式数组只剩下首页可搜；改回 `'auto'` 后，侧边栏里的页面都能搜到。
- 因此**想让某篇手记能被搜到，就要让它在 `_sidebar.md` 里有一个链接**。目前项目是空框架，侧边栏还没有手记；新笔记先在对应主题页里加一行，再在侧边栏新建“全部手记”分组并按日期倒序插入，**旧篇不要移除**。v5 的上下篇导航（docsify-pagination）也只会读侧边栏链接，移除后会同时失去搜索索引和上一篇/下一篇，只挂在主题页里的手记能访问但搜不到。
- 搜索结果缓存在 IndexedDB 里，`maxAge` 为一天；改完内容没看到新结果，调小 `maxAge` 或清一次站点数据。
- **`.docsifyignore` 并不是 Docsify 的功能**，写了也不会生效。要排除某页，就别把它链接进侧边栏；要排除单个搜索结果，可以给那个侧边栏链接加 `data-nosearch`。

---

## 六、`_drafts/` 的真实边界（重要）

Docsify 的路由**没有**“下划线开头就不渲染”这种规则：`_sidebar.md`、`_coverpage.md`、`_404.md` 只是配置里的默认文件名，不是路由黑名单。所以在 GitHub Pages 上：

- 因为根目录有 `.nojekyll`，Jekyll 不再过滤下划线目录，`_drafts/` 里的草稿（例如 `_drafts/某篇草稿.md`）**会被原样发布**；
- 知道或猜到地址的人，直接访问 `https://zhycn.github.io/compound-thoughts/#/_drafts/某篇草稿` 就能看到内容。

也就是说 `_drafts/` 只是“不列出来”，不是“看不见”。如果某篇草稿真的不能公开，别推进 `main` 分支：把它移出仓库并加进 `.gitignore`，已经提交过的还要改写 Git 历史（加 `.gitignore` 不会让它从历史里消失），或者干脆放独立私有仓库。

---

## 七、本地预览

不需要装依赖，两种都行：

```bash
# 方式一：任意静态服务器（没有 livereload）
python3 -m http.server 3000

# 方式二：docsify-cli（带 livereload，改完自动刷新）
npx docsify-cli serve .            # 默认 http://localhost:3000
npx docsify-cli serve . --port 4000 --open
```

> 必须用 HTTP 服务打开，直接双击 `index.html`（`file://`）会因为浏览器同源限制读不到 Markdown。

---

## 八、部署与回滚

1. 所有文件推到仓库 **`main` 分支根目录**（不要放进子目录）。
2. 仓库 **Settings → Pages**：Source 选 **Deploy from a branch**，Branch 选 **`main`**，Folder 选 **`/ (root)`**。
3. 一两分钟后访问 `https://<用户名>.github.io/<仓库名>/`。

不需要 Actions，不需要构建产物。

**回滚**：Pages 永远发布 `main` 的最新提交，所以把上一次的提交 revert 再 push 即可；也可以用 `gh api repos/zhycn/compound-thoughts/pages/builds/latest` 看构建状态，用 `gh api repos/zhycn/compound-thoughts/pages` 看站点配置。

---

## 九、主题：纸墨（`assets/custom.css`）

v5 的主题模型和 v4 完全不同：**一个 core 主题 + 若干 add-on**，全部靠 CSS 变量控制。add-on 必须排在 `core.min.css` **之后**。

本仓库的选择是：**core 主题打底，再加一层自己的 `assets/custom.css`**，只用变量覆盖 + 少量排版选择器，不 fork、不替换 core。这样上游升级不会把布局打散，改配色也只需要动一个文件。

配色：暖白纸 `#fbf9f4` + 墨色正文 `#2c2925` + 靛青强调 `#3b6b7a`；标题用宋体（`Songti SC` → `Noto Serif CJK SC` → `SimSun`），正文用系统无衬线；手机上把左右留白收到 22px，字号保持 17px。

常用变量（改这几个就能换风格）：

| 变量 | 当前值 | 作用 |
| --- | --- | --- |
| `--color-bg` | `#fbf9f4` | 纸色（正文底色） |
| `--color-text` | `#2c2925` | 墨色正文 |
| `--theme-color` | `#3b6b7a` | 强调色：链接、激活项、按钮 |
| `--font-family` | PingFang SC 等 | 正文/界面字体 |
| `--font-size` / `--line-height` | `17px` / `1.85` | 中文正文的密度 |
| `--content-max-width` | `46rem` | 正文栏宽（约 43 个汉字一行；想更窄改回 40rem 即可） |
| `--sidebar-bg` / `--sidebar-border-color` | `#f6f2e9` / `#e7e0d2` | 侧边栏纸色与分隔线 |
| `--cover-bg` | 纸色底 + 三层淡“墨色晕染” | 封面背景（靛青 / 朱砂 / 赭石，可调 alpha） |
| `--button-bg` / `--button-color` | `#2c2925` / `#fbf9f4` | 封面按钮 |
| `--code-bg` | `#f1ece2` | 行内代码/代码块底色 |
| `--codeblock-*` | 见 `custom.css` | 代码高亮 token 色：core 自带那组在纸色底上只有 2.9:1，这里换成浅色 ≥4.9:1、深色 ≥5.3:1 的一组 |

**深色模式**：同一套变量在 `@media (prefers-color-scheme: dark)` 里换一组值，跟随系统，不额外加载官方 `core-dark` add-on（两套都开会互相覆盖）。想手动切换的话，把 `custom.css` 里那段 `@media` 改成 `[data-theme="dark"]` 选择器，再加一个按钮切 `document.documentElement.dataset.theme`。

**封面背景**有两个坑：

1. v5 在**没有**指定封面背景时，每次刷新会**随机生成一条 oklch 渐变**——同一个站点每次打开颜色都不一样。本仓库在 `custom.css` 里固定了 `--cover-bg`。
2. 用 Markdown 指定背景时（`_coverpage.md` 最后一行写 `![color](#f0f0f0)` 改纯色，或 `![](图片地址)` 换背景图），那一行**必须是最后一段**；而且只要 CSS 里设了 `--cover-bg`，Markdown 的写法就会被忽略——两处只能二选一。

**官方自带的主题到底有几个**：v5 只有 **1 个 core 主题 + 2 个 add-on**（`core-dark`、`vue`）。包里另外那些 `themes/{vue,buble,dark,dolphin,pure}.css` 是与 4.13.1 字节相同的 v4 遗留文件，v5 文档也不引用它们。网上说的“docsify 自带 4 个/5 个主题”说的是 v4。

**第三方主题**：

- `docsify-themeable`（`theme-simple` 等）：0.9.0，2022 年后没再发版，官方从未声明支持 v5。实测在 5.1.0 下能渲染，但整套 `--base-*` 变量与 v5 的 `--color-*` 无关，不建议。
- `catppuccin-docsify@10`：只是**配色覆盖层**（不含布局），选择器写的是 v4 类名，配 v5 core 会只改到一部分元素；npm 包里是 `{latte,frappe,macchiato,mocha}/<accent>.css`，没有 `.min.css`（那是 jsDelivr 现场压缩的结果）。

---

## 十、写作与发布流程

一篇新笔记从创建到上线：

1. **建文件**：`notes/YYYY-MM-DD-标题.md`，第一行写 `# 标题`。
2. **挂到主题页**：在对应 `topics/*.md` 里加一行

   ```markdown
   - [标题](notes/YYYY-MM-DD-标题.md) —— 一句话说明这篇在讲什么
   ```

   **链接从站点根目录写起，不要写 `../notes/...`**：v5 默认 `relativePath: false`，`../` 会被原样带进 hash，变成 `#/../notes/…`，还会让上下篇导航失效。
   代价是这类链接在 GitHub 的 Markdown 预览里点不开（GitHub 按文件所在目录解析）——站点能跑、GitHub 预览不能，取舍时以站点为准；需要在 GitHub 上也能点，就写成完整的 `https://zhycn.github.io/compound-thoughts/#/notes/...`。
3. **加入侧边栏的“全部手记”**：如果侧边栏还没有这个分组就先新建；按日期倒序插入，**不要移除旧篇**（搜索索引和上下篇都依赖侧边栏，见第五节）。
4. **更新首页的“最近”**：在 `README.md` 的“从哪里开始”里新增/更新“最近：标题”那一条（按文件名日期）。当前空框架里没有这一条。
5. **本地看效果**：`npx docsify-cli serve .`，确认标题、链接、上下篇都对。
6. **发布**：`git push`，等 Pages 重新构建。

其他约定：

- 草稿放 `_drafts/`，不链接；但见第六节，它不是真正的私密空间。
- 主题页当前是空模板（一句主题定位 + “暂无手记”）；加入手记时把占位句换成链接列表。
- 引用格式：`*（非投资建议，仅为个人笔记。）*` 这样的尾部说明沿用现有风格。

---

## 十一、与常见旧教程的差异（照抄最容易踩的坑）

| 旧教程的说法 | 实际情况（Docsify 5.1.0） |
| --- | --- |
| `docsify@4` 是稳定版，`@5` 是 RC，别用 | 反了。5.0.0 已于 2026-07-23 正式发布，当前 5.1.0 |
| 脚本走 `docsify@4/lib/docsify.min.js` | v5 的正式入口是 `docsify@5/dist/docsify.min.js` |
| 写成 `docsify@5/lib/docsify.min.js` “也能用” | **能加载，但那是 v4.13.1**：v5 包里保留了 `lib/` 目录，内容其实是 v4 构建 + 一行弃用警告 |
| 插件在 `docsify@4/lib/plugins/`，含 `pagination`、`copy-code` | v5 的插件在 `dist/plugins/`，且**不含** pagination / copy-code |
| “官方自带 4 个主题，挑一个用” | v5 只有 core + 两个 add-on（core-dark、vue）；其余是 v4 遗留文件 |
| `search.paths: ['/', '/notes/', '/topics/']` 指“要索引的目录” | v5 里数组项是**文件路径**；目录式写法只会索引失败，用默认 `'auto'` |
| 用 `.docsifyignore` 排除草稿 | 没有这个特性；靠“不链接”排除，或用 `data-nosearch` |
| 封面不用管，默认就好看 | v5 默认是**每次刷新随机生成**的渐变，得自己用 `--cover-bg` 固定 |
| `onlyCover: false` 才能“封面和首页同时显示” | 能显示，但首屏没有侧边栏和搜索（它们在封面之后），等于把导航藏起来 |
| 主题链接写 `docsify@5.1.0/themes/core.min.css` | 少一层 `dist/` 会 404，正确是 `docsify@5.1.0/dist/themes/core.min.css` |
| `executeScript: false` 就安全了 | 它只挡 `<script>`，不清理 HTML 和内联事件 |
| 不要漏 `.nojekyll` | 这条是对的，而且仍然是必需项 |
| `docsify serve .` 默认 3000 端口 | 这条是对的；`--port` 改端口，`--open` 自动开浏览器 |
