import copy
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tutor_demo.__main__ import main
from tutor_demo.scenario import MAX_BYTES, ValidationError, load_lesson, parse_lesson, validate_lesson

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "training_lesson.json"


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def test_example_and_immutable_result(self):
        lesson = load_lesson(EXAMPLE)
        self.assertEqual(tuple(s.mode for s in lesson.steps), ("show", "repeat", "check"))
        self.assertEqual(lesson.steps[2].expected_clicks, 1)
        self.assertIn("учебная", lesson.steps[0].hint.label)
        self.raw["steps"][0]["hint"]["label"] = "Другой текст"
        self.assertNotEqual(lesson.steps[0].hint.label, self.raw["steps"][0]["hint"]["label"])

    def test_rejects_non_objects_missing_and_unknown_fields(self):
        for raw in (None, [], "lesson", {}, {1: "value"}, {**self.raw, "execute": "anything"}):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                validate_lesson(raw)
        for field in self.raw:
            raw = copy.deepcopy(self.raw)
            del raw[field]
            with self.subTest(missing=field), self.assertRaises(ValidationError):
                validate_lesson(raw)

    def test_version_requires_integer_one(self):
        for value in (True, False, 1.0, "1", None, 0, 2):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_lesson({**self.raw, "version": value})

    def test_fixed_step_count_and_order(self):
        for steps in (None, {}, self.raw["steps"][:2], self.raw["steps"] * 2,
                      list(reversed(self.raw["steps"]))):
            with self.subTest(steps=steps), self.assertRaises(ValidationError):
                validate_lesson({**self.raw, "steps": steps})

    def test_rejects_unknown_step_commands_and_external_targets(self):
        for field, value in (("cmd", "click"), ("x", 100), ("subprocess", "anything")):
            raw = copy.deepcopy(self.raw)
            raw["steps"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValidationError):
                validate_lesson(raw)
        for field, value in (("target", "desktop"), ("shape", "click"),
                             ("color", "red"), ("color", "#ffffff;anything"),
                             ("padding", True), ("padding", 3), ("padding", 25),
                             ("padding", 4.0), ("padding", "4"), ("label", "")):
            raw = copy.deepcopy(self.raw)
            raw["steps"][0]["hint"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                validate_lesson(raw)

    def test_hint_fields_and_check_fields_are_strict(self):
        for location in ("hint", "check"):
            raw = copy.deepcopy(self.raw)
            if location == "hint":
                raw["steps"][0]["hint"]["x"] = 1
            else:
                raw["steps"][2]["hint"] = raw["steps"][0]["hint"]
            with self.subTest(location=location), self.assertRaises(ValidationError):
                validate_lesson(raw)
        for value in (0, 6, True, 1.0, "1", None):
            raw = copy.deepcopy(self.raw)
            raw["steps"][2]["expected_clicks"] = value
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_lesson(raw)

    def test_numeric_and_text_boundaries(self):
        for padding in (4, 24):
            for clicks in (1, 5):
                raw = copy.deepcopy(self.raw)
                raw["title"] = "Я" * 80
                raw["steps"][0]["text"] = "Я" * 400
                raw["steps"][0]["hint"].update(padding=padding, label="Я" * 60, color="#Aa09Ff")
                raw["steps"][2]["expected_clicks"] = clicks
                self.assertEqual(validate_lesson(raw).steps[2].expected_clicks, clicks)

    def test_bad_text_is_rejected(self):
        for value in (None, [], 123, "", "  ", "Я" * 81, "имя\nстрока", "\x00", "\ud800", "\u202e"):
            with self.subTest(value=repr(value)), self.assertRaises(ValidationError):
                validate_lesson({**self.raw, "title": value})
        for field, value in (("text", "Я" * 401), ("hint", None)):
            raw = copy.deepcopy(self.raw)
            raw["steps"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValidationError):
                validate_lesson(raw)

    def test_rejects_malformed_utf8_json_duplicates_and_constants(self):
        cases = (b"", b"{", b"\xff", b"[]", b'{"version":1,"version":1}',
                 b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}',
                 b"[" * 2000 + b"]" * 2000,
                 b'{"x":' + b"9" * 5000 + b"}")
        for data in cases:
            with self.subTest(prefix=data[:40]), self.assertRaises(ValidationError):
                parse_lesson(data)

    def test_size_limit(self):
        data = EXAMPLE.read_bytes()
        self.assertLess(len(data), MAX_BYTES)
        self.assertEqual(parse_lesson(data + b" " * (MAX_BYTES - len(data))).title,
                         load_lesson(EXAMPLE).title)
        with self.assertRaises(ValidationError):
            parse_lesson(data + b" " * (MAX_BYTES + 1 - len(data)))
        with self.assertRaises(ValidationError):
            parse_lesson("not bytes")

    def test_file_errors_and_oversize_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lesson.json"
            with self.assertRaises(ValidationError):
                load_lesson(path)
            path.write_bytes(b" " * (MAX_BYTES + 1))
            with self.assertRaises(ValidationError):
                load_lesson(path)

    def test_cli_validation_and_rejection_never_create_tk(self):
        with patch("tkinter.Tk", side_effect=AssertionError("GUI forbidden")):
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["--validate-only"]), 0)
            self.assertIn("GUI не запускался", output.getvalue())
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "bad.json"
                path.write_bytes(b'{"execute":"not allowed"}')
                with redirect_stderr(io.StringIO()) as errors:
                    self.assertEqual(main(["--lesson", str(path)]), 2)
                self.assertIn("Сценарий отклонён", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
