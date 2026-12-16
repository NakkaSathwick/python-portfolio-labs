"""Offline cloud cost reporting for a single billing currency."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

MONTH = r"[0-9]{4}-(?:0[1-9]|1[0-2])"
AMOUNT = r"[0-9]{1,12}(?:\.[0-9]{1,2})?"
FIELDS = {"date", "service", "cost"}
MAX_SERVICE_LENGTH = 100


def money(cents: int) -> str:
    return f"{Decimal(cents) / 100:.2f}"


def cents(value: str) -> int:
    if not re.fullmatch(AMOUNT, value):
        raise ValueError("cost must be a nonnegative amount with up to two decimal places")
    return int(Decimal(value) * 100)


def period(value: str) -> str:
    if not re.fullmatch(MONTH, value) or value.startswith("0000-"):
        raise argparse.ArgumentTypeError("use a month in YYYY-MM format")
    return value


def budget_amount(value: str) -> int:
    try:
        return cents(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def read_costs(path: Path) -> dict[str, Counter[str]]:
    totals: dict[str, Counter[str]] = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(FIELDS) or set(headers) != FIELDS:
            raise ValueError("expected exactly these CSV columns: date,service,cost")
        for row in reader:
            try:
                if None in row or any(row[key] is None for key in FIELDS):
                    raise ValueError("row does not have three columns")
                raw_date = row["date"].strip()
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_date):
                    raise ValueError("date must be YYYY-MM-DD")
                month = date.fromisoformat(raw_date).isoformat()[:7]
                service = row["service"].strip()
                if not service or len(service) > MAX_SERVICE_LENGTH or not service.isprintable():
                    raise ValueError("service must be 1–100 printable characters")
                totals.setdefault(month, Counter())[service] += cents(row["cost"].strip())
            except ValueError as exc:
                raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    if not totals:
        raise ValueError("CSV contains no usage rows")
    return totals


def report(totals: dict[str, Counter[str]], month: str, baseline: str | None, budget: int | None) -> dict:
    current = totals.get(month)
    if current is None:
        raise ValueError(f"no billing rows for {month}")
    previous = totals.get(baseline) if baseline else None
    if baseline and previous is None:
        raise ValueError(f"no billing rows for comparison month {baseline}")
    total = current.total()
    previous_total = previous.total() if previous is not None else None
    items = []
    for key in sorted(current.keys() | (previous.keys() if previous is not None else set()),
                      key=lambda key: (-current[key], key.casefold(), key)):
        item = {"name": key, "cost": money(current[key])}
        if previous is not None:
            item.update(baseline_cost=money(previous[key]), change=money(current[key] - previous[key]))
        items.append(item)
    return {
        "month": month,
        "total": money(total),
        "compare_to": baseline,
        "baseline_total": money(previous_total) if previous_total is not None else None,
        "change": money(total - previous_total) if previous_total is not None else None,
        "budget": money(budget) if budget is not None else None,
        "over_budget": total > budget if budget is not None else None,
        "remaining_budget": money(budget - total) if budget is not None else None,
        "services": items,
    }


def render(data: dict) -> str:
    lines = [f"Cloud cost report | {data['month']}", f"Total: {data['total']}"]
    if data["compare_to"]:
        lines.append(f"Compared with {data['compare_to']}: {data['baseline_total']} "
                     f"(change {Decimal(data['change']):+.2f})")
    if data["budget"] is not None:
        state = "OVER BUDGET" if data["over_budget"] else "Within budget"
        lines.append(f"{state}: limit {data['budget']}, remaining {data['remaining_budget']}")
    lines.extend(["", "Service breakdown"])
    for item in data["services"]:
        change = f" ({Decimal(item['change']):+.2f})" if "change" in item else ""
        lines.append(f"  {item['name']}: {item['cost']}{change}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--month", type=period, help="report month; defaults to latest in the file")
    parser.add_argument("--compare-to", type=period, help="optional baseline month")
    parser.add_argument("--budget", type=budget_amount, help="inclusive budget limit")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--fail-on-budget", action="store_true", help="return exit code 2 if over budget")
    args = parser.parse_args(argv)
    if args.fail_on_budget and args.budget is None:
        parser.error("--fail-on-budget requires --budget")
    try:
        totals = read_costs(args.csv_file)
        data = report(totals, args.month or max(totals), args.compare_to, args.budget)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(data, indent=2) if args.format == "json" else render(data))
    return 2 if args.fail_on_budget and data["over_budget"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
