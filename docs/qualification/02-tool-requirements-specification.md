# 02 工具需求规格说明（工具需求 / Tool Requirements）草案（最终 R4 回填）

| 项目 | 内容 |
|---|---|
| 文档类型 | 工具需求规格（Tool Requirements Specification）草案；`TW-*` 为本包编号 |
| 工具工作名 | SSY TraceWeave（溯织）— TraceWeave Engine 0.1.0，`traceweave/v1`（最终 R4 冻结快照 2026-12-17T04:53:24Z） |
| 文档状态 | **DRAFT 0.1 — 规格草案；版本 0.1 DRAFT；未批准；不得作符合性声明；不是已满足 / 资格批准声明** |
| 日期 | 2026-12-17（Asia/Shanghai）；最终回填基于独立 R4 报告（报告 SHA-256 `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d`） |
| 项目 / 批准人 | TBD；需求评审、正式 TQP / TOR 批准均未完成（07 表空白） |
| 效力声明 | 不得作符合性声明。需求由开发者 / 维护者起草；独立红队关闭的是限定快照上的开发候选缺陷验证证据，**不是正式工具资格独立验证、不是 TQL 或适航结论**。 |

## 1. 范围、来源与阅读规则

- **最终状态口径**：回填区分三层：① 开发自测 / 观察（`DEV_CANDIDATE_PASS`、`PARTIAL_DEV_ONLY`）；② 原先 R1 基线开放缺陷经修复、由独立 evidence-redteam 在最终 R4 冻结版独立复测关闭并载明最终报告（`DEV_VERIFIED_REDTEAM_CLOSED`），**仍只是开发候选证据，非正式资格批准**；③ 未验证 / 生产目标未实现。早期 R1→R2→R3→R4 历史完整保留于 [10](10-r4-final-verification-closure.md) 与原始 redteam 归档，不用最终结果倒推早期已“通过”。
- **来源 / 理由**：公开契约（最终 `engine/README.md`）、用户离线只读追溯需求、独立 redteam 最终报告、以及本包提出的生产化目标。`TW-*` 为工具需求候选；正式资格须建立 `TOR-* → TW-* → TC → 结果` 双向追溯，`TOR` 由申请人另行批准。机器可读全列见 [08 CSV](08-tool-requirements-verification-matrix.csv)。
- **优先级**：P0 攸关错误覆盖 / 漏报 / 完整性 / 安全或阻断信用；P1 重要可维护 / 可复现 / 质量；P2 边界增强。
- **安全相关性 / 方法**：`是` 表示失守可能直接改变追溯判定、数据完整 / 安全或证据可信；验证方法列是计划，不代表正式执行。Demo 不单独证明核心。
- **当前状态**（与 08 `CurrentStatus` 一致）：
  - `DEV_CANDIDATE_PASS`：开发自测 / 红队确认的有限候选，非全面保证。
  - `DEV_VERIFIED_REDTEAM_CLOSED`：**R1 原开放缺陷已由开发者修复，独立红队在最终 R4 快照独立复测 Closed（报告无开放 Blocker/High/Medium/Low FINDING）；仅表示该具体开发候选缺陷关闭，不表示正式资格通过、全部需求验证或永久保证。**
  - `PARTIAL_DEV_ONLY`：可复现的已知缺陷已关闭或部分能力候选通过，但总体需求仍有范围 / 资源 / 批准边界。
  - `NOT_VERIFIED`：无足够直接验证证据、保持未验证（例如平台、性能、GTest 域正确性、真实 DOORS）。
  - `NOT_IMPLEMENTED`：生产目标原型未实现 / 不承诺，不计满足。
  - `FAIL_OPEN`：**最终 R4 为 0 项**；保留作为未来回归异常时重新打开的状态词。

## 2. 最终 R4 工作台账统计（开发候选，不是资格通过率）

| 主类别 | 需求草案条数 |
|---|---|
| 功能 | 18 |
| 安全相关 | 11 |
| 性能 | 2 |
| 接口 | 5 |
| 环境 | 6 |
| 安全 | 2 |

| 当前状态 | 条数（草案台账；不得表述为资格通过率） |
|---|---|
| 开发候选通过（非资格结论）（`DEV_CANDIDATE_PASS`） | 21 |
| 开发候选证据经独立红队关闭（非正式资格）（`DEV_VERIFIED_REDTEAM_CLOSED`） | 7 |
| 部分观察 / 总体未验（非通过）（`PARTIAL_DEV_ONLY`） | 5 |
| Not Implemented（生产目标未实现）（`NOT_IMPLEMENTED`） | 4 |
| Not Verified（未验证）（`NOT_VERIFIED`） | 7 |

> 合计 44 条。`DEV_VERIFIED_REDTEAM_CLOSED` 7 条 + 原 `DEV_CANDIDATE_PASS` / 部分升级 21 条只构成**开发证据**，仍缺正式需求评审、批准 TOR/TQP、独立资格验证、目标环境 / 真实 DOORS / 现场确认与签批。`NOT_VERIFIED 7` + `NOT_IMPLEMENTED 4` + `PARTIAL 5` 不计满足。最终 R4 报告结论仅针对基础核心验收范围，残余边界见 10 / 03；新并入的 GTest 域（TW-FUN-018）未做独立领域审查，保持 Not Verified。

## 3. 工具需求清单（最终 R4 回填）

### 功能/精确匹配

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-001** | **精确需求 ID 匹配，无模糊纠错**。对已导入需求集合按 ID 精确成员判定关联；不得大小写折叠、编辑距离、子串、语义或标题相似度自动改名 / 纠错；未知引用只能作为孤立引用。 | P0 | 是 | Test | **开发候选通过（非资格结论）** | test_basic_rows_and_source_metadata; test_nonconforming_id_is_imported_with_warning; test_orphan_reference_is_linked_to_nothing_and_reported; redteam A unknown→orphan；位置：engine/tests/test_requirements.py; engine/tests/test_scanner.py; verification/redteam/logs/03-adversarial-run.txt。独立性：开发自测；无独立验证。 备注：ID 词边界异常见 TW-FUN-002；候选通过不等于端到端正确。。 |

### 功能/标签词法

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-002** | **仅在真实注释中识别文档化标签且不误读字面量 / 嵌套**。仅识别约定的 `@satisfies`、反斜线形式、`at satisfies`（大小写敏感）；只在真实注释读取，不把字符串 / 字符 / raw 字面量中的伪标签当注释；嵌套 / 未闭合注释行为须明确且不伪造位置。 | P0 | 是 | Test | **开发候选证据经独立红队关闭（非正式资格）** | R1 曾报 char_escaped / nested block comment 等 MISMATCH；最终 R4 独立报告 §4（A 组 43 项 OK）：普通双引号 / 转义引号 / char 转义 / raw / u8R / 反斜杠续行的伪标签不被当注释或标签；含转义引号 char 后真实块注释识别正常；嵌套块注释按 README 最近 `*/` 结束不崩溃。R4 final 57=52 OK+5 RESOLVED、无 FINDING；299 tests OK（含红队回归 23）。；位置：engine/tests/test_scanner.py; docs/verification/evidence-redteam-report.md; verification/redteam/retest-r4/logs/05-final-checks.txt; verification/redteam/retest-r4/logs/01-unittest.txt。独立性：开发自测 + 独立红队 R4 独立复测关闭（仍非正式资格 / 批准）。 开放问题 / 边界：—（原词法边界差异最终 R4 确认正常 / 无开放 FINDING）。 备注：历史见 10 号关闭史；仅对 R4 冻结快照核心验收范围；不构成正式资格批准、需求正确性或适航结论。。 |

