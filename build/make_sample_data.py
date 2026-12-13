"""生成演示用的电商订单数据集：data/orders.csv。

固定随机种子，保证每次生成的数据完全一致（演示里的数字可复现）。
用法：.venv\\Scripts\\python.exe build\\make_sample_data.py
"""
from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 20260101
ROW_COUNT = 2400
START = date(2025, 1, 1)
DAYS = 365

REGIONS = [
    ("华东", 0.30),
    ("华南", 0.20),
    ("华北", 0.18),
    ("西南", 0.14),
    ("华中", 0.10),
    ("东北", 0.08),
]

CATEGORIES = [
    ("数码", 1800, 9000),
    ("家电", 1200, 6000),
    ("服饰", 120, 900),
    ("食品", 30, 260),
    ("图书", 25, 180),
]

CHANNELS = [("APP", 0.45), ("小程序", 0.28), ("网页", 0.17), ("线下", 0.10)]

# 月份权重：双十一、双十二、年货节更旺
MONTH_WEIGHTS = [1.0, 0.85, 0.9, 0.9, 0.95, 1.05, 1.0, 0.95, 1.0, 1.1, 1.6, 1.45]


def weighted_choice(rng: random.Random, items):
    total = sum(weight for _, weight in items)
    threshold = rng.random() * total
    cumulative = 0.0
    for name, weight in items:
        cumulative += weight
        if threshold <= cumulative:
            return name
    return items[-1][0]


def main() -> None:
    rng = random.Random(SEED)
    output = Path(__file__).resolve().parent.parent / "data" / "orders.csv"
    output.parent.mkdir(parents=True, exist_ok=True)

    day_weights = []
    for offset in range(DAYS):
        current = START + timedelta(days=offset)
        day_weights.append(MONTH_WEIGHTS[current.month - 1])

    total_weight = sum(day_weights)
    customers = 600
    rows = []

    for order_number in range(1, ROW_COUNT + 1):
        threshold = rng.random() * total_weight
        cumulative = 0.0
        day_offset = 0
        for index, weight in enumerate(day_weights):
            cumulative += weight
            if threshold <= cumulative:
                day_offset = index
                break

        order_date = START + timedelta(days=day_offset)
        region = weighted_choice(rng, REGIONS)
        category, low, high = rng.choice(CATEGORIES)
        channel = weighted_choice(rng, CHANNELS)

        quantity = rng.choices([1, 2, 3, 4, 5], weights=[55, 25, 12, 5, 3])[0]
        unit_price = rng.uniform(low, high)
        amount = round(unit_price * quantity, 2)
        customer_id = f"C{rng.randint(1, customers):04d}"
        is_refund = 1 if rng.random() < 0.035 else 0

        rows.append(
            [
                f"O{order_number:06d}",
                order_date.isoformat(),
                region,
                category,
                channel,
                quantity,
                amount,
                customer_id,
                is_refund,
            ]
        )

    header = [
        "order_id",
        "order_date",
        "region",
        "category",
        "channel",
        "quantity",
        "amount",
        "customer_id",
        "is_refund",
    ]
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)

    print(f"已生成 {output}：{len(rows)} 行")


if __name__ == "__main__":
    main()
