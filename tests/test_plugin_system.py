import json
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from plugin_system import PluginManager

GOOD_PLUGIN = '''
from langchain_core.tools import tool

PLUGIN_NAME = "加法"
PLUGIN_VERSION = "2.0"
PLUGIN_DESCRIPTION = "测试用插件"


@tool
def add_two_numbers(a: int, b: int) -> str:
    """把两个整数相加。"""
    return str(a + b)


def register(context):
    return [add_two_numbers]
'''


class PluginManagerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"dsh-plugin-test-{uuid.uuid4().hex}"
        self.plugin_dir = self.root / "plugins"
        self.plugin_dir.mkdir(parents=True)
        self.config_path = self.root / "plugins.json"
        self.manager = PluginManager(self.plugin_dir, self.config_path)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write_plugin(self, name, source):
        path = self.plugin_dir / name
        path.write_text(source, encoding="utf-8")
        return path

    def test_loads_valid_plugin(self):
        self.write_plugin("add.py", GOOD_PLUGIN)
        records = self.manager.scan()

        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertTrue(record.ok, record.error)
        self.assertEqual(record.name, "加法")
        self.assertEqual(record.version, "2.0")
        self.assertEqual(record.description, "测试用插件")

        tools = self.manager.tools()
        self.assertEqual([tool.name for tool in tools], ["add_two_numbers"])
        self.assertEqual(tools[0].invoke({"a": 1, "b": 2}), "3")

    def test_broken_plugin_does_not_block_others(self):
        self.write_plugin("a_broken.py", "import definitely_missing_module_xyz\n")
        self.write_plugin("b_good.py", GOOD_PLUGIN)

        records = {record.key: record for record in self.manager.scan()}
        self.assertFalse(records["a_broken.py"].ok)
        self.assertIn("definitely_missing_module_xyz", records["a_broken.py"].error)
        self.assertTrue(records["b_good.py"].ok)
        self.assertEqual([tool.name for tool in self.manager.tools()], ["add_two_numbers"])

    def test_plugin_without_register_is_reported(self):
        self.write_plugin("no_register.py", "VALUE = 1\n")
        record = self.manager.scan()[0]
        self.assertFalse(record.ok)
        self.assertIn("register", record.error)

    def test_plugin_with_invalid_return_is_reported(self):
        self.write_plugin("bad_return.py", "def register(context):\n    return 42\n")
        record = self.manager.scan()[0]
        self.assertFalse(record.ok)
        self.assertIn("@tool", record.error)

    def test_register_exception_is_isolated(self):
        self.write_plugin(
            "boom.py", 'def register(context):\n    raise RuntimeError("boom")\n'
        )
        record = self.manager.scan()[0]
        self.assertFalse(record.ok)
        self.assertIn("boom", record.error)

    def test_duplicate_tool_names_are_rejected(self):
        self.write_plugin("first.py", GOOD_PLUGIN)
        self.write_plugin(
            "second.py", GOOD_PLUGIN.replace('PLUGIN_NAME = "加法"', 'PLUGIN_NAME = "加法2"')
        )

        records = {record.key: record for record in self.manager.scan()}
        self.assertTrue(records["first.py"].ok)
        self.assertFalse(records["second.py"].ok)
        self.assertIn("重复", records["second.py"].error)
        self.assertEqual(len(self.manager.tools()), 1)

    def test_disabling_persists_and_hides_tools(self):
        self.write_plugin("add.py", GOOD_PLUGIN)
        self.manager.scan()
        self.assertTrue(self.manager.set_enabled("add.py", False))
        self.assertEqual(self.manager.tools(), [])

        saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved, {"disabled": ["add.py"]})

        reloaded = PluginManager(self.plugin_dir, self.config_path)
        records = reloaded.scan()
        self.assertFalse(records[0].enabled)
        self.assertEqual(reloaded.tools(), [])

    def test_discovery_skips_hidden_and_non_python(self):
        self.write_plugin("_hidden.py", GOOD_PLUGIN)
        self.write_plugin("notes.txt", "hello")
        self.write_plugin("real.py", GOOD_PLUGIN)
        (self.plugin_dir / "plain_dir").mkdir()

        keys = [record.key for record in self.manager.scan()]
        self.assertEqual(keys, ["real.py"])

    def test_package_plugin_is_loaded(self):
        package = self.plugin_dir / "pkg_plugin"
        package.mkdir()
        (package / "__init__.py").write_text(
            GOOD_PLUGIN.replace("add_two_numbers", "package_tool"), encoding="utf-8"
        )

        records = self.manager.scan()
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0].ok, records[0].error)
        self.assertEqual([tool.name for tool in records[0].tools], ["package_tool"])

    def test_missing_plugin_directory_is_created(self):
        missing = self.root / "not_yet"
        manager = PluginManager(missing, self.config_path)
        self.assertEqual(manager.scan(), [])
        self.assertTrue(missing.is_dir())

    def test_repository_example_plugin_loads(self):
        repo_plugins = Path(__file__).resolve().parent.parent / "plugins"
        manager = PluginManager(repo_plugins, self.root / "plugins.json")

        records = manager.scan()
        self.assertTrue(records, "示例插件没有加载到")
        self.assertTrue(all(record.ok for record in records), [r.error for r in records])
        self.assertIn("文本统计", {record.name for record in records})
        self.assertIn("count_text_stats", {tool.name for tool in manager.tools()})


if __name__ == "__main__":
    unittest.main()
