import unittest

from ia import runtime
from ia.errors import IaRuntimeError
from ia.runtime import Builtin, Environment, SetValue


class RuntimeTests(unittest.TestCase):
    def test_environment_scopes(self):
        root = Environment()
        root.define("value", 1)
        child = Environment(root)
        self.assertEqual(child.get("value", 1), 1)
        child.assign("value", 2, 1)
        self.assertEqual(root.get("value", 1), 2)
        child.define("local", 3)
        self.assertEqual(child.get("local", 1), 3)
        with self.assertRaises(IaRuntimeError):
            root.get("local", 1)

    def test_format_custom_is_recursive(self):
        class Custom:
            pass

        def custom(value):
            if isinstance(value, Custom):
                return "<custom>"
            return None

        self.assertEqual(runtime.format_value([Custom()], custom), "[<custom>]")
        self.assertEqual(runtime.format_repr(["a\n"], custom), '["a\\n"]')

    def test_equality_and_sets(self):
        first = Builtin("first", lambda arguments, line: None)
        second = Builtin("second", lambda arguments, line: None)
        identity_types = (Builtin,)
        self.assertFalse(runtime.equal_values(first, second, identity_types))
        self.assertTrue(runtime.equal_values(first, first, identity_types))
        self.assertTrue(
            runtime.equal_values(
                SetValue([1, 2]), SetValue([2, 1]), identity_types
            )
        )
        self.assertFalse(runtime.equal_values(True, 1, identity_types))

    def test_indexed_access_and_assignment(self):
        values = [1, 2]
        self.assertEqual(runtime.get_index(values, -1, 1), 2)
        runtime.set_index(values, 0, 5, 1)
        self.assertEqual(values, [5, 2])
        runtime.set_index(values, -1, 7, 1)
        self.assertEqual(values, [5, 7])
        with self.assertRaises(IaRuntimeError):
            runtime.get_index(values, True, 1)
        with self.assertRaises(IaRuntimeError):
            runtime.get_index({}, [], 1)

    def test_shared_operations_and_validation(self):
        equal = lambda left, right: left == right
        self.assertEqual(runtime.binary_operation("PLUS", 2, 3, 1, equal), 5)
        self.assertEqual(runtime.binary_operation("SLASH", 8, 2, 1, equal), 4)
        self.assertTrue(runtime.binary_operation("LESS", 2, 3, 1, equal))
        with self.assertRaises(IaRuntimeError):
            runtime.binary_operation("SLASH", 8, 0, 1, equal)
        with self.assertRaises(IaRuntimeError):
            runtime.check_arity("f", [1], 1, 2)
        self.assertEqual(runtime.number_list([], "sum", 1), [])
        with self.assertRaises(IaRuntimeError):
            runtime.number_list([], "min", 1, False)


if __name__ == "__main__":
    unittest.main()
