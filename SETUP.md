# 复利与沉思 · 站点搭建与维护

一个基于 **Docsify 5** 的零构建公开写作站：没有构建步骤、没有 GitHub Actions，`git push` 之后就更新。

本文档记录的是**已经在本仓库里跑通并逐项验证过**的配置，不是从旧教程抄来的模板。文末有一节“与常见旧教程的差异”，列出了那些容易照抄出错的地方。

---

## 一、目录结构

```text
/
├── index.html               # 站点入口，所有配置都在这里
├── README.md                # 首页正文
├── _coverpage.md            # 封面页
├── _sidebar.md              # 侧边栏（索引，不是完整目录）
├── .nojekyll                # 必须：空文件，防止 GitHub Pages 的 Jekyll 忽略下划线文件
├── .gitignore
├── about.md                 # 关于这本手记
├── topics/                  # 主题索引页
│   ├── 复利.md
│   ├── 风险.md
│   ├── 自由.md
│   └── 欲望.md
├── notes/                   # 手记正文，文件名 YYYY-MM-DD-标题.md
│   ├── 2026-11-27-复利不只是利息.md
│   ├── 2026-11-28-风险承受力是一种自我认识.md
│   └── 2026-11-29-长期主义不是无限期等待.md
└── _drafts/                 # 草稿：不链接、不进侧边栏，就不出现在站点和搜索里
    └── 未完成的想法.md      # 注意：它并未被“隐藏”，见第五节
```

---

## 二、版本（2026-11-27 核实）

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| `docsify` | **5.1.0** | 5.0.0 于 2026-07-23 发布，5.1.0 于 2026-10-30 发布，**已经是正式稳定版**，不再是 RC |
| `docsify-cli` | 5.0.0 | 本地预览用，`serve` 默认端口 3000 |
| `docsify-pagination` | 2.10.1 | 社区插件，Docsify 5 未内置，实测可用 |
| `docsify-copy-code` | 3.0.2 | 社区插件，Docsify 5 未内置，实测可用 |
| 官方主题 | `docsify@5/dist/themes/core.min.css` | v5 自带主题，替代了 `docsify-themeable` |

站内所有 CDN 地址都走 jsDelivr（`//cdn.jsdelivr.net/npm/...`），协议相对，http/https 都能用。

---

## 三、`index.html` 关键点

Docsify 5 和 4 在文件布局上有几处必须改的地方：

1. **运行时用 `dist/`，不是 `lib/`**
   ```html
   <script src="//cdn.jsdelivr.net/npm/docsify@5/dist/docsify.min.js"></script>
   ```
2. **主题用 v5 自带的 `core.css`**，旧教程里的 `docsify-themeable` 是 v4 时代的产物（最后更新 2022 年）。深色主题同目录下有现成的 `addons/core-dark.min.css`，把它加在 `core.min.css` **之后**即可。
3. **官方插件也在 `dist/plugins/` 下**，v5 内置的有：`search`、`zoom-image`、`front-matter`、`emoji`、`external-script`、`disqus`、`ga`、`gtag`、`matomo`、`gitalk`。
4. **`pagination` 和 `copy-code` 不在 v5 包里**，需要用社区包，并且把版本固定住：
   ```html
   <script src="//cdn.jsdelivr.net/npm/docsify-pagination@2.10.1/dist/docsify-pagination.min.js"></script>
   <script src="//cdn.jsdelivr.net/npm/docsify-copy-code@3.0.2/dist/docsify-copy-code.min.js"></script>
   ```
5. **`executeScript` 保持 `false`**：手记内容会混入 AI 整理稿，站内不该执行随意嵌入的脚本。真有需要再改 `true`。

当前配置（注释见 `index.html`）：`loadSidebar` + `subMaxLevel: 2`（侧边栏会在当前页展开二级标题）、`coverpage` + `onlyCover: false`（封面与首页内容同时存在，读者不用先点“进入”）、`auto2top`、`notFoundPage`（未匹配路由显示 404 文案）。

