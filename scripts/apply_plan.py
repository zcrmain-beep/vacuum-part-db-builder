#!/usr/bin/env python3
import argparse
import collections
import json
import re
import shutil
import sqlite3
from pathlib import Path

REQUIRED = {
    "Part": ("Id", "Location", "Name", "Node"),
    "PartData": ("Id", "PartId", "Name", "Type", "Node"),
    "PartCommand": ("Id", "PartId", "Command", "Node", "EnableNode"),
    "EventDef": ("Id", "Name", "Priority", "Address", "Message"),
    "IO": ("Id", "Name", "Type", "Location", "Module", "Address"),
    "EtherCAT": ("Id", "Location", "Name", "Des"),
    "CoolingWater": ("Id", "Name", "Chinese", "Location"),
    "ProcessDef": ("Id", "Name", "Group", "DataType", "Address", "Unit", "Des"),
    "Parameter": ("Id", "Name", "Unit", "Address", "Value", "Location", "Type", "DefaultValue", "MinValue", "MaxValue")
}
CJK = re.compile(r"[\u4e00-\u9fff]")


def interface(value, expected_prefix=None):
    match = re.match(r"([A-Za-z0-9_]+)\[(\d+)\]$", value or "")
    if not match:
        raise ValueError(f"接口格式错误：{value!r}")
    array, index = match.group(1), int(match.group(2))
    if expected_prefix and array != expected_prefix:
        raise ValueError(f"接口应为 {expected_prefix}[n]，实际为 {value!r}")
    return array, index


def quote(identifier):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", identifier):
        raise ValueError(f"非法 SQL 标识符：{identifier!r}")
    return f'"{identifier}"'


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_evidence(operation):
    evidence = operation.get("evidence")
    if not isinstance(evidence, dict):
        raise ValueError("每个操作都必须有 evidence 对象")
    useful = ("drawing", "plc", "io", "review_note")
    if not any(str(evidence.get(key, "")).strip() for key in useful):
        raise ValueError("evidence 至少填写 drawing、plc、io、review_note 中的一项")


def validate_part_id(connection, table, values):
    if table not in ("PartData", "PartCommand"):
        return
    part_id = values.get("PartId")
    row = connection.execute("SELECT Name FROM Part WHERE Id=?", (part_id,)).fetchone()
    if row is None:
        raise ValueError(f"{table}.PartId={part_id} 在 Part 中不存在")
    if table == "PartCommand" and (row[0] or "").lower().startswith("sensor"):
        raise ValueError(f"Sensor 部件 {row[0]} 不允许生成输出命令")


def validate_alignment(table, values, config):
    if table == "Part":
        _, index = interface(values["Node"], "Part_State")
        if index != values["Id"]:
            raise ValueError(f'Part.Id={values["Id"]} 与 Node={values["Node"]} 不对齐')
    elif table == "PartData":
        array, index = interface(values["Node"])
        offsets = config.get("part_data_id_offsets", {"Part_Data1": 0, "Part_Data2": 250})
        if array not in offsets:
            raise ValueError(f"项目配置缺少 {array} 的 Id 偏移")
        expected = index + int(offsets[array])
        if values["Id"] != expected:
            raise ValueError(f'PartData.Id={values["Id"]} 应为 {expected}，Node={values["Node"]}')
        if values["Type"] not in ("R", "RW"):
            raise ValueError(f'PartData.Type 只允许 R/RW，实际为 {values["Type"]!r}')
        if values["Type"] == "RW" and not str(values.get("SetNode", "")).strip():
            raise ValueError("RW 数据必须填写真实 SetNode")
        if values["Type"] == "RW":
            _, set_index = interface(values["SetNode"])
            if set_index != index:
                raise ValueError("RW 数据的 SetNode 下标必须与 Node 下标一致")
    elif table == "PartCommand":
        _, node_index = interface(values["Node"], "Part_Command")
        _, enable_index = interface(values["EnableNode"], "Part_Command_En")
        if node_index != values["Id"] or enable_index != values["Id"]:
            raise ValueError(f'PartCommand.Id={values["Id"]} 与命令或使能下标不对齐')
    elif table == "EventDef":
        _, index = interface(values["Address"], "EQ_Alarm1")
        if index != values["Id"]:
            raise ValueError(f'EventDef.Id={values["Id"]} 与 Address 不对齐')
        if config.get("enforce_bilingual_eventdef", True):
            if CJK.search(str(values["Name"])):
                raise ValueError("EventDef.Name 必须填英文，不能含中文")
            if not CJK.search(str(values["Message"])):
                raise ValueError("EventDef.Message 必须填中文")
    elif table == "IO":
        _, index = interface(values["Address"], "EQ_IO")
        if index != values["Id"]:
            raise ValueError(f'IO.Id={values["Id"]} 与 Address 不对齐')
    elif table == "ProcessDef":
        _, index = interface(values["Address"], "EQ_Process")
        if index != values["Id"]:
            raise ValueError(f'ProcessDef.Id={values["Id"]} 与 Address 不对齐')
    elif table == "Parameter":
        _, index = interface(values["Address"], "EQ_Parameter1")
        if index != values["Id"]:
            raise ValueError(f'Parameter.Id={values["Id"]} 与 Address 不对齐')


def schema(connection, table):
    return [row[1] for row in connection.execute(f'PRAGMA table_info({quote(table)})')]