### 功能/声明锚定

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-003** | **只锚定到其后的真实代码声明；非声明不得猜 symbol 或计入 linked**。标签仅可附着到其后的下一个可识别代码声明；函数内赋值、自增、调用、标签、独立语句等非声明前的标签必须报 UNATTACHED_ANNOTATION 且不创建位置、不计 covered，不以 `x`/`x++`/`reset` 等占位为符号。 | P0 | 是 | Test; Review; Analysis | **开发候选证据经独立红队关闭（非正式资格）** | R1 HIGH RT-01：普通赋值 / 自增 / 成员调用 / 宏调用 / 标签 / 独立调用前标签误锚成 x / x++ / reset / LOG / retry / helper 并使 covered 1；R2 起关闭，R3/R4 独立保持。R4 六原 exploit 均 UNATTACHED_ANNOTATION、无位置、仅 warning、covered 0；扩展 51/51 语句无位置 + 9/9 合法声明仍 linked；7 条函数内歧义指针语句拒绝 linked、4 条显式合法局部指针仍 linked；无新绕过。；位置：docs/verification/evidence-redteam-report.md §3.2–§3.3; verification/redteam/retest-r4/results/final-checks.json; verification/redteam/retest-r4/logs/02-r4-extra-checks.txt; engine/tests/test_redteam_regressions.py; verification/redteam/retest-r4/logs/01-unittest.txt。独立性：开发自测 + 独立红队 R4 独立复测关闭（仍非正式资格 / 批准）。 开放问题 / 边界：RT-01 Closed（R2 首闭，R3/R4 保持）— 非开放缺陷。 备注：原 HIGH 历史保留在 R4 报告 §3、§3.1–§3.3 与 10 号关闭史；仅对 R4 冻结快照核心验收范围；不构成正式资格批准、需求正确性或适航结论。。 |

### 功能/多对多

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-004** | **一个需求多位置、一条标签多 ID、多条标签同声明正确计数**。多个 ID 分隔 / 多标签 / 多声明形成多个 codeLocations；同一需求有多个 linked 位置时 covered 只计一次，validLocations / totalAnnotations 按位置计数。 | P1 | 是 | Test | **开发候选通过（非资格结论）** | test_multiline_doc_block_multi_ids_and_exact_line_numbers; test_space_and_tab_separated_multiple_ids_on_one_line; test_all_label_spellings_and_multiple_tags_on_one_line; test_two_annotation_comments_before_one_declaration_both_attach; test_same_requirement_multiple_places_still_one_covered_requirement；位置：engine/tests/test_scanner.py。独立性：开发自测；无独立验证。 开放问题 / 边界：依赖于 TW-FUN-003。 备注：仅对正例且已正确锚定的声明成立；错误锚定另见 003。。 |

### 功能/缺口

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-005** | **缺口集合正确且不因错误锚定变绿**。gap 为已导入不同需求中无任何 status=linked 代码位置的项；仅有孤立引用的需求仍为 gap，reason=no-code-anchor；任何非声明误锚不得减少 gaps 或提高 covered。 | P0 | 是 | Test; Analysis | **开发候选证据经独立红队关闭（非正式资格）** | R1 HIGH RT-01 曾把无真实标注的 LLR 误报 covered 并减少 gaps；R4 独立复测关闭：原六形态与扩展语句前标签均为 UNATTACHED_ANNOTATION 不创建位置，相关需求保持 gap / covered 不增加；正常合法声明仍正确 linked（防修复误伤）。R4 final 无 FINDING。；位置：docs/verification/evidence-redteam-report.md §3.3; verification/redteam/retest-r4/results/final-checks.json; engine/tests/test_redteam_regressions.py; docs/verification/evidence-redteam-report.md §4。独立性：开发自测 + 独立红队 R4 独立复测关闭（仍非正式资格 / 批准）。 开放问题 / 边界：RT-01 Closed — 缺口误变 covered 缺陷不再开放。 备注：统计公式候选与端到端攻击回归区分；仅对 R4 冻结快照核心验收范围；不构成正式资格批准、需求正确性或适航结论。。 |

### 功能/孤立引用

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-006** | **未知需求 ID 标为 orphan，不与合法 linked 混计或静默消失**。标签 ID 不在已导入需求集合时，每个锚定位置记 orphan 并产生 ORPHAN_REFERENCE；不计入 covered / validLocations，计入 orphanReferences / totalAnnotations；空 / 未附着标签不作为 orphan 位置。 | P1 | 是 | Test | **开发候选通过（非资格结论）** | test_orphan_reference_is_linked_to_nothing_and_reported; test_empty_or_non_id_tag_values_produce_warning_issue; test_comment_before_eof_or_non_declaration_is_reported_unattached; redteam A unknown requirement/orphan；redteam B positive vars；位置：engine/tests/test_scanner.py; verification/redteam/logs/03-adversarial-run.txt。独立性：开发自测；无独立验证。 开放问题 / 边界：边缘标签解析见 TW-FUN-002。 备注：空 / UNATTACHED 不纳入 totalAnnotations；ID 边界差异单列。。 |

### 功能/统计自洽

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-007** | **统计值按定义自洽并按半入四舍五入计算**。requirements=len(distinct requirements)，covered=有≥1 linked 位置的不同需求数，gaps=requirements−covered，coveragePct=covered/requirements×100 十进制 ROUND_HALF_UP 到 0.1，无需求为 0.0；validLocations+orphanReferences=totalAnnotations；issues=len(issues)。仅标注覆盖口径。 | P0 | 是 | Test; Analysis | **开发候选通过（非资格结论）** | test_stats_gaps_orphans_and_issue_views; test_coverage_percentage_rounds_half_up_to_one_decimal; test_top_level_contract_keys_and_values; redteam D stats tamper except NaN；位置：engine/tests/test_build_model.py; engine/tests/test_verify.py; verification/redteam/logs/03-adversarial-run.txt。独立性：开发自测；无独立验证。 开放问题 / 边界：非有限值漏洞见 TW-SAF-004。 备注：仅对有界有限数及正确输入锚定成立；不得称验证覆盖率。。 |

### 功能/确定性

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-008** | **同输入同配置同固定时间字节级可复现**。相同工具版本、输入字节、配置与 `--generated-at` 下，模型 / 导出产物应逐字节相同；未固定时间时仅 generatedAt 随当前 UTC 变化；顺序不依赖文件系统枚举偶然顺序。 | P0 | 是 | Test; Analysis | **开发候选通过（非资格结论）** | test_identical_inputs_produce_byte_identical_model_with_fixed_time; test_repeated_builds_on_same_directory_only_vary_generated_at; test_sources_requirements_and_locations_follow_stable_source_order; test_output_deterministic_and_independent_of_input_row_order; redteam E-repro；位置：engine/tests/test_build_model.py; engine/tests/test_catalog.py; verification/redteam/logs/03-adversarial-run.txt。独立性：开发自测 + 红队候选观察；无独立验证。 备注：修复后须重跑；默认时间 / 不同 locale 未做完整矩阵。。 |

### 功能/verify

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-009** | **verify 对模型结构、统计、引用一致性执行确定性检查**。verify 必须解析 JSON 对象、校验必需键 / 类型 / schemaVersion / generatedAt / tool / 来源哈希格式 / ID 唯一 / uid 顺序 / 行号范围 / stats 重算 / gaps / orphans / issues / codeContents 集合；一致 rc0，不一致 rc1，不可读 / 非法程序输入 rc2。仅检查自洽，不重读源或证明真实性。 | P0 | 是 | Test; Review | **开发候选通过（非资格结论）** | test_freshly_built_model_is_consistent; test_optional_fields_are_accepted; test_schema_and_header_tampering; test_verify_tampered_model_exits_nonzero_with_reason; VerifyRejectsTamperingTests 其余逐类篡改测试; test_verify_tampered_model_exits_nonzero_with_reason; redteam D多数篡改拒绝；位置：engine/tests/test_verify.py; engine/tests/test_cli_exports.py; verification/redteam/logs/03-adversarial-run.txt。独立性：开发自测 + 红队多数确认；无独立验证。 开放问题 / 边界：严格数值 / 巨整数 / 未覆盖未知字段见 TW-SAF-004/005；verify 非真实性证明见 TW-SAF-010。 备注：范围限定为有界良构有限数模型；发现的两个开放缺陷未关闭前不得称完整。。 |