---

## 四、`.nojekyll`（不要删）

GitHub Pages 用 `Deploy from a branch` 部署时，默认会走 Jekyll 处理；Jekyll 会**忽略所有以 `_` 开头的文件和目录**，于是 `_sidebar.md`、`_coverpage.md` 直接 404，站点看起来像“侧边栏和封面都坏了”。

根目录放一个空的 `.nojekyll`（提交进仓库）就能关掉 Jekyll。如果以后把站点挪到 `/docs` 子目录，`.nojekyll` 要跟着放进 `/docs`。

---

## 五、搜索是怎么索引的（v5 行为变了）

- `search.paths` 默认是 `'auto'`：**索引侧边栏（`.sidebar-nav`）里链接到的所有页面**。
- 如果写成数组，v5 会把数组里的每一项当成**一个要抓取的 Markdown 文件路径**。旧教程里 `paths: ['/', '/notes/', '/topics/']` 的写法在 v5 下只会抓到首页 + 两个 404 目录，结果就是“搜索什么都只出首页”。
  > 这一点在本仓库里实测过：显式数组只剩下首页可搜；改回 `'auto'` 后，侧边栏里的四篇主题页/手记都能搜到。
- 因此**想让某篇手记能被搜到，就要让它在 `_sidebar.md` 里有一个链接**。目前的做法是：新笔记先在对应主题页里加一行，同时把最近的三五篇放进侧边栏“最近手记”。只挂在主题页里、不在侧边栏的手记能被主题页访问，但不会被搜索索引。
- 搜索结果缓存在 IndexedDB 里，默认 `maxAge` 为一天；改完内容没看到新结果，可以调小 `maxAge` 或清一次站点数据。
- **`.docsifyignore` 并不是 Docsify 的功能**，写了也不会生效。要排除某页，就别把它链接进侧边栏；要排除某个搜索框之外的元素，可以给元素加 `data-nosearch`。

### `_drafts/` 的真实边界（重要）

Docsify 的路由**没有**“下划线开头就不渲染”这种规则：`_sidebar.md`、`_coverpage.md`、`_404.md` 只是配置里的默认文件名，不是路由黑名单。所以在 GitHub Pages 上：

- 因为根目录有 `.nojekyll`，Jekyll 不再过滤下划线目录，`_drafts/未完成的想法.md` **会被原样发布**；
- 知道或猜到地址的人，直接访问 `https://<站点>/#/_drafts/未完成的想法` 就能看到内容。

也就是说 `_drafts/` 只是“不列出来”，不是“看不见”。如果某篇草稿真的不能公开，别推进 `main` 分支：把它留在本地（`.gitignore` 里加 `_drafts/`），或者放独立私有仓库。

---

## 六、本地预览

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

## 七、部署到 GitHub Pages

1. 把所有文件推到仓库 **`main` 分支根目录**（不要放进子目录）。
2. 仓库 **Settings → Pages**。
3. **Source** 选 **Deploy from a branch**，Branch 选 **`main`**，Folder 选 **`/ (root)`**，保存。
4. 一两分钟后访问：`https://<用户名>.github.io/<仓库名>/`，本仓库即 `https://zhycn.github.io/compound-thoughts/`。

不需要 Actions，不需要构建产物。没开 Pages 之前，站点目录在本地也能完整运行。

---

## 八、主题与封面

v5 的主题模型和 v4 完全不同：**一个 core 主题 + 若干 add-on**，颜色靠 CSS 变量覆盖。add-on 必须排在 `core.min.css` **之后**。

