import tempfile
import unittest
from pathlib import Path

from ia import Interpreter, Lexer, Parser
from ia.errors import IaRuntimeError


def run(source, interpreter=None):
    statements = Parser(Lexer(source).tokenize()).parse()
    return (interpreter or Interpreter()).interpret(statements)


class JsonTests(unittest.TestCase):
    def test_parse_and_stringify(self):
        output = run(
            """
            let json = import "json";
            let value = json.parse('{"a":[1,true]}');
            print value["a"][0];
            print json.stringify(value);
            """
        )
        self.assertEqual(output, ["1", '{"a":[1,true]}'])

    def test_tuples_and_sets_are_converted_to_arrays(self):
        output = run(
            """
            let json = import "json";
            print json.stringify((1, "a"));
            let values = {1, 2};
            print json.stringify(values);
            """
        )
        self.assertEqual(output, ['[1,"a"]', "[1,2]"])

    def test_invalid_json_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run('let json = import "json"; json.parse("{");')

    def test_non_string_dictionary_keys_are_rejected(self):
        with self.assertRaises(IaRuntimeError):
            run('let json = import "json"; json.stringify({1: "x"});')


class RegexTests(unittest.TestCase):
    def test_match_search_replace_and_split(self):
        output = run(
            """
            let regex = import "regex";
            print regex.match("^a", "abc");
            print regex.search("[0-9]+", "abc123");
            print regex.replace("a", "aba", "x");
            print regex.split(",", "a,b");
            """
        )
        self.assertEqual(output, ["true", "123", "xbx", '["a", "b"]'])

    def test_search_without_match_returns_none(self):
        output = run(
            'let regex = import "regex"; print regex.search("[0-9]+", "abc");'
        )
        self.assertEqual(output, ["none"])

    def test_invalid_regex_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run('let regex = import "regex"; regex.match("[", "abc");')


class DatesTests(unittest.TestCase):
    def test_parse_and_add_days(self):
        output = run(
            """
            let dates = import "dates";
            let value = dates.parse("2024-01-31");
            print value["year"];
            print value["month"];
            print dates.add_days("2024-01-31", 1);
            """
        )
        self.assertEqual(output, ["2024", "1", "2024-02-01"])

    def test_now_and_today_return_strings(self):
        output = run(
            """
            let dates = import "dates";
            print type(dates.now());
            print type(dates.today());
            """
        )
        self.assertEqual(output, ["string", "string"])

    def test_invalid_date_is_an_error(self):
        with self.assertRaises(IaRuntimeError):
            run('let dates = import "dates"; dates.add_days("not-a-date", 1);')


class FilesTests(unittest.TestCase):
    def test_write_read_and_exists_are_limited_to_project(self):
        with tempfile.TemporaryDirectory() as directory:
            interpreter = Interpreter(base_dir=directory, root_dir=directory)
            output = run(
                """
                let files = import "files";
                files.write("note.txt", "bonjour");
                print files.read("note.txt");
                print files.exists("note.txt");
                """,
                interpreter,
            )
            self.assertEqual(output, ["bonjour", "true"])
            self.assertEqual(
                Path(directory, "note.txt").read_text(encoding="utf-8"), "bonjour"
            )

    def test_path_outside_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            interpreter = Interpreter(base_dir=directory, root_dir=directory)
            with self.assertRaises(IaRuntimeError):
                run(
                    'let files = import "files"; files.read("../outside.txt");',
                    interpreter,
                )

    def test_missing_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            interpreter = Interpreter(base_dir=directory, root_dir=directory)
            with self.assertRaises(IaRuntimeError):
                run('let files = import "files"; files.read("missing.txt");', interpreter)


if __name__ == "__main__":
    unittest.main()
