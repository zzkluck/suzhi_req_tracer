# Doxygen XML 适配器验证记录（tw-doxygen-bridge）

日期：2026-12-17（Asia/Shanghai）  
写权限内产物：`bridges/doxygen_xml/**`、本 notes。未改 `engine/**`、`doxygen/**`、其他 docs、frontends。  
完整使用说明：[bridges/doxygen_xml/README.md](../../bridges/doxygen_xml/README.md)。本文件只记录实测数字、命令、哈希、差异与残余。

## 1. 结论

- 完成了纯标准库离线桥 `tw-doxygen-bridge`：解析 Doxygen 1.18 原生 `requirements.xml` 与成员/需求 compound XML，结合受控 DOORS CSV 输出 `schemaVersion:"traceweave/v1"`、profile `traceweave/v1+doxygen-native-xml` 的 JSON，并带 `doxygen` provenance/`extractorMode:"doxygen-native-xml"`、XML 文件 SHA-256、来源哈希、显式 gaps/orphans/issues/stats。
- 在真实归档 XML（`doxygen/lab-require/out/xml`）上输出 5 条需求：**SSY-LLR-003 由 `fuel_monitor_update` 满足；001/002/004/005 四条 gap；1 validLoc、0 orphan、0 issue、covered 1 / 20.0%**。
- 实际下载并校验官方 Doxygen 1.18.0（macOS arm64），**真实重跑** fuel_monitor lab 与 ADM 12 条快照。lab 仍为上述 5 条/1 valid/4 gaps；ADM 原生结果 **12 req / covered 10 / gaps 2 / 83.3% / valid 13 / orphan 1 / totalAnnotations 14 / issues 1**，与 engine 直接扫描 canonical 的 14 valid 比 **少 1 条位置**，唯一差异是 `SSY-LLR-011 ← adm_alert_update` 被逗号多 ID 语法规约丢掉。完全由真实 XML 实测，不是猜测。
- 27 个 unittest 全过（0.618s）。`bridge verify` 三模型 rc0；**现有 `python3 -m traceweave_engine verify` 对 native 模型 rc=1**，原因仅为 4 个桥如实不伪造的字段/location：`tag` 值 `doxygen:satisfies` 与三行号 `null`；不是 stats/gaps/sources/哈希错误。已保留真实日志，需后续 engine 适配，未改 engine、未隐藏 rc1（§5）。

## 2. 工具链真实下载与运行

- 来源：官方 GitHub Release `Release_1_18_0` 资产 `doxygen-1.18.0-mac-arm.zip`（通过 `https://www.doxygen.nl/files/doxygen-1.18.0-mac-arm.zip` 下载到 `/tmp/tw-doxygen-1.18.0`；不入交付）。
- zip 大小 46,879,516 bytes，SHA-256 `31d1c74467a9f6f456b4e6a4eff0c03e93d1ffa92da5fdf2d53a2f14ebaabbd7`，与 `docs/proposal/02-doxygen-integration.md` 及 GitHub release API asset digest 一致。
- 解压后 `doxygen --version` 实测 `1.18.0 (8e760943e5d9581a444cf327f43a0b4d20d29482)`；binary SHA-256 `e3ac617dbecfe770492cd5d55d0334560bde39de9895f8c7713b88f037a23692`；arm64 Mach-O；Python 3.14.6。
- 真实重跑命令（原始 rc/stdout/stderr/warnings 在 `bridges/doxygen_xml/lab/{fuel_monitor,adm}/`）：

```sh
(cd bridges/doxygen_xml/lab/fuel_monitor && /tmp/tw-doxygen-1.18.0/extracted/doxygen-1.18.0/doxygen Doxyfile)
# rc=0; warnings.log 0 bytes; stdout/stderr 0 bytes
python3 doxygen/tools/doors_csv_to_requirement_catalog.py \
  examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv \
  -o bridges/doxygen_xml/lab/adm/generated/requirements.dox
# generated 12 requirement declarations, rc=0
(cd bridges/doxygen_xml/lab/adm && /tmp/tw-doxygen-1.18.0/extracted/doxygen-1.18.0/doxygen Doxyfile)
# rc=0; warnings.log 1106 bytes / 6 lines
```

