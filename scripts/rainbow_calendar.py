"""Validate the brief and print a Monday-first proof for the rainbow calendar."""
import argparse
import calendar
import json
from pathlib import Path

from render_calendar_card import WEEKDAYS, validate_data

MONTHS = "January February March April May June July August September October November December".split()


def proof(data):
    year, month, name, labels, kinds = validate_data(data)
    if not 1000 <= year <= 9999 or name != MONTHS[month - 1]:
        raise ValueError("Check year and English month")
    if not kinds.keys() <= labels.keys() or set(kinds.values()) - {"festival", "solar_term", "lunar"}:
        raise ValueError("Unknown date or kind")
    if "days" in data:
        seen = set()
        for item in data["days"]:
            day = item["day"]
            if type(day) is not int or day not in labels or day in seen:
                raise ValueError(f"Unexpected date {day}")
            if item["weekday"] != calendar.weekday(year, month, day) or item["label"] != labels[day]:
                raise ValueError(f"Inconsistent weekday or label on {day}")
            if "lunar_day" in item:
                lunar = item["lunar_month"] if item["lunar_day"] == "初一" else item["lunar_day"]
                festival, term = item.get("festival"), item.get("solar_term")
                if festival and term and item.get("festival_type") not in {"solar", "traditional"}:
                    raise ValueError(f"Specify festival_type on {day}: solar or traditional")
                if term and (not festival or item.get("festival_type") == "solar"):
                    label, kind = term, "solar_term"
                elif festival:
                    label, kind = festival, "festival"
                else:
                    label, kind = lunar, "lunar"
                if labels[day] != label or kinds.get(day, "lunar") != kind:
                    raise ValueError(f"Check holiday, solar term or lunar label on {day}")
            seen.add(day)
        if seen != labels.keys():
            raise ValueError("Incomplete daily records")

    weeks = calendar.Calendar(0).monthdayscalendar(year, month)
    rows = []
    for week in weeks:
        row = []
        for col, day in enumerate(week):
            if not day:
                row.append(None)
                continue
            color = {"solar_term": "绿", "festival": "红"}.get(kinds.get(day), "红" if col == 6 else "棕")
            row.append((day, labels[day], color))
        rows.append(row)
    return f"{name.upper()} {year}", rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    title, rows = proof(json.loads(args.data.read_text(encoding="utf-8-sig")))
    print(title)
    print(" | ".join(WEEKDAYS))
    for row in rows:
        print(" | ".join("%d/%s(%s)" % cell if cell else "空" for cell in row))


if __name__ == "__main__":
    main()
