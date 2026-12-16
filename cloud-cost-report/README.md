# Cloud Cost Report

An offline Python CLI for a small cloud operations team reviewing monthly spend. It aggregates synthetic billing CSV records into a service breakdown, compares two months, and flags a budget overrun. No cloud accounts, credentials, third-party packages, or network requests are needed.

## Try it on Windows

Open PowerShell in this folder with Python 3.11 or later installed:

```powershell
py -3 cloud_cost.py demo/usage.csv --month 2026-11 --compare-to 2026-10 --budget 95
py -3 cloud_cost.py demo/usage.csv --compare-to 2026-10 --budget 90 --format json
py -3 -m unittest discover -s tests -v
```

On macOS or Linux, replace `py -3` with `python3`. The first command reports November spend of **90.05**, up **18.30** from October, with **4.95** of budget remaining. Omitting `--month` selects the latest month in the input file.

## CSV contract

| Column | Meaning |
| --- | --- |
| `date` | Billing date in `YYYY-MM-DD` form |
| `service` | Service label used to group rows (case-sensitive) |
| `cost` | Nonnegative monetary amount; at most two decimal places |

Use UTF-8 CSV with these three headers, one row per cost item, and the same currency throughout. The included fixture is fictional. Calculations use integer cents, so exact budget boundaries do not drift. A service omitted from one month is treated as zero for its comparison, but an entirely missing month is reported as an error.

Use `--format json` for machine-readable output and `--fail-on-budget` with `--budget` for an automation gate. JSON uses strings for exact monetary decimals. Exit codes: **0** valid report (including overruns unless gating is on); **1** file or data error; **2** gated budget overrun or invalid CLI arguments.

### Scope

This is a portfolio project, not a live cloud billing platform. It does not estimate unbilled spend, convert currencies, consider credits or refunds, or interpret a provider's invoice schema. A real export would need to be mapped to this schema first.
