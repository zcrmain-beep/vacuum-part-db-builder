# 数据库结构与编号规则

## 表关系

- Part.Id 是部件唯一编号；Part 表没有 PartId 列。
- PartData.PartId = Part.Id，表示数据归属。
- PartCommand.PartId = Part.Id，表示按钮归属。
- IO 和 EventDef 不通过 PartId 归属，分别对应物理点和报警接口。

## rowid

rowid 只是 SQLite 记录排列号，不承担部件业务含义。不要把 rowid 当成 Part.Id、PartId 或工程接口编号。

## Part

常见字段：Id、Location、Name、Node、Interlock。

- Id：部件唯一编号。
- Node：状态接口，当前项目类约定通常为 Part_State[Id]。
- Name：画面实际绑定名。
- Interlock：无明确工艺标识时留空。

不要因为两个 Part 的 Node 相同就自动合并或删除；先判断画面绑定和部件身份。

## PartData

常见字段：Id、PartId、Name、Type、Node、SetNode、Min、Max、Unit、Chinese。

- Id：数据接口编号，按数组和项目偏移规则对齐。
- PartId：所属 Part.Id。
- Type：R 或 RW。
- Node：Part_Data1[n] 或 Part_Data2[n]。
- SetNode：真实可写时的设定接口。
- Min/Max/Unit：有手册、工程或有效同类配置依据才填写。
- Chinese：中文数据名。

当前一类项目约定示例：Part_Data1[n] 使用 Id=n；Part_Data2[n] 使用 Id=250+n。该偏移必须进入项目配置，不得假定为所有项目通用。

## PartCommand

常见字段：Id、PartId、Command、Node、EnableNode、Chinese、Info。

- Id：命令编号。
- Node：Part_Command[Id]。
- EnableNode：Part_Command_En[Id]。
- PartId：所属 Part.Id。
- Command：英文命令词，如 Open、Close、FWD、STOP。
- Chinese：中文按钮名。

命令存在必须有完整消费链：HMI 命令 → 按钮转换 → 手动或工艺分支 → 部件命令。

## EventDef

常见字段：Id、Name、Priority、Address、Message。

- Id：与 EQ_Alarm1[Id] 对齐。
- Address：与 PLC ArrAlarm 对应的 EQ_Alarm1[n]。
- Name：英文报警名。
- Message：中文报警名。
- Name 与 Message 含义一致，不写“触发条件：……”。
- Priority：沿用同类有效配置。

显示别名和程序内部名可以不同，但 Address 必须继续指向真实报警接口。

## IO

常见字段：Id、Name、Type、Location、Module、Address、Chinese、English、Des。

按图纸、IO 表和工程实际点位填写，不由部件名称虚构。

## EtherCAT

常见字段：Id、Location、Name、Des。按实际分支器、耦合器或设备清单生成，Id 按当前表递增。

## CoolingWater

常见字段：Id、Name、Chinese、Location。按实际冷却水回路生成，不套部件数据或按钮模板。

## ProcessDef

常见字段：Id、Name、Group、DataType、Address、Unit、Min、Max、Des、Filter。Address=EQ_Process[Id]，用于过程记录和曲线通道。

## Parameter

常见字段：Id、Name、Unit、Address、Value、Location、Type、Chinese、English、DefaultValue、MinValue、MaxValue。Address=EQ_Parameter1[Id]，默认值和上下限必须来自项目要求或有效参考配置。

## IO 编号

IO.Id 与 Address=EQ_IO[Id] 对齐。Name、Type、Location、Module 按图纸和 IO 表，English 和 Des 不用于反推接线。

## 变更计划

统一格式见 assets/plan.example.json。

- reviewed=false：只能预览。
- reviewed=true：允许写入数据库副本。
- allow_delete=true：才允许 delete 操作。
- 每个操作必须有 evidence。
- 先写 Part，再写其 PartData 和 PartCommand。
- 默认输出新数据库，不覆盖源文件。