- 重跑配置沿用 `doxygen/lab-require/Doxyfile.require` 的原生项（`GENERATE_REQUIREMENTS=YES`、`REQ_TRACEABILITY_INFO=YES`、`GENERATE_XML=YES`、`XML_OUTPUT=xml`、`XML_PROGRAMLISTING=YES`，无任何 `satisfies` ALIASES），放在 `lab/fuel_monitor/Doxyfile` 与 `lab/adm/Doxyfile`，INPUT 为相对仓库根的原目录与生成的 requirements.dox。fuel_monitor 用 `WARN_AS_ERROR=YES` 并 rc0；ADM 因有故意的未知引用 `SSY-LLR-099` 而用 `WARN_AS_ERROR=NO` 以保留 XML，属于已知实验设置，不主张生产可这样放行。ADM warning 6 行 = 1 条 `.../adm_health.c:42: warning: Reference to unknown requirement 'SSY-LLR-099' found` + 5 条既有源码 `documented return type ... does not return anything`；未用 `WARN_IF_DOC_ERROR=NO` 过滤，全部保留。未重跑 1.9.8。
- 真实重跑 ADM XML 文件系统 43 个条目，其中桥解析的 `*.xml` 38 个（含 Doxyfile.xml/index.xml 等）；fuel_monitor 真实重跑 `*.xml` 14 个（归档输出是 12 个；两次归档/重跑模型哈希不同因 `doxygen.xmlFiles` 列表与 `xmlDirectoryLabel` 不同，统计语义相同）。归档目录 `doxygen/lab-require/out/xml` 未改。
- 真实重跑输出哈希：fuel `lab/fuel_monitor/out/xml/requirements.xml` SHA-256 `3823911067e540dd8bb5469d538a3fcd44945d5998ac2f9aef12096c2475fd01`；ADM `lab/adm/out/xml/requirements.xml` `2bca582636b4f4efa40f8385fbe7e691f6583868bd14650e5c069edbe0a8cf84`；`adm__alert_8c.xml` `466eadae942af3689440ec20d038cff08b91dab26480af6aa1faeae908a9ec0d`；生成目录 `lab/adm/generated/requirements.dox` `24d237e7af45880a58bf82626f05a05b12e321f1547c487f27d51580007a073f`；归档 `doxygen/lab-require/out/xml/requirements.xml` `670b61bccb2ca2060bad852b646e09cb68422f6b60755f9732910642e8fed944`；ADM CSV `d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990`；直接扫描模型 `2edd708a7bc4b7aea0aecd1a55ba74f431a3bd6403d3f30fe546deb593c1db65`。
- 真实 Doxygen `verifies` 探针（`/tmp/tw-doxygen-1.18.0/verifies-probe`，未入库）：1.18.0 rc0/warnings 0；聚合 `requirements.xml` 确有 `<verifiedby refid="...">probe_test</verifiedby>`，成员确有 `<verifies><requirement refid="requirement__..."></requirement></verifies>`。桥对这些标签解析已支持且合成单测 `test_verifies_is_provenance_not_implementation_coverage` 覆盖；覆盖统计只计 satisfies。

## 3. 模型实测哈希与数字

| 文件（`bridges/doxygen_xml/models/`） | SHA-256 | 数字 |
|---|---|---|
| `lab-require.traceweave.json`（归档 XML） | `b7380e75d0b62359a83d804b58b9976fd66fb27c8af23d9983cc6dcd5f18b13a` | 5 req; covered 1; gaps 4; 20.0%; valid 1; orphan 0; totalAnnotations 1; issues 0 |
| `lab-require.rerun.traceweave.json`（真实重跑 XML） | `1c0c71505838520609f2a0f0a18c3f4fe3b2df16c3b5665a42490cf0cf20afe4` | 同上 5/1/4/20.0/1/0/1/0；warnings.log sha e3b0…（空） |
| `adm-native.traceweave.json`（真实重跑 XML） | `6ba8793402a92bcc889506fbb818ea37466f97724b4258bf44713a51e618ccc5` | 12 req; covered 10; gaps 2; 83.3%; valid 13; orphan 1; totalAnnotations 14; issues 1 |
| `adm-native-vs-direct.reconciliation.json` | `19ce713656a89ac754d69c4372873fcf873292c37e802508ce0504503d877521` | 12 比 12：11 match / 1 mismatch；valid native13−direct14=−1；orphan 1 vs 1（symbol+file 匹配 true） |

