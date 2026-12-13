import os
import re
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import data_analysis as da


class DataAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"dsh-data-{uuid.uuid4().hex}"
        self.root.mkdir(parents=True)
        (self.root / "orders.csv").write_text(
            "order_id,order_date,region,amount,quantity\n"
            "O1,2025-01-01,华东,100.5,2\n"
            "O2,2025-01-02,华南,200,1\n"
            "O3,2025-02-01,华东,300.25,3\n",
            encoding="utf-8",
        )
        self.env = patch.dict(os.environ, {"DATASCOPE_DATA_DIR": str(self.root)})
        self.env.start()
        da.refresh_datasets()

    def tearDown(self):
        self.env.stop()
        da.refresh_datasets()
        shutil.rmtree(self.root, ignore_errors=True)

    def test_lists_datasets(self):
        text = da.list_datasets.invoke({})

        self.assertIn("orders", text)
        self.assertIn("3 行", text)

    def test_describes_columns_and_types(self):
        text = da.describe_table.invoke({"table": "orders"})

        self.assertIn("amount（REAL", text)
        self.assertIn("quantity（INTEGER", text)
        self.assertIn("样例", text)

    def test_unknown_table_is_reported(self):
        self.assertIn("没有这张表", da.describe_table.invoke({"table": "nope"}))

    def test_runs_aggregate_query(self):
        text = da.run_sql.invoke(
            {
                "sql": "SELECT region, SUM(amount) AS total FROM orders "
                "GROUP BY region ORDER BY total DESC"
            }
        )

        self.assertIn("共 2 行", text)
        self.assertIn("华东", text)
        self.assertIn("400.75", text)

    def test_rejects_writes_and_multi_statements(self):
        cases = {
            "DROP TABLE orders": "只允许",
            "UPDATE orders SET amount = 0": "只允许",
            "INSERT INTO orders VALUES (1)": "只允许",
            "SELECT 1; SELECT 2": "一次只能",
            "ATTACH DATABASE 'x' AS y": "只允许",
            "PRAGMA table_info(orders)": "只允许",
        }
        for sql, expected in cases.items():
            with self.subTest(sql=sql):
                self.assertIn(expected, da.run_sql.invoke({"sql": sql}))

    def test_empty_sql_is_rejected(self):
        self.assertIn("不能为空", da.run_sql.invoke({"sql": "   "}))

    def test_make_chart_writes_png(self):
        text = da.make_chart.invoke(
            {
                "sql": "SELECT region, SUM(amount) FROM orders GROUP BY region",
                "kind": "bar",
                "title": "测试图",
            }
        )

        self.assertIn("[图表]", text)
        match = re.search(r"\[图表\]\s*(\S+\.png)", text)
        self.assertIsNotNone(match)
        chart = Path(match.group(1))
        self.assertTrue(chart.is_file())
        self.assertGreater(chart.stat().st_size, 1000)
        chart.unlink(missing_ok=True)

    def test_chart_requires_two_columns(self):
        text = da.make_chart.invoke(
            {"sql": "SELECT region FROM orders", "kind": "bar"}
        )

        self.assertIn("两列", text)

    def test_chart_kind_is_validated(self):
        text = da.make_chart.invoke(
            {
                "sql": "SELECT region, SUM(amount) FROM orders GROUP BY region",
                "kind": "radar",
            }
        )

        self.assertIn("bar、line、pie", text)

    def test_works_from_another_thread(self):
        """worker 线程里也要能查：SQLite 连接不能跨线程复用。"""
        import threading

        results, errors = [], []

        def run():
            try:
                results.append(da.list_datasets.invoke({}))
                results.append(
                    da.run_sql.invoke({"sql": "SELECT COUNT(*) FROM orders"})
                )
            except Exception as error:  # pragma: no cover - 失败时给断言用
                errors.append(error)

        thread = threading.Thread(target=run)
        thread.start()
        thread.join(15)

        self.assertFalse(errors, errors)
        self.assertIn("orders", results[0])
        self.assertIn("3", results[1])

    def test_no_data_directory_hint(self):
        with patch.dict(os.environ, {"DATASCOPE_DATA_DIR": str(self.root / "missing")}):
            da.refresh_datasets()
            self.assertIn("还没有数据", da.list_datasets.invoke({}))


class ChartMarkerTests(unittest.TestCase):
    def test_marker_survives_tool_event_truncation(self):
        from ui.worker import format_tool_event

        text = format_tool_event(
            "make_chart",
            {"kind": "bar"},
            "[图表] C:\\tmp\\chart_1.png\n- 华东：264.1万\n- 华南：167.0万",
        )

        self.assertIn("[图表]", text)
        self.assertIn(".png", text)


if __name__ == "__main__":
    unittest.main()