### 功能/CSV 矩阵

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-010** | **矩阵 CSV 每需求一行并正确编码关联位置与转义**。export-csv 对每需求输出一行及规定列；多 linked 位置按平行列拆分，不丢失 / 不串行；缺口、孤立等状态可辨；UTF-8 BOM、RFC4180 引号 / 逗号 / 换行 / 双引号正确；不一致模型拒绝导出。 | P1 | 是 | Test | **开发候选通过（非资格结论）** | test_export_csv_one_row_per_requirement_with_linked_locations_split; test_trace_csv_function_matches_cli_and_has_parallel_columns; test_export_csv_refuses_inconsistent_model_and_writes_nothing; test_rfc4180_quoted_commas_newlines_and_escaped_quotes（见 TW-IO-001）；位置：engine/tests/test_cli_exports.py。独立性：开发自测；无独立验证。 开放问题 / 边界：公式注入见 TW-SAF-007。 备注：仅数据映射候选通过；不得在电子表格中安全打开含不可信字段的导出。。 |

### 功能/HTML 摘要

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-011** | **自包含、无脚本 / 外链的静态 HTML 并披露覆盖口径与自己生成的演示状态**。导出自包含 UTF-8 HTML（内联 CSS，无脚本、外链、远程字体 / 图片 / URL）；转义不可信字段防活动标签；展示来源哈希、缺口、孤立、问题与“覆盖≠验证 / 非演示不标 demo”披露。 | P1 | 是 | Test; Review | **开发候选通过（非资格结论）** | 开发单测：自包含 HTML、内联 CSS、无脚本 / 外链 / http(s) / url() / @import，恶意标题等按 HTML 实体转义。最终 R4 报告 §4：以 script/img/svg/onerror/onload/javascript: 等注入项目名 / 描述 / 基线 / 各列后，解析仅出现导出器合法静态标签（html/head/style/body/table 等）；无 script/img/svg、无 on*/src/href/action 属性、无外链；无 CSP 为纵深建议非承诺缺陷，未发现可利用 XSS。；位置：engine/tests/test_cli_exports.py; docs/verification/evidence-redteam-report.md §4 HTML; docs/verification/evidence-redteam-report.md。独立性：开发自测 + R4 独立探针候选确认；未作正式安全认证或任意 sanitizer 证明。 开放问题 / 边界：—（最终 R4 未列 RT-HTML 为缺陷；无 CSP 仅纵深建议）。 备注：仅限已测静态约束与 payload；继续本地只读打开，非全面 XSS 保证。。 |

### 功能/Doxygen 目录

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-012** | **从同一受控快照为全部已导入需求生成完整、排序、纯注释需求目录**。generate-doxygen-catalog 输出每条不同需求恰一个 `@requirement` 声明（包括 gaps，不编造源码无的 @satisfies）；排序稳定、重复输入顺序无关；仅注释与空行；`--ids-only` 省略标题正文；输出目录不等于需求权威。 | P1 | 是 | Test | **开发候选通过（非资格结论）** | test_every_requirement_is_declared_once_in_sorted_order_and_matches_native_syntax; test_output_deterministic_and_independent_of_input_row_order; test_multiline_crlf_body_and_trailing_blank_lines; test_ids_only_omits_titles_and_bodies; test_parity_with_verified_doxygen_trace_generator_when_present; redteam E catalog parity；位置：engine/tests/test_catalog.py; verification/redteam/logs/03-adversarial-run.txt; engine/build/demo/doxygen/requirements.dox。独立性：开发自测 + 红队候选；独立 oracle 有共因风险。 开放问题 / 边界：原生 Doxygen 全链路外部验证见 TW-ENV-004。 备注：格式单测 / 字节 parity 不证明 Doxygen 一定解析或需求语义正确。。 |

### 功能/Doxygen 目录转义

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-013** | **目录标题与正文中和 Doxygen 命令 / HTML 注入**。对不安全标题不进 markup-parsed title slot 而放入转义正文；正文及标题对 `& < >` 等实体化，`@` 与反斜线倍增以防命令执行 / 标签注入；逐行 `///` 注释不形成可执行代码或提前闭合注释；高风险控制字符拒绝。 | P0 | 是 | Test; Review | **开发候选通过（非资格结论）** | test_title_and_body_markup_are_neutralised; test_control_characters_are_rejected_in_title_and_text; test_multiline_crlf_body_and_trailing_blank_lines; redteam E catalog injection neutralised / hostile parity；位置：engine/tests/test_catalog.py; verification/redteam/logs/03-adversarial-run.txt。独立性：开发自测 + 红队复核；独立安全评审未做。 备注：只证明生成的文本转义；下游 Doxygen 自身漏洞与旧版 alias 另评。。 |

### 功能/演示隔离

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-014** | **合成演示仅在显式请求时标记 demo:true 且绝不冒充真实结果**。仅 CLI `--demo` 才写 `demo:true`；普通 build 不因目录名 / 路径 / 内容自动标演示或去除标记；HTML 在 demo:true 时显示合成水印；演示结果不得写入真实基线或资格证据。 | P0 | 是 | Test; Analysis | **开发候选通过（非资格结论）** | test_demo_marker_only_on_explicit_request; test_demo_flag_is_explicit_and_only_adds_true_marker; test_html_function_is_pure_and_does_not_mark_real_model_as_demo; 合成模型哈希见 05；位置：engine/tests/test_build_model.py; engine/tests/test_cli_exports.py; engine/build/demo/。独立性：开发自测；演示人工对照非独立资格验证。 备注：隔离标记不提高数据正确性；普通 build 完整源码复制风险见 TW-SEC-001。。 |

### 功能/来源可追溯

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-015** | **输入文件 SHA-256、工具版本与项目元数据可追溯且不伪称真实性**。模型保留来源文件相对路径、原始字节精确 SHA-256、语言 / module / moduleVersion、tool name/version、project baseline 等；目录生成不改变输入原始字节哈希；哈希只证明所读字节相同，不是签名或真实性证明。 | P0 | 是 | Test; Analysis | **开发候选通过（非资格结论）** | test_sources_entries_and_sha256_are_exact_original_bytes; test_requirement_entries_preserve_source_fields; test_top_level_contract_keys_and_values; test_bom_and_original_csv_hash_unchanged; redteam E generatedAt only；位置：engine/tests/test_build_model.py; engine/tests/test_catalog.py; verification/redteam/logs/03-adversarial-run.txt。独立性：开发自测；无独立重算。 备注：verify 不重读源和重算内容哈希（TW-SAF-010）；模型无签名 / 防篡改存储。。 |

### 功能/只读边界

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-016** | **对输入仅读、不改写业务源码 / 快照，目录输入输出不得相同**。build / export / catalog 不得修改工作区源码、DOORS 快照或受控输入；catalog 拒绝输入与输出同一路径；输出写入调用者指定路径。 | P0 | 是 | Review; Test | **部分观察 / 总体未验（非通过）** | test_cli_generates_standalone_file_without_modifying_snapshot; test_cli_refuses_same_input_and_output; test_bom_and_original_csv_hash_unchanged; 代码审阅 pathlib read_bytes / mkdtemp / os.replace；位置：engine/tests/test_catalog.py; engine/traceweave_engine/modelio.py; engine/traceweave_engine/builder.py。独立性：开发者代码审阅；独立代码审阅未完成。 开放问题 / 边界：输出路径别名 / 工作区内 out 未系统测见 TW-SEC-002。 备注：只覆盖测试路径；不防运行账户对文件系统拥有写权限造成的误用。。 |

### 功能/配置

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-017** | **配置加载与 CLI 覆盖可预测，未知键拒绝**。显式 --config 优先，否则自动发现 workspace traceweave.json；CLI 覆盖配置；未知键 / 类型错 / 非法正则 / 非法值必须可行动错误而非静默回退默认；--demo 不因配置暗置。 | P1 | 是 | Test | **开发候选通过（非资格结论）** | test_auto_discovered_workspace_config_passes_project_metadata_and_pattern; test_external_config_and_cli_precedence; test_config_errors_are_actionable; test_defaults_and_explicit_missing_file; ConfigLoadingTests；位置：engine/tests/test_cli_exports.py。独立性：开发自测；无独立验证。 开放问题 / 边界：有效配置未完整嵌入模型见 TW-ENV-002。 备注：配置错误候选通过；适用范围仍由部署固定。。 |

