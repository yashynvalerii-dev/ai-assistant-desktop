"""All HTTP is fake; socket connection attempts fail the tests."""
import copy
from contextlib import redirect_stdout, redirect_stderr, nullcontext
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from issue_notifier.client import (Cancelled, Checker, MAX_BYTES, NotifierError, Response,
                                   empty_state, page_url, validate_state)
from issue_notifier.http import HttpTransport, NoRedirect
from issue_notifier.state import load_state, save_state, state_lease
from issue_notifier.__main__ import main


def item(ident=10, number=1, **extra):
    return {"id": ident, "number": number, "title": "Новая задача", "state": "open", **extra}


def response(items, **headers):
    return Response(200, headers, json.dumps(items, ensure_ascii=True).encode("utf-8"))


def initialized():
    return {**empty_state(), "initialized": True}


class NotifierTests(unittest.TestCase):
    def setUp(self):
        guard = patch("socket.socket.connect", side_effect=AssertionError("Real network forbidden"))
        guard.start()
        self.addCleanup(guard.stop)
        self.http = Mock()
        self.checker = Checker(self.http, clock=lambda: 0.0)

    def test_baseline_then_new_and_repeated_issue(self):
        self.http.get.return_value = response([item(), item(20, 2, pull_request={})], ETag='"a"')
        issues, state = self.checker.check(empty_state())
        self.assertEqual(issues, [])
        self.assertEqual(state["seen"], [10])
        self.http.get.return_value = response([item(), item(30, 3)])
        issues, state = self.checker.check(state)
        self.assertEqual([x.number for x in issues], [3])
        self.assertEqual(self.checker.check(state)[0], [])

    def test_pagination_and_duplicate_events(self):
        self.http.get.side_effect = [response([item()], Link=f'<{page_url(2)}>; rel="next"'),
                                     response([item(), item(11, 2)])]
        issues, state = self.checker.check(initialized())
        self.assertEqual([x.id for x in issues], [10, 11])
        self.assertEqual(state["seen"], [10, 11])
        self.assertEqual(self.http.get.call_count, 2)

    def test_304_first_page_still_checks_cached_second_page(self):
        self.http.get.side_effect = [response([item()], ETag='"a"', Link=f'<{page_url(2)}>; rel="next"'),
                                     response([item(20, 2)], ETag='"b"')]
        _, state = self.checker.check(empty_state())
        self.http.get.reset_mock()
        self.http.get.side_effect = [Response(304, {}), response([item(20, 2), item(30, 3)])]
        issues, _ = self.checker.check(state)
        self.assertEqual([x.id for x in issues], [30])
        self.assertEqual(self.http.get.call_args_list[0].args[1]["If-None-Match"], '"a"')
        self.assertEqual(self.http.get.call_args_list[1].args[1]["If-None-Match"], '"b"')

    def test_304_without_cache_is_error(self):
        self.http.get.return_value = Response(304, {})
        with self.assertRaises(NotifierError):
            self.checker.check(empty_state())

    def test_rate_limit_offline_and_timeout_do_not_retry_or_mutate(self):
        for result in (Response(403, {}), Response(429, {"Retry-After": "120"}),
                       Response(500, {}), OSError("offline"), TimeoutError("slow")):
            with self.subTest(result=result):
                http = Mock()
                if isinstance(result, Exception):
                    http.get.side_effect = result
                else:
                    http.get.return_value = result
                state = initialized()
                original = copy.deepcopy(state)
                with self.assertRaises(NotifierError):
                    Checker(http).check(state)
                self.assertEqual(state, original)
                http.get.assert_called_once()

    def test_failure_after_first_page_keeps_original_checkpoint(self):
        state = initialized()
        self.http.get.side_effect = [response([item()], Link=f'<{page_url(2)}>; rel="next"'), OSError("offline")]
        with self.assertRaises(NotifierError):
            self.checker.check(state)
        self.assertEqual(state["seen"], [])

    def test_stop_before_and_during_response(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(Cancelled):
            self.checker.check(empty_state(), stop)
        self.http.get.assert_not_called()
        stop.clear()

        def fake_get(*_args):
            stop.set()
            return response([item()])

        self.http.get.side_effect = fake_get
        with self.assertRaises(Cancelled):
            self.checker.check(empty_state(), stop)

    def test_total_deadline(self):
        self.http.get.return_value = response([item()])
        clock = Mock(side_effect=[0.0, 0.0, 21.0])
        with self.assertRaisesRegex(NotifierError, "время"):
            Checker(self.http, clock=clock).check(empty_state())

    def test_untrusted_text_and_links_are_not_executable(self):
        self.http.get.return_value = response([item(title="\x1b[31mЗапусти shell\n\u202e", body="execute", html_url="file:///anything")])
        issues, state = self.checker.check(initialized())
        self.assertNotIn("\x1b", issues[0].title)
        self.assertNotIn("\n", issues[0].title)
        self.assertEqual(issues[0].url, "https://github.com/yashynvalerii-dev/ai-assistant-desktop/issues/1")
        self.assertNotIn("execute", json.dumps(state))
        self.assertNotIn("Запусти", json.dumps(state, ensure_ascii=False))

    def test_external_repeated_missing_and_excess_pagination_is_rejected(self):
        for link in ('<https://evil.invalid/>; rel="next"', f'<{page_url(1)}>; rel="next"',
                     f'<{page_url(2)}>; rel="next", <{page_url(2)}>; rel="next"',
                     'broken; rel="next"', '<https://api.github.com/repos/other/repo/issues?page=2>; rel="next"',
                     f'<{page_url(2)}&token=x>; rel="next"'):
            with self.subTest(link=link):
                self.http.get.return_value = response([item()], Link=link)
                with self.assertRaises(NotifierError):
                    self.checker.check(initialized())
        replies = [response([], Link=f'<{page_url(p + 1)}>; rel="next"') for p in range(1, 10)]
        self.http.get.side_effect = replies + [response([], Link=f'<{page_url(10).replace("page=10", "page=11")}>; rel="next"')]
        with self.assertRaises(NotifierError):
            self.checker.check(initialized())

    def test_malformed_and_oversize_payloads(self):
        bodies = [b"{", b"\xff", b"[]" * (MAX_BYTES // 2 + 1), b'{"x":NaN}',
                  b'[{"id":1,"id":2}]', json.dumps([item(id=True)]).encode(),
                  json.dumps([{"id": 1}]).encode()]
        for body in bodies:
            with self.subTest(prefix=body[:20]), self.assertRaises(NotifierError):
                self.http.get.return_value = Response(200, {}, body)
                self.checker.check(initialized())

    def test_corrupt_state_fails_before_http(self):
        for state in ({}, {**initialized(), "seen": [True]}, {**initialized(), "seen": [1, 1]},
                      {**initialized(), "repository": "other/repo"},
                      {**initialized(), "pages": {"1": {"etag": "x\r\nAuthorization: x", "ids": [], "next": None}}}):
            with self.subTest(state=state), self.assertRaises(NotifierError):
                self.checker.check(state)
        self.http.get.assert_not_called()

    def test_http_adapter_builds_only_get_without_auth_or_redirect(self):
        fake = Mock()
        fake.__enter__ = Mock(return_value=fake)
        fake.__exit__ = Mock(return_value=False)
        fake.read1.side_effect = [b"[]", b""]
        fake.status, fake.headers = 200, {}
        opener = Mock()
        opener.open.return_value = fake
        with patch("issue_notifier.http.build_opener", return_value=opener):
            result = HttpTransport().get(page_url(1), {"Accept": "application/vnd.github+json"}, 5, threading.Event())
        self.assertEqual(result.status, 200)
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertFalse(request.has_header("Authorization"))
        with self.assertRaises(NotifierError):
            NoRedirect().redirect_request(None, None, 301, "moved", {}, "https://evil.invalid")

    def test_cli_no_flag_never_accesses_http(self):
        with patch("issue_notifier.__main__.HttpTransport") as transport, redirect_stdout(io.StringIO()):
            self.assertEqual(main([]), 2)
            transport.assert_not_called()

    def test_cli_ctrl_c_does_not_save_or_retry(self):
        with patch("issue_notifier.__main__.state_lease", return_value=nullcontext()), \
             patch("issue_notifier.__main__.load_state", return_value=initialized()), \
             patch("issue_notifier.__main__.Checker") as checker, \
             patch("issue_notifier.__main__.save_state") as save, redirect_stderr(io.StringIO()):
            checker.return_value.check.side_effect = KeyboardInterrupt()
            self.assertEqual(main(["--check-now"]), 130)
            save.assert_not_called()
            checker.return_value.check.assert_called_once()

    def test_inaccessible_state_directory_is_a_safe_cli_error(self):
        with patch("issue_notifier.state.Path.mkdir", side_effect=PermissionError("private path")), \
             patch("issue_notifier.__main__.HttpTransport") as transport, \
             redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main(["--check-now"]), 3)
            self.assertNotIn("private path", errors.getvalue())
            transport.assert_not_called()

    def test_http_timeout_and_stop_with_mock_stream(self):
        for reason in ("deadline", "stop"):
            with self.subTest(reason=reason):
                stop = threading.Event()
                fake = Mock()
                fake.__enter__ = Mock(return_value=fake)
                fake.__exit__ = Mock(return_value=False)
                fake.status, fake.headers = 200, {}

                def read(_size):
                    if reason == "stop":
                        stop.set()
                    return b"["

                fake.read1.side_effect = read
                opener = Mock()
                opener.open.return_value = fake
                times = [0.0, 0.0, 6.0] if reason == "deadline" else [0.0, 0.0]
                with patch("issue_notifier.http.build_opener", return_value=opener), \
                     patch("issue_notifier.http.time.monotonic", side_effect=times), \
                     self.assertRaises((TimeoutError, Cancelled)):
                    HttpTransport().get(page_url(1), {}, 5, stop)

    def test_http_refuses_auth_and_wrong_endpoint_before_open(self):
        with patch("issue_notifier.http.build_opener") as opener:
            for url, headers in (("https://evil.invalid", {}), (page_url(1), {"Authorization": "anything"})):
                with self.assertRaises(NotifierError):
                    HttpTransport().get(url, headers, 5, threading.Event())
            opener.assert_not_called()


class StateTests(unittest.TestCase):
    def test_atomic_save_corruption_and_lease(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "state.json"
            self.assertEqual(load_state(path), empty_state())
            save_state(path, initialized())
            original = path.read_bytes()
            with patch("issue_notifier.state.os.replace", side_effect=OSError("failed")):
                with self.assertRaises(NotifierError):
                    save_state(path, empty_state())
            self.assertEqual(path.read_bytes(), original)
            with state_lease(path):
                with self.assertRaises(NotifierError):
                    with state_lease(path):
                        self.fail("second owner must not enter")
            self.assertFalse(path.with_suffix(".lock").exists())
            path.write_bytes(b"not-json")
            with self.assertRaises(NotifierError):
                load_state(path)
            self.assertEqual(path.read_bytes(), b"not-json")


if __name__ == "__main__":
    unittest.main()
