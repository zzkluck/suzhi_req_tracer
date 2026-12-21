# SSY TraceWeave · Doxygen 集成资产

完整实测报告：[docs/proposal/02-doxygen-integration.md](../docs/proposal/02-doxygen-integration.md)。

## 用户直接可用的闭环（Doxygen 1.18.0 原生）

源码仅保留原有 `@satisfies SSY-LLR-nnn`，不需要加 `@requirement`。由受控 DOORS 快照导出 CSV，再生成独立的 `.dox` 需求目录：

```sh
# 在仓库根目录；输出目录按 CI 工作区替换，须独立于业务源码树。
python3 doxygen/tools/doors_csv_to_requirement_catalog.py \
  doors_snapshot.doors.csv -o "$WORK/generated/requirements.dox"

# 把 Doxyfile.template 复制为 CI 工作目录的 Doxyfile，替换所有 <...> 占位符。
# <GENERATED_REQUIREMENT_DOX> 为上面生成的 requirements.dox 的路径；
# <DOXYGEN_OUTPUT_DIR> 单独用于输出，不能包含 generated/requirements.dox。
doxygen Doxyfile
```

生成器要求九列表头 `ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`，只把 `ID`、`Title`、`Text` 带入 Doxygen 展示；其余仅用于结构校验。ID 保守正则 `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`；空/非法/重复（含大小写折叠冲突）返回 2 且不覆盖旧输出。`--ids-only` 只导入 ID 最小目录。仅 Python 标准库，无网络。

**禁止在原生模式定义 `satisfies` ALIASES**：1.18.0 中同名用户 alias 会悄悄覆盖内建 requirements，退回非结构化的 `<xrefsect>`。旧版降级配置是另一套文件，绝不混用。

## 文件

| 路径 | 内容 |
|---|---|
| [Doxyfile.template](Doxyfile.template) | 推荐原生配置，1.18.0 实测通过；`WARN_AS_ERROR=YES`，只输出 XML。 |
| [Doxyfile.legacy-1.9.template](Doxyfile.legacy-1.9.template) / [aliases-legacy-1.9.cfg](aliases-legacy-1.9.cfg) | 仅 Doxygen 1.9.x 的 ALIASES + xrefitem 降级，非原生目录，无自动缺口清单。 |
| [tools/doors_csv_to_requirement_catalog.py](tools/doors_csv_to_requirement_catalog.py) | 离线 CSV→`.dox` 生成器，纯 stdlib、原子写、确定排序。 |
| [tools/test_doors_csv_to_requirement_catalog.py](tools/test_doors_csv_to_requirement_catalog.py) | 12 个 stdlib unittest 回归测试。 |
| [lab-require/](lab-require/) | 最高优先级原型闭环：真实快照输入、生成目录、原始 Doxygen XML/告警、用例原始输出。 |
| [lab/probes/](lab/probes/) | 1.18.0 / 1.9.8 行为对照原始 XML、日志、摘要。 |

## 最小实测结果

- 1.18.0：仅源码 `@satisfies SSY-LLR-003` + 自动生成 5 条需求的 `.dox`，rc=0、告警 0 字节；`requirements.xml` 列出 5 条，只有 003 有 `<satisfiedby>`，其余四条为无代码引用的缺口。输出 5 个 `requirement__*.xml`。
- 1.18.0 原生每条 `@satisfies` 只指向一个 ID；多 ID 每行重复一个，逗号/空格后的第二个 ID 被当作描述，不是第二条关系。旧版 1.9.8 无原生；裸标签为 unknown command，新式 `.dox` 被静默忽略（没有需求实体、无告警），只能用 ALIASES 降级或升级/另扫描。
- Doxygen XML 中成员 `<satisfies>/<requirement refid="requirement__...">` 指向派生需求 compound；原始需求号取 `requirements.xml` 的 `refid` 或该 compound 的 `<compoundname>`。`satisfiedby` 是反向成员引用；缺口 = 快照原始需求在聚合列表存在但没有 `satisfiedby`。Doxygen 不做 DOORS 连接、审批或基线控制；展示文本可能被规范化为 markup 输出，受控原文以 DOORS 快照为准。
