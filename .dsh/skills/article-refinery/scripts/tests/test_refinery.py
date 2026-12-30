from __future__ import annotations

import functools
import hashlib
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import unicodedata
import unittest
from datetime import datetime
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "refinery.py"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "sample_article.html"
SOURCE_URL = "https://example.com/article"


def normalized_len(text: str) -> int:
    return sum(
        1
        for ch in text
        if unicodedata.category(ch)[0] in {"L", "N", "M"}
    )


class RefineryTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.write("_sidebar.md", self.sidebar_text())
        self.write("README.md", self.readme_text())

    # -- filesystem helpers -------------------------------------------------

    def write(self, relative: str, content: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    @staticmethod
    def sidebar_text() -> str:
        return (
            "- [首页](README.md)\n"
            "- [关于这本手记](about.md)\n\n"
            "**文章**\n\n"
            "<!-- articles:start -->\n"
            "（暂无文章。）\n"
            "<!-- articles:end -->\n"
        )

    @staticmethod
    def readme_text() -> str:
        return (
            "# 复利与沉思\n\n"
            "## 最新\n\n"
            "<!-- latest:start -->\n"
            "（暂无文章。）\n"
            "<!-- latest:end -->\n\n"
            "## 全部文章\n\n"
            "<!-- all-articles:start -->\n"
            "（暂无文章。）\n"
            "<!-- all-articles:end -->\n"
        )

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root), *args],
            capture_output=True,
            text=True,
            timeout=120,
        )

    # -- source/draft helpers ----------------------------------------------

    def prepare_source(
        self,
        source_id: str = "2026-12-16-sample",
        original: str | None = None,
        url: str = SOURCE_URL,
    ) -> dict:
        if original is None:
            original = (
                "这是一段独立的原文材料，用来测试检查器，不应当和成稿发生大段重合。"
                "原文还会讨论时间记录的问题，并给出一些具体的观察。"
            )
        meta = {
            "version": 1,
            "id": source_id,
            "url": url,
            "final_url": url,
            "title": "原标题",
            "author": "测试作者",
            "sitename": "测试站",
            "published": "2026-12-01",
            "captured_at": "2026-12-16T10:00:00+08:00",
            "html": "page.html",
            "screenshot": "screenshot.png",
            "original_md": "original.md",
            "char_count": len(original),
        }
        self.write(f"sources/{source_id}/original.md", original)
        self.write(f"sources/{source_id}/meta.json", json.dumps(meta, ensure_ascii=False))
        self.write(f"sources/{source_id}/page.html", "<html></html>")
        (self.root / f"sources/{source_id}/screenshot.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.write(f"sources/{source_id}/analysis.md", "# 来源分析\n\n测试拆解。\n")
        self.write(f"sources/{source_id}/factcheck.md", "# 事实核订\n\n测试核订。\n")
        return meta

    def draft_text(
        self,
        source_id: str = "2026-12-16-sample",
        body: str | None = None,
        url: str = SOURCE_URL,
        title: str = "测试文章标题",
    ) -> str:
        if body is None:
            body = (
                "## 一\n\n"
                "作者把长期安排看作需要不断校准的尝试。在他看来，记下每天做了什么，"
                "并不是为了给自己打分，而是为了让以后能回头检查判断是否有根据。"
                "人若只依赖回想，往往会挑对自己有利的片段。\n\n"
                "## 二\n\n"
                "作者还提醒，只保留完成的日期会误判自身的稳定程度。"
                "把没有完成的日子也留下，反而更容易看清哪些情形让人停下。"
            )
        return (
            f"# {title}\n\n"
            f"{body}\n\n"
            "## 参考来源\n\n"
            "本文根据下列来源整理改写。\n\n"
            f"- [原标题]({url}) · 测试作者 · 2026-12-01\n"
        )

    def write_draft(
        self,
        text: str,
        source_id: str = "2026-12-16-sample",
    ) -> Path:
        return self.write(f"_drafts/{source_id}.md", text)

    def read_checks(self, source_id: str = "2026-12-16-sample") -> dict:
        return json.loads(
            (self.root / f"sources/{source_id}/checks.json").read_text(encoding="utf-8")
        )

    def write_review(
        self,
        role: str,
        sha: str,
        *,
        source_id: str = "2026-12-16-sample",
        round_no: int = 1,
        verdict: str = "pass",
        issues: list[dict] | None = None,
    ) -> Path:
        payload = {
            "role": role,
            "round": round_no,
            "reviewed_draft_sha256": sha,
            "verdict": verdict,
            "issues": issues or [],
            "notes": "测试审校",
        }
        return self.write(
            f"sources/{source_id}/reviews/round-{round_no}-{role}.json",
            json.dumps(payload, ensure_ascii=False),
        )

    def passing_inputs(self, source_id: str = "2026-12-16-sample") -> tuple[Path, str]:
        self.prepare_source(source_id)
        draft = self.write_draft(self.draft_text(source_id), source_id)
        result = self.run_cli("check", "--source", source_id)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        sha = hashlib.sha256(draft.read_bytes()).hexdigest()
        self.write_review("fidelity", sha, source_id=source_id)
        self.write_review("style", sha, source_id=source_id)
        return draft, sha


class ArchiveTests(RefineryTestCase):
    def archive(self, *extra: str, source_id: str | None = "2026-12-16-sample"):
        shot = self.root / "shot.png"
        shot.write_bytes(b"\x89PNG\r\n\x1a\n")
        args = [
            "archive",
            "--url",
            SOURCE_URL,
            "--final-url",
            SOURCE_URL,
            "--html",
            str(FIXTURE),
            "--screenshot",
            str(shot),
        ]
        if source_id:
            args += ["--id", source_id]
        args += list(extra)
        return self.run_cli(*args)

    def test_archive_extracts_markdown_and_metadata(self) -> None:
        result = self.archive()
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        source_id = summary["source_id"]
        self.assertEqual(source_id, "2026-12-16-sample")

        source_dir = self.root / f"sources/{source_id}"
        original = (source_dir / "original.md").read_text(encoding="utf-8")
        meta = json.loads((source_dir / "meta.json").read_text(encoding="utf-8"))

        self.assertEqual(meta["title"], "一次关于时间的实验")
        self.assertEqual(meta["author"], "林舟")
        self.assertEqual(meta["sitename"], "测试刊物")
        self.assertTrue(meta["published"].startswith("2026-11-20"))
        self.assertEqual(meta["screenshot"], "screenshot.png")
        self.assertTrue((source_dir / "page.html").is_file())
        self.assertTrue((source_dir / "screenshot.png").is_file())

        self.assertIn("# 一次关于时间的实验", original)
        self.assertIn("## 第一节：从记录开始", original)
        self.assertIn("[一份旧笔记](https://example.com/notes)", original)
        self.assertIn("| 安排方式 | 每周投入 | 中断后的恢复时间 |", original)
        self.assertIn(
            "![三种安排方式的投入对比图](https://example.com/images/time-chart.png)",
            original,
        )
        self.assertIn("> 如果一件事总被安排在一天的最后", original)
        self.assertNotIn("首页", original)
        self.assertNotIn("版权所有", original)
        self.assertGreater(meta["char_count"], 500)

    def test_auto_id_deduplicates(self) -> None:
        first = self.archive("--title", "同一个标题", source_id=None)
        second = self.archive("--title", "同一个标题", source_id=None)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        today = datetime.now().astimezone().date().isoformat()
        first_id = json.loads(first.stdout)["source_id"]
        second_id = json.loads(second.stdout)["source_id"]
        self.assertEqual(first_id, f"{today}-同一个标题")
        self.assertEqual(second_id, f"{today}-同一个标题-2")
        self.assertTrue((self.root / f"sources/{first_id}").is_dir())
        self.assertTrue((self.root / f"sources/{second_id}").is_dir())

    def test_explicit_duplicate_id_fails(self) -> None:
        self.assertEqual(self.archive().returncode, 0)
        second = self.archive()
        self.assertNotEqual(second.returncode, 0)
        self.assertIn("来源 ID 已存在", second.stderr)

    def test_id_starting_with_dot_is_rejected(self) -> None:
        result = self.archive(source_id=".hidden")
        self.assertEqual(result.returncode, 2)
        self.assertIn("非法的 id", result.stderr)

    def test_auto_id_avoids_existing_article(self) -> None:
        today = datetime.now().astimezone().date().isoformat()
        self.write(f"articles/{today}-已占用.md", "# 已占用\n")
        result = self.archive("--title", "已占用", source_id=None)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["source_id"], f"{today}-已占用-2")

    def test_missing_html_fails_cleanly(self) -> None:
        result = self.run_cli(
            "archive",
            "--url",
            SOURCE_URL,
            "--html",
            str(self.root / "missing.html"),
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--html 文件不存在", result.stderr)


class MaterialsTests(RefineryTestCase):
    def test_downloads_images_and_records_failures(self) -> None:
        serve_dir = self.root / "serve"
        serve_dir.mkdir()
        image_bytes = b"\x89PNG\r\n\x1a\n" + b"image-bytes"
        (serve_dir / "pic.png").write_bytes(image_bytes)

        class QuietHandler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                pass

        handler = functools.partial(QuietHandler, directory=str(serve_dir))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"

        source_id = "2026-12-16-images"
        self.prepare_source(source_id)
        self.write(
            f"sources/{source_id}/original.md",
            f"正文\n\n![示例图]({base}/pic.png)\n\n![坏图]({base}/missing.png)\n",
        )

        result = self.run_cli("materials", "--source", source_id)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["images"], 2)
        self.assertEqual(summary["downloaded"], 1)
        self.assertEqual(summary["failed"], 1)

        index = json.loads(
            (self.root / f"sources/{source_id}/images.json").read_text(encoding="utf-8")
        )
        records = {item["url"]: item for item in index["images"]}
        good = records[f"{base}/pic.png"]
        self.assertEqual(good["alt"], "示例图")
        self.assertIsNone(good["error"])
        local_path = self.root / f"sources/{source_id}" / good["local_path"]
        self.assertEqual(local_path.read_bytes(), image_bytes)
        bad = records[f"{base}/missing.png"]
        self.assertIsNotNone(bad["error"])
        self.assertIsNone(bad["local_path"])


