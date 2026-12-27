import sys
import unittest
from unittest import mock

from ia import Interpreter, Lexer, Parser, VM, regex_runner
from ia.compiler import compile_program
from ia.errors import IaRuntimeError


def run(source, vm=False):
    statements = Parser(Lexer(source).tokenize()).parse()
    if vm:
        return VM().run(compile_program(statements))
    return Interpreter().interpret(statements)


class RegexSecurityTests(unittest.TestCase):
    def test_macos_worker_limits_skip_address_space_only(self):
        if regex_runner.resource is None:
            self.skipTest("resource indisponible")
        fake_resource = mock.Mock()
        fake_resource.RLIMIT_CPU = object()
        fake_resource.RLIMIT_AS = object()
        fake_resource.RLIMIT_CORE = object()
        fake_resource.setrlimit = mock.Mock()
        with mock.patch.object(regex_runner, "resource", fake_resource), mock.patch.object(
            regex_runner.sys, "platform", "darwin"
        ):
            regex_runner._limit_worker_resources()
        limited_names = [call.args[0] for call in fake_resource.setrlimit.call_args_list]
        self.assertIn(fake_resource.RLIMIT_CPU, limited_names)
        self.assertIn(fake_resource.RLIMIT_CORE, limited_names)
        self.assertNotIn(fake_resource.RLIMIT_AS, limited_names)

    def test_regular_expressions_work_in_both_modes(self):
        source = """
        let regex = import "regex";
        print regex.match("^a", "abc");
        print regex.search("[0-9]+", "abc123");
        print regex.replace("a", "aba", "x");
        print regex.split(",", "a,b");
        """
        expected = ["true", "123", "xbx", '["a", "b"]']
        self.assertEqual(run(source), expected)
        self.assertEqual(run(source, vm=True), expected)

    def test_pattern_and_text_limits(self):
        sources = [
            'let regex = import "regex"; regex.match("' + ("a" * 1025) + '", "a");',
            'let regex = import "regex"; regex.search("a", "' + ("a" * 65537) + '");',
        ]
        for source in sources:
            with self.subTest(source=source[:80]):
                with self.assertRaises(IaRuntimeError):
                    run(source)

    def test_replacement_expansion_is_bounded(self):
        source = (
            'let regex = import "regex"; '
            'regex.replace("a", "xx", "' + ("a" * 40000) + '");'
        )
        with self.assertRaises(IaRuntimeError):
            run(source)

    def test_costly_regex_times_out_in_both_modes(self):
        source = (
            'let regex = import "regex"; '
            'print regex.search("(a+)+$", "' + ("a" * 40) + '!");'
        )
        for vm in (False, True):
            with self.subTest(vm=vm):
                with self.assertRaises(IaRuntimeError) as context:
                    run(source, vm=vm)
                self.assertIn("coûteuse", str(context.exception))

    def test_invalid_pattern_is_reported_in_both_modes(self):
        source = 'let regex = import "regex"; regex.match("[", "a");'
        for vm in (False, True):
            with self.subTest(vm=vm):
                with self.assertRaises(IaRuntimeError) as context:
                    run(source, vm=vm)
                self.assertIn("invalide", str(context.exception))

    def test_split_item_limit_is_enforced_in_both_modes(self):
        source = (
            'let regex = import "regex"; regex.split("", "'
            + ("a" * (regex_runner.MAX_REGEX_SPLIT_ITEMS + 1))
            + '");'
        )
        for vm in (False, True):
            with self.subTest(vm=vm):
                with self.assertRaises(IaRuntimeError) as context:
                    run(source, vm=vm)
                self.assertIn("volumineux", str(context.exception))

    def test_nonfinite_timeout_is_rejected(self):
        for timeout in (float("nan"), float("inf"), 0, -1):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ValueError):
                    regex_runner.execute_regex("match", "a", "a", timeout=timeout)

    def test_repeated_results_are_cached_and_copied(self):
        key = (None, "split", "^cache$", "cache", None)
        with regex_runner._REGEX_CACHE_LOCK:
            regex_runner._REGEX_CACHE.pop(key, None)
        try:
            with mock.patch.object(
                regex_runner, "_execute_regex_uncached", return_value=["a", "b"]
            ) as execute:
                first = regex_runner.execute_regex("split", "^cache$", "cache")
                first.append("changed")
                second = regex_runner.execute_regex("split", "^cache$", "cache")
            self.assertEqual(second, ["a", "b"])
            self.assertEqual(execute.call_count, 1)
        finally:
            with regex_runner._REGEX_CACHE_LOCK:
                regex_runner._REGEX_CACHE.pop(key, None)

    def test_spawn_fallback_without_main_file(self):
        with mock.patch.object(
            regex_runner.multiprocessing,
            "get_all_start_methods",
            return_value=["spawn"],
        ):
            with mock.patch.object(
                sys.modules["__main__"], "__file__", "<stdin>", create=True
            ):
                self.assertTrue(regex_runner.execute_regex("match", "a", "a"))

    def test_spawn_fallback_enforces_timeout(self):
        with mock.patch.object(
            regex_runner.multiprocessing,
            "get_all_start_methods",
            return_value=["spawn"],
        ):
            with mock.patch.object(
                sys.modules["__main__"], "__file__", "<stdin>", create=True
            ):
                with self.assertRaises(regex_runner.RegexTimeoutError):
                    regex_runner.execute_regex(
                        "search", "(a+)+$", "a" * 40 + "!"
                    )


if __name__ == "__main__":
    unittest.main()