### 安全相关/失败闭环

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-001** | **error 级输入 / 畸形输入 fail-closed：不发布部分或旧结果冒充当前**。生产目标：任何 error 级输入（空 / 缺 ID / 非法 UTF-8 / 未闭合引号 / 不规则行 / 后续行损坏等）必须以非零退出，不写出成功模型 / 导出，且不覆盖先前受控输出；不能被下游当作完整当前结果。若保留诊断模型，须处于隔离、显式不可用状态，不得成为默认输入。 | P0 | 是 | Test; Analysis; Review | **Not Implemented（生产目标未实现）** | 最终 R4 报告 §4 明确：畸形 / 未闭合引号 / 非法 UTF-8 / 缺列等需求导入为 rc0 + error issue +（多数）零需求；中途坏行保留此前有效行并记 error；重复 ID 保留首条 warning。报告视作 README 已披露的 fail-open + 上游消费 issues 设计，不列为缺陷。最终实现未改为非零 / 不发布，故本包更严格生产目标未实现、不计满足。；位置：docs/verification/evidence-redteam-report.md §4 需求导入; engine/README.md §4 / §6.2; engine/traceweave_engine/cli.py; engine/tests/test_build_model.py。独立性：未独立资格验证；R4 最终报告确认现行行为为设计边界而非缺陷。 开放问题 / 边界：—（非开放缺陷；生产目标 NOT_IMPLEMENTED：由调用方消费 issues + 人工复核，不可当完整成功模型）。 备注：旧草案曾按 R1 harness 记 FAIL_OPEN/部分输出；最终报告裁定为文档化 fail-open 设计。保留历史但当前不计满足、不计开放缺陷。。 |

### 安全相关/重复 ID

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-002** | **重复 ID 不得静默择一充当权威；build 须阻断，catalog 已拒绝**。生产目标：同一 ID 在不同行 / 文件 / Markdown 重复时 build 必须非零并不发布；最低诊断不得静默。catalog 当前须拒绝大小写折叠冲突，保留已验证部分。 | P0 | 是 | Test | **Not Implemented（生产目标未实现）** | build: test_duplicate_requirement_id_keeps_first_and_reports_issue; test_duplicate_across_files_and_markdown_is_reported_against_later_source; catalog: test_duplicate_and_casefold_collision_ids_are_rejected; test_cli_refuses_invalid_or_duplicate_snapshot_nonzero_without_output; redteam E duplicate/casefold rejected；位置：engine/tests/test_build_model.py; engine/tests/test_catalog.py; verification/redteam/logs/03-adversarial-run.txt。独立性：开发自测：catalog 候选通过；build 目标未实现。 开放问题 / 边界：build 重复仍 warning 保留首个 rc0（Open 目标缺口）。 备注：catalog 候选通过仅限生成器；build 行为不可标已验证 / 已满足；按 TQP 决定是否阻断。。 |

### 安全相关/原子写

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-003** | **产物经同目录临时文件原子替换，失败不损坏既有输出且不残留临时文件**。输出写成功才替换目标；参数 / 输入 / 一致性校验失败不得截断、覆盖已有结果或留下临时文件；应报告明确退出码。原子性不保证输入完整性或模型正确。 | P1 | 是 | Test; Analysis | **开发候选通过（非资格结论）** | test_build_error_paths_are_diagnostic_nonzero_and_do_not_leave_output; test_export_csv_refuses_inconsistent_model_and_writes_nothing; test_cli_refuses_invalid_or_duplicate_snapshot_nonzero_without_output; test_cli_generates_standalone_file_without_modifying_snapshot; redteam E sentinel intact / no temp siblings；位置：engine/tests/test_cli_exports.py; engine/tests/test_catalog.py; verification/redteam/logs/03-adversarial-run.txt [E-repro]。独立性：开发自测 + 红队候选；尚无独立复测。 备注：仅写机制的候选证据；语义失败闭环见 SAF-001，不能互相抵消。。 |

### 安全相关/verify 严格性

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-004** | **verify 对任意输入只接受有界、有限、严格 JSON 数值；拒绝 NaN / Infinity / bool 冒充数字且无未捕获异常**。verify 对 coveragePct 等数值必须有限（禁止 NaN / ±Infinity / bool 代替），JSON 解码不得放行非标准常量；非法 / 越界大整数须给单行诊断和规定退出码，不输出 traceback。通过 verify 必须蕴含内部统计严格自洽而非 NaN 比较恒 false。 | P0 | 是 | Test; Analysis | **开发候选证据经独立红队关闭（非正式资格）** | R1/R2 曾复现 RT-03：verify 接受 stats.coveragePct=NaN rc0，export-html 渲染 nan%；R3 关闭、R4 独立保持。R4 对裸 NaN / Infinity / -Infinity / 1e999 / -1e999 / 1e309 / 4301 位正负整数等 8 类 × verify/export-csv/export-html 均 rc2 单行严格 JSON 错误、无 Traceback / OK: / Wrote、旧输出哨兵不变；直接 verify_model 对 nan/+inf/-inf 返回 error；合法有限数与字符串不误拒。；位置：docs/verification/evidence-redteam-report.md §3.2–§3.3; verification/redteam/retest-r4/results/final-checks.json; verification/redteam/retest-r4/logs/05-final-checks.txt; engine/tests/test_redteam_regressions.py; verification/redteam/retest-r4/logs/01-unittest.txt。独立性：开发自测 + 独立红队 R4 独立复测关闭（仍非正式资格 / 批准）。 开放问题 / 边界：RT-03 / RT-04 Closed（R3 关闭，R4 独立复测保持）。 备注：严格有限数只限 JSON 数值域；不把 verify 当真实性证明（TW-SAF-010）；仅对 R4 冻结快照核心验收范围；不构成正式资格批准、需求正确性或适航结论。。 |

### 安全相关/健壮性

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-005** | **对恶意 / 超大 / 畸形输入有界处理：不崩溃、不回溯、资源可控**。解析器与校验器须对超长行 / 巨整数 / 深层嵌套 / 大量畸形记录等按明确资源界限安全失败，返回约定非零错误、单行诊断、无 Python traceback、不挂死或耗尽内存。具体阈值由 TOR / 测试环境定。 | P1 | 是 | Test; Analysis | **部分观察 / 总体未验（非通过）** | 原 FAIL_OPEN 的巨整数未捕获 ValueError traceback（RT-04）已在 R3 关闭、R4 独立保持：4301/5000 位十进制整数经模型与 config 均 rc2 干净、无 traceback、旧输出不变；严格 JSON 8 类坏 token 均处理；早先 10,000,001 字符字段 INVALID_CSV、catalog 1 MiB parity 等观察保留。R4 残余：未做穷尽 fuzz / 属性测试，无大仓库内存 / 时间阈值、无形式化资源上限。；位置：docs/verification/evidence-redteam-report.md §3.2–§3.3、§6.2–§6.3; verification/redteam/retest-r4/results/final-checks.json; engine/tests/test_redteam_regressions.py。独立性：R4 独立确认具体极端数值修复；一般资源界限 / 模糊测试未资格验证。 开放问题 / 边界：—（RT-04 Closed；无已知开放缺陷，但总体有界性 / 性能 Not Verified，见 TW-PERF-001/002）。 备注：由 FAIL_OPEN 降为 PARTIAL：具体已知缺陷已关闭，但需求的一般资源上限未有直接充分证据，不写整体通过。。 |