- lab 唯一 linked：uid `loc-0001`，SSY-LLR-003 ← `fuel_monitor_update`，file `src/fuel_monitor.c`，signature `int fuel_monitor_update(int fuel_quantity)`，anchorLine 5，endLine 10，tag `doxygen:satisfies`，rawValue `SSY-LLR-003`，`tagLine/commentStartLine/commentEndLine=null`，status linked。gaps 按 ID 排序 `SSY-LLR-001,002,004,005`。归档和重跑两份模型语义/统计一致（仅 provenance XML 列表/标签不同）。
- ADM linked 13 行：001→adm_timestamp_is_fresh(anchor26,end31), 002→adm_pressure_raw_in_range(44,48), 003→adm_pressure_to_altitude_ft(65,95)+adm_altitude_step(162,234), 004→adm_altitude_rate_limit(108,119)+adm_altitude_step(162,234), 005→adm_alert_hysteresis_trigger(46,49)+adm_alert_update(93,122), 006→adm_fault_count_step(24,31), 007→adm_health_update(97,122), 010→adm_output_set_safe(30,40), 011→adm_alert_level(23,34), 012→adm_health_recover(141,161)。gaps `SSY-LLR-008,SSY-LLR-009`。orphan 1 行 `adm_fault_count_clear` file `src/adm_health.c` anchor44 end52，requirementId 为原始派生 refid `requirement__s_s_y-_l_l_r-099`，issues[0]=warning ORPHAN_REFERENCE（line null），stats issues=1。
- 受控文本未被 Doxygen 覆盖：模型 `requirements[]` 的 title/text/source module/objectId/row 与 DOORS CSV 原值逐项一致（lab SSY-LLR-005 的测试性 HTML/`@satisfies` 文本原样保留；ADM 中文原样）；Doxygen 规范化 title/正文只在 `doxygen.requirementCatalog[]`/`normalizedTextSha256`。
- 直接扫描 canonical `engine/build/demo/trace-model.json`：12 req、covered 10、gaps 2、83.3%、valid 14、orphan 1、totalAnnotations 15、issues 1。native 与它差仅 valid/total −1，requirements/covered/gaps/orphans 数量一致；`adm-native-vs-direct.reconciliation.json` 的 `requirements[SSY-LLR-011]`：native 1 (`adm_alert_level`) vs direct 2 (`adm_alert_level`,`adm_alert_update`)，`missingInNative=[{"symbol":"adm_alert_update","file":"src/adm_alert.c"}]`，`classification:"native_fewer_than_direct"`，带 warning。直接扫描 orphan 需求号 `SSY-LLR-099` vs native 原始 refid；按 symbol+file `adm_fault_count_clear/src/adm_health.c` 匹配，不把原始 refid 当业务 ID。
- 真实 ADM XML 铁证：`lab/adm/out/xml/adm__alert_8c.xml` 的 `adm_alert_update` memberdef (`adm__alert_8c_1a355fd60aa90d568870b13fee52411444`) 只有一个 `<satisfies>`，子 `<requirement refid="requirement__s_s_y-_l_l_r-005">, SSY-LLR-011</requirement>`；无 SSY-LLR-011 的第二结构化边。聚合 requirements.xml 共 13 个 `<satisfiedby>`，与 bridge valid 13 一致。warning log 中 unknown ID 原号 `SSY-LLR-099` 被桥捕获进 `doxygen.warningLog.unknownRequirementWarnings`（bytes 1106, sha256 `179a3afa566cc5fb74f7a4faec9b8a43b367e883dcb854171a1b0f7cea9338a7`）。

## 4. 测试实测

```sh
python3 -m unittest discover -s bridges/doxygen_xml/tests -v
# Ran 27 tests in 0.618s
# OK
```

27 个纯 stdlib 测试详见 README §6；其中一条读取提交的真实 ADM XML 与 engine demo，校验 13 valid、`adm_alert_update` 仅 SSY-LLR-005 且 linkDescription `, SSY-LLR-011`、对账恰 1 mismatch；一条读取归档 lab 校验 5/1/4/20.0；一条调用真实 engine verify 断言只有 4 个预期适配错误。负向覆盖 XML malformed/DOCTYPE+ENTITY 不展开/缺 requirements.xml/缺或错版本/超大/symlink/缺 member/坏 CSV；错误 rc2 且旧输出不覆盖、无临时文件、无 traceback；重复 CLI 构建字节相同；确定性排序。测试 fixtures 是 `tests/test_bridge.py` 内由临时目录构造的最小 Doxygen 1.18 形状 XML 与真实归档/重跑输出。

