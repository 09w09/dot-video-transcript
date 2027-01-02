"""Isolated CLI tests for archive lookup, imports and batch runs."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "video-transcript/scripts/read_video.py"
LINK = "https://www.bilibili.com/video/BV1aBC23De45?p=2"
YOUTUBE = "https://www.youtube.com/watch?v=01234567890"

sys.path.insert(0, str(CLI.parent))
import read_video
from pipeline import Pipeline
from project import component


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "资料 & 库"
        self.sub = self.root / "旅行 & 记录.srt"
        self.sub.write_text("1\n00:00:01,000 --> 00:00:03,000\n原句仅留在文件里。\n", encoding="utf-8")
        self.env = {
            **os.environ, "PYTHONUTF8": "1", "HOME": tmp.name, "USERPROFILE": tmp.name,
            "VIDEO_TRANSCRIPT_LIBRARY": str(self.root / "unused"),
            "VIDEO_TRANSCRIPT_PROJECT": str(self.root / "from-env"),
        }

    def tearDown(self):
        self.assertFalse((self.root / "unused").exists())
        self.assertFalse((self.root / "Movies" / "VideoTranscript").exists())
        for pattern in ("*.txt", "*.srt", ".record.json", "transcript.md"):
            self.assertEqual(list(self.project.rglob(pattern)), [])

    def call(self, *args, ok=True, cli=CLI, use_env=False):
        options = [] if use_env else ["--project", str(self.project)]
        result = subprocess.run(
            [sys.executable, str(cli), *options, *map(str, args)], cwd=self.root,
            capture_output=True, encoding="utf-8", env=self.env, timeout=20,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result


class Portable(Fixture):
    def test_import_and_reuse_markdown(self):
        p = self.call("--file", self.sub, "--link", LINK + "&t=99", "--agent")
        path = Path(p.stdout.strip())
        self.assertTrue(path.is_absolute())
        self.assertEqual(p.stderr, "")
        self.assertEqual(path.suffix, ".md")
        self.assertEqual(path.relative_to(self.project).parts[0], "Bilibili")
        text = path.read_text(encoding="utf-8")
        self.assertIn(f'url: "{LINK}"', text)
        self.assertIn("## 逐字稿\n\n[00:01] 原句仅留在文件里。", text)
        self.sub.unlink()
        hit = self.call("--agent", "--link", LINK, "--offline", "--model", "missing")
        self.assertEqual(hit.stdout.strip(), str(path))
        result = json.loads(self.call("--link", LINK, "--offline").stdout)
        self.assertTrue(result["reused"])
        self.assertEqual(result["md"], str(path))
        self.assertEqual(result["source"], LINK)
        self.assertTrue({"txt", "srt", "cached", "schemaVersion"}.isdisjoint(result))
        self.call("--link", LINK.replace("p=2", "p=3"), "--offline", ok=False)
        self.call("--file", self.sub, "--link", LINK, ok=False)

    def test_formats_and_invalid(self):
        for name, content, phrase in [
            ("v.vtt", "WEBVTT\n\n00:01.000 --> 00:02.500\n<c>小船靠岸。</c>", "[00:01] 小船靠岸"),
            ("j.json", '{"transcription":[{"offsets":{"from":500,"to":2450},"text":"太阳落山。"}]}', "太阳落山"),
            ("n.txt", "回家了。", "[第 1 段] 回家了"),
        ]:
            path = self.root / name
            path.write_text(content, encoding="utf-8")
            data = json.loads(self.call("--file", path).stdout)
            self.assertIn(phrase, Path(data["md"]).read_text(encoding="utf-8"))
        for name, content in [
            ("bad.srt", "00:00:03,000 --> 00:00:02,000\n倒序。"),
            ("bad.vtt", "[00:01] 缺少结束时间"),
            ("bad.json", "no json"),
        ]:
            path = self.root / name
            path.write_text(content, encoding="utf-8")
            self.call("--file", path, ok=False)

    def test_offline_and_host_validation(self):
        p = self.call("--link", LINK, "--offline", ok=False)
        self.assertIn("未联网", p.stderr)
        self.assertFalse(self.project.exists())
        self.call("--link", "https://www.bilibili.com.evil.example/video/BV1aBC23De45", "--offline", ok=False)

    def test_only_supported_cli(self):
        result = self.call("--help").stdout
        for option in ("--dot", "--authorized-online", "--output"):
            self.assertNotIn(option, result)
        for option in ("--agent", "--project", "--batch"):
            self.assertIn(option, result)

    def test_quality_warning(self):
        path = self.root / "重复.txt"
        path.write_text("Repeated sentence.\n" * 4, encoding="utf-8")
        for _ in range(2):
            p = self.call("--file", path, "--agent")
            self.assertIn("连续重复", p.stderr)
            self.assertEqual(Path(p.stdout.strip()).read_text(encoding="utf-8").count("Repeated sentence."), 4)

    def test_install(self):
        target = self.root / "skills"
        default = self.root / "installed-default"
        p = subprocess.run(
            [sys.executable, str(ROOT / "install.py"), "--offline", "--skills-dir", str(target),
             "--project", str(default)],
            capture_output=True, encoding="utf-8", env=self.env, cwd=self.root, timeout=30,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        installed = target / "video-transcript"
        self.assertTrue((installed / "SKILL.md").is_file())
        self.assertFalse((self.root / "from-env").exists())
        self.assertFalse(default.exists())
        cli = installed / "scripts/read_video.py"
        result = json.loads(self.call("--file", self.sub, cli=cli).stdout)
        self.assertTrue(Path(result["md"]).is_relative_to(self.project))
        env = json.loads(self.call("--file", self.sub, cli=cli, use_env=True).stdout)
        self.assertTrue(Path(env["md"]).is_relative_to(self.root / "from-env"))
        del self.env["VIDEO_TRANSCRIPT_PROJECT"]
        installed_result = json.loads(self.call("--file", self.sub, cli=cli, use_env=True).stdout)
        self.assertTrue(Path(installed_result["md"]).is_relative_to(default))


class Archive(Fixture):
    def test_legacy_library_is_never_imported(self):
        old = self.root / "old"
        self.env["VIDEO_TRANSCRIPT_LIBRARY"] = str(old)
        folder = old / "legacy"
        folder.mkdir(parents=True)
        payload = {"schemaVersion": 1, "key": LINK, "source": LINK, "saved": 42}
        (folder / ".record.json").write_text(json.dumps(payload), encoding="utf-8")
        (folder / "transcript.txt").write_text("[00:00] legacy", encoding="utf-8")
        before = {p: p.read_bytes() for p in old.rglob("*") if p.is_file()}
        self.call("--link", LINK, "--offline", ok=False)
        fresh = json.loads(self.call("--file", self.sub, "--link", LINK).stdout)
        self.assertFalse(fresh["reused"])
        self.assertIn("原句仅留在文件里", Path(fresh["md"]).read_text(encoding="utf-8"))
        self.assertEqual({p: p.read_bytes() for p in old.rglob("*") if p.is_file()}, before)

    def test_project_precedence_and_isolation(self):
        direct = json.loads(self.call("--file", self.sub).stdout)
        self.assertTrue(Path(direct["md"]).is_relative_to(self.project))
        self.assertFalse((self.root / "from-env").exists())
        env = json.loads(self.call("--file", self.sub, use_env=True).stdout)
        self.assertTrue(Path(env["md"]).is_relative_to(self.root / "from-env"))
        self.assertFalse(env["reused"])

    def test_local_identity_follows_content(self):
        first = json.loads(self.call("--file", self.sub).stdout)
        self.assertEqual(first["source"], "sha256:" + hashlib.sha256(self.sub.read_bytes()).hexdigest())
        path = Path(first["md"])
        self.assertEqual(path.relative_to(self.project).parts[0], "Local")
        other = self.root / "renamed.srt"
        other.write_bytes(self.sub.read_bytes())
        duplicate = json.loads(self.call("--file", other).stdout)
        self.assertTrue(duplicate["reused"])
        self.assertEqual(duplicate["md"], first["md"])
        self.sub.write_text("1\n00:00:01,000 --> 00:00:03,000\n修订后的原句。\n", encoding="utf-8")
        changed = json.loads(self.call("--file", self.sub).stdout)
        self.assertFalse(changed["reused"])
        self.assertNotEqual(changed["md"], first["md"])
        self.assertIn("原句仅留在文件里", path.read_text(encoding="utf-8"))

    def test_windows_safe_title(self):
        self.assertNotEqual(component("CON"), "CON")
        self.assertNotRegex(component("a:b?c*<d>"), r'[<>:"/\\|?*]')

    def test_concurrent_imports(self):
        cmd = [sys.executable, str(CLI), "--file", str(self.sub), "--project", str(self.project), "--agent"]
        children = [
            subprocess.Popen(cmd, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             encoding="utf-8", env=self.env)
            for _ in range(4)
        ]
        results = [p.communicate(timeout=20) for p in children]
        for p, (_, err) in zip(children, results):
            self.assertEqual(p.returncode, 0, err)
        paths = {Path(out.strip()) for out, _ in results}
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths, set(self.project.rglob("*.md")))

    def test_douyin_short_alias(self):
        short = "https://v.douyin.com/-x2wxuv2uPY/"
        canonical = "https://www.douyin.com/video/7722064203745479972"
        self.sub.rename(self.root / "7722064203745479972.srt")
        argv = [str(CLI), "--link", short, "--project", str(self.project), "--folder", str(self.root)]
        with patch.dict(os.environ, self.env), patch.object(sys, "argv", argv), \
             patch.object(read_video, "resolve_short", return_value=canonical), \
             patch.object(Pipeline, "run", side_effect=AssertionError("Unexpected external tool")), \
             redirect_stdout(StringIO()) as stdout:
            read_video.main()
        original = json.loads(stdout.getvalue())
        self.assertEqual(original["source"], canonical)
        for link in (short, canonical, "https://www.iesdouyin.com/share/video/7722064203745479972"):
            hit = json.loads(self.call("--offline", "--link", link).stdout)
            self.assertTrue(hit["reused"])
            self.assertEqual(hit["md"], original["md"])

    def test_batch_and_single_share_archive(self):
        first = json.loads(self.call("--file", self.sub, "--link", LINK).stdout)
        self.sub.rename(self.root / "01234567890.srt")
        batch = self.root / "links.txt"
        batch.write_text(f"{LINK}&t=32\nhttps://youtu.be/01234567890\n{LINK}\n{YOUTUBE}\n", encoding="utf-8")
        items = json.loads(self.call("--batch", batch, "--offline", "--folder", self.root).stdout)
        self.assertEqual([item["source"] for item in items], [LINK, YOUTUBE])
        self.assertEqual([item["reused"] for item in items], [True, False])
        self.assertEqual(items[0]["md"], first["md"])
        self.assertEqual(self.call("--link", YOUTUBE, "--offline", "--agent").stdout.strip(), items[1]["md"])
        paths = self.call("--link", YOUTUBE, "--link", LINK, "--link", LINK, "--offline", "--agent")
        self.assertEqual(paths.stdout.splitlines(), [items[1]["md"], first["md"]])
        self.assertEqual(len(list(self.project.rglob("*.md"))), 2)

    def test_batch_continues_after_offline_miss(self):
        self.sub.rename(self.root / "01234567890.srt")
        p = self.call("--offline", "--link", LINK, "--link", YOUTUBE, "--folder", self.root, ok=False)
        successes = [item for item in json.loads(p.stdout) if "md" in item]
        self.assertEqual([item["source"] for item in successes], [YOUTUBE])
        self.assertTrue(Path(successes[0]["md"]).is_file())
