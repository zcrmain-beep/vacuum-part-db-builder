#!/usr/bin/env python3
import argparse
import json
import sqlite3
from pathlib import Path

KEYS = {"Part": "Id", "PartData": "Id", "PartCommand": "Id", "EventDef": "Id", "IO": "Name"}


def load(path):
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    tables = {}
    for (table,) in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ):
        columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
        key = KEYS.get(table, "rowid")
        if key not in columns:
            key = columns[0]
        records = {}
        for row in connection.execute(f'SELECT rowid AS __rowid__, * FROM "{table}"'):
            item = dict(row)
            identity = str(item[key])
            item.pop("__rowid__", None)
            records[identity] = item
        tables[table] = {"key": key, "records": records}
    connection.close()
    return tables


def compare(before_path, after_path):
    before = load(before_path)
    after = load(after_path)
    result = {"before": str(before_path), "after": str(after_path), "tables": {}}
    for table in sorted(set(before) | set(after)):
        old = before.get(table, {"key": KEYS.get(table, "rowid"), "records": {}})
        new = after.get(table, {"key": KEYS.get(table, "rowid"), "records": {}})
        old_rows = old["records"]
        new_rows = new["records"]
        added = sorted(set(new_rows) - set(old_rows))
        removed = sorted(set(old_rows) - set(new_rows))
        changed = []
        for key in sorted(set(old_rows) & set(new_rows)):
            if old_rows[key] == new_rows[key]:
                continue
            fields = {}
            for column in sorted(set(old_rows[key]) | set(new_rows[key])):
                old_value = old_rows[key].get(column)
                new_value = new_rows[key].get(column)
                if old_value != new_value:
                    fields[column] = {"before": old_value, "after": new_value}
            changed.append({"key": key, "fields": fields})
        if added or removed or changed or old["key"] != new["key"]:
            result["tables"][table] = {
                "key": new["key"],
                "added": added,
                "removed": removed,
                "changed": changed,
                "summary": {
                    "added": len(added),
                    "removed": len(removed),
                    "changed": len(changed)
                }
            }
    result["summary"] = {
        "changed_tables": len(result["tables"]),
        "added": sum(x["summary"]["added"] for x in result["tables"].values()),
        "removed": sum(x["summary"]["removed"] for x in result["tables"].values()),
        "changed": sum(x["summary"]["changed"] for x in result["tables"].values())
    }
    return result


def markdown(report):
    lines = ["# 数据库修改前后对比", "", "| 表 | 新增 | 删除 | 修改 |", "|---|---:|---:|---:|"]
    for table, info in report["tables"].items():
        summary = info["summary"]
        lines.append(f'| {table} | {summary["added"]} | {summary["removed"]} | {summary["changed"]} |')
    summary = report["summary"]
    lines.extend(["", f'合计：新增 {summary["added"]}，删除 {summary["removed"]}，修改 {summary["changed"]}。', ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="逐行比较两个 SQLite 数据库")
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--output")
    parser.add_argument("--markdown")
    args = parser.parse_args()
    report = compare(Path(args.before), Path(args.after))
    text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    if args.markdown:
        Path(args.markdown).write_text(markdown(report), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
