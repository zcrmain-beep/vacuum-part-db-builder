---
name: vacuum-part-db-builder
description: Build and audit HMI SQLite databases from vacuum-system drawings, IO lists, PLC projects, and Sensor number maps. Use when adding or correcting valves, door valves, motors, Sensors, cathode power supplies, or cathode rotation motors in Part, PartData, PartCommand, EventDef, and IO tables; when mapping database records to PLC interfaces; or when checking duplicate nodes, dead addresses, and PartId links.
agent_created: true
---

# Vacuum Part DB Builder

## Overview

Build a traceable chain from physical device to database record:

`drawing identity → physical IO → PLC object/FB → Part.Id → PartData/PartCommand by PartId → PartState display → EventDef alarm`

Keep reusable rules in this skill and project-specific values in a project configuration file. Do not hardcode one project's chambers, node numbers, or names into the reusable workflow.

## Non-negotiable rules

1. Use drawings for device identity and Chinese names, IO lists for physical points, and PLC projects for actual interfaces.
2. Do not invent a device absent from the drawing or an interface absent from the PLC project.
3. Do not infer wiring or state addresses from comments, old database names, or component names alone.
4. Treat `Part.Id` as the component key. The Part table has no PartId column.
5. Link every PartData and PartCommand record through `PartId = Part.Id`.
6. Keep each record's own Id aligned with its engineering interface using the project numbering rules.
7. Treat Sensor display numbers as names, not automatically as Part.Id or Part_State indices.
8. Write EventDef.Name in English and EventDef.Message in Chinese with the same alarm meaning.
9. Generate a preview by default. Write only a reviewed plan to a new database copy; never silently overwrite the source.
10. Prove both intended changes and unchanged content after writing.

## Required inputs

Collect what is available before asking the user:

- Vacuum-system drawing or a device ledger exported from it.
- IO list.
- PLC project, preferably `.smc2` parsed with the project's SMC2 tooling.
- HMI SQLite database.
- Sensor `position ↔ HMI number` map when Sensors are present.
- Project configuration based on `assets/project_config.example.json`.

Ask only for facts that cannot be found in these sources.

## Workflow

### 1. Build the device ledger

Extract one row per physical device:

- drawing tag and page;
- Chinese name;
- location;
- component category;
- DI/DO points;
- Sensor HMI number where applicable.

Use `assets/devices.example.json` as the interchange format.

### 2. Map each device to the PLC

Follow this evidence chain:

1. Find physical DI/DO assignments.
2. Find where those variables are read or written.
3. Find the component object and FB instance.
4. Find actual Part_State, Part_Data, Part_Command, and ArrAlarm assignments.
5. Record drawing, IO, and PLC evidence for every proposed database operation.

Classify a device as `unresolved` when only its name matches. Do not auto-merge candidates.

### 3. Classify the component

Read `references/part_rules.md` and apply the correct category:

- normal valve;
- door valve;
- transfer/auxiliary servo;
- DD rotary motor;
- cathode rotation motor;
- cathode power/combined cathode/DC supply;
- Sensor.

Do not reuse a normal-valve or normal-servo template for door valves, DD motors, or cathode equipment.

### 4. Inspect the database

Run:

```bash
python scripts/inspect_db.py project.db --output inspection.json --markdown inspection.md
```

Review:

- table schemas and counts;
- Id/interface alignment;
- PartData array-specific offsets;
- PartId orphans;
- duplicate nodes;
- existing inconsistencies that must not be attributed to the new changes.

Read `references/database_schema.md` for field and numbering rules.

### 5. Create the change plan

Create JSON using `assets/plan.example.json`.

Rules:

- Start with `"reviewed": false`.
- Use `insert`, `update`, or explicitly reviewed `delete` operations.
- Give every operation evidence.
- Insert or update Part before dependent PartData/PartCommand records.
- Allocate unused engineering interface numbers before writing the plan.
- Preserve project-specific Part_Data2 Id offsets through the configuration.
- Leave unavailable data or commands absent instead of using zero or placeholder nodes.

### 6. Render the preview

Run:

```bash
python scripts/render_plan.py plan.json --output preview.md
```

Present the preview, unresolved devices, missing PLC interfaces, duplicates, and proposed deletions. Do not write the database at this stage.

### 7. Apply only a reviewed plan

After review, set `"reviewed": true` in the plan. Run:

```bash
python scripts/apply_plan.py project.db plan.json --config project_config.json --output project_updated.db
```

The script:

- refuses unreviewed plans;
- refuses an output path equal to the source;
- validates required fields, evidence, PartId links, Id/interface alignment, Sensor command restrictions, and bilingual EventDef text;
- refuses deletes unless the plan sets `"allow_delete": true`;
- preserves the source and creates a source backup beside the output;
- writes a JSON apply report.

### 8. Verify the result

Run:

```bash
python scripts/compare_db.py project.db project_updated.db --output diff.json --markdown diff.md
python scripts/inspect_db.py project_updated.db --output updated_inspection.json --markdown updated_inspection.md
```

Confirm:

- every PartData/PartCommand PartId resolves to Part.Id;
- every Node/Address has a real PLC mapping;
- every command has a real consumer and enable chain;
- every Sensor has no invented output command;
- EventDef Name is English and Message is Chinese;
- only intended rows changed.

## Resource guide

- `references/part_rules.md`: component categories and what each category may contain.
- `references/database_schema.md`: table fields, foreign keys, numbering, naming, and language rules.
- `references/engineering_mapping.md`: PLC evidence chain and unresolved cases.
- `assets/project_config.example.json`: project-specific numbering and naming configuration.
- `assets/devices.example.json`: device ledger format.
- `assets/plan.example.json`: reviewed-change plan format.

## Scope limits

This skill does not claim to infer missing PLC functionality. Drawing OCR, vector schematic extraction, and SMC2 parsing remain separate steps or skills. This skill consumes their results and makes the database mapping deterministic and auditable.