### 安全相关/工作区边界

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-006** | **输入枚举与读取不越过受控工作区；不读取 / 外泄越界文件或把二进制 / 后段 NUL 当源码**。源码 / 需求发现必须限定在批准的受控根内；文件符号链接不得逃逸读取工作区外内容；目录链接不跟随；NUL 或二进制检测覆盖整文件或给出可辩护限制，不静默接受。 | P0 | 是 | Test; Review | **开发候选证据经独立红队关闭（非正式资格）** | R1 观察并后续确认 RT-05 尾部 NUL/控制比例仅查前 8192、RT-06 outside file symlink 被读取并复制、RT-07 CSV NUL 进入 ID/标题；R3 关闭、R4 独立保持。最终全文件 NUL / 控制比例检测：9000 字节后 NUL 或 >30% 控制字节的 code / md / CSV 均整文件跳过不入 sources / codeContents / loc；合法长 padding 仍 linked；文件 / 目录 / broken / 内外目标 symlink 全部跳过，仅真实普通 src/real.c 进入。；位置：docs/verification/evidence-redteam-report.md §3.2–§3.3; verification/redteam/retest-r4/results/final-checks.json; engine/tests/test_redteam_regressions.py; verification/redteam/retest-r4/logs/01-unittest.txt。独立性：开发自测 + 独立红队 R4 独立复测关闭（仍非正式资格 / 批准）。 开放问题 / 边界：RT-05 / RT-06 / RT-07 Closed（R3 关闭，R4 独立保持）。 备注：特殊文件 FIFO/socket 另见 TW-SAF-011；仅对 R4 冻结快照核心验收范围；不构成正式资格批准、需求正确性或适航结论。。 |

### 安全相关/CSV 公式注入

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-007** | **导出 CSV 对电子表格公式 / 命令触发前缀作明确防护与提示，不能无警示原样输出**。不可信需求标题 / 正文 / 标识符以 `=` `+` `-` `@` 或制表符等开头时，导出不得在未中和且未警示情况下被电子表格当作公式执行；应选择经批准的转义 / 强制文本前缀策略并保持可逆 / 不破坏追溯数据，附带用户警告与安全打开方式。 | P0 | 是 | Test; Review | **开发候选证据经独立红队关闭（非正式资格）** | R1/R2 曾复现 RT-02 CSV 公式注入；R3 关闭，R4 独立保持。最终展示层保护对以 = + - @ 开头或前导 TAB/CR/LF/ASCII 空白后出现的公式字符前置单引号、已有前导单引号双写；1501 个对抗串 protect / restore 往返全过且保护后无公式风险；hostile trace 导出 0 风险，各列可逆还原；evidence / --include-tests 追加 6 列全部保护；JSON 保留原值仅 CSV 展示层转义；demo CSV 哈希 a57a408b…e668。；位置：docs/verification/evidence-redteam-report.md §3.3; verification/redteam/retest-r4/results/final-checks.json; verification/redteam/retest-r4/logs/05-final-checks.txt; engine/tests/test_redteam_regressions.py; engine/traceweave_engine/exporters.py。独立性：开发自测 + 独立红队 R4 独立复测关闭（仍非正式资格 / 批准）。 开放问题 / 边界：RT-02 Closed（R3 关闭，R4 独立保持）。 备注：残余：未真实运行 Excel / LibreOffice，非 ASCII 空白 / 零宽字符特例未实测；按受控文本 + 可逆规则使用，不称表格软件绝对安全。仅对 R4 冻结快照核心验收范围；不构成正式资格批准、需求正确性或适航结论。。 |

### 安全相关/HTML 主动内容

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-008** | **HTML 摘要不得产生可执行脚本、事件属性、外部资源请求或恶意导航；展示格式改变不破坏来源完整性**。所有模型不可信字段按上下文输出转义；仅允许最小静态展示标签；不得出现 script、style 属性、javascript: / data: 危险 URI、on* 事件、外链 / 远程资源；证据原文若要加强调不能改写数值 / 标识符可读性。 | P0 | 是 | Test; Review | **开发候选通过（非资格结论）** | R4 最终报告 §4：hostile metadata / title / module / status 注入后 HTML 仅含导出器合法标签白名单、1 个固定内联 style，无 script/img/svg、无 on*/src/href/action、无 http(s):// 或 url(；<script 等以转义文本出现；无 CSP 未承诺，不列缺陷。开发单测补充自包含 / 无外链 / 转义。；位置：docs/verification/evidence-redteam-report.md §4 HTML; engine/tests/test_cli_exports.py; verification/redteam/results/hostile-export.html。独立性：开发测试 + R4 独立探针确认；非独立渗透测试或正式安全保证。 开放问题 / 边界：—（无开放缺陷；CSP 属纵深建议，非 README 承诺）。 备注：未穷尽所有浏览器 / 编码变体；按静态离线结果使用。。 |

### 安全相关/错误处理

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-009** | **CLI 错误非交互、单行可行动、无 traceback，退出码符合约定**。错误路径须返回约定退出码（0 成功 / 一致性失败 1 / 参数、输入不可读或格式等错误 2），错误消息单行可诊断、不打印堆栈、不等待输入；对格式坏但可读 JSON 的 ValueError 也必须归类处理。 | P1 | 是 | Test | **部分观察 / 总体未验（非通过）** | RT-04 超长整数未捕获 ValueError traceback 已在 R3 关闭、R4 独立保持：模型 / config 极端数值全 rc2 单行错误无 traceback；一般缺失 / 非法 JSON / 导出不一致 / 配置错等开发测试与 R4 独立探针候选通过。但 R4 报告 §4 确认部分需求导入 error 数据仍 rc0 + error issue（按 README fail-open 设计；本包 TW-SAF-001 更严格目标未实现）。；位置：docs/verification/evidence-redteam-report.md §3.3、§4; verification/redteam/retest-r4/results/final-checks.json; engine/tests/test_cli_exports.py; engine/tests/test_redteam_regressions.py。独立性：R4 独立确认 RT-04 关闭；整体错误码策略仍有 fail-open 设计边界。 开放问题 / 边界：—（RT-04 Closed；无已知开放缺陷；不把 PARTIAL 当全部错误契约通过）。 备注：由 FAIL_OPEN 降为 PARTIAL：traceback 缺陷关闭，但统一非零错误策略未完全实现（见 TW-SAF-001 NOT_IMPLEMENTED）。。 |

### 安全相关/证据完整性披露

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-010** | **验证 / 导出边界与证据局限必须显式，不能把自洽校验或哈希当真实性证明**。文档、帮助、输出须明示 verify 不重读原始源 / 不重算 codeContents 哈希、SHA-256 不防篡改 / 不证明真实性、只读不等于无错、覆盖不是验证、演示不是项目结果；代码注释中的声明由人负责。 | P0 | 是 | Review; Test | **部分观察 / 总体未验（非通过）** | 开发测试与 R4 最终报告 §4/§6 确认：verify 不重读原源、不重算 codeContents 语义哈希，仅自洽；哈希非签名、覆盖≠验证、demo 水印披露存在；最终 README 更新为 299 tests 并补严格 JSON / CSV 保护 / symlink / FIFO 行为；残余性能、真实 DOORS/Doxygen/目标 OS、Excel 等仍须披露。；位置：engine/tests/test_cli_exports.py; engine/tests/test_verify.py; engine/README.md; docs/verification/evidence-redteam-report.md §4、§6。独立性：开发自测 + R4 独立核对声明；非正式文档批准。 开放问题 / 边界：—（README 计数 / FIFO 声明已随最终 R4 更新；无开放缺陷；仍只是披露非真实性证明）。 备注：保留 PARTIAL：披露充分性仍需资格 / 申请人评审，披露本身不使工具可信。。 |

### 性能/规模

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-PERF-001** | **在批准的规模与运行环境下完成构建 / 校验 / 导出，资源有界且不因规模激增漏项**。目标规模 `[TBD：典型 / 最大源文件数、LOC、需求数、注释数、并行位置数、并发运行数]` 下完成时间≤`[TBD]`、峰值内存≤`[TBD]`，结果与黄金对照一致，无超时 / 截断；大输入拒绝阈值可预测。 | P1 | 是 | Test; Analysis; Demo | **Not Verified（未验证）** | 仅有合成 ADM 小型演示与有限 1 MiB / 10M 字符对抗观察；无项目规模 load / memory / 超时数据；位置：engine/README.md; verification/redteam/logs/03-adversarial-run.txt。独立性：未执行资格性能验证。 开放问题 / 边界：无数据，不推断性能满足。 备注：项目必须给目标规模与预算，再由独立测试确认。。 |

