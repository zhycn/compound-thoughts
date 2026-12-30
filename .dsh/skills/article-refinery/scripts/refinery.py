#!/usr/bin/env python3
"""Deterministic file workbench for the article-refinery workflow.

This script never fetches article pages.  It only works with files that the
agent has captured with agent-browser, runs local checks, and stages an
approved draft into the Docsify site.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import unescape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import (
    parse_qsl,
    unquote,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)
from urllib.request import Request, urlopen

VERSION = 1
USER_AGENT = "article-refinery/1.0 (+https://github.com/zhycn/compound-thoughts)"

SIDEBAR_START = "<!-- articles:start -->"
SIDEBAR_END = "<!-- articles:end -->"
README_START = "<!-- latest:start -->"
README_END = "<!-- latest:end -->"
README_ALL_START = "<!-- all-articles:start -->"
README_ALL_END = "<!-- all-articles:end -->"
EMPTY_ARTICLES = "（暂无文章。）"

SOURCE_DIR = "sources"
DRAFT_DIR = "_drafts"
ARTICLE_DIR = "articles"
REVIEW_DIR = "reviews"

_LABEL_PATTERN = r"((?:\\.|[^\]\\\n])*)"
MD_IMAGE_START_RE = re.compile(r"!\[" + _LABEL_PATTERN + r"\]\(")
MD_LINK_START_RE = re.compile(r"(?<!!)\[" + _LABEL_PATTERN + r"\]\(")
ATTR_LINE_RE = re.compile(r"^\s{0,3}>\s*原文[：:]\s*(.+)$", re.M)
REF_HEADING_RE = re.compile(r"^##\s+参考来源\s*$", re.M)

PRIVATE_TOP_DIRS = {
    "sources",
    "_drafts",
    ".venv",
    ".git",
    "node_modules",
    ".idea",
    ".vscode",
    "__pycache__",
}
SIMILARITY_MIN = 20
SIMILARITY_WARN = 30
SIMILARITY_FAIL = 60

PLACEHOLDER_PATTERNS = [
    (re.compile(r"\{\{|\}\}"), "双花括号模板占位符"),
    (re.compile(r"\bTODO\b"), "TODO 占位符"),
    (re.compile(r"\bTBD\b"), "TBD 占位符"),
    (re.compile(r"待填写"), "待填写占位符"),
    (re.compile(r"<标题>|<原文|<URL>|<来源"), "尖括号占位符"),
]

REFERENCE_DEF_RE = re.compile(r"^[ \t]{0,3}(?:>[ \t]*)*\[[^\]\n]+\]:[ \t]*\S", re.M)
REFERENCE_USE_RE = re.compile(r"!?\[[^\]\n]*\]\[[^\]\n]*\]")
RAW_HTML_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>", re.S)

IMAGE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
    "image/avif": ".avif",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
}


class RefineryError(Exception):
    """A user-facing workflow error."""


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, raw_tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(raw_tmp)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_json(path: Path, data: object) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RefineryError(f"文件不存在：{path}") from exc
    except json.JSONDecodeError as exc:
        raise RefineryError(f"JSON 解析失败：{path}：{exc}") from exc


def relative_posix(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def resolve_root(explicit: Path | None) -> Path:
    if explicit is not None:
        root = explicit.expanduser().resolve()
        if not root.is_dir():
            raise RefineryError(f"工作区不存在：{root}")
        return root

    env_root = os.environ.get("REFINERY_ROOT")
    if env_root:
        root = Path(env_root).expanduser().resolve()
        if root.is_dir():
            return root

    cwd = Path.cwd()
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        candidate = Path(result.stdout.strip()).resolve()
        if candidate.is_dir():
            return candidate
    except (OSError, subprocess.SubprocessError):
        pass

    return Path(__file__).resolve().parents[4]


def assert_safe_id(value: str, label: str = "source id") -> str:
    if (
        not value
        or value.startswith(".")
        or any(sep in value for sep in ("/", "\\", "\0"))
    ):
        raise RefineryError(f"非法的 {label}：{value!r}")
    if not re.fullmatch(r"[A-Za-z0-9\u0080-\uffff._-]+", value):
        raise RefineryError(f"非法的 {label}：{value!r}")
    return value


def source_id_in_use(root: Path, source_id: str) -> bool:
    return (
        (root / SOURCE_DIR / source_id).exists()
        or (root / ARTICLE_DIR / f"{source_id}.md").exists()
        or (root / DRAFT_DIR / f"{source_id}.md").exists()
    )


def slugify(text: str, max_length: int = 60) -> str:
    text = unicodedata.normalize("NFKC", text or "").strip().lower()
    pieces: list[str] = []
    pending_dash = False
    for ch in text:
        category = unicodedata.category(ch)
        if category[0] in {"L", "N"} or category[0] == "M":
            if pending_dash and pieces:
                pieces.append("-")
            pieces.append(ch)
            pending_dash = False
        else:
            pending_dash = True
    slug = "".join(pieces).strip("-")
    if len(slug) > max_length:
        slug = slug[:max_length].rstrip("-")
    return slug or "article"


def hostname_slug(url: str) -> str:
    host = urlsplit(url).hostname or "article"
    host = host.lower().removeprefix("www.")
    return slugify(host.replace(".", "-")) or "article"


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    path = parts.path
    if path == "/":
        path = ""
    elif path.endswith("/"):
        path = path.rstrip("/")
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(("utm_", "gclid", "fbclid", "mc_cid", "mc_eid"))
    ]
    query = urlencode(sorted(query_pairs))
    return urlunsplit((scheme, netloc, path, query, ""))


def clean_url(url: str) -> str:
    return url.strip().rstrip(".,;:!?，。；：！？、）】」》")


def _parse_link_destination(text: str, index: int) -> tuple[str, int] | None:
    """Parse a Markdown link destination allowing balanced parentheses."""
    length = len(text)
    i = index
    while i < length and text[i] in " \t\r\n":
        i += 1
    if i < length and text[i] == "<":
        close = text.find(">", i + 1)
        if close == -1:
            return None
        destination = text[i + 1 : close]
        i = close + 1
    else:
        start = i
        depth = 0
        while i < length:
            ch = text[i]
            if ch == "\\" and i + 1 < length:
                i += 2
                continue
            if ch == "(":
                depth += 1
                i += 1
                continue
            if ch == ")":
                if depth == 0:
                    break
                depth -= 1
                i += 1
                continue
            if ch in " \t\r\n" and depth == 0:
                break
            i += 1
        destination = text[start:i]
        if not destination:
            return None
    while i < length and text[i] in " \t\r\n":
        i += 1
    if i < length and text[i] in "\"'":
        quote = text[i]
        i += 1
        closed = False
        while i < length:
            if text[i] == "\\" and i + 1 < length:
                i += 2
                continue
            if text[i] == quote:
                i += 1
                closed = True
                break
            i += 1
        if not closed:
            return None
        while i < length and text[i] in " \t\r\n":
            i += 1
    if i < length and text[i] == ")":
        return destination.strip(), i + 1
    return None


def extract_urls(text: str) -> list[str]:
    """Extract http(s) URLs, allowing balanced parentheses in the path."""
    urls: list[str] = []
    cursor = 0
    while True:
        match = re.search(r"https?://", text[cursor:], re.IGNORECASE)
        if not match:
            break
        start = cursor + match.start()
        j = cursor + match.end()
        depth = 0
        while j < len(text):
            ch = text[j]
            if ch.isspace() or ch in "<>\"'":
                break
            if ch == "(":
                depth += 1
                j += 1
                continue
            if ch == ")":
                if depth == 0:
                    break
                depth -= 1
                j += 1
                continue
            j += 1
        url = clean_url(text[start:j])
        if url:
            urls.append(url)
        cursor = max(j, start + 1)
    return urls


def iter_markdown_images(text: str):
    for match in MD_IMAGE_START_RE.finditer(text):
        parsed = _parse_link_destination(text, match.end())
        if parsed is not None:
            yield match.group(1), parsed[0]


def iter_markdown_links(text: str):
    for match in MD_LINK_START_RE.finditer(text):
        parsed = _parse_link_destination(text, match.end())
        if parsed is not None:
            yield match.group(1), parsed[0]


def html_meta(html_text: str) -> dict[str, str]:
    """Best-effort meta tag parser used only as a metadata fallback."""
    values: dict[str, str] = {}
    for tag_match in re.finditer(r"<meta\b[^>]*>", html_text, re.IGNORECASE | re.DOTALL):
        tag = tag_match.group(0)
        attrs: dict[str, str] = {}
        for attr_match in re.finditer(
            r"([A-Za-z_:][A-Za-z0-9_:.-]*)\s*=\s*(\"([^\"]*)\"|'([^']*)'|([^\s>]+))",
            tag,
        ):
            key = attr_match.group(1).lower()
            value = (
                attr_match.group(3)
                if attr_match.group(3) is not None
                else attr_match.group(4)
                if attr_match.group(4) is not None
                else attr_match.group(5)
            )
            attrs[key] = unescape(value).strip()
        key = (attrs.get("name") or attrs.get("property") or attrs.get("itemprop") or "").lower()
        content = attrs.get("content", "")
        if key and content and key not in values:
            values[key] = content
    title_match = re.search(r"<title\b[^>]*>(.*?)</title>", html_text, re.IGNORECASE | re.DOTALL)
    if title_match:
        values.setdefault("__title__", unescape(re.sub(r"\s+", " ", title_match.group(1))).strip())
    return values


def extract_h1(markdown: str) -> str | None:
    for line in markdown.splitlines():
        match = re.match(r"^#\s+(.+?)\s*#*\s*$", line)
        if match:
            return match.group(1).strip()
    return None


def escape_link_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


# ---------------------------------------------------------------------------
# Marker-maintained site files
# ---------------------------------------------------------------------------


def replace_marker_region(text: str, start: str, end: str, body: str) -> str:
    if text.count(start) != 1 or text.count(end) != 1:
        raise RefineryError(f"标记必须各出现一次：{start} / {end}")
    if text.index(start) > text.index(end):
        raise RefineryError(f"标记顺序错误：{start} / {end}")
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    clean_body = body.strip("\n")
    return pattern.sub(lambda _m: f"{start}\n{clean_body}\n{end}", text, count=1)


def article_entries(root: Path) -> list[dict[str, str]]:
    article_dir = root / ARTICLE_DIR
    if not article_dir.is_dir():
        return []
    entries: list[dict[str, str]] = []
    for path in article_dir.glob("*.md"):
        if path.name.startswith("."):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise RefineryError(f"读取文章失败：{path}：{exc}") from exc
        entries.append({"id": path.stem, "title": extract_h1(text) or path.stem})
    entries.sort(key=lambda item: item["id"], reverse=True)
    return entries


def render_article_links(entries: list[dict[str, str]]) -> str:
    if not entries:
        return EMPTY_ARTICLES
    return "\n".join(
        f"- [{escape_link_text(entry['title'])}]({ARTICLE_DIR}/{entry['id']}.md)"
        for entry in entries
    )


def render_latest_link(entries: list[dict[str, str]]) -> str:
    if not entries:
        return EMPTY_ARTICLES
    entry = entries[0]
    return f"- [{escape_link_text(entry['title'])}]({ARTICLE_DIR}/{entry['id']}.md)"


# ---------------------------------------------------------------------------
# Similarity (verbatim overlap guard)
# ---------------------------------------------------------------------------


def _blank(chars: list[str], start: int, end: int) -> None:
    for idx in range(start, end):
        if chars[idx] != "\n":
            chars[idx] = " "


def _mask(pattern: re.Pattern[str], chars: list[str], flags: int = 0) -> None:
    text = "".join(chars)
    for match in pattern.finditer(text, flags):
        _blank(chars, match.start(), match.end())


def _mask_fenced_code(text: str) -> list[str]:
    chars = list(text)
    in_fence = False
    fence_char = "`"
    offset = 0
    for line in text.splitlines(keepends=True):
        start, end = offset, offset + len(line)
        offset = end
        stripped = line.lstrip()
        if not in_fence:
            match = re.match(r"(`{3,}|~{3,})", stripped)
            if match:
                in_fence = True
                fence_char = match.group(1)[0]
                _blank(chars, start, end)
        else:
            _blank(chars, start, end)
            if re.match(rf"\s*{re.escape(fence_char)}{{3,}}\s*$", line.rstrip("\n")):
                in_fence = False
    return chars


def _mask_blockquote_lines(text: str, chars: list[str]) -> None:
    offset = 0
    for line in text.splitlines(keepends=True):
        start, end = offset, offset + len(line)
        offset = end
        if re.match(r"^\s{0,3}>", line):
            _blank(chars, start, end)


def normalized_for_similarity(markdown: str, *, draft: bool) -> tuple[str, list[int]]:
    """Return normalized characters plus their positions in the source text.

    For drafts, blockquotes, quoted text and the reference list are ignored so
    that properly marked quotations do not count as unmarked copying.
    """
    chars = _mask_fenced_code(markdown)
    _mask(re.compile(r"`[^`\n]*`"), chars)
    _mask(re.compile(r"<!--.*?-->", re.DOTALL), chars)
    _mask(re.compile(r"!\[[^\]]*\]\([^)]*\)"), chars)
    _mask(re.compile(r"\]\([^)]*\)"), chars)
    if draft:
        _mask_blockquote_lines(markdown, chars)
        _mask(re.compile(r"“[^”]*”"), chars, re.DOTALL)
        _mask(re.compile(r"『[^』]*』"), chars, re.DOTALL)
        _mask(re.compile(r"「[^」]*」"), chars, re.DOTALL)
        _mask(re.compile(r"\"[^\"\n]*\""), chars)
        text = "".join(chars)
        ref_match = REF_HEADING_RE.search(text)
        if ref_match:
            _blank(chars, ref_match.start(), len(chars))
        # Ignore the draft title; the original title is metadata, not prose.
        text = "".join(chars)
        title_match = re.match(r"^\s*#\s+.*$", text, re.M)
        if title_match:
            _blank(chars, title_match.start(), title_match.end())

    normalized: list[str] = []
    positions: list[int] = []
    for idx, ch in enumerate(chars):
        category = unicodedata.category(ch)
        if category[0] in {"L", "N", "M"}:
            low = ch.lower()
            if len(low) != 1:
                low = low[:1]
            if low:
                normalized.append(low)
                positions.append(idx)
    return "".join(normalized), positions


def common_runs(source: str, draft: str, minimum: int = SIMILARITY_MIN) -> list[tuple[int, int]]:
    if len(source) < minimum or len(draft) < minimum:
        return []
    index: dict[str, list[int]] = {}
    for start in range(0, len(source) - minimum + 1):
        index.setdefault(source[start : start + minimum], []).append(start)

    runs: list[tuple[int, int]] = []
    i = 0
    while i <= len(draft) - minimum:
        candidates = index.get(draft[i : i + minimum])
        if not candidates:
            i += 1
            continue
        best_length = 0
        for source_start in candidates:
            length = minimum
            while (
                i + length < len(draft)
                and source_start + length < len(source)
                and draft[i + length] == source[source_start + length]
            ):
                length += 1
            if length > best_length:
                best_length = length
        if best_length >= minimum:
            runs.append((i, best_length))
            i += best_length - minimum + 1
        else:
            i += 1
    return runs


def check_similarity(root: Path, source_text: str, draft_text: str) -> tuple[list[dict], list[dict], dict]:
    errors: list[dict] = []
    warnings: list[dict] = []
    source_norm, _ = normalized_for_similarity(source_text, draft=False)
    draft_norm, draft_positions = normalized_for_similarity(draft_text, draft=True)
    runs = common_runs(source_norm, draft_norm)

    matches: list[dict] = []
    for norm_start, length in sorted(runs, key=lambda item: item[1], reverse=True):
        if length < SIMILARITY_WARN:
            continue
        orig_start = draft_positions[norm_start]
        orig_end = draft_positions[norm_start + length - 1] + 1
        line = draft_text.count("\n", 0, orig_start) + 1
        excerpt = re.sub(r"\s+", " ", draft_text[orig_start:orig_end]).strip()
        if len(excerpt) > 90:
            excerpt = excerpt[:87] + "..."
        matches.append({"length": length, "line": line, "excerpt": excerpt})
        if length >= SIMILARITY_FAIL:
            errors.append(
                {
                    "code": "verbatim-overlap",
                    "message": f"第 {line} 行有 {length} 字与原文逐字重合（未加引号）：{excerpt}",
                }
            )
        else:
            warnings.append(
                {
                    "code": "verbatim-overlap-warning",
                    "message": f"第 {line} 行有 {length} 字与原文逐字重合（未加引号）：{excerpt}",
                }
            )

    total = sum(length for _start, length in runs)
    summary = {
        "thresholds": {"warning": SIMILARITY_WARN, "error": SIMILARITY_FAIL},
        "max_run_length": max((length for _start, length in runs), default=0),
        "matches": matches[:20],
        "draft_normalized_chars": len(draft_norm),
        "total_matched_chars": total,
        "overlap_ratio": round(total / len(draft_norm), 3) if draft_norm else 0.0,
    }
    return errors, warnings, summary


# ---------------------------------------------------------------------------
# archive / materials
# ---------------------------------------------------------------------------


def _read_source_text(path: Path) -> str:
    data = path.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def _extract_original(html_text: str, url: str, favor_recall: bool) -> tuple[str, dict[str, str]]:
    try:
        import trafilatura
    except ImportError as exc:  # pragma: no cover - depends on local env
        raise RefineryError(
            "缺少 trafilatura。请先运行：.venv/bin/python -m pip install -r "
            ".dsh/skills/article-refinery/scripts/requirements.txt"
        ) from exc

    metadata = trafilatura.extract_metadata(html_text, default_url=url)
    raw_meta = {
        "title": (getattr(metadata, "title", None) or "").strip(),
        "author": (getattr(metadata, "author", None) or "").strip(),
        "sitename": (getattr(metadata, "sitename", None) or "").strip(),
        "published": (getattr(metadata, "date", None) or "").strip(),
    }
    extracted = trafilatura.extract(
        html_text,
        url=url,
        output_format="markdown",
        include_comments=False,
        include_tables=True,
        include_images=True,
        include_links=True,
        include_formatting=True,
        favor_recall=favor_recall,
        with_metadata=False,
    )
    if not extracted or not extracted.strip():
        raise RefineryError(
            "无法从页面抽取正文。请使用 agent-browser 重新抓取并确认正文已加载，或检查需要调整提取范围。"
        )
    return extracted.strip() + "\n", raw_meta


def cmd_archive(args: argparse.Namespace, root: Path) -> int:
    url = args.url.strip()
    scheme = urlsplit(url).scheme.lower()
    if scheme not in {"http", "https"}:
        raise RefineryError("--url 必须是 http(s) URL")
    final_url = (args.final_url or url).strip()
    final_scheme = urlsplit(final_url).scheme.lower()
    if final_scheme not in {"http", "https"}:
        raise RefineryError("--final-url 必须是 http(s) URL")

    html_path = args.html.expanduser().resolve()
    if not html_path.is_file():
        raise RefineryError(f"--html 文件不存在：{html_path}")
    screenshot_path = args.screenshot.expanduser().resolve() if args.screenshot else None
    if screenshot_path is not None and not screenshot_path.is_file():
        raise RefineryError(f"--screenshot 文件不存在：{screenshot_path}")

    html_text = _read_source_text(html_path)
    original_text, extracted_meta = _extract_original(html_text, final_url, args.favor_recall)

    fallback_meta = html_meta(html_text)
    title = (
        args.title
        or extracted_meta["title"]
        or fallback_meta.get("__title__")
        or fallback_meta.get("og:title")
        or ""
    ).strip()
    author = (
        args.author
        or extracted_meta["author"]
        or fallback_meta.get("author")
        or fallback_meta.get("article:author")
        or ""
    ).strip()
    published = (
        args.published
        or extracted_meta["published"]
        or fallback_meta.get("article:published_time")
        or fallback_meta.get("datepublished")
        or ""
    ).strip()
    sitename = (
        args.sitename
        or extracted_meta["sitename"]
        or fallback_meta.get("og:site_name")
        or (urlsplit(final_url).hostname or "")
    ).strip()

    if args.id:
        source_id = assert_safe_id(args.id, "id")
        if source_id_in_use(root, source_id):
            raise RefineryError(f"来源 ID 已存在或与文章/草稿冲突：{source_id}")
    else:
        base = f"{datetime.now().astimezone().date().isoformat()}-{slugify(title or hostname_slug(url))}"
        source_id = base
        suffix = 2
        while source_id_in_use(root, source_id):
            source_id = f"{base}-{suffix}"
            suffix += 1
        assert_safe_id(source_id, "来源 ID")

    source_dir = root / SOURCE_DIR / source_id
    source_dir.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(html_path, source_dir / "page.html")
    screenshot_name = None
    if screenshot_path is not None:
        shutil.copyfile(screenshot_path, source_dir / "screenshot.png")
        screenshot_name = "screenshot.png"
    atomic_write_text(source_dir / "original.md", original_text)

    meta = {
        "version": VERSION,
        "id": source_id,
        "url": url,
        "final_url": final_url,
        "title": title,
        "author": author,
        "sitename": sitename,
        "published": published,
        "captured_at": now_iso(),
        "html": "page.html",
        "screenshot": screenshot_name,
        "original_md": "original.md",
        "char_count": len(original_text.strip()),
        "favor_recall": bool(args.favor_recall),
    }
    write_json(source_dir / "meta.json", meta)

    warnings: list[str] = []
    if screenshot_name is None:
        warnings.append("未提供页面截图；完整性核对会缺少原始页面对照。")
    if meta["char_count"] < 200:
        warnings.append(f"抽取正文仅 {meta['char_count']} 字符，请核对是否提取完整。")
    summary = {
        "source_id": source_id,
        "source_dir": f"{SOURCE_DIR}/{source_id}",
        "original_md": f"{SOURCE_DIR}/{source_id}/original.md",
        "title": title,
        "char_count": meta["char_count"],
        "warnings": warnings,
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def _filename_extension(url: str, content_type: str | None) -> str:
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype in IMAGE_EXTENSIONS:
        return IMAGE_EXTENSIONS[ctype]
    suffix = Path(urlsplit(url).path).suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".avif", ".bmp", ".tif", ".tiff"}:
        return suffix
    return ".img"


def _download_image(url: str, target_dir: Path) -> dict:
    filename_base = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    target: Path | None = None
    try:
        request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/*,*/*;q=0.8"})
        with urlopen(request, timeout=25) as response:
            data = response.read()
            content_type = response.headers.get("Content-Type", "")
        if not data:
            raise RefineryError("下载结果为空")
        extension = _filename_extension(url, content_type)
        target = target_dir / f"{filename_base}{extension}"
        target_dir.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return {"bytes": len(data), "content_type": content_type, "filename": target.name}
    except (HTTPError, URLError, OSError, ValueError, RefineryError) as exc:
        if target is not None and target.exists():
            target.unlink()
        return {"error": f"{type(exc).__name__}: {exc}"}


def cmd_materials(args: argparse.Namespace, root: Path) -> int:
    source_id = assert_safe_id(args.source, "source id")
    source_dir = root / SOURCE_DIR / source_id
    if not source_dir.is_dir():
        raise RefineryError(f"来源不存在：sources/{source_id}")
    original_path = source_dir / "original.md"
    if not original_path.is_file():
        raise RefineryError(f"缺少 original.md：{original_path}")
    meta = read_json(source_dir / "meta.json")
    base_url = (meta.get("final_url") or meta.get("url") or "") if isinstance(meta, dict) else ""
    text = original_path.read_text(encoding="utf-8")

    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for alt, raw_target in iter_markdown_images(text):
        alt, raw_target = alt.strip(), raw_target.strip()
        if raw_target in seen:
            continue
        seen.add(raw_target)
        found.append((alt, raw_target))

    images_dir = source_dir / "images"
    records: list[dict] = []
    for alt, raw_target in found:
        if raw_target.startswith("data:"):
            joined = raw_target
        else:
            joined = urljoin(base_url, raw_target)
        record = {"url": joined, "alt": alt, "local_path": None, "error": None}
        if not joined.lower().startswith(("http://", "https://")):
            record["error"] = "不是 http(s) 图片地址"
        else:
            result = _download_image(joined, images_dir)
            if "error" in result:
                record["error"] = result["error"]
            else:
                record.update(
                    {
                        "local_path": f"images/{result['filename']}",
                        "content_type": result["content_type"],
                        "bytes": result["bytes"],
                    }
                )
        records.append(record)

    payload = {
        "version": VERSION,
        "source_id": source_id,
        "generated_at": now_iso(),
        "images": records,
    }
    write_json(source_dir / "images.json", payload)
    downloaded = sum(1 for record in records if record.get("local_path"))
    failed = len(records) - downloaded
    print(
        json.dumps(
            {
                "source_id": source_id,
                "images": len(records),
                "downloaded": downloaded,
                "failed": failed,
                "index": f"{SOURCE_DIR}/{source_id}/images.json",
            },
            ensure_ascii=False,
        )
    )
    return 0


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------


def strip_code_for_scan(markdown: str) -> str:
    """Remove fenced code and inline code while keeping line count stable."""
    chars = _mask_fenced_code(markdown)
    _mask(re.compile(r"`[^`\n]*`"), chars)
    return "".join(chars)


def resolve_local_target(root: Path, target: str) -> tuple[Path | None, str]:
    target = unquote(target.strip())
    target = target.split("#", 1)[0].split("?", 1)[0]
    if not target:
        return None, "empty"
    if target.startswith("/"):
        target = target.lstrip("/")
    if target.startswith("../") or "/../" in target:
        return None, "escapes-root"
    path = (root / target).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None, "escapes-root"
    return path, ""


def is_private_path(root: Path, path: Path) -> bool:
    try:
        relative = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return True
    parts = Path(relative).parts
    if not parts:
        return True
    if parts[0] in PRIVATE_TOP_DIRS:
        return True
    if "__pycache__" in parts or relative.endswith((".pyc", ".pyo")):
        return True
    if (root / ".git").exists():
        try:
            result = subprocess.run(
                ["git", "-C", str(root), "check-ignore", "-q", "--", relative],
                capture_output=True,
                timeout=10,
            )
            if result.returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    return False


def _add_error(errors: list[dict], code: str, message: str) -> None:
    errors.append({"code": code, "message": message})


def _add_warning(warnings: list[dict], code: str, message: str) -> None:
    warnings.append({"code": code, "message": message})


def _probe_url(url: str) -> dict:
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    for method in ("HEAD", "GET"):
        request = Request(url, method=method, headers=headers)
        if method == "GET":
            request.add_header("Range", "bytes=0-1023")
        try:
            with urlopen(request, timeout=15) as response:
                return {"url": url, "status": getattr(response, "status", None)}
        except HTTPError as exc:
            if method == "HEAD":
                continue
            return {"url": url, "status": exc.code}
        except (URLError, OSError, ValueError, TimeoutError) as exc:
            if method == "HEAD":
                continue
            return {"url": url, "error": f"{type(exc).__name__}: {exc}"}
    return {"url": url, "error": "所有请求方式均失败"}


def _check_online_links(urls: list[str]) -> tuple[list[dict], list[dict], list[dict]]:
    errors: list[dict] = []
    warnings: list[dict] = []
    results: list[dict] = []
    if not urls:
        return errors, warnings, results
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(_probe_url, urls))
    for outcome in outcomes:
        results.append(outcome)
        url = outcome["url"]
        status = outcome.get("status")
        error = outcome.get("error")
        if error:
            warnings.append({"code": "online-link-warning", "message": f"无法验证链接 {url}：{error}"})
        elif status in {404, 410}:
            errors.append({"code": "online-link-not-found", "message": f"链接失效（HTTP {status}）：{url}"})
        elif status is None or status >= 400:
            warnings.append({"code": "online-link-warning", "message": f"链接返回 HTTP {status}：{url}"})
    return errors, warnings, results


def cmd_check(args: argparse.Namespace, root: Path) -> int:
    source_id = assert_safe_id(args.source, "source id")
    source_dir = root / SOURCE_DIR / source_id
    if not source_dir.is_dir():
        raise RefineryError(f"来源不存在：sources/{source_id}")
    meta_path = source_dir / "meta.json"
    original_path = source_dir / "original.md"
    if not meta_path.is_file() or not original_path.is_file():
        raise RefineryError(f"来源缺少 meta.json 或 original.md：sources/{source_id}")
    draft_path = (
        Path(args.draft).expanduser()
        if args.draft
        else root / DRAFT_DIR / f"{source_id}.md"
    )
    if not draft_path.is_absolute():
        draft_path = root / draft_path
    draft_path = draft_path.resolve()
    if not draft_path.is_file():
        raise RefineryError(f"成稿不存在：{draft_path}")

    meta = read_json(meta_path)
    if not isinstance(meta, dict):
        raise RefineryError("meta.json 格式错误")
    original_text = original_path.read_text(encoding="utf-8")
    draft_text = draft_path.read_text(encoding="utf-8")
    draft_sha = sha256_file(draft_path)
    errors: list[dict] = []
    warnings: list[dict] = []

    scan_text = strip_code_for_scan(draft_text)
    h1_lines = re.findall(r"^#\s+\S.*$", scan_text, re.M)
    if not h1_lines:
        _add_error(errors, "h1-missing", "缺少一级标题（# 标题）。")
    elif len(h1_lines) > 1:
        _add_error(errors, "h1-multiple", f"一级标题出现 {len(h1_lines)} 次，只允许一个。")
    title = extract_h1(scan_text) or ""

    source_urls = {
        normalize_url(str(meta.get("url") or "")),
        normalize_url(str(meta.get("final_url") or "")),
    }
    source_urls.discard("")
    if not source_urls:
        _add_error(errors, "source-meta-url-missing", "meta.json 缺少可用的原文 URL。")

    if "原文" in scan_text:
        _add_error(
            errors,
            "editorial-voice",
            "公开成稿里出现“原文”二字。来源只在“参考来源”里标注；正文用作者、文章、书中等自然称呼。",
        )
    if "原书" in scan_text:
        _add_warning(
            warnings,
            "editorial-voice",
            "公开成稿里出现“原书”。建议改为作者、书中、这本书等自然称呼。",
        )
    if "核订说明" in scan_text:
        _add_error(
            errors,
            "correction-notes-in-article",
            "公开成稿不设“核订说明”。请把纠正记录留在 factcheck.md 与验收报告中。",
        )

    if "本文根据下列来源整理改写" not in draft_text:
        _add_error(errors, "statement-missing", "缺少“本文根据下列来源整理改写”的整理声明。")

    ref_match = REF_HEADING_RE.search(scan_text)
    if not ref_match:
        _add_error(errors, "references-missing", "缺少 `## 参考来源` 章节。")
    else:
        ref_text = scan_text[ref_match.end():]
        ref_urls = {normalize_url(url) for url in extract_urls(ref_text)}
        if source_urls and not (ref_urls & source_urls):
            _add_error(errors, "reference-source-missing", "“参考来源”中没有来源文章链接。")
        else:
            ref_links = list(iter_markdown_links(ref_text))
            first_url = normalize_url(ref_links[0][1]) if ref_links else ""
            if source_urls and first_url not in source_urls:
                _add_error(
                    errors,
                    "reference-source-first",
                    "“参考来源”的第 1 条链接必须是来源文章；补充来源列在后面。",
                )

    for pattern, label in PLACEHOLDER_PATTERNS:
        if pattern.search(scan_text):
            _add_error(errors, "placeholder", f"残留模板占位符：{label}")
    ref_def = REFERENCE_DEF_RE.search(scan_text)
    if ref_def:
        _add_error(
            errors,
            "reference-style-link",
            f"成稿只能使用内联 Markdown 链接，不能有引用定义：{ref_def.group(0).strip()[:80]}",
        )
    ref_use = REFERENCE_USE_RE.search(scan_text)
    if ref_use:
        _add_error(
            errors,
            "reference-style-link",
            f"成稿只能使用内联 Markdown 链接，不能有引用式链接/图片：{ref_use.group(0)[:80]}",
        )
    html_tag = RAW_HTML_TAG_RE.search(scan_text)
    if html_tag:
        _add_error(
            errors,
            "raw-html",
            f"成稿不允许原始 HTML 标签，请改用 Markdown：{html_tag.group(0)[:80]}",
        )
    if "<!--" in draft_text:
        _add_warning(warnings, "html-comment", "成稿里还有 HTML 注释，请确认不是残留的模板提示。")

    # Images.  Scan only non-code text.
    for alt, target in iter_markdown_images(scan_text):
        target = target.strip()
        if not alt.strip():
            _add_error(errors, "image-alt-empty", f"图片缺少 alt 文本：{target}")
        if target.lower().startswith(("http://", "https://", "//")):
            _add_error(errors, "remote-image", f"成稿中的图片必须是本地文件：{target}")
            continue
        if target.lower().startswith("data:"):
            _add_error(errors, "inline-image", "不支持 data: 图片，请落到本地文件。")
            continue
        resolved, problem = resolve_local_target(root, target)
        if problem == "escapes-root":
            _add_error(errors, "image-path-escape", f"图片路径越出仓库：{target}")
            continue
        if resolved is None:
            continue
        if is_private_path(root, resolved):
            _add_error(errors, "private-path-reference", f"图片指向未发布的私有路径：{target}")
            continue
        if not resolved.is_file():
            _add_error(errors, "image-missing", f"图片文件不存在：{target}")
            continue
        rel_target = relative_posix(resolved, root)
        expected_prefix = f"assets/articles/{source_id}/"
        if not rel_target.startswith(expected_prefix):
            _add_error(
                errors,
                "image-outside-article-assets",
                f"图片必须在 {expected_prefix} 下：{target}",
            )

    # Local Markdown links.
    for _label, target in iter_markdown_links(scan_text):
        target = target.strip()
        if target.lower().startswith(("http://", "https://", "mailto:", "tel:", "data:")):
            continue
        if target.startswith("#"):
            continue
        resolved, problem = resolve_local_target(root, target)
        if problem == "escapes-root":
            _add_error(errors, "link-path-escape", f"站内链接越出仓库：{target}")
            continue
        if resolved is None:
            continue
        if is_private_path(root, resolved):
            _add_error(errors, "private-path-reference", f"链接指向未发布的私有路径：{target}")
        elif not resolved.exists():
            _add_error(errors, "local-link-missing", f"站内链接目标不存在：{target}")

    sim_errors, sim_warnings, similarity = check_similarity(root, original_text, draft_text)
    errors.extend(sim_errors)
    warnings.extend(sim_warnings)

    online_results: list[dict] = []
    if args.online:
        urls = sorted(set(extract_urls(scan_text)))
        online_errors, online_warnings, online_results = _check_online_links(urls)
        errors.extend(online_errors)
        warnings.extend(online_warnings)

    status = "pass" if not errors else "fail"
    payload = {
        "version": VERSION,
        "source_id": source_id,
        "draft": relative_posix(draft_path, root),
        "draft_sha256": draft_sha,
        "checked_at": now_iso(),
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "similarity": similarity,
        "online_links": online_results,
    }
    checks_path = source_dir / "checks.json"
    write_json(checks_path, payload)
    print(
        json.dumps(
            {
                "status": status,
                "errors": len(errors),
                "warnings": len(warnings),
                "checks": f"{SOURCE_DIR}/{source_id}/checks.json",
                "title": title,
            },
            ensure_ascii=False,
        )
    )
    return 0 if status == "pass" else 1


# ---------------------------------------------------------------------------
# stage
# ---------------------------------------------------------------------------


def _latest_review_files(source_dir: Path, role: str) -> list[tuple[int, Path]]:
    review_dir = source_dir / REVIEW_DIR
    if not review_dir.is_dir():
        return []
    found: list[tuple[int, Path]] = []
    pattern = re.compile(rf"^round-(\d+)-{re.escape(role)}\.json$")
    for path in review_dir.glob(f"round-*-{role}.json"):
        match = pattern.match(path.name)
        if match:
            found.append((int(match.group(1)), path))
    return sorted(found, key=lambda item: (item[0], item[1].name))


def _review_gate(source_dir: Path, draft_sha: str) -> tuple[list[str], list[dict]]:
    problems: list[str] = []
    accepted: list[dict] = []
    for role in ("fidelity", "style"):
        candidates = _latest_review_files(source_dir, role)
        if not candidates:
            problems.append(f"缺少 {role} 审校记录（sources/.../reviews/round-*-{role}.json）")
            continue
        round_no, path = candidates[-1]
        try:
            data = read_json(path)
        except RefineryError as exc:
            problems.append(f"{role} 审校记录无法读取：{path.name}：{exc}")
            continue
        if not isinstance(data, dict):
            problems.append(f"{role} 审校记录格式错误：{path.name}")
            continue
        if data.get("role") != role:
            problems.append(f"{path.name} 的 role 字段不正确")
            continue
        if data.get("round") != round_no:
            problems.append(f"{path.name} 的 round 字段与文件名不一致")
            continue
        if str(data.get("reviewed_draft_sha256", "")).lower() != draft_sha.lower():
            problems.append(f"{role} 最新审校记录（round {round_no}）不是针对当前成稿哈希")
            continue
        if str(data.get("verdict", "")).lower() != "pass":
            problems.append(f"{role} 最新审校 verdict 不是 pass（round {round_no}）")
            continue
        if "issues" not in data:
            problems.append(f"{role} 审校记录缺少 issues 字段")
            continue
        issues = data.get("issues")
        if not isinstance(issues, list):
            problems.append(f"{role} 审校记录的 issues 不是数组")
            continue
        malformed = [
            issue
            for issue in issues
            if not isinstance(issue, dict)
            or str(issue.get("severity", "")).lower() not in {"blocker", "major", "minor"}
        ]
        if malformed:
            problems.append(f"{role} 审校记录的 issues 缺少合法的 severity（{len(malformed)} 项）")
            continue
        bad = [
            issue
            for issue in issues
            if str(issue.get("severity", "")).lower() in {"blocker", "major"}
        ]
        if bad:
            problems.append(f"{role} 审校仍有 {len(bad)} 个 blocker/major 问题")
            continue
        accepted.append({"role": role, "round": round_no, "path": path.name})
    return problems, accepted


def cmd_stage(args: argparse.Namespace, root: Path) -> int:
    source_id = assert_safe_id(args.source, "source id")
    source_dir = root / SOURCE_DIR / source_id
    if not source_dir.is_dir():
        raise RefineryError(f"来源不存在：sources/{source_id}")
    for required in ("original.md", "meta.json", "screenshot.png", "analysis.md", "factcheck.md"):
        required_path = source_dir / required
        missing = not required_path.is_file()
        empty_text = (
            not missing
            and required != "screenshot.png"
            and not required_path.read_text(encoding="utf-8").strip()
        )
        if missing or empty_text:
            raise RefineryError(
                f"来源产物不完整：缺少或为空 sources/{source_id}/{required}；"
                "请先完成抓取核对、内容拆解和事实核订。"
            )
    draft_path = (
        Path(args.draft).expanduser()
        if args.draft
        else root / DRAFT_DIR / f"{source_id}.md"
    )
    if not draft_path.is_absolute():
        draft_path = root / draft_path
    draft_path = draft_path.resolve()
    if not draft_path.is_file():
        raise RefineryError(f"成稿不存在：{draft_path}")
    draft_text = draft_path.read_text(encoding="utf-8")
    draft_sha = sha256_file(draft_path)

    checks_path = source_dir / "checks.json"
    if not checks_path.is_file():
        raise RefineryError("未找到 checks.json，请先运行 check。")
    checks = read_json(checks_path)
    if not isinstance(checks, dict):
        raise RefineryError("checks.json 格式错误")
    if checks.get("source_id") != source_id:
        raise RefineryError("checks.json 的 source_id 与 --source 不一致")
    if checks.get("status") != "pass":
        raise RefineryError("最新自动检查未通过，不能 stage。")
    if str(checks.get("draft_sha256", "")).lower() != draft_sha.lower():
        raise RefineryError("成稿已变更，checks.json 的哈希已过期，请重新 check。")

    review_problems, reviews = _review_gate(source_dir, draft_sha)
    if review_problems:
        raise RefineryError("独立审校门禁未通过：" + "；".join(review_problems))

    title = extract_h1(draft_text)
    if not title:
        raise RefineryError("成稿缺少 H1，无法生成侧边栏标题。")

    article_path = root / ARTICLE_DIR / f"{source_id}.md"
    # Validate marker regions before modifying any article file.
    sidebar_path = root / "_sidebar.md"
    readme_path = root / "README.md"
    if not sidebar_path.is_file() or not readme_path.is_file():
        raise RefineryError("缺少 _sidebar.md 或 README.md。")
    sidebar_text = sidebar_path.read_text(encoding="utf-8")
    readme_text = readme_path.read_text(encoding="utf-8")
    replace_marker_region(sidebar_text, SIDEBAR_START, SIDEBAR_END, "validation")
    replace_marker_region(readme_text, README_START, README_END, "validation")
    replace_marker_region(readme_text, README_ALL_START, README_ALL_END, "validation")

    atomic_write_text(article_path, draft_text)
    entries = article_entries(root)
    if not any(entry["id"] == source_id for entry in entries):
        raise RefineryError("stage 后未在 articles/ 中找到新文章。")
    new_sidebar = replace_marker_region(
        sidebar_text, SIDEBAR_START, SIDEBAR_END, render_article_links(entries)
    )
    new_readme = replace_marker_region(
        readme_text, README_START, README_END, render_latest_link(entries)
    )
    new_readme = replace_marker_region(
        new_readme, README_ALL_START, README_ALL_END, render_article_links(entries)
    )
    atomic_write_text(sidebar_path, new_sidebar)
    atomic_write_text(readme_path, new_readme)

    print(
        json.dumps(
            {
                "status": "staged",
                "source_id": source_id,
                "article": relative_posix(article_path, root),
                "title": title,
                "reviews": reviews,
                "checks": f"{SOURCE_DIR}/{source_id}/checks.json",
                "note": "未提交、未推送。请先验收。",
            },
            ensure_ascii=False,
        )
    )
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="refinery",
        description="Article workbench: archive browser-captured pages, check drafts and stage accepted articles.",
    )
    parser.add_argument("--root", type=Path, default=None, help="仓库根目录（默认为当前 git 根）")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    archive = subparsers.add_parser("archive", help="从浏览器保存的 HTML 建立来源存档")
    archive.add_argument("--url", required=True)
    archive.add_argument("--final-url")
    archive.add_argument("--html", required=True, type=Path)
    archive.add_argument("--screenshot", type=Path)
    archive.add_argument("--title")
    archive.add_argument("--author")
    archive.add_argument("--published")
    archive.add_argument("--sitename")
    archive.add_argument("--id")
    archive.add_argument("--favor-recall", action="store_true")

    materials = subparsers.add_parser("materials", help="下载原文中引用的图片")
    materials.add_argument("--source", required=True)

    check = subparsers.add_parser("check", help="检查成稿并写 checks.json")
    check.add_argument("--source", required=True)
    check.add_argument("draft", nargs="?")
    check.add_argument("--online", action="store_true", help="联网检查外部链接")

    stage = subparsers.add_parser("stage", help="把通过门禁的成稿暂存到 articles/")
    stage.add_argument("--source", required=True)
    stage.add_argument("draft", nargs="?")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        root = resolve_root(args.root)
        if args.command == "archive":
            return cmd_archive(args, root)
        if args.command == "materials":
            return cmd_materials(args, root)
        if args.command == "check":
            return cmd_check(args, root)
        if args.command == "stage":
            return cmd_stage(args, root)
        parser.error(f"未知命令：{args.command}")
    except RefineryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