## 5. `traceweave_engine verify` rc1 查清（真实输出保留）

命令与日志（`bridges/doxygen_xml/lab/engine-verify/` 保存 stdout/stderr/rc）：

```sh
PYTHONPATH=engine python3 -m traceweave_engine verify --model bridges/doxygen_xml/models/lab-require.rerun.traceweave.json
# rc=1; stderr 4 ERROR + 末行 FAILED
PYTHONPATH=engine python3 -m traceweave_engine verify --model bridges/doxygen_xml/models/adm-native.traceweave.json
# rc=1; stderr 56 ERROR + FAILED
```

- lab 重跑 1 个 location → 4 条；ADM native 14 个 locations → 56 条（14×4）。逐条仅为：`codeLocations[i].tag: expected one of ['@satisfies', '\\satisfies', 'at satisfies'], got 'doxygen:satisfies'`；`codeLocations[i].commentStartLine: expected a positive 1-based integer line number`；`codeLocations[i].commentEndLine: expected a positive 1-based integer line number`；`codeLocations[i].tagLine: expected a positive 1-based integer line number`。已用 `grep -v -E 'codeLocations\[[0-9]+\]\.(tag|commentStartLine|commentEndLine|tagLine):|^FAILED:'` 实测无其他 ERROR 类别；哈希/来源/gaps/orphans/stats/issues/UID 全通过。
- 根因：`engine/traceweave_engine/verify.py` 的 `traceweave/v1` 要求 line keys 为 ≥1 整数并检查 `commentStartLine ≤ tagLine ≤ commentEndLine ≤ anchorLine ≤ endLine`，`tag` 仅允许三种源码拼写。Doxygen XML 没有注释范围/tag 行，且 `@` vs `\` 拼写未知；把 anchorLine 复制进 tagLine 或写 `@satisfies` 是伪造证据，桥拒绝这样做。按用户授权“若 engine verify 不接受缺失 tagLine … 明确报告需 engine 适配”。
- 现状：**当前 native 模型不是 engine verify rc0 的模型，未通过 engine verify；未改 engine；engine export-html/export-csv 未测试适配**。shape 层面已兼容 schemaVersion/stats/requirements/gaps/orphans/sources，待后续整合二选一：(A) engine 支持 profile `traceweave/v1+doxygen-native-xml`：允许 tag `doxygen:satisfies` 与三行号 null；(B) engine/可选源扫描层补全真实 tag/comment 行后合并（桥的 native 边做权威关系）。README §5 同样声明。

## 6. 残余风险 / 未验证 / 交接

- 未验证：Windows/Linux Doxygen 二进制、非 C 语言、重载/重名成员 ref、其他 Doxygen 18 patch 版本；1.9.8 本次未重跑（仅基于仓库既有证据并做桥的缺失/旧版本错误行为合成测试）；engine 适配未做；海量 XML 性能未做基准（默认限制 8MiB/文件、5000 文件仅防御）。真实运行仅 macOS arm64 Doxygen 1.18.0 + fuel_monitor/ADM 两个 lab。
- 运行环境路径依赖：Doxygen 重跑产生的 member `location/@file` 为绝对路径（因 Doxyfile INPUT 用 `../../../../` 相对路径），桥要求 `--code-root` 相对化并拒绝越界；如果不给 `--code-root` 且 XML 是绝对路径则明确 `UNSAFE_MEMBER_FILE`，不猜。归档 XML 是相对路径可用。`--code-root` 只用于计算 member 文件 SHA-256 与绝对路径相对化，不读代码注释/不扫描实现关系。
- 所有写入仅在 `bridges/doxygen_xml/**` 与本 notes；已清理桥内 `__pycache__`。官方 Doxygen zip/binary 仅在 `/tmp/tw-doxygen-1.18.0`，不在交付树。下游 release-integrator 可直接调用 `python3 bridges/doxygen_xml/traceweave_doxygen_bridge.py build|verify|compare`，接口与参数见 README §3；若需合并进 engine，按 §5 做 profile/nullable 行字段适配后再宣称 engine verify 通过。