### 性能/超时与输出稳定

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-PERF-002** | **导出 / catalog 对大批量与长字段不产生隐性截断、错位或超长资源消耗**。生产目标：对大需求标题 / 正文 / 多位置展开导出不静默截断、不丢失编码位置；catalog 大字段在目标规模内成功或明确拒绝；内存不随单字段或位置数无界膨胀。 | P2 | 是 | Test; Analysis | **Not Verified（未验证）** | redteam E catalog 1 MiB field rc0 parity 候选；无 export-csv/html 大字段、最大位置数专项；位置：verification/redteam/logs/03-adversarial-run.txt。独立性：未执行完整验证。 开放问题 / 边界：仅单点对抗观察，无系统边界 / 阈值批准。 备注：需在 TQP 设可测限值与环境，不留空泛“足够快”。。 |

### 接口/CSV 输入

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-IO-001** | **DOORS CSV 九列 / BOM / CRLF / 引号 / 换行字段按约定解析并保留来源**。按 doors-csv-v1 解析 UTF-8（含 BOM）、CRLF / LF、固定可选表头、RFC4180 quoted comma/newline/double-quote；保留原始字节哈希、模块 / 版本 / 行号等来源；前导零 ID 作为文本保持；畸形另见 SAF-001。 | P0 | 是 | Test; Review | **开发候选通过（非资格结论）** | DoorsCsvTests: test_basic_rows_and_source_metadata; test_bom_crlf_and_odd_header_case_spacing; test_missing_optional_columns; test_id_only_column; test_rfc4180_quoted_commas_newlines_and_escaped_quotes; test_blank_lines_and_truncated_optional_cells；位置：engine/tests/test_requirements.py。独立性：开发自测（合成 CSV）；真实 DXL 产物 Not Verified。 开放问题 / 边界：真实 DOORS 导出来源见 TW-ENV-006 / 06；畸形闭环见 SAF-001。 备注：仅以合成输入验证格式；未真实 DOORS 8.3/9.2。。 |

### 接口/Markdown 适配器

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-IO-002** | **本地 Markdown 需求适配器规则明确且不把代码围栏 / 装饰当需求**。生产目标：仅约定适配器的 heading / 子正文 / fenced code / ID 装饰与重复边界行为可预测、与文档一致；不把代码围栏伪标题当需求，不对非需求误收。仅用于本地替代，不代替批准 DOORS 基线。 | P2 | 是 | Test; Review | **开发候选通过（非资格结论）** | 开发 MarkdownAdapterTests：标题 / 子标题正文 / 围栏伪标题 / 装饰 / 重复 warning。R4 最终报告 §4：围栏伪标题不入 LLR、更深子标题独立并保留父正文、重复 warning、非 requirements 目录忽略、标题装饰由 _strip_id 转 plain 不引入 HTML；R1 的旧预期差异按最终行为 / 文档裁定，无开放缺陷。；位置：docs/verification/evidence-redteam-report.md §4 Markdown; engine/tests/test_requirements.py; engine/README.md §4.2。独立性：开发自测 + R4 独立边界确认；仍仅本地替代适配器，不作受控 DOORS 信用。 开放问题 / 边界：—（最终报告确认符合文档，无开放缺陷）。 备注：不改 Markdown 非权威定位；复杂下游格式另评。。 |

### 接口/规范 JSON

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-IO-003** | **canonical traceweave/v1 模型键序、类型、编码稳定，缺失必填键被拒**。模型为 UTF-8 无 BOM、两空格缩进、固定键序、末尾 LF；顶层必需键、类型、状态枚举、uid 格式与行号约束符合契约；可选 codeContents / demo / 扩展 project 与必需键区分。 | P0 | 是 | Test; Review | **开发候选通过（非资格结论）** | ContractShapeTests: test_top_level_contract_keys_and_values; test_code_location_key_order_and_types; test_stats_gaps_orphans_and_issue_views; verify tests missing keys / wrong leaf types；位置：engine/tests/test_build_model.py; engine/tests/test_verify.py。独立性：开发自测；无独立 schema 评审。 开放问题 / 边界：任意恶意类型 / NaN 边界见 SAF-004 / 005。 备注：对有限良性对象候选通过，不授权任意 JSON 输入可信。。 |

### 接口/CLI 契约

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-IO-004** | **CLI 子命令、参数、退出码、输出位置符合文档且可脚本化**。build / verify / export-csv / export-html / generate-doxygen-catalog 的命令行参数、stdout/stderr、退出码与模型 / 输出写入路径符合 06 / 引擎 README；--help / --version 非交互；不要求常驻服务 / GUI / 网络。 | P1 | 是 | Test; Demo | **开发候选通过（非资格结论）** | test_help_and_version_are_noninteractive; test_build_writes_verified_contract_model_and_out_dirs; test_cli_text_overrides; test_custom_id_pattern_overrides_default; CliVerifyTests; CsvExportTests; HtmlExportTests；位置：engine/tests/test_cli_exports.py; engine/traceweave_engine/cli.py。独立性：开发自测；目标 OS 安装 Demo 未执行。 备注：仅基线 CLI；未来薄壳 / Web 入口不在范围。。 |

### 接口/输出编码

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-IO-005** | **产物编码与原样保留 / 注释前缀等输出契约明确**。模型 UTF-8/LF 稳定；CSV UTF-8 BOM 且字段转义不损坏新行；HTML `<meta charset=utf-8>` 与内联资源；catalog LF、`///` 每行注释且不夹带可执行声明。 | P1 | 是 | Test | **开发候选通过（非资格结论）** | test_top_level_contract_keys_and_values; test_export_csv_one_row_per_requirement_with_linked_locations_split; test_export_html_is_self_contained_escaped_and_auditable; test_every_requirement_is_declared_once_in_sorted_order_and_matches_native_syntax; test_title_and_body_markup_are_neutralised; test_bom_and_original_csv_hash_unchanged；位置：engine/tests/test_build_model.py; engine/tests/test_cli_exports.py; engine/tests/test_catalog.py。独立性：开发自测；无目标 Windows 编码 / 换行测试。 开放问题 / 边界：Windows/Linux 未测见 ENV-003；CSV 安全见 SAF-007。 备注：编码候选仅当前基线环境。。 |

### 环境/版本标识

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-ENV-001** | **工具名、版本、schema 与 --version 输出可识别且与模型声明一致**。工具名 TraceWeave Engine、版本 0.1.0、schema traceweave/v1 须出现在代码常量、--version、模型 tool / schemaVersion 且一致；版本变化有受控发布记录。 | P1 | 是 | Test; Review | **开发候选通过（非资格结论）** | test_top_level_contract_keys_and_values; test_help_and_version_are_noninteractive; engine/traceweave_engine/__init__.py 常量；model tool.name/version；位置：engine/traceweave_engine/__init__.py; engine/tests/test_build_model.py; engine/tests/test_cli_exports.py。独立性：开发自测 + 快照核对候选；未独立配置审计。 开放问题 / 边界：完整构建来源 / 配置哈希未嵌入见 ENV-002。 备注：同版本源码可改：不能只凭 0.1.0 认基线；必须归档哈希（05）。。 |