class CheckTests(RefineryTestCase):
    def test_valid_draft_passes(self) -> None:
        self.prepare_source()
        self.write_draft(self.draft_text())
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        checks = self.read_checks()
        self.assertEqual(checks["status"], "pass")
        self.assertEqual(checks["errors"], [])
        self.assertTrue(checks["draft_sha256"])

    def test_source_must_be_first_reference(self) -> None:
        self.prepare_source()
        draft = self.draft_text().replace(
            "- [原标题](https://example.com/article) · 测试作者 · 2026-12-01\n",
            "- [其他来源](https://example.com/other)\n"
            "- [原标题](https://example.com/article) · 测试作者 · 2026-12-01\n",
        )
        self.write_draft(draft)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("reference-source-first", codes)

    def test_missing_statement_fails(self) -> None:
        self.prepare_source()
        draft = self.draft_text().replace(
            "本文根据下列来源整理改写。\n\n",
            "",
        )
        self.write_draft(draft)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("statement-missing", codes)

    def test_editorial_voice_fails(self) -> None:
        self.prepare_source()
        draft = self.draft_text(body="## 一\n\n原文还提醒过这一点。\n")
        self.write_draft(draft)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("editorial-voice", codes)

    def test_correction_section_in_article_fails(self) -> None:
        self.prepare_source()
        draft = self.draft_text() + "\n## 核订说明\n\n- 测试核订。\n"
        self.write_draft(draft)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("correction-notes-in-article", codes)

    def test_missing_references_fails(self) -> None:
        self.prepare_source()
        draft = self.draft_text()
        draft = draft.split("## 参考来源", 1)[0]
        self.write_draft(draft)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("references-missing", codes)

    def test_placeholder_fails(self) -> None:
        self.prepare_source()
        self.write_draft(self.draft_text().replace("## 二", "## {{标题}}"))
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("placeholder", codes)

    def test_remote_image_fails(self) -> None:
        self.prepare_source()
        body = self.draft_text().replace(
            "## 二",
            "![远程图](https://example.com/pic.png)\n\n## 二",
        )
        self.write_draft(body)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("remote-image", codes)

    def test_local_image_must_exist(self) -> None:
        self.prepare_source()
        body = self.draft_text().replace(
            "## 二",
            "![示意图](assets/articles/2026-12-16-sample/missing.png)\n\n## 二",
        )
        self.write_draft(body)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("image-missing", codes)

    def test_empty_alt_fails(self) -> None:
        self.prepare_source()
        image = self.root / "assets/articles/2026-12-16-sample/pic.png"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"png")
        body = self.draft_text().replace(
            "## 二",
            "![](assets/articles/2026-12-16-sample/pic.png)\n\n## 二",
        )
        self.write_draft(body)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("image-alt-empty", codes)

    def test_placeholder_inside_code_block_is_ignored(self) -> None:
        self.prepare_source()
        body = "## 一\n\n正文段落。\n\n```text\nTODO {{模板占位符}}\n```\n"
        self.write_draft(self.draft_text(body=body))
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_private_source_references_fail(self) -> None:
        self.prepare_source()
        insert = (
            "![截图](sources/2026-12-16-sample/screenshot.png)\n\n"
            "参见[拆解](sources/2026-12-16-sample/analysis.md)\n\n"
        )
        self.write_draft(self.draft_text().replace("## 二", insert + "## 二"))
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        private_errors = [
            item for item in self.read_checks()["errors"]
            if item["code"] == "private-path-reference"
        ]
        self.assertGreaterEqual(len(private_errors), 2)

    def test_image_outside_article_assets_fails(self) -> None:
        self.prepare_source()
        image = self.root / "assets/other/pic.png"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"png")
        body = self.draft_text().replace("## 二", "![图](assets/other/pic.png)\n\n## 二")
        self.write_draft(body)
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("image-outside-article-assets", codes)

    def test_url_with_balanced_parentheses_matches(self) -> None:
        url = "https://example.com/foo_(bar)"
        self.prepare_source(url=url)
        self.write_draft(self.draft_text(url=url))
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(self.read_checks()["errors"], [])

    def test_reference_style_links_fail(self) -> None:
        self.prepare_source()
        body = (
            "## 一\n\n"
            "![图][img]\n\n"
            "参见[拆解][a]\n\n"
            "[img]: https://example.com/x.png\n"
            "[a]: sources/2026-12-16-sample/analysis.md\n"
        )
        self.write_draft(self.draft_text(body=body))
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("reference-style-link", codes)

    def test_raw_html_tags_fail(self) -> None:
        self.prepare_source()
        body = (
            "## 一\n\n"
            '<a href="sources/2026-12-16-sample/analysis.md">内部</a>\n\n'
            '<img src="https://example.com/x.png" alt="图">\n'
        )
        self.write_draft(self.draft_text(body=body))
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in self.read_checks()["errors"]}
        self.assertIn("raw-html", codes)

    def test_markdown_autolinks_are_allowed(self) -> None:
        self.prepare_source()
        body = "## 一\n\n参见 <https://example.com/foo_(bar)>。\n"
        self.write_draft(self.draft_text(body=body))
        result = self.run_cli("check", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_similarity_thresholds(self) -> None:
        source_id = "2026-12-16-sim"
        self.prepare_source(source_id, original="")
        self.write_draft(self.draft_text(source_id), source_id)
        # Placeholder source is not used for this test; each case writes its own.
        base_phrase = "长期记录能够帮助一个人看清自己的时间分配与真实进展并且发现反复出现的偏差与不必要的消耗"
        phrase_warn = (base_phrase * 2)[:40]
        self.assertGreaterEqual(normalized_len(phrase_warn), 30)
        self.assertLess(normalized_len(phrase_warn), 60)
        self.prepare_source(source_id, original=phrase_warn)
        body = (
            "## 一\n\n"
            f"这是一段新的表述，其中保留了来源文章的一句话：{phrase_warn}。"
            "其他部分全部重新组织，用来触发低级别的逐字重合警告。"
        )
        self.write_draft(self.draft_text(source_id, body=body), source_id)
        result = self.run_cli("check", "--source", source_id)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        checks = self.read_checks(source_id)
        self.assertEqual(checks["status"], "pass")
        self.assertTrue(
            any(item["code"] == "verbatim-overlap-warning" for item in checks["warnings"])
        )

        phrase_fail = (base_phrase * 2)[:80]
        self.prepare_source(source_id, original=phrase_fail)
        body = (
            "## 一\n\n"
            f"这是一段新的表述，其中保留了来源文章的一句话：{phrase_fail}。"
            "其他部分全部重新组织，用来验证长段重合会失败。"
        )
        self.write_draft(self.draft_text(source_id, body=body), source_id)
        result = self.run_cli("check", "--source", source_id)
        self.assertEqual(result.returncode, 1)
        checks = self.read_checks(source_id)
        self.assertTrue(any(item["code"] == "verbatim-overlap" for item in checks["errors"]))

    def test_quotes_are_not_flagged(self) -> None:
        source_id = "2026-12-16-quote"
        phrase = (
            "长期记录能够帮助一个人看清自己的时间分配与真实进展并且发现反复出现的偏差与不必要的消耗"
        )
        self.prepare_source(source_id, original=phrase)
        body = (
            "## 一\n\n"
            f"作者写道：“{phrase}”\n\n"
            f"> {phrase}\n\n"
            "以上都明确标为引用，因此不应触发逐字重合错误。"
        )
        self.write_draft(self.draft_text(source_id, body=body), source_id)
        result = self.run_cli("check", "--source", source_id)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_online_links_404_fails_and_403_warns(self) -> None:
        routes = {
            "/ok": (200, b"ok"),
            "/gone": (404, b"missing"),
            "/blocked": (403, b"blocked"),
        }
        head_broken = "/head-missing"

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self) -> None:  # noqa: N802
                self._respond(head=True)

            def do_GET(self) -> None:  # noqa: N802
                self._respond(head=False)

            def _respond(self, *, head: bool) -> None:
                if self.path == head_broken:
                    status, body = (404, b"head missing") if head else (200, b"ok")
                else:
                    status, body = routes.get(self.path, (404, b"missing"))
                self.send_response(status)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if not head:
                    self.wfile.write(body)

            def log_message(self, *_args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        base = f"http://127.0.0.1:{server.server_address[1]}"

        source_id = "2026-12-16-online"
        self.prepare_source(source_id, url=f"{base}/ok")
        body = (
            "## 一\n\n"
            f"一个可用链接：[好]({base}/ok)；"
            f"一个只支持 GET 的链接：[GET]({base}{head_broken})；"
            f"一个失效链接：[坏]({base}/gone)；"
            f"一个被拒绝的链接：[拒绝]({base}/blocked)。"
        )
        self.write_draft(
            self.draft_text(source_id, body=body, url=f"{base}/ok"),
            source_id,
        )
        result = self.run_cli("check", "--source", source_id, "--online")
        self.assertEqual(result.returncode, 1)
        checks = self.read_checks(source_id)
        self.assertTrue(any(item["code"] == "online-link-not-found" for item in checks["errors"]))
        self.assertTrue(any(item["code"] == "online-link-warning" for item in checks["warnings"]))
        statuses = {item["url"]: item.get("status") for item in checks["online_links"]}
        self.assertEqual(statuses[f"{base}/ok"], 200)
        self.assertEqual(statuses[f"{base}{head_broken}"], 200)
        self.assertEqual(statuses[f"{base}/gone"], 404)
        self.assertEqual(statuses[f"{base}/blocked"], 403)
        self.assertFalse(
            any(
                head_broken in item["message"]
                for item in checks["errors"] + checks["warnings"]
            )
        )


class StageTests(RefineryTestCase):
    def test_stage_updates_article_sidebar_and_readme(self) -> None:
        draft, _sha = self.passing_inputs()
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["status"], "staged")
        article = self.root / "articles/2026-12-16-sample.md"
        self.assertTrue(article.is_file())
        self.assertEqual(article.read_text(encoding="utf-8"), draft.read_text(encoding="utf-8"))

        sidebar = (self.root / "_sidebar.md").read_text(encoding="utf-8")
        self.assertIn("- [测试文章标题](articles/2026-12-16-sample.md)", sidebar)
        self.assertNotIn("（暂无文章。）", sidebar)
        readme = (self.root / "README.md").read_text(encoding="utf-8")
        self.assertIn("- [测试文章标题](articles/2026-12-16-sample.md)", readme)
        self.assertNotIn("（暂无文章。）", readme)

        before = (
            (self.root / "_sidebar.md").read_text(encoding="utf-8"),
            (self.root / "README.md").read_text(encoding="utf-8"),
        )
        again = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(again.returncode, 0, again.stderr + again.stdout)
        after = (
            (self.root / "_sidebar.md").read_text(encoding="utf-8"),
            (self.root / "README.md").read_text(encoding="utf-8"),
        )
        self.assertEqual(before, after)

    def test_stage_requires_both_reviews(self) -> None:
        self.prepare_source()
        self.write_draft(self.draft_text())
        self.assertEqual(self.run_cli("check", "--source", "2026-12-16-sample").returncode, 0)
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("缺少 fidelity 审校记录", result.stderr)
        self.assertFalse((self.root / "articles/2026-12-16-sample.md").exists())

    def test_stage_rejects_stale_check(self) -> None:
        draft, _sha = self.passing_inputs()
        draft.write_text(draft.read_text(encoding="utf-8") + "\n改动一句。\n", encoding="utf-8")
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("哈希已过期", result.stderr)
        self.assertFalse((self.root / "articles/2026-12-16-sample.md").exists())

    def test_stage_rejects_failed_check(self) -> None:
        self.prepare_source()
        self.write_draft(self.draft_text().replace("## 二", "## {{标题}}"))
        self.assertEqual(self.run_cli("check", "--source", "2026-12-16-sample").returncode, 1)
        sha = hashlib.sha256(
            (self.root / "_drafts/2026-12-16-sample.md").read_bytes()
        ).hexdigest()
        self.write_review("fidelity", sha)
        self.write_review("style", sha)
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("最新自动检查未通过", result.stderr)
        self.assertFalse((self.root / "articles/2026-12-16-sample.md").exists())

    def test_stage_rejects_review_for_other_sha(self) -> None:
        self.prepare_source()
        self.write_draft(self.draft_text())
        self.assertEqual(self.run_cli("check", "--source", "2026-12-16-sample").returncode, 0)
        self.write_review("fidelity", "0" * 64)
        self.write_review("style", "0" * 64)
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("不是针对当前成稿哈希", result.stderr)

    def test_stage_rejects_major_issue(self) -> None:
        self.prepare_source()
        self.write_draft(self.draft_text())
        self.assertEqual(self.run_cli("check", "--source", "2026-12-16-sample").returncode, 0)
        sha = hashlib.sha256(
            (self.root / "_drafts/2026-12-16-sample.md").read_bytes()
        ).hexdigest()
        self.write_review("fidelity", sha)
        self.write_review(
            "style",
            sha,
            issues=[{"severity": "major", "location": "第 1 段", "problem": "问题", "suggestion": "修改"}],
        )
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("blocker/major", result.stderr)

    def test_stage_rejects_review_without_issues_field(self) -> None:
        self.passing_inputs()
        review = self.root / "sources/2026-12-16-sample/reviews/round-1-fidelity.json"
        data = json.loads(review.read_text(encoding="utf-8"))
        data.pop("issues")
        review.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("issues", result.stderr)
        self.assertFalse((self.root / "articles/2026-12-16-sample.md").exists())

    def test_stage_rejects_review_round_mismatch(self) -> None:
        self.passing_inputs()
        review = self.root / "sources/2026-12-16-sample/reviews/round-1-style.json"
        data = json.loads(review.read_text(encoding="utf-8"))
        data["round"] = 9
        review.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("round 字段", result.stderr)
        self.assertFalse((self.root / "articles/2026-12-16-sample.md").exists())

    def test_stage_sorts_articles(self) -> None:
        self.write(
            "articles/2026-12-20-newer.md",
            "# 较新的文章\n\n正文。\n\n## 参考来源\n\n本文根据下列来源整理改写。\n\n"
            "- [原标题](https://example.com/new) · 测试作者\n",
        )
        self.passing_inputs()
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        sidebar = (self.root / "_sidebar.md").read_text(encoding="utf-8")
        self.assertLess(sidebar.index("articles/2026-12-20-newer.md"), sidebar.index("articles/2026-12-16-sample.md"))
        readme = (self.root / "README.md").read_text(encoding="utf-8")
        self.assertIn("[较新的文章](articles/2026-12-20-newer.md)", readme)

    def test_stage_lists_all_articles_in_readme(self) -> None:
        self.write("articles/2026-12-20-newer.md", "# 较新的文章\n\n正文。\n")
        self.passing_inputs()
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        readme = (self.root / "README.md").read_text(encoding="utf-8")
        latest = readme.split("<!-- latest:start -->", 1)[1].split("<!-- latest:end -->", 1)[0]
        all_articles = readme.split("<!-- all-articles:start -->", 1)[1].split(
            "<!-- all-articles:end -->", 1
        )[0]
        self.assertIn("[较新的文章](articles/2026-12-20-newer.md)", latest)
        self.assertNotIn("articles/2026-12-16-sample.md", latest)
        self.assertIn("[较新的文章](articles/2026-12-20-newer.md)", all_articles)
        self.assertIn("[测试文章标题](articles/2026-12-16-sample.md)", all_articles)

    def test_stage_requires_workflow_artifacts(self) -> None:
        self.passing_inputs()
        (self.root / "sources/2026-12-16-sample/analysis.md").unlink()
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("analysis.md", result.stderr)
        self.assertFalse((self.root / "articles/2026-12-16-sample.md").exists())

    def test_stage_requires_markers(self) -> None:
        self.passing_inputs()
        self.write("_sidebar.md", "- [首页](README.md)\n")
        result = self.run_cli("stage", "--source", "2026-12-16-sample")
        self.assertEqual(result.returncode, 2)
        self.assertIn("标记", result.stderr)
        self.assertFalse((self.root / "articles/2026-12-16-sample.md").exists())


if __name__ == "__main__":
    unittest.main()