- **官方 v5 主题**：`docsify@5/dist/themes/core.min.css`（当前使用）。
- **深色**：在 `core.min.css` 之后加 `docsify@5/dist/themes/addons/core-dark.min.css`；想让深色跟随系统，给它加 `media="(prefers-color-scheme: dark)"`。v5 的 add-on 只有 `core-dark` 和 `vue` 两个。
- **`docsify-themeable`**：v4 时代的东西（0.9.0，2022-07 之后没再发版，官方从没声明支持 v5）。实测在 5.1.0 下能正常渲染，但它的整套 `--base-*` 变量命名和 v5 的 `--color-*` 无关；除非就是喜欢那个外观，否则别用，一旦 v5 改结构就会失配。
- **`catppuccin-docsify@10`**：只是**配色覆盖层**，不提供布局，必须叠在别的主题上；选择器写的是 v4 的类名（`--theme-color`、`.sidebar` 等），不适合直接配 v5 core。另外 npm 包里只有 `mocha/mauve.css`，`.min.css` 是 jsDelivr 现场压缩的结果，别当稳定地址引用。
- 想全局改配色，覆盖变量即可：`--theme-color`、`--color-bg`、`--color-text`、`--sidebar-*` 等。

**封面背景**有两个坑：

1. v5 在**没有**指定封面背景时，每次刷新会**随机生成一条 oklch 渐变**——同一个站点每次打开颜色都不一样。本仓库因此在 `index.html` 的 `<style>` 里固定了 `--cover-bg`。
2. 用 Markdown 指定背景时（`_coverpage.md` 最后一行写 `![color](#f0f0f0)` 改纯色，或 `![](图片地址)` 换背景图），那一行**必须是最后一段**；而且只要 CSS 里设了 `--cover-bg`，Markdown 的写法就会被忽略——两处只能二选一，别同时改。

---

## 九、日常节奏

- **写新笔记**：`notes/YYYY-MM-DD-标题.md`，写完在对应 `topics/*.md` 里加一行“链接 —— 一句话说明”。
- **想被搜到**：把这篇也加进 `_sidebar.md` 的“最近手记”，并顺手把最旧的一条挪出去。
- **暂不公开**：放 `_drafts/`，不链接、不写进侧边栏——不出现在导航和搜索里。注意它仍然会被 Pages 发布（见第五节），真要保密就别推上 `main`。
- **发布**：`git push`，刷新页面即可，没有构建等待。

---

## 十、与常见旧教程的差异（照抄最容易踩的坑）

| 旧教程的说法 | 实际情况（Docsify 5.1.0） |
| --- | --- |
| `docsify@4` 是稳定版，`@5` 是 RC，别用 | 反了。5.0.0 已于 2026-07-23 正式发布，当前 5.1.0 |
| 脚本走 `docsify@4/lib/docsify.min.js` | v5 的正式入口是 `docsify@5/dist/docsify.min.js` |
| 写成 `docsify@5/lib/docsify.min.js` “也能用” | **能加载，但那是 v4.13.1**：v5 包里保留了 `lib/` 目录，内容其实是 v4 构建 + 一行弃用警告。用 `dist/` |
| 插件在 `docsify@4/lib/plugins/`，含 `pagination`、`copy-code` | v5 的插件在 `dist/plugins/`，且**不含** pagination / copy-code |
| 主题用 `docsify-themeable` | v5 自带 `dist/themes/core.min.css`（+ `addons/core-dark.min.css`） |
| `search.paths: ['/', '/notes/', '/topics/']` 指“要索引的目录” | v5 里数组项是**文件路径**；目录式写法只会索引失败，用默认 `'auto'` |
| 用 `.docsifyignore` 排除草稿 | 没有这个特性；靠“不链接”排除，或用 `data-nosearch` |
| 封面不用管，默认就好看 | v5 默认是**每次刷新随机生成**的渐变，得自己用 `--cover-bg` 固定 |
| `catppuccin-docsify/mocha/mauve.min.css` | 包里只有 `.css`，`.min.css` 是 CDN 现场压缩；而且它只是配色层，v4 类名 |
| 不要漏 `.nojekyll` | 这条是对的，而且仍然是必需项 |
| `docsify serve .` 默认 3000 端口 | 这条是对的；`--port` 改端口，`--open` 自动开浏览器 |