### 环境/完整配置指纹

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-ENV-002** | **生产目标：模型可重定位地记录有效配置、工具构建指纹与运行环境标识（不冒称安全签名）**。生产目标：产出须带足以复算的有效配置（规则 / ID 正则、扩展 / 排除、demo、生成时间语义）、工具源码 / 包指纹、目标运行环境标识；不同配置导致的输出差异可归因；无敏感环境泄露。当前原型仅记录部分元数据。 | P1 | 否 | Review; Test | **Not Implemented（生产目标未实现）** | 现有 model.tool 仅 name/version；project 元数据可透传；sources 哈希存在；未见完整有效配置 / 构建指纹；测试未覆盖完整配置溯源；位置：engine/traceweave_engine/builder.py; engine/traceweave_engine/config.py; engine/README.md §6–7。独立性：生产目标未实现，不计已满足。 备注：项目应先用外部受控清单 / 环境快照补足，不得称模型自带完整可复现保证。。 |

### 环境/平台兼容

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-ENV-003** | **在项目批准的目标 OS / Python patch / 文件系统上安装、运行、编码、原子替换与回归通过**。平台和语法下限不等于已验证：须在目标 Windows / Linux（如果适用）、精确 Python 版本、目标 locale / 时区 / 大小写敏感文件系统 / 权限下执行规定套件、现场验收与性能验证；平台差异入限制。 | P0 | 是 | Test; Demo; Review | **Not Verified（未验证）** | engine/README §1 / §8：开发与测试 macOS Python 3.14.6，语法≥3.10；无 Windows/Linux/其他 patch 实测；DOORS 现场未接；位置：engine/README.md; docs/qualification/05-tool-configuration-index-template.md。独立性：无目标环境资格验证。 开放问题 / 边界：平台移植 / 真实现场为路线 P3；不得据语法≥3.10声称支持。。 备注：批准哪些平台由 TQP 定；每个环境安装确认与样本重测。。 |

### 环境/Doxygen 外部原生链路

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-ENV-004** | **若以 Doxygen 原生需求关系为输入 / 证据，目标 Doxygen 版本与配置须独立验证；旧版不等价须明示**。仅批准版本（当前候选官方 Doxygen 1.18.0）和批准 Doxyfile 下：目录 + 业务源码生成原生 requirement 实体 / satisfiedby；告警被捕获；测试在目标 OS 实际运行并归档 XML / 日志；旧 1.9.8 alias 降级不声称等价。 | P1 | 是 | Review; Demo; Test | **Not Verified（未验证）** | doxygen/README.md：官方 macOS arm64 1.18.0 合成 lab 5 LLR，rc0、告警 0、5 requirements、仅 003 satisfiedby、其余 4 缺口；1.9.8 新目录静默无效；未入 Engine 117 tests 主链；Windows/Linux/真实项目未测；位置：doxygen/README.md; doxygen/lab-require/; doxygen/lab/probes/; docs/proposal/02-doxygen-integration.md。独立性：独立合成 lab 仅候选，非正式验证；macOS only。 备注：真实项目多 ID / 旧版 alias / 跨平台需新证据；Doxygen 若入信用链另评。。 |

### 环境/离线与无外部资源

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-ENV-005** | **Engine 运行不访问网络、不调用外部服务、不要求 CDN / API key，静态 HTML 无外链**。生产目标：Engine CLI（含导出 / 生成目录）不发起网络、无遥测、无运行时下载或远程模型；HTML 无外链。离线脚本化，依赖 stdlib。 | P0 | 是 | Review; Analysis; Test | **部分观察 / 总体未验（非通过）** | test_export_html_is_self_contained_escaped_and_auditable；redteam [D-html]; code imports stdlib；漏洞风控无 actual packet capture / egress audit；Doxygen 等外部步骤单独；位置：engine/tests/test_cli_exports.py; engine/traceweave_engine/; verification/redteam/logs/03-adversarial-run.txt。独立性：代码审阅 / 测试候选；无独立网络隔离审计。 备注：“纯 stdlib” 降低但非形式证明零网络；目标内网以受控环境实测 / 白名单。。 |

### 环境/DOORS 数据来源

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-ENV-006** | **真实 DOORS 8.3 / 9.2 受控快照的来源、导出模板与字段映射经现场验证后才用于真实项目**。DXL 模板只在真实 DOORS Classic 客户端受控只读运行时才算验证；须确认版本、模块 / 视图 / 对象类型、九列映射、编码 / 转义 / 多值、权限、空值、时点一致性与清单哈希。合成 CSV 测试不能替代。 | P0 | 是 | Review; Demo; Test | **Not Verified（未验证）** | doors/README.md：export_llr_csv.dxl 未在真实 DOORS 编译 / 加载 / 运行；本地仅合成 CSV 验证；25 项本地测试不证明 DOORS DXL 语法 / 运行时；位置：doors/README.md; doors/export_llr_csv.dxl; docs/proposal/01-doors-integration.md; docs/qualification/03-tool-verification-strategy-and-results.md。独立性：无真实客户端验证。 开放问题 / 边界：真实 DOORS 8.3/9.2 从未接入；必须现场验收与版本覆盖。 备注：本文档不提供可执行 DXL 保证；真实部署前 P3 必做。。 |

### 安全/数据最小化与保密

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SEC-001** | **敏感源码与需求数据受最小化、访问控制与脱敏保护；普通 build 不默认外泄全量 codeContents**。生产目标：按项目保密制度对 trace-model.json / HTML / CSV 分类，codeContents 全量源码仅在必需且授权时生成或访问者受限；应提供 / 批准最小化、脱敏、保留 / 清理、传输加密与存储访问控制，避免普通非 demo build 默认嵌入未标注敏感源码。 | P0 | 是 | Review; Analysis; Test | **Not Implemented（生产目标未实现）** | R4 最终报告 §4 隐私范围确认：demo codeContents 含全部扫描源（约 86,662 字节），普通非 demo build 同样把未标注源码写入模型 codeContents；audit HTML 未内联完整源码正文但含需求标题 / 符号 / 签名元数据；模型无网络上传 / 遥测，但基础引擎当前无可关闭 codeContents 的开关。生产最小化 / 脱敏 / 受保护片段目标仍未实现。；位置：docs/verification/evidence-redteam-report.md §4 隐私范围; verification/redteam/logs/03-adversarial-run.txt [codecontents_checks]; engine/README.md; engine/traceweave_engine/builder.py。独立性：观察候选；保护机制未实现 / 未验证。 开放问题 / 边界：RT-PRIVACY（设计边界，需项目风险处置）。 备注：R4 最终报告将其视为已披露设计边界 / 隐私加固建议，不列开放缺陷；本包仍按生产目标 NOT_IMPLEMENTED，须以数据分类、ACL、隔离 / 脱敏补偿，不计已满足。。 |

### 安全/输出路径

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SEC-002** | **生产目标：输出路径与符号链接别名受控，不通过输出替换破坏输入 / 越界写**。生产目标：写入不得跟随恶意 symlink 覆盖受保护文件；不得把输出写进 HIDDEN / 受控输入导致自损；输出目标权限 / 目录由运维批准并拒绝不可信硬链接 / 设备文件等。当前仅测试普通参数 / 不一致模型。 | P2 | 是 | Test; Review | **Not Verified（未验证）** | modelio._write_atomic 同目录 mkstemp + os.replace；无输出 symlink / 父目录 / 只读 / 跨卷 / 并发专项验证；input==output 仅 catalog 有测试；位置：engine/traceweave_engine/modelio.py; engine/tests/test_catalog.py。独立性：开发实现观察；攻击边界未验证。 备注：保留为生产目标与待评项；部署用专用低权限账号、隔离 out 目录。。 |

