import unittest

from tools import calculate


class CalculateTests(unittest.TestCase):
    def test_calculate_evaluates_arithmetic(self):
        self.assertEqual(calculate.invoke({"expression": "2 + 3 * 4"}), "14")
        self.assertEqual(calculate.invoke({"expression": "(1 + 2) ** 3"}), "27")
        self.assertEqual(calculate.invoke({"expression": "round(3.14159, 2)"}), "3.14")
        self.assertEqual(calculate.invoke({"expression": "-5 % 3"}), "1")
        self.assertEqual(calculate.invoke({"expression": "sum((1, 2, 3))"}), "6")

    def test_calculate_rejects_code_execution(self):
        for expression in (
            "__import__('os').getcwd()",
            "open('x')",
            "print(1)",
            "1 if True else 2",
            "lambda: 1",
            "'text'",
        ):
            with self.subTest(expression=expression):
                result = calculate.invoke({"expression": expression})
                self.assertTrue(result.startswith("计算失败"), result)

    def test_calculate_rejects_oversized_power(self):
        result = calculate.invoke({"expression": "2 ** 10 ** 9"})
        self.assertTrue(result.startswith("计算失败"), result)

    def test_calculate_handles_division_by_zero(self):
        result = calculate.invoke({"expression": "1 / 0"})
        self.assertTrue(result.startswith("计算失败"), result)


if __name__ == "__main__":
    unittest.main()
