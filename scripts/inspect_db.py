#!/usr/bin/env python3
import argparse
import collections
import json
import re
import sqlite3
from pathlib import Path

TABLES = ("Part", "PartData", "PartCommand", "EventDef", "IO")


def index_of(value):
    match = re.search(r"\[(\d+)\]", value or "")
    return int(match.group(1)) if match else None


def rows(cursor, sql):
    cursor.row_factory = sqlite3.Row
    return [dict(row) for row in cursor.execute(sql)]


def inspect_database(path):
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    report = {"database": str(path), "tables": {}, "checks": {}}
    existing = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )}
    for table in TABLES:
        if table not in existing:
            report["tables"][table] = {"exists": False}
            continue
        columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
        count = connection.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
        report["tables"][table] = {"exists": True, "columns": columns, "rows": count}

    checks = report["checks"]
    if "Part" in existing:
        mismatches = []
        nodes = collections.defaultdict(list)
        for row in connection.execute("SELECT Id, Location, Name, Node FROM Part"):
            if index_of(row["Node"]) != row["Id"]:
                mismatches.append({"Id": row["Id"], "Node": row["Node"]})
            nodes[row["Node"]].append(f'{row["Location"]}.{row["Name"]}')
        checks["part_id_state_alignment"] = {
            "mismatches": mismatches,
            "count": len(mismatches)
        }
        checks["part_duplicate_nodes"] = {
            key: value for key, value in nodes.items() if key and len(value) > 1
        }

    if "PartData" in existing:
        offsets = collections.Counter()
        orphans = []
        for row in connection.execute(
            "SELECT PartData.Id, PartData.PartId, PartData.Node, Part.Name "
            "FROM PartData LEFT JOIN Part ON PartData.PartId=Part.Id"
        ):
            match = re.match(r"(Part_Data[12])\[(\d+)\]", row["Node"] or "")
            if match:
                offsets[(match.group(1), row["Id"] - int(match.group(2)))] += 1
            if row["Name"] is None:
                orphans.append({"Id": row["Id"], "PartId": row["PartId"]})
        checks["part_data_id_offsets"] = [
            {"array": key[0], "id_minus_node_index": key[1], "rows": value}
            for key, value in sorted(offsets.items())
        ]
        checks["part_data_orphans"] = {"count": len(orphans), "rows": orphans}

    if "PartCommand" in existing:
        mismatches = []
        orphans = []
        for row in connection.execute(
            "SELECT PartCommand.Id, PartCommand.PartId, PartCommand.Node, "
            "PartCommand.EnableNode, Part.Name "
            "FROM PartCommand LEFT JOIN Part ON PartCommand.PartId=Part.Id"
        ):
            node_id = index_of(row["Node"])
            enable_id = index_of(row["EnableNode"])
            if node_id != row["Id"] or enable_id != row["Id"]:
                mismatches.append({
                    "Id": row["Id"],
                    "Node": row["Node"],
                    "EnableNode": row["EnableNode"]
                })
            if row["Name"] is None:
                orphans.append({"Id": row["Id"], "PartId": row["PartId"]})
        checks["part_command_alignment"] = {
            "mismatches": mismatches,
            "count": len(mismatches)
        }
        checks["part_command_orphans"] = {"count": len(orphans), "rows": orphans}

    if "EventDef" in existing:
        mismatches = []
        for row in connection.execute("SELECT Id, Address FROM EventDef"):
            if index_of(row["Address"]) != row["Id"]:
                mismatches.append({"Id": row["Id"], "Address": row["Address"]})
        checks["event_def_alignment"] = {
            "mismatches": mismatches,
            "count": len(mismatches)
        }
    connection.close()
    return report


def markdown(report):
    lines = ["# 数据库检查报告", "", f'数据库：`{report["database"]}`', "", "## 表概况", "",
             "| 表 | 存在 | 行数 |", "|---|---|---:|"]
    for table, info in report["tables"].items():
        lines.append(f'| {table} | {info.get("exists", False)} | {info.get("rows", "-")} |')
    lines.extend(["", "## 检查结果", ""])
    for name, value in report["checks"].items():
        if isinstance(value, dict) and "count" in value:
            lines.append(f'- {name}: **{value["count"]}**')
        elif isinstance(value, dict):
            lines.append(f'- {name}: **{len(value)} 组**')
        else:
            lines.append(f'- {name}: `{json.dumps(value, ensure_ascii=False)}`')
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="检查真空部件 HMI SQLite 数据库")
    parser.add_argument("database")
    parser.add_argument("--output")
    parser.add_argument("--markdown")
    args = parser.parse_args()
    report = inspect_database(Path(args.database))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    if args.markdown:
        Path(args.markdown).write_text(markdown(report), encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
