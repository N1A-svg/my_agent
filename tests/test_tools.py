import sys
import unittest
from unittest.mock import patch

import tools
from tools import execute_python_code


class ExecutePythonCodeTests(unittest.TestCase):
    def test_execute_python_code_returns_output(self):
        result = execute_python_code.invoke({"code": "print(2 + 3)\nvalue = 7\nprint(value * 2)"})
        self.assertIn("5", result)
        self.assertIn("14", result)

    def test_execute_python_code_returns_error_message(self):
        result = execute_python_code.invoke({"code": "print(1 / 0)"})
        self.assertIn("错误", result)

    def test_execute_python_code_allows_exception_handling_and_isinstance(self):
        code = (
            "try:\n"
            "    1 / 0\n"
            "except ZeroDivisionError as error:\n"
            "    print('caught', isinstance(error, ZeroDivisionError))\n"
        )
        result = execute_python_code.invoke({"code": code})
        self.assertIn("caught True", result)

    def test_execute_python_code_allows_allowed_imports_and_fstrings(self):
        code = (
            "import math\n"
            "import json\n"
            "print(f\"{math.sqrt(16):.1f}\", json.dumps({'a': 1}, ensure_ascii=False))\n"
        )
        result = execute_python_code.invoke({"code": code})
        self.assertIn("4.0", result)
        self.assertIn('{"a": 1}', result)

    def test_execute_python_code_blocks_attribute_traversal_escape(self):
        code = (
            "d = ().__class__.__base__.__subclasses__()\n"
            "w = [c for c in d if c.__name__ == 'catch_warnings']\n"
            "imp = w[0].__init__.__globals__['__builtins__']['__import__']\n"
            "print(imp('os').getcwd())\n"
        )
        result = execute_python_code.invoke({"code": code})
        self.assertIn("未通过安全校验", result)
        self.assertNotIn("my_agent", result)

    def test_execute_python_code_blocks_disallowed_import(self):
        result = execute_python_code.invoke({"code": "import os\nprint(os.getcwd())"})
        self.assertIn("不允许导入模块：os", result)

    def test_execute_python_code_blocks_dunder_in_string_literal(self):
        result = execute_python_code.invoke({"code": "print('{0.__class__}'.format(1))"})
        self.assertIn("未通过安全校验", result)

    def test_execute_python_code_blocks_runtime_built_format_spec(self):
        code = (
            "spec = chr(123) + '0.' + chr(95) * 2 + 'class' + chr(95) * 2 + chr(125)\n"
            "print(spec.format(1))\n"
        )
        result = execute_python_code.invoke({"code": code})
        self.assertIn("不允许访问属性：format", result)

    def test_execute_python_code_blocks_while_loop(self):
        result = execute_python_code.invoke({"code": "while True:\n    pass"})
        self.assertIn("While", result)

    def test_execute_python_code_truncates_long_output(self):
        result = execute_python_code.invoke({"code": "print('x' * 20000)"})
        self.assertIn("输出过长，已截断", result)
        self.assertLess(len(result), 9000)


class ExecutePythonTimeoutTests(unittest.TestCase):
    def test_runaway_loop_is_stopped(self):
        with patch.object(tools, "CODE_TIMEOUT_SECONDS", 0.2):
            result = execute_python_code.invoke(
                {"code": "total = 0\nfor i in range(10**9):\n    total += i\nprint(total)"}
            )

        self.assertIn("超时", result)

    def test_normal_loop_still_works(self):
        result = execute_python_code.invoke(
            {"code": "total = 0\nfor i in range(1000):\n    total += i\nprint(total)"}
        )

        self.assertEqual(result, "499500")

    def test_tracer_is_restored_after_timeout(self):
        with patch.object(tools, "CODE_TIMEOUT_SECONDS", 0.2):
            execute_python_code.invoke({"code": "for i in range(10**9):\n    pass"})

        self.assertIsNone(sys.gettrace())


if __name__ == "__main__":
    unittest.main()
