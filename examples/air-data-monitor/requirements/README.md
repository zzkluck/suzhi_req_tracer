> **SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件**
>
> 本目录中的需求快照是为 SSY TraceWeave 演示而人工合成的数据，不是真实 DOORS 导出，不代表任何真实公司的需求基线、审批或适航证据。

# 合成 LLR 导出快照说明

[LLR_Snapshot.doors.csv](LLR_Snapshot.doors.csv) 是本演示工程的**唯一需求正文来源**。它模仿从 DOORS 模块导出的表格形态，供需求追溯扫描、原型界面、自动化测试和演示使用；不包含任何真实项目文本。

## 文件格式

- 编码为 UTF-8 with BOM，字节以 `EF BB BF` 开头；行结束符为 CRLF。
- 由 Python 标准库 `csv` 模块写出（最小引用规则），包含逗号、引号或换行的字段会被正确加引号；可用 `csv` 模块无损读回。
- 第一行是精确表头，共 9 列，顺序为：`ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`。
- 表头之后固定 12 条数据行，外加 1 行表头；不存在额外的标题行、说明行、空行或汇总行。由于首行必须是精确表头，注释性横幅不能写入 CSV；合成属性改由每条 `Text` 末尾的“合成演示需求，仅用于工具验证，非真实适航软件需求。”文字标记，并在文件所在目录的说明与本工程 README 中声明。

## 列含义与固定演示口径

| 列名 | 含义 | 本快照的演示口径 |
| --- | --- | --- |
| `ID` | 需求唯一标识 | 固定 `SSY-LLR-001` 至 `SSY-LLR-012`，共 12 个，连续无重复 |
| `Title` | 短标题 | 人工合成的中文标题；与 `expected-trace.json` 的 `title` 及主 README 映射表一致 |
| `Text` | 低层需求正文 | 人工编写的量化中文规范，含阈值、边界、取整/饱和规则和函数名；末尾附合成演示标记 |
| `Module` | DOORS 模块名 | 全部为 `SSY_LowLevelRequirements`（演示名） |
| `Module Version` | 模块版本 | 全部为 `C.3`（演示值） |
| `Absolute Number` | 模块内绝对编号 | `1021` 至 `1032`，自 1021 起连续，以十进制字符串保存 |
| `Object ID` | 对象编号 | 每行唯一的纯数字字符串，自 `482101` 至 `482112` 依次对应 001 至 012 行；仅作演示键，不指向真实 DOORS 对象 |
| `Status` | 需求状态 | 全部为 `Approved`，仅模仿导出形态，不代表任何真实审批 |
| `Modified` | 最后修改时间 | 固定字符串 `YYYY-MM-DD HH:MM:SS`，分布在 2026-11-16 至 2026-11-17，早于快照日期 2026-11-18 |

这些编号、版本、状态和时间都是合成固定值，仅用于稳定演示与截图复现。

## 读回示例

```python
import csv

path = "examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv"
with open(path, "r", encoding="utf-8-sig", newline="") as handle:
    rows = list(csv.DictReader(handle))

assert len(rows) == 12
assert list(rows[0]) == [
    "ID", "Title", "Text", "Module", "Module Version",
    "Absolute Number", "Object ID", "Status", "Modified",
]
print(rows[0]["ID"], rows[0]["Module"], rows[0]["Module Version"], rows[0]["Status"])
# SSY-LLR-001 SSY_LowLevelRequirements C.3 Approved
```

注意读取时使用 `encoding="utf-8-sig"` 让 Python 去掉 BOM；若用 `utf-8` 读，第一列列名会带一个不可见的 BOM 字符。也可运行 `python3 tests/verify_snapshot.py`（从工程根目录）检查编码、表头、行数、编号连续性及与源码/预期映射的一致性。

## 与追溯结果的关系

快照中 12 条 LLR 全部为合成 `Approved` 状态，这并不意味着每条都被源码标签覆盖。按预期映射：10 条被有效锚点覆盖，2 条（`SSY-LLR-008`、`SSY-LLR-009`）故意没有任何 `@satisfies` 锚点，是声明缺口；源码中另有 1 个孤立的错误引用 `SSY-LLR-099`，该 ID 不在本快照内。完整映射、统计和口径以本目录上一级的 [README.md](../README.md) 与 [expected-trace.json](../expected-trace.json) 为准。本文件不复制任何需求正文，避免与 CSV 形成重复需求来源。
