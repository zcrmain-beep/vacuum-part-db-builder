#!/usr/bin/env python3
import argparse
import collections
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_plan import render


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def part_key(part):
    return f'{part["Location"]}.{part["Name"]}'


def infer_category(part, config):
    if part.get("category"):
        return part["category"]
    name = part["Name"]
    lower = name.lower()
    overrides = config.get("category_overrides", {})
    if name in overrides:
        return overrides[name]
    if lower.startswith("sensor") or lower.startswith("pe"):
        return "sensor"
    if lower.startswith("mfc"):
        return "flow_controller"
    if re.match(r"m\d.*_(a|nio|ito)$", lower):
        return "cathode_rotation"
    if name in config.get("dd_motor_names", []) or lower.startswith("dd"):
        return "dd_motor"
    if re.match(r"m\d", lower):
        return "transfer_servo"
    if lower.startswith("dv"):
        return "door_valve"
    if lower.startswith(("igv", "cgv", "svv", "avv", "vv", "rv", "fv", "mv", "gv")):
        return "valve"
    if lower.startswith("ca"):
        return "cathode_combined"
    if lower.startswith("dc"):
        return "dc_power"
    if lower.startswith("bp"):
        return "pump_set"
    if lower.startswith("tp"):
        return "turbo_pump"
    if lower.startswith("cp"):
        return "cryo_pump"
    if lower.startswith(("pcg", "pg", "ig", "cg")):
        return "vacuum_gauge"
    return "generic"


class Allocator:
    def __init__(self, database):
        self.used = collections.defaultdict(set)
        self.max_ids = collections.defaultdict(lambda: -1)
        if not database:
            return
        connection = sqlite3.connect(str(database))
        queries = {
            "Part": "SELECT Id, Node FROM Part",
            "PartData": "SELECT Id, Node FROM PartData",
            "PartCommand": "SELECT Id, Node FROM PartCommand",
            "EventDef": "SELECT Id, Address FROM EventDef",
            "IO": "SELECT Id, Address FROM IO",
            "ProcessDef": "SELECT Id, Address FROM ProcessDef",
            "Parameter": "SELECT Id, Address FROM Parameter",
            "EtherCAT": "SELECT Id FROM EtherCAT",
            "CoolingWater": "SELECT Id FROM CoolingWater"
        }
        arrays = {
            "Part": "Part_State",
            "PartCommand": "Part_Command",
            "EventDef": "EQ_Alarm1",
            "IO": "EQ_IO",
            "ProcessDef": "EQ_Process",
            "Parameter": "EQ_Parameter1"
        }
        for table, sql in queries.items():
            try:
                rows = list(connection.execute(sql))
            except sqlite3.Error:
                continue
            for row in rows:
                self.max_ids[table] = max(self.max_ids[table], int(row[0]))
                if table == "PartData":
                    match = re.match(r"(Part_Data[12])\[(\d+)\]", row[1] or "")
                    if match:
                        self.used[(table, match.group(1))].add(int(match.group(2)))
                elif table in arrays:
                    match = re.search(r"\[(\d+)\]", row[1] or "")
                    if match:
                        self.used[(table, arrays[table])].add(int(match.group(1)))
        connection.close()

    def allocate(self, table, array):
        index = 0
        while index in self.used[(table, array)]:
            index += 1
        self.used[(table, array)].add(index)
        return index

    def reserve(self, table, array, index):
        self.used[(table, array)].add(int(index))
        return int(index)

    def next_id(self, table):
        self.max_ids[table] += 1
        return self.max_ids[table]


def evidence_for(item, mapping, ready):
    evidence = dict(item.get("evidence", {}))
    evidence.update(mapping.get("evidence", {}))
    if not evidence:
        evidence["review_note"] = "由输入清单生成"
    if not ready:
        evidence["review_note"] = "候选编号已分配，写入前必须补 PLC 接口映射"
    return evidence


def operation(table, values, status, evidence, source_key):
    return {
        "action": "insert",
        "table": table,
        "status": status,
        "source_key": source_key,
        "values": values,
        "evidence": evidence
    }


