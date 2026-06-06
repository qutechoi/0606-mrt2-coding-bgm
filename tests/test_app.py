"""Unit tests for app.py helper functions (stdlib unittest, no external deps)."""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import app


class TestSafePrompt(unittest.TestCase):
    def test_sample_prompts_accepted(self):
        for prompt in app.SAMPLE_PROMPTS:
            with self.subTest(prompt=prompt):
                self.assertIsNotNone(app.SAFE_PROMPT.match(prompt))

    def test_allowed_punctuation_accepted(self):
        self.assertIsNotNone(
            app.SAFE_PROMPT.match("lofi (chill) - 90's beat, #2 @home 50% [v1] & more!")
        )

    def test_empty_rejected(self):
        self.assertIsNone(app.SAFE_PROMPT.match(""))

    def test_over_240_chars_rejected(self):
        self.assertIsNone(app.SAFE_PROMPT.match("a" * 241))

    def test_exactly_240_chars_accepted(self):
        self.assertIsNotNone(app.SAFE_PROMPT.match("a" * 240))

    def test_disallowed_characters_rejected(self):
        for bad in ("`cmd`", "$(cmd)", "a | b", "a > b", "a < b", "a * b", "{a}", "a\\b", "a~b"):
            with self.subTest(bad=bad):
                self.assertIsNone(app.SAFE_PROMPT.match(bad))

    def test_newlines_rejected(self):
        # \s 대신 스페이스/탭만 허용 + \Z 사용으로 개행이 더는 통과하지 못한다
        for bad in ("a\nb", "abc\n", "line1\r\nline2", "a\rb"):
            with self.subTest(bad=bad):
                self.assertIsNone(app.SAFE_PROMPT.match(bad))


class TestValidatePrompt(unittest.TestCase):
    def test_valid_prompt_stripped(self):
        prompt, err = app.validate_prompt("  lofi coding beat  ")
        self.assertEqual(prompt, "lofi coding beat")
        self.assertEqual(err, "")

    def test_non_string_rejected(self):
        for raw in (None, 123, 1.5, True, ["a", "b"], {"x": 1}):
            with self.subTest(raw=raw):
                prompt, err = app.validate_prompt(raw)
                self.assertIsNone(prompt)
                self.assertTrue(err)

    def test_leading_dash_rejected(self):
        # argument injection 방지: CLI 옵션처럼 보이는 입력 차단
        for raw in ("--duration", "-rf", "- leading dash"):
            with self.subTest(raw=raw):
                prompt, _ = app.validate_prompt(raw)
                self.assertIsNone(prompt)

    def test_inner_dash_accepted(self):
        prompt, err = app.validate_prompt("lo-fi beat")
        self.assertEqual(prompt, "lo-fi beat")
        self.assertEqual(err, "")

    def test_unsafe_characters_rejected(self):
        prompt, _ = app.validate_prompt("beat `rm`")
        self.assertIsNone(prompt)


class TestValidateDuration(unittest.TestCase):
    def test_none_uses_server_default(self):
        duration, err = app.validate_duration(None)
        self.assertEqual(duration, app.DURATION_SECONDS)
        self.assertEqual(err, "")

    def test_int_and_float_accepted(self):
        self.assertEqual(app.validate_duration(30)[0], 30.0)
        self.assertEqual(app.validate_duration(12.5)[0], 12.5)

    def test_non_number_rejected(self):
        # bool은 int의 서브클래스지만 duration으로는 거부되어야 한다
        for raw in ("30", True, False, [30], {"seconds": 30}):
            with self.subTest(raw=raw):
                duration, err = app.validate_duration(raw)
                self.assertIsNone(duration)
                self.assertTrue(err)

    def test_out_of_range_rejected(self):
        self.assertIsNone(app.validate_duration(app.MIN_DURATION_SECONDS - 0.1)[0])
        self.assertIsNone(app.validate_duration(app.MAX_DURATION_SECONDS + 0.1)[0])

    def test_boundary_values_accepted(self):
        self.assertEqual(app.validate_duration(app.MIN_DURATION_SECONDS)[0], app.MIN_DURATION_SECONDS)
        self.assertEqual(app.validate_duration(app.MAX_DURATION_SECONDS)[0], app.MAX_DURATION_SECONDS)


class TestMagentaHome(unittest.TestCase):
    def test_env_override(self):
        home = app.magenta_home({"MAGENTA_HOME": "/tmp/custom"})
        self.assertEqual(home, pathlib.Path("/tmp/custom/magenta-rt-v2"))

    def test_default_location(self):
        home = app.magenta_home({})
        self.assertEqual(home, pathlib.Path.home() / "Documents" / "Magenta" / "magenta-rt-v2")


class TestFindCli(unittest.TestCase):
    def test_env_override_wins(self):
        with mock.patch.dict(os.environ, {"MRT2_MRT_BIN": "/opt/bin/mrt"}):
            self.assertEqual(app.find_cli(), "/opt/bin/mrt")

    def test_falls_back_to_which(self):
        env = {k: v for k, v in os.environ.items() if k != "MRT2_MRT_BIN"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("app.shutil.which", return_value="/usr/local/bin/mrt"):
                self.assertEqual(app.find_cli(), "/usr/local/bin/mrt")

    def test_returns_none_when_missing(self):
        env = {k: v for k, v in os.environ.items() if k != "MRT2_MRT_BIN"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("app.shutil.which", return_value=None):
                self.assertIsNone(app.find_cli())


class TestNewestAudioFile(unittest.TestCase):
    def test_missing_directory_returns_none(self):
        self.assertIsNone(app.newest_audio_file(pathlib.Path("/nonexistent-mrt2-test"), 0))

    def test_picks_newest_matching_file(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            old = d / "old.wav"
            new = d / "new.wav"
            old.write_bytes(b"x")
            new.write_bytes(b"y")
            past = time.time() - 100
            os.utime(old, (past, past))
            self.assertEqual(app.newest_audio_file(d, time.time() - 10), new)

    def test_ignores_files_older_than_since(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            old = d / "old.wav"
            old.write_bytes(b"x")
            past = time.time() - 100
            os.utime(old, (past, past))
            self.assertIsNone(app.newest_audio_file(d, time.time() - 10))

    def test_ignores_non_audio_extensions(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            (d / "notes.txt").write_bytes(b"x")
            self.assertIsNone(app.newest_audio_file(d, 0))


if __name__ == "__main__":
    unittest.main()