def existing_row(connection, table, where):
    if not isinstance(where, dict) or len(where) != 1:
        raise ValueError("update/delete 的 where 必须只有一个条件")
    column, value = next(iter(where.items()))
    if column not in schema(connection, table):
        raise ValueError(f"{table} 没有条件字段 {column}")
    rows = list(connection.execute(
        f'SELECT * FROM {quote(table)} WHERE {quote(column)}=?', (value,)
    ))
    if len(rows) != 1:
        raise ValueError(f"{table} 条件 {where} 命中 {len(rows)} 行，必须恰好一行")
    return rows[0]


def validate_operation(connection, operation, config):
    action = operation.get("action")
    table = operation.get("table")
    if action not in ("insert", "update", "delete"):
        raise ValueError(f"不支持的动作：{action!r}")
    if table not in REQUIRED:
        raise ValueError(f"不支持的表：{table!r}")
    validate_evidence(operation)
    values = operation.get("values", {})
    if not isinstance(values, dict):
        raise ValueError("values 必须是对象")
    columns = schema(connection, table)
    unknown = set(values) - set(columns)
    if unknown:
        raise ValueError(f"{table} 存在未知字段：{sorted(unknown)}")

    if action == "insert":
        missing = [name for name in REQUIRED[table] if name not in values]
        if missing:
            raise ValueError(f"{table} 新增缺少字段：{missing}")
        merged = dict(values)
    else:
        current = existing_row(connection, table, operation.get("where"))
        if action == "delete":
            return
        if "Id" in values:
            raise ValueError("update 不允许修改 Id；需要换号时请明确执行删除和新增")
        if not values:
            raise ValueError("update 的 values 不能为空")
        merged = dict(current)
        merged.update(values)

    validate_part_id(connection, table, merged)
    if table not in ("EtherCAT", "CoolingWater"):
        validate_alignment(table, merged, config)


def apply_plan(source, output, plan, config, overwrite=False):
    if plan.get("reviewed") is not True:
        raise ValueError("计划 reviewed 不是 true，只允许预览，拒绝写库")
    operations = plan.get("operations")
    if not isinstance(operations, list) or not operations:
        raise ValueError("计划必须包含非空 operations 列表")
    if source.resolve() == output.resolve():
        raise ValueError("输出必须为新数据库副本，不能覆盖源文件")
    if output.exists() and not overwrite:
        raise FileExistsError(f"输出已存在：{output}；需要覆盖时显式使用 --overwrite")
    if any(op.get("action") == "delete" for op in operations) and not plan.get("allow_delete", False):
        raise ValueError("计划含 delete，但 allow_delete 不是 true")
    if plan.get("generation", {}).get("ready_to_apply") is False:
        raise ValueError("生成结果仍有待 PLC 接入项，拒绝写库")
    incomplete = [op.get("source_key", op.get("table")) for op in operations if op.get("status", "ready") != "ready"]
    if incomplete:
        raise ValueError(f"以下操作缺少 PLC 接口映射：{incomplete}")

    backup = Path(str(output) + ".source_backup")
    shutil.copy2(source, backup)
    shutil.copy2(source, output)
    connection = sqlite3.connect(str(output))
    connection.row_factory = sqlite3.Row
    counts = collections.Counter()
    try:
        connection.execute("BEGIN")
        for index, operation in enumerate(operations, 1):
            try:
                validate_operation(connection, operation, config)
                action = operation["action"]
                table = operation["table"]
                values = operation.get("values", {})
                if action == "insert":
                    columns = list(values)
                    placeholders = ",".join("?" for _ in columns)
                    connection.execute(
                        f'INSERT INTO {quote(table)} ({",".join(quote(c) for c in columns)}) '
                        f'VALUES ({placeholders})',
                        [values[column] for column in columns]
                    )
                elif action == "update":
                    where = operation["where"]
                    where_column, where_value = next(iter(where.items()))
                    assignments = ",".join(f'{quote(column)}=?' for column in values)
                    connection.execute(
                        f'UPDATE {quote(table)} SET {assignments} WHERE {quote(where_column)}=?',
                        list(values.values()) + [where_value]
                    )
                    if not values:
                        raise ValueError("update 的 values 不能为空")
                else:
                    where = operation["where"]
                    where_column, where_value = next(iter(where.items()))
                    connection.execute(
                        f'DELETE FROM {quote(table)} WHERE {quote(where_column)}=?',
                        (where_value,)
                    )
                counts[(table, action)] += 1
            except Exception as error:
                raise ValueError(f"第 {index} 个操作失败：{error}") from error
        connection.commit()
    except Exception:
        connection.rollback()
        connection.close()
        output.unlink(missing_ok=True)
        raise
    connection.close()

    report = {
        "source": str(source),
        "output": str(output),
        "source_backup": str(backup),
        "operations": [
            {"table": table, "action": action, "count": count}
            for (table, action), count in sorted(counts.items())
        ],
        "total": sum(counts.values())
    }
    report_path = Path(str(output) + ".apply_report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description="把已审阅的数据库变更计划写入新副本")
    parser.add_argument("database")
    parser.add_argument("plan")
    parser.add_argument("--config")
    parser.add_argument("--output", required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    plan = load_json(args.plan)
    config = load_json(args.config) if args.config else {}
    report = apply_plan(
        Path(args.database), Path(args.output), plan, config, args.overwrite
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