### 安全相关/特殊文件与可用性

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-SAF-011** | **FIFO / socket 等非普通文件不得阻塞或误读，须非阻塞拒绝并记 FILE_READ_ERROR**。build 枚举候选源码路径遇到普通无写端 FIFO、AF_UNIX socket 或其他非普通文件时须在有限时间返回：不读取内容、不进入 codeFiles / codeContents / codeLocations，产生 error 级 FILE_READ_ERROR 跳过，同时正常普通源码文件仍可扫描与 linked，不崩溃、不悬挂。 | P1 | 是 | Test; Analysis | **开发候选证据经独立红队关闭（非正式资格）** | RT-08 于 R3 发现，R4 经 builder O_NONBLOCK + fstat 仅接受普通文件定向热修后独立关闭：R4 R4 final_checks 原 FIFO 探针 RESOLVED，timed_out=False、rc0、约 0.07s；独立 r4_extra_checks 在同一 workspace 放真实 src/real.c + 无写端 FIFO src/pipe.c + 已绑定 AF_UNIX socket src/sock.c，0.073s 内返回 rc0，codeFiles/codeContents 仅 src/real.c，唯一 linked=(src/real.c, real_fn)、covered=1，恰 2 条 error FILE_READ_ERROR（pipe.c / sock.c），stats.issues=2；正常源码未误伤。；位置：docs/verification/evidence-redteam-report.md §3.3; verification/redteam/retest-r4/results/final-checks.json; verification/redteam/retest-r4/results/r4-extra-checks.json; verification/redteam/retest-r4/logs/05-final-checks.txt; engine/tests/test_redteam_regressions.py; engine/traceweave_engine/builder.py。独立性：开发回归 + 独立红队 R4 新建探针独立复测关闭（非正式资格批准）。 开放问题 / 边界：—（RT-08 Closed；R4 最终无开放 Blocker/High/Medium/Low FINDING）。 备注：探针仅 macOS Python3.14.6 实测；目标 Windows/Linux 特殊文件行为仍未验证（TW-ENV-003），不扩大为跨平台保证。仅对 R4 冻结快照核心验收范围；不构成正式资格批准、需求正确性或适航结论。。 |

### 功能/GTest 可选测试追溯域

| ID | 需求陈述（草案） | 优先级 | 安全相关 | 验证方法 | 当前状态 | 候选证据 / 剩余边界（详见 08） |
|---|---|---|---|---|---|---|
| **TW-FUN-018** | **可选 GTest 域显式接入且不混同实现覆盖或验证结论**。引擎可选 import-gtest / report-gtest：静态识别文档注释 @verifies 到 TEST/TEST_F/TEST_P 模板，严格导入 GTest XML + run manifest 并依据 binarySha256 / fullName 与注册清单对账，结果仅作为可选测试域追加到已验证 v1 模型；build 默认输出不产生测试域，不加 --include-tests 的原导出逐字节不变，原 covered / coveragePct 不被测试结果改变；执行状态只是某次运行事实，不声称 LLR 已验证或适航。 | P1 | 是 | Test; Review | **Not Verified（未验证）** | 最终 R4 冻结副本包含 traceweave_engine/gtest/*、tests/test_gtest_*/159 个开发单测、demo/gtest；R4 自带 Ran 299 tests in 0.722s / OK (skipped=1)=原基础 117+红队回归 23+GTest 159。R4 报告 §3.3/§6：独立红队仅辅助运行 GTest 159 自带测试并检查 --include-tests CSV / 模型不回归，未对其领域正确性（XML / 注册表 / 参数化对账 / 状态映射）做红队级独立审查；GTest 不在基础 v1 原始验收范围。原 research/gtest 28 tests 是先前研究资产，不当作最终产品 159 个证据。；位置：docs/verification/evidence-redteam-report.md §3.3、§6.7; verification/redteam/retest-r4/logs/01-unittest.txt; engine/tests/test_gtest_scan.py; engine/tests/test_gtest_xml.py; engine/tests/test_gtest_domain.py; engine/tests/test_gtest_cli.py; engine/README.md §11。独立性：仅开发自测 + R4 辅助回归；领域正确性未独立红队审查、无正式资格验证。 开放问题 / 边界：—（非已知失败；范围限制：NOT_VERIFIED，不能给资格信用）。 备注：原草案称 GTest 研究原型未接产品已过时；最终 R4 产品确实包含可选 GTest 域，但仅核心 v1 验收通过，不扩大 GTest 保证。。 |

## 4. 已知限制、人工补偿与不承诺项（最终 R4 后仍有效）

下列边界不因 RT-01..08 关闭而消失；正式资格 / 生产前须继续评估：

| 主题 | 最终 R4 后的限制 / 非目标 | 人工 / 使用控制（不产生资格信用） |
|---|---|---|
| 标注语义 | `@satisfies` / `@verifies` 是人工声明线索；任何覆盖 / passed 执行事实都不是实现正确或验证完成证明。 | 独立评审逐条核对语义；原需求评审 / 代码评审 / 测试验证全部保留。 |
| 标签续行 / 尾注释 / 解析边界 | 不支持标签值跨行续写；`///<` 尾注释不作前声明标注；标签大小写敏感；轻量词法非完整 C/C++ 前端，不展开宏 / 条件编译 / 重载 / 模板实例化；歧义声明保守 `UNATTACHED` 或按最终 README 已知边界；文件作用域歧义指针声明与显式局部区别见 R4。 | 批准编码规范 + 编译预处理 / 符号人工核对；歧义或 UNATTACHED 逐条人工评审；不把自动结果唯一依据。 |
| RT-01 修复范围 | 最终独立复测证明原六 exploit、扩展 51 语句、7 条歧义指针与合法声明正反例；未穷尽所有 C++ 语法 / 随机属性 fuzz，无形式化正确性证明。 | 新语料 / 版本变更回归；遇到未附着或可疑 linked 人工核查并报 PR。 |
| CSV 公式防护 | 展示层可逆保护已闭合 RT-02；未真实运行 Excel/LibreOffice；非 ASCII 前导空白 / 零宽字符等特例未实测，不保证所有表格软件行为。 | 优先受控文本 / 程序消费；若打开电子表格按批准安全流程，保留原始模型与还原规则。 |
| verify / 哈希 | 严格 JSON 与有限数值已闭合 RT-03/04；verify 只自洽，不重读原始源，不重算 codeContents 真实哈希；哈希 / generatedAt 非签名、非防篡改。 | 独立复算来源字节 / 人工核对哈希清单与受控归档；不把 rc0 当真实性证明。 |
| 特殊输入 / 隐私 | 全文件 NUL / 控制比例与 symlink 跳过、FIFO/socket 非阻塞拒绝已闭合 RT-05..08；模型 codeContents 仍含全部扫描源码（普通 demo 均默认），无最小化开关；模型内源码 / 需求属受控资产。 | 低权限隔离、受控目录 / ACL、脱敏 / 批准范围；不公开传模型或真实输出；生产数据最小化另行实现与验证。 |
| 性能 / 目标环境 | 未跑大仓库 / 10^5 标注 / 深度嵌套内存 / 长时间稳定性；无通用超时或资源阈值。仅 macOS 26.3 arm64 + Python 3.14.6 本地；Windows/Linux / 其他 Python / post-copy 并发 / 电源故障未验。 | 现场 P3 代表性规模 / 平台重新验证；设置外部作业超时、监控与回退。 |
| DOORS / Doxygen / GTest | 真实 DOORS 8.3/9.2 与 DXL 模板未接入验证；Doxygen 原生仅 macOS 合成 5 LLR lab，旧 1.9.8 不等价；最终 R4 辅助确认 GTest 159 dev tests 但无红队级领域正确性审查。 | DOORS 授权只读导出 + 基线清单；Doxygen 锁版本 / 配置重新验证；GTest 域按未验证扩展，不用于信用。 |
| 范围外 | Web / Studio / VS Code 扩展、发布 bundle / 审批流 / 凭据 / 签名、真实品种项目集成未验证；本包仅 Engine 核心 + 可选 GTest 域的候选需求。 | 另评用途、范围、TQP 与独立验证；不继承 Engine 证据。 |

## 5. 评审与维护

- 最终回填仅更新事实状态与证据，仍为 DRAFT。正式需求评审用 07 表逐条确认；不得把开发候选 / 红队关闭直接写成资格批准、TQL 或全面安全证明。
- 修改任何 `TW-*` / 状态：追加版本和原因、受影响用例、证据路径 / 哈希；若出现新反例，从 `DEV_VERIFIED_REDTEAM_CLOSED` 重新打开并记录，不可删除 TBD 关闭史。
- 自检 `scripts/check_qualification_package.py` 仅结构检查，不替代工程判断。
