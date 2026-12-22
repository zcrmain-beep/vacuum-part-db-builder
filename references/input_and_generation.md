# 输入清单、自动分类与接口映射

## 支持生成的表

- IO
- EtherCAT
- CoolingWater
- Part
- PartData
- PartCommand
- EventDef
- ProcessDef
- Parameter

## 输入文件

以 `assets/input.example.json` 为模板，包含：

- `project`：项目名。
- `io`：IO 点列表。
- `parts`：各腔体部件列表，也可以包含 EtherCAT 和 CoolingWater 类别。
- `process_channels`：过程记录通道。
- `parameters`：系统参数。

最简部件只需要：

```json
{"Location": "C1", "Name": "M11", "Interlock": ""}
```

可选覆盖项：

- `category`：明确部件类别，优先于名称推断。
- `Id`：指定部件 Id，不指定则按 Part_State 编号。
- `data`：覆盖该部件的数据模板。
- `commands`：覆盖该部件的命令模板。
- `alarm`：覆盖报警模板；设为 null 可取消默认报警。
- `evidence`：图纸、IO 或其他来源依据。

## 名称推断顺序

1. 显式 `category`。
2. 项目配置 `category_overrides`。
3. Sensor/PE → sensor。
4. MFC → flow_controller。
5. M 加 `_A`、`_NIO`、`_ITO` 等阴极后缀 → cathode_rotation。
6. 项目配置 `dd_motor_names` 或 DD 前缀 → dd_motor。
7. 其他 M+数字 → transfer_servo。
8. DV → door_valve。
9. IGV/CGV/SVV/AVV/VV/RV/FV/MV/GV → valve。
10. CA/DC/BP/TP/CP → cathode_combined、dc_power、pump_set、turbo_pump、cryo_pump。
11. PCG/PG/IG/CG → vacuum_gauge。
12. 其余 → generic。

EtherCAT 和 CoolingWater 需要显式 category，避免仅凭名字误分类。

## 电机模板不等于全部 RW

- 实际速度、位置、实际扭矩、错误码默认 R。
- 只有模板或自定义数据明确为 RW 时才生成 RW。
- RW 数据必须同时具备实际值 Node 和设定值 SetNode。
- SetNode 与 Node 使用相同下标，数组由项目配置决定。
- 按钮只由对应部件模板生成，Sensor 默认无按钮。

## 编号分配

生成器从现有数据库中查找各接口已用下标，从最小空闲号开始分配：

- Part.Id ↔ Part_State[n]
- PartCommand.Id ↔ Part_Command[n] ↔ Part_Command_En[n]
- PartData.Id ↔ Part_Data1[n] 或 Part_Data2[n]+项目偏移
- EventDef.Id ↔ EQ_Alarm1[n]
- IO.Id ↔ EQ_IO[n]
- ProcessDef.Id ↔ EQ_Process[n]
- Parameter.Id ↔ EQ_Parameter1[n]

EtherCAT 和 CoolingWater 的 Id 按当前表最大 Id 递增。

## PLC 接口映射

以 `assets/engineering_map.example.json` 为模板，可填写：

- `io.<点号>.address`
- `parts.<Location.Name>.part_state`
- `parts.<Location.Name>.data.<数据名>`
- `parts.<Location.Name>.set_data.<数据名>`
- `parts.<Location.Name>.commands.<命令名>`
- `parts.<Location.Name>.alarm`
- `process_channels.<通道名>.address`
- `parameters.<参数名>.address`

映射中的 `evidence.plc` 用于记录实际工程出处。

## 两种生成结果

### 未提供完整映射

- 生成完整候选计划和预览。
- 候选编号已分配，但操作标为 `needs_plc_mapping`。
- `generation.ready_to_apply=false`。
- 即使把 reviewed 改为 true，写库脚本仍拒绝执行。

### 提供完整映射

- 所有操作标为 ready。
- `generation.ready_to_apply=true`。
- 仍需人工审阅预览并把 reviewed 改为 true，才会写入新数据库副本。

## 命令

```bash
python scripts/generate_plan.py source.db input.json \
  --config project_config.json \
  --templates component_templates.json \
  --engineering-map engineering_map.json \
  --output plan.json \
  --preview preview.md
```

不提供 `--engineering-map` 时，输出的是待接入预览，不是可直接写库的最终结果。
