#!/usr/bin/env python3
import argparse
import collections
import json
from pathlib import Path


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("|", "\\|")


def render(plan):
    operations = plan.get("operations", [])
    counts = collections.Counter((op.get("table"), op.get("action")) for op in operations)
    lines = [
        "# 数据库变更预览",
        "",
        f'项目：{plan.get("project", "")}',
        f'已审阅：**{plan.get("reviewed", False)}**',
        f'允许删除：**{plan.get("allow_delete", False)}**',
        "",
        "## 操作统计",
        "",
        "| 表 | 动作 | 数量 |",
        "|---|---|---:|"
    ]
    for (table, action), count in sorted(counts.items()):
        lines.append(f"| {table} | {action} | {count} |")
    if plan.get("generation"):
        generation = plan["generation"]
        lines.extend([
            "",
            "## 生成状态",
            "",
            f'- 可操作：{generation.get("ready_count", 0)}',
            f'- 待 PLC 接入：{generation.get("unresolved_count", 0)}',
            f'- 全部可写库：{generation.get("ready_to_apply", False)}',
            ""
        ])
    lines.extend([
        "",
        "## 操作明细",
        "",
        "| 序号 | 动作 | 表 | 状态 | 条件 | 内容 | 依据 |",
        "|---:|---|---|---|---|---|---|"
    ])
    for index, op in enumerate(operations, 1):
        lines.append(
            f'| {index} | {op.get("action", "")} | {op.get("table", "")} '
            f'| {op.get("status", "ready")} '
            f'| {compact(op.get("where", {}))} | {compact(op.get("values", {}))} '
            f'| {compact(op.get("evidence", {}))} |'
        )
    if plan.get("unresolved"):
        lines.extend(["", "## 待 PLC 接入项", ""])
        for item in plan["unresolved"]:
            lines.append(f'- {item["source_key"]} → {item["table"]}：{item["reason"]}')
    lines.extend([
        "",
        "## 写入限制",
        "",
        "- reviewed=false 时只允许预览。",
        "- 写入前必须人工审阅本预览并检查缺失接口。",
        "- allow_delete=false 时删除操作会被拒绝。",
        ""
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="把数据库变更计划渲染为 Markdown 预览")
    parser.add_argument("plan")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    Path(args.output).write_text(render(plan), encoding="utf-8")
    print(f'已生成预览：{args.output}，操作数：{len(plan.get("operations", []))}')


if __name__ == "__main__":
    main()