def generate(database, source, config, templates, engineering_map):
    allocator = Allocator(database)
    operations = []
    category_counts = collections.Counter()
    offsets = config.get("part_data_id_offsets", {"Part_Data1": 0, "Part_Data2": 250})
    default_array = config.get("default_data_array", "Part_Data1")
    set_array = config.get("default_set_data_array", "Part_Data_Set1")

    for item in source.get("io", []):
        name = item["Name"]
        mapping = engineering_map.get("io", {}).get(name, {})
        ready = "address" in mapping
        index = mapping.get("address") if ready else allocator.allocate("IO", "EQ_IO")
        allocator.reserve("IO", "EQ_IO", index)
        values = dict(item)
        values["Id"] = item.get("Id", index)
        values["Address"] = f"EQ_IO[{index}]"
        values.setdefault("English", f'{name}_{item.get("Chinese", "")}')
        values.setdefault("Des", item.get("Chinese", ""))
        operations.append(operation("IO", values, "ready" if ready else "needs_plc_mapping",
                                    evidence_for(item, mapping, ready), name))

    for item in source.get("parts", []):
        name = item["Name"]
        location = item["Location"]
        key = part_key(item)
        category = infer_category(item, config)
        category_counts[category] += 1
        mapping = engineering_map.get("parts", {}).get(key, {})

        if category == "ethercat":
            values = {
                "Id": item.get("Id", allocator.next_id("EtherCAT")),
                "Location": location,
                "Name": name,
                "Des": item.get("Des", name)
            }
            operations.append(operation("EtherCAT", values, "ready",
                                        evidence_for(item, mapping, True), key))
            continue
        if category == "cooling_water":
            values = {
                "Id": item.get("Id", allocator.next_id("CoolingWater")),
                "Name": name,
                "Chinese": item.get("Chinese", name),
                "Location": location
            }
            operations.append(operation("CoolingWater", values, "ready",
                                        evidence_for(item, mapping, True), key))
            continue

        template = templates[category]
        state_ready = "part_state" in mapping
        state_index = mapping.get("part_state") if state_ready else allocator.allocate("Part", "Part_State")
        allocator.reserve("Part", "Part_State", state_index)
        part_id = item.get("Id", state_index)
        values = {
            "Id": part_id,
            "Location": location,
            "Name": name,
            "Node": f"Part_State[{state_index}]",
            "Interlock": item.get("Interlock", "")
        }
        operations.append(operation("Part", values, "ready" if state_ready else "needs_plc_mapping",
                                    evidence_for(item, mapping, state_ready), key))

        data_items = item.get("data", template["data"])
        for data in data_items:
            data_name = data["Name"]
            array = data.get("array", default_array)
            data_map = mapping.get("data", {})
            ready = data_name in data_map
            index = data_map.get(data_name) if ready else allocator.allocate("PartData", array)
            allocator.reserve("PartData", array, index)
            set_node = ""
            if data["Type"] == "RW":
                set_map = mapping.get("set_data", {})
                set_ready = data_name in set_map
                set_index = set_map.get(data_name, index)
                set_node = f"{set_array}[{set_index}]"
                ready = ready and set_ready
            values = {
                "Id": index + int(offsets[array]),
                "PartId": part_id,
                "Name": data_name,
                "Type": data["Type"],
                "Node": f"{array}[{index}]",
                "SetNode": set_node,
                "Min": data.get("Min", 0),
                "Max": data.get("Max", 0),
                "Unit": data.get("Unit", ""),
                "Chinese": data.get("Chinese", data_name)
            }
            operations.append(operation("PartData", values, "ready" if ready else "needs_plc_mapping",
                                        evidence_for(item, mapping, ready), f"{key}/{data_name}"))

        commands = item.get("commands", template["commands"])
        for command in commands:
            command_name = command["Command"]
            command_map = mapping.get("commands", {})
            ready = command_name in command_map
            index = command_map.get(command_name) if ready else allocator.allocate("PartCommand", "Part_Command")
            allocator.reserve("PartCommand", "Part_Command", index)
            values = {
                "Id": index,
                "PartId": part_id,
                "Command": command_name,
                "Node": f"Part_Command[{index}]",
                "EnableNode": f"Part_Command_En[{index}]",
                "Chinese": command.get("Chinese", command_name),
                "Info": command.get("Info", "")
            }
            operations.append(operation("PartCommand", values, "ready" if ready else "needs_plc_mapping",
                                        evidence_for(item, mapping, ready), f"{key}/{command_name}"))

        alarm = item.get("alarm", template["alarm"])
        if alarm:
            ready = "alarm" in mapping
            index = mapping.get("alarm") if ready else allocator.allocate("EventDef", "EQ_Alarm1")
            allocator.reserve("EventDef", "EQ_Alarm1", index)
            values = {
                "Id": index,
                "Name": alarm["en"].format(location=location, name=name),
                "Priority": item.get("priority", config.get("default_event_priority", 7)),
                "Address": f"EQ_Alarm1[{index}]",
                "Message": alarm["zh"].format(location=location, name=name)
            }
            operations.append(operation("EventDef", values, "ready" if ready else "needs_plc_mapping",
                                        evidence_for(item, mapping, ready), f"{key}/alarm"))

    for item in source.get("process_channels", []):
        name = item["Name"]
        mapping = engineering_map.get("process_channels", {}).get(name, {})
        ready = "address" in mapping
        index = mapping.get("address") if ready else allocator.allocate("ProcessDef", "EQ_Process")
        allocator.reserve("ProcessDef", "EQ_Process", index)
        values = dict(item)
        values["Id"] = item.get("Id", index)
        values["Address"] = f"EQ_Process[{index}]"
        operations.append(operation("ProcessDef", values, "ready" if ready else "needs_plc_mapping",
                                    evidence_for(item, mapping, ready), name))

    for item in source.get("parameters", []):
        name = item["Name"]
        mapping = engineering_map.get("parameters", {}).get(name, {})
        ready = "address" in mapping
        index = mapping.get("address") if ready else allocator.allocate("Parameter", "EQ_Parameter1")
        allocator.reserve("Parameter", "EQ_Parameter1", index)
        values = dict(item)
        values["Id"] = item.get("Id", index)
        values["Address"] = f"EQ_Parameter1[{index}]"
        operations.append(operation("Parameter", values, "ready" if ready else "needs_plc_mapping",
                                    evidence_for(item, mapping, ready), name))

    unresolved = [
        {"source_key": op["source_key"], "table": op["table"], "reason": "缺少 PLC 接口映射"}
        for op in operations if op["status"] != "ready"
    ]
    table_counts = collections.Counter(op["table"] for op in operations)
    plan = {
        "project": source.get("project", config.get("project", "")),
        "reviewed": False,
        "allow_delete": False,
        "generation": {
            "ready_to_apply": not unresolved,
            "operation_count": len(operations),
            "ready_count": len(operations) - len(unresolved),
            "unresolved_count": len(unresolved),
            "categories": dict(category_counts),
            "tables": dict(table_counts)
        },
        "operations": operations,
        "unresolved": unresolved
    }
    return plan


def main():
    parser = argparse.ArgumentParser(description="由 IO 和部件清单生成数据库变更计划")
    parser.add_argument("database", help="现有 SQLite 数据库；没有数据时可给不存在路径")
    parser.add_argument("input", help="输入 JSON")
    parser.add_argument("--config", required=True)
    parser.add_argument("--templates", required=True)
    parser.add_argument("--engineering-map")
    parser.add_argument("--output", required=True)
    parser.add_argument("--preview")
    args = parser.parse_args()
    database = Path(args.database) if Path(args.database).exists() else None
    source = load(args.input)
    config = load(args.config)
    templates = load(args.templates)
    engineering_map = load(args.engineering_map) if args.engineering_map else {}
    plan = generate(database, source, config, templates, engineering_map)
    Path(args.output).write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.preview:
        Path(args.preview).write_text(render(plan), encoding="utf-8")
    print(json.dumps(plan["generation"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
