# 05 Tool Configuration Index（TCI）与最终 R4 配置索引

| 项目 | 内容 |
|---|---|
| 文档类型 | Tool Configuration Index（工具配置索引）TEMPLATE + 最终 R4 真实冻结快照 |
| 工具工作名 | SSY TraceWeave（溯织）— TraceWeave Engine 0.1.0，`traceweave/v1`（含可选 GTest 域） |
| 文档状态 | **DRAFT / TEMPLATE，版本 0.1 DRAFT；最终 R4 回填；不得作符合性声明；不是已批准资格 TCI / 发布批准** |
| 日期 | 2026-12-17（Asia/Shanghai）；最终冻结 `2026-12-17T04:53:24Z`（UTC），只读复制 `04:54:38Z` |
| 项目 / 批准人 | TBD；TCI 编号 `TCI-TW-R4-DRAFT`；未签、未批准 |
| 效力声明 | 不得作符合性声明。哈希只证明所算字节与清单一致，不是正确性、签名真实性、防篡改或资格批准。 |

## 1. 最终冻结基线身份（权威）与历史基线保留

- **当前最终基线 = R4 冻结副本** `verification/redteam/retest-r4/engine/`：`2026-12-17T04:53:24Z` 冻结，`04:54:38Z` 红队只读复制；**59 个非缓存文件**，清单 `verification/redteam/retest-r4/engine-sha256.txt` SHA-256 **`500bcbf7c8b7a4fda36ba637e3f1d1049b23f3ba8ce7b2bdcee9214bbddd85d6`**。本包回填只读重算当前 `engine/` 59 文件 SHA-256，与清单逐项一致；源文件未在本包改动。
- **R4 定向热修相对 R3**仅 `builder.py`、`tests/test_redteam_regressions.py`、`README.md`、demo `trace-model.json` / `audit-summary.html` 时间戳变化；其余哈希不变；`cscan.py`、exporters、modelio、verify 等沿用 R3 修复后的最终哈希。R4 关闭 R3 新发现 LOW RT-08 无写端 FIFO 阻塞，原 RT-01..07 保持 Closed；详见 [10](10-r4-final-verification-closure.md) 与最终报告。
- **旧 R1 基线保留（不是当前 TCI）**：`verification/redteam/snapshot/engine-sha256.txt` 26 文件，`2026-12-17T03:10:44Z`，清单 SHA `b4c0b36cc4f2d06e77ad01f73cd24b96276a2edb21e233a88206b825cc20f2cc`；R1 117 tests OK 但存在 HIGH 等开放缺陷，仅作历史缺陷复现 / 根因对照。归档副本 `verification/redteam/baseline/engine`；其旧 demo hash `2edd708a…c1db65` / CSV `a649859a…d48e` / HTML `4893e333…ea0` 留在历史，不用于最终结果。中间 R2 `retest-p0`、R3 `retest-final` 归档同样保留，不覆盖、不把 R4 回填成当时已通过。
- **版本字符串相同不识别变化**：旧 R1 与新 R4 均 `Engine 0.1.0`；必须用归档 SHA-256 / 清单，不能只看 `--version`。

## 2. 配置项与证据索引

| 字段 | 最终值 / 状态 |
|---|---|
| TCI ID / 版本 / 状态 | `TCI-TW-R4-DRAFT / 0.1 DRAFT / 未批准`；正式批准后另赋受控编号 |
| 工具 / schema / 平台 | TraceWeave Engine `0.1.0`、`traceweave/v1`；macOS 26.3 arm64、Python 3.14.6 本地最终红队 / 自测观察；其他平台 Not Verified |
| Git commit / tag | `[TBD：归档清单未声明 commit；正式批准须记录完整 commit / tag]`；最终可复算身份以 59 文件清单 SHA 为准 |
| 归档 / 构建 | 纯 Python 源码包，无编译二进制；归档时记录受控 zip / Git bundle 哈希与构建命令 `[TBD]`；当前归档目录为 `verification/redteam/retest-r4/engine` |
| 配置管理责任人 | `[TBD]`；当前归档由独立红队只读复制，非 CM 发布批准 |
| 有效配置 / 运行环境完整指纹 | engine 仍未内嵌完整有效配置 / 构建指纹（TW-ENV-002 NOT_IMPLEMENTED）；正式运行应以外部受控清单 / 环境快照补足 |

## 3. 最终核心模块哈希（真实，来自 R4 清单 / 当前 engine 核对一致）

| 文件（仓库 `engine/` 相对） | SHA-256 | 角色 |
|---|---|---|
| `traceweave_engine/builder.py` | `06f5f896b8ac633f5850c48e3fa1bf5a5dffc046fb5787aaa5ee4982a6f14437` | 工作区枚举、模型构建；R4 `O_NONBLOCK` + `fstat S_ISREG` 拒绝 FIFO/socket，含 RT-01/05/06/08 等修复 |
| `traceweave_engine/cscan.py` | `18b57aa4bfcb124e0087a6a4ec5d45a6711a02d48c6059db7a29f8f6deefac98` | C/C++ 注释与声明词法；RT-01 误锚修复、字符 / 嵌套词法边界 |
| `traceweave_engine/exporters.py` | `505da1003e8207bd3d83edbb65cda3ba42dd78452483b296fe6112866f21d116` | CSV 展示层可逆公式 guard、HTML / 摘要导出 |
| `traceweave_engine/modelio.py` | `e613d662d1a707abefbe5b44f71f8b813cdac9ee834a41aecb1050ffd3ae009f` | 严格 JSON / 有限数、原子写辅助 |
| `traceweave_engine/verify.py` | `f0bf48a101ba30e816b63e81750fd8aa38b755450c4baa3ac298452b229f03f9` | 模型自洽、有限数值与测试域校验；不作真实性证明 |
| `traceweave_engine/config.py` | `e70dd985baadfc1d4a93bda0a91c42f082b89178c2062467698d01a79fcbd9cd` | 配置加载 / 严格解析 |
| `traceweave_engine/cli.py` | `81f9d95f9d4acf0e3169f0d3beef932fa43ecec08569232b944d736a67f999b2` | CLI 入口 / 退出码 / 可选 import-gtest、report-gtest、--include-tests |
| `traceweave_engine/catalog.py` | `1845c14aef559c345d03907f7feedb5e4a5737acd011f8454dd003166e1762c2` | Doxygen `.dox` 目录生成（未变） |
| `traceweave_engine/models.py` | `23463cdf6eaf1c27eb710a3221bd910b5528e8f2b1feb77339279950c716a312` | 模型结构定义 |
| `traceweave_engine/requirements.py` | `8351b27935cc713335ac2dcf2e84dc4ba1a67ab85fe22df42b9d2af4763f2238` | DOORS CSV / Markdown 适配 |
| `traceweave_engine/__init__.py` | `c49f4cf4b1fd767f228a34ffe6cef6501cfa2bbb74899abf512de7e8f36a7746` | 工具名 / 版本 / schema 常量 |
| `traceweave_engine/__main__.py` | `5ae7cb7be4069f1d8a7b4e7a46a9d1f10f9cc87ef75720dd281149c515def5a1` | 模块入口 |
| `traceweave_engine/errors.py` | `3df8de418f456f99e3c3f768e1a0c4d9e9dc0b43bcb02efb67446576a287346b` | 错误类型 |
| `README.md` | `66f6c18a9cdc2bef1c525467a802b719de9b4f31783c39d1d8d1c41f89df177f` | 最终 299 tests / 严格 JSON / FIFO 修复 / 已知边界声明（非资格文件） |

### 3.1 最终 R4 证据、测试与 demo 产物哈希

| 证据 / 产物 | SHA-256 | 说明 |
|---|---|---|
| `docs/verification/evidence-redteam-report.md` | `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d` | 232 行最终独立报告，R4 为准 |
| `verification/redteam/retest-r4/engine-sha256.txt` | `500bcbf7c8b7a4fda36ba637e3f1d1049b23f3ba8ce7b2bdcee9214bbddd85d6` | 最终 59 文件清单 |
| `verification/redteam/retest-r4/results/final-checks.json` | `f51712e6370e44eb86f1f72766cb8ee82ca4907d3213b7f6a31aeca69e530362` | 最终独立 57/57：52 OK+5 RESOLVED，0 FINDING / MISMATCH / ERROR |
| `verification/redteam/retest-r4/results/r4-extra-checks.json` | `a3dde340d63ccb0fb0bc4d4ce3272df0a04d8388d831ab1595c8c4b1d100b403` | R4 新强化探针 3/3 OK：real.c+FIFO+socket，0.073s rc0，恰 2 FILE_READ_ERROR |
| `verification/redteam/retest-r4/logs/01-unittest.txt` | `2ed35500eb78806a11c8ee86fdde5e6ecccc4a26881ddfe5d28474c82da3cb33` | Ran 299 tests in 0.722s / OK (skipped=1) |
| `verification/redteam/retest-r4/logs/05-final-checks.txt` | `f325a4826667f350ebdbb7cdcc5851062d1666d0c75f453fabb3d08d806aa3eb` | R4 final_checks 原始日志 |
| `verification/redteam/retest-r4/logs/02-r4-extra-checks.txt` | `0c6adb9623003283f1738419fa51dc06f2e7414c2a9d938426e31277a887a354` | extra 探针日志 |
| `engine/build/demo/trace-model.json` | `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39` | 最终合成 ADM，generatedAt `2026-12-17T04:53:14Z`，`demo:true`；stats 12/10/2/14/1/15/83.3；非资格结果 |
| `engine/build/demo/trace-matrix.csv` | `a57a408be53bbf537141377254bdebea2227ed5bc2a0abb6a2bd46bc8db5e668` | 最终合成矩阵，含可逆 CSV 展示保护；与 R3 同哈希 |
| `engine/build/demo/audit-summary.html` | `fc014a5ef61d270409f245482349c45555376e70f4a15f41aaa8cfc6d5c2069c` | 最终合成 HTML（时间戳更新后） |
| `engine/build/demo/doxygen/requirements.dox` | `24d237e7af45880a58bf82626f05a05b12e321f1547c487f27d51580007a073f` | 合成 catalog 12 条含 gaps；与 R3 同哈希，和独立生成器产物一致 |
| `engine/demo/adm.traceweave.json` | `4f7f2de79e3e601a899bf5bf4df971d6426e75f8e5db71dc5aa64bd69c50f6b5` | 合成 ADM 配置 |
| `examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv` | `d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990` | 合成需求输入快照 |
| `doors/export_llr_csv.dxl` | `4b5832156568b797768775bda45c66df2db10225fedf6d3c2f710e65486c5544` | 仍仅参考模板，真实 DOORS 未验证；哈希不代表可运行 |

> 历史 R1 证据保留在 `verification/redteam/logs/01-baseline.txt`（SHA `187c9a7f…9314`）、`baseline-results/adversarial-results.json`、`logs/03-adversarial-run.txt`、旧 `snapshot/`、`baseline/engine`；中间 R2/R3 在 `retest-p0/`、`retest-final/`。原文哈希易随归档复制改变时不改写历史；正式提交按受控归档重新计算，引用以原报告和 JSON 为准。

## 4. 最终 Engine 全部 59 文件哈希清单（R4 冻结副本，逐项核对一致）

| 文件（相对最终冻结副本 `engine/`） | SHA-256 |
|---|---|
| `README.md` | `66f6c18a9cdc2bef1c525467a802b719de9b4f31783c39d1d8d1c41f89df177f` |
| `build/demo/audit-summary.html` | `fc014a5ef61d270409f245482349c45555376e70f4a15f41aaa8cfc6d5c2069c` |
| `build/demo/doxygen/requirements.dox` | `24d237e7af45880a58bf82626f05a05b12e321f1547c487f27d51580007a073f` |
| `build/demo/trace-matrix.csv` | `a57a408be53bbf537141377254bdebea2227ed5bc2a0abb6a2bd46bc8db5e668` |
| `build/demo/trace-model.json` | `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39` |
| `build/gtest-demo/audit-summary-with-tests.html` | `98e369160c4f887cfbf327fb20b7eec8769164ae6b356b410de516f09c0a0480` |
| `build/gtest-demo/base-model.json` | `337f188a90978b4b24d50ee3da32f874f542e20f28f3b9df6b60c85d41c9b3a7` |
| `build/gtest-demo/gtest-report.md` | `321e07a5a8ba433f6e8fcbaa36743d1039490037b37d94ff3f31070b603a1da2` |
| `build/gtest-demo/trace-matrix-with-tests.csv` | `b2cb18497ceab44c1b6a22cc6d31205042c420ee7a2db6bef4ea186246de5165` |
| `build/gtest-demo/trace-model.json` | `93279616ecb5970112597cd96e295e86a17434c811ebc6fdc6c4a798c1587ded` |
| `demo/adm.traceweave.json` | `4f7f2de79e3e601a899bf5bf4df971d6426e75f8e5db71dc5aa64bd69c50f6b5` |
| `demo/gtest/README.md` | `7a3bcd8bbab0984611e035f50a408325f95360d2115bda49cf945fb7ce77e556` |
| `demo/gtest/input/basic_run.xml` | `84a18f058d38970e07c72f1378175dc443803e196cfe7a8c80ffd9948db06b0e` |
| `demo/gtest/input/disabled_enabled_run.xml` | `2ffaefc80a53baccde0f6762580a161ba5d1da6d741de4cd43f000c64fec3728` |
| `demo/gtest/input/filtered_run.xml` | `5589749d8fbff1abd3f84201a1844da6f17d09a756f3b0633789023ee59519c8` |
| `demo/gtest/input/manifests/basic_run.manifest.json` | `09862e67eb8d2e94fbb5bcb2e9f10f406fe15c405c952c1d14eb1398d7103260` |
| `demo/gtest/input/manifests/disabled_enabled_run.manifest.json` | `57871a2d3b5abb82912a015c37398cc999ccf38fdd79d197f7e999270b236b9a` |
| `demo/gtest/input/manifests/filtered_run.manifest.json` | `787c68813cedf33c74f99bf951df205f7baac9af88f659a5ea88345ec8373b06` |
| `demo/gtest/input/manifests/repeat_run.manifest.json` | `1925d8291ceafabd13763763f0f83614fae2f12e04869ecc373511a5dc8cc2e0` |
| `demo/gtest/input/registered_tests.txt` | `9cd077392ecceeb1c8f13a69bafbb6fdd661624511e23baae68cba6668184740` |
| `demo/gtest/input/repeat_run.xml` | `90bc193f976e3a6222a66ef96a6971e706a9fa399d01418451b38037ce4321ea` |
| `demo/gtest/workspace/requirements/LLR_Snapshot.doors.csv` | `99842d2394a48399588243ef042d74d82af18879a430f44ae54d0b80166778af` |
| `demo/gtest/workspace/src/gtest_demo.c` | `77ea2eb9ade40dec3cf70320ca2c7c31ac64c669ab50d0fbfee068639228edd4` |
| `demo/gtest/workspace/tests/gtest/sample_tests.cpp` | `7339ce075e05a437988deb7008b3e3bc6fdffb66512678860a809fb9d70b472b` |
| `tests/support.py` | `01e171811c8224a6677be3767bb82cbb3c36a3efab8df2b2777b967be404ba9e` |
| `tests/support_gtest.py` | `6a3b5ad7dc1fd1f7f1df6a1066466513c4e12380af06c4c37bc662490f7d644c` |
| `tests/test_build_model.py` | `58cde2f7f2e382348221e9c4a959bf344809d1376c326f2193ab59e0d94b3df9` |
| `tests/test_catalog.py` | `a46568c59d53e4b3e465cace4d5251ce9aed39c5e941e21e4dee74a3c0af44d7` |
| `tests/test_cli_exports.py` | `28a4ce6b7f01ea3ca3c3d02470315f960bb4e80fd442701fada2888a62e8790e` |
| `tests/test_gtest_cli.py` | `01334f774743bcfcbb3ff233371f05f0e30bc321e1684e024fe54bb92957fdff` |
| `tests/test_gtest_domain.py` | `29993d65c6f565c98a844f267ba60ae64062bfe4a011cfb459275488b4bd62a0` |
| `tests/test_gtest_scan.py` | `4571eb0275e63f22d3f55fdf83cecb29b2d4e785b669444d105d2a305e7e57b3` |
| `tests/test_gtest_xml.py` | `88a6d90cc83a864921d3697df0cd71455bcb7523d2d5a5f92dfb0e20dd18cb96` |
| `tests/test_redteam_regressions.py` | `95cc56a330d916eb5a2044d3c8b15a6e05bc808f20acfa6ee0412575c917af02` |
| `tests/test_requirements.py` | `77dfda50c5dce01322ebdb9d55dc6d83f6bc44af3ce6a23ed2abcc79a2e5604b` |
| `tests/test_scanner.py` | `70145a5f4e5666d4d4a59811a8c252c8b6d6679477e77b9d8d09f2d796a1d1e9` |
| `tests/test_verify.py` | `f4ba72e5f4739f193049a0ebf0ca2f89b2b4e5d0d0eb2c44821174f4c4ac4aa6` |
| `traceweave_engine/__init__.py` | `c49f4cf4b1fd767f228a34ffe6cef6501cfa2bbb74899abf512de7e8f36a7746` |
| `traceweave_engine/__main__.py` | `5ae7cb7be4069f1d8a7b4e7a46a9d1f10f9cc87ef75720dd281149c515def5a1` |
| `traceweave_engine/builder.py` | `06f5f896b8ac633f5850c48e3fa1bf5a5dffc046fb5787aaa5ee4982a6f14437` |
| `traceweave_engine/catalog.py` | `1845c14aef559c345d03907f7feedb5e4a5737acd011f8454dd003166e1762c2` |
| `traceweave_engine/cli.py` | `81f9d95f9d4acf0e3169f0d3beef932fa43ecec08569232b944d736a67f999b2` |
| `traceweave_engine/config.py` | `e70dd985baadfc1d4a93bda0a91c42f082b89178c2062467698d01a79fcbd9cd` |
| `traceweave_engine/cscan.py` | `18b57aa4bfcb124e0087a6a4ec5d45a6711a02d48c6059db7a29f8f6deefac98` |
| `traceweave_engine/errors.py` | `3df8de418f456f99e3c3f768e1a0c4d9e9dc0b43bcb02efb67446576a287346b` |
| `traceweave_engine/exporters.py` | `505da1003e8207bd3d83edbb65cda3ba42dd78452483b296fe6112866f21d116` |
| `traceweave_engine/gtest/__init__.py` | `176bfec668a51050a31cf656698d05a8922cde976d819ed0da9418c9a1ab1c2f` |
| `traceweave_engine/gtest/cli.py` | `e5d31f6a6e54b2e8bed62b6c7667f9409eb6f55442b59cd886951e19d2938b72` |
| `traceweave_engine/gtest/common.py` | `ad15e2d549f6b7ffc47a2dff9001f89cbfff29d540c768bc1973df7f603e29e5` |
| `traceweave_engine/gtest/domain.py` | `23cdfd95850a2d80c468b6d0f4a9c7d4c92a86e007f7ab24e94fab9acc770d9a` |
| `traceweave_engine/gtest/registry.py` | `74e25f228eb1d2dc0071a89fc2752cc67b9ac294c2103b344b3f8d37d0b6e6bb` |
| `traceweave_engine/gtest/report.py` | `815ca7e9355d7069243575e42667cb862132de55e581c013712dbba8a7e1fc62` |
| `traceweave_engine/gtest/scan.py` | `e8f364e326919d260d1f68e676ac083f8fdf0920ff6b7f6ded344bd4f484a532` |
| `traceweave_engine/gtest/verify_domain.py` | `2f43251112c81f47845a282cfe28c114fcc0da94711f1240a96ec0fb6317c8f0` |
| `traceweave_engine/gtest/xmlimport.py` | `1da0192d93f50d9d5484f8081fc9bc4ffbed8b5bbd4eb438f6fd527bb531b924` |
| `traceweave_engine/modelio.py` | `e613d662d1a707abefbe5b44f71f8b813cdac9ee834a41aecb1050ffd3ae009f` |
| `traceweave_engine/models.py` | `23463cdf6eaf1c27eb710a3221bd910b5528e8f2b1feb77339279950c716a312` |
| `traceweave_engine/requirements.py` | `8351b27935cc713335ac2dcf2e84dc4ba1a67ab85fe22df42b9d2af4763f2238` |
| `traceweave_engine/verify.py` | `f0bf48a101ba30e816b63e81750fd8aa38b755450c4baa3ac298452b229f03f9` |

> 上表即 `verification/redteam/retest-r4/engine-sha256.txt` 完整 59 项（排序按清单）。含可选 `traceweave_engine/gtest/*`、`tests/test_gtest_*`、`demo/gtest/**` 与 `build/gtest-demo/**`；这些属最终产品内容，但独立红队未对其领域正确性作红队级审查（TW-FUN-018 NOT_VERIFIED），不因列出哈希获得资格信用。正式批准 TCI 需项目重新冻结并签批，不是本表哈希自动生效。

## 5. 依赖、运行环境与 GTest 边界（最终）

| 项 | 最终事实 / 待定 | 资格配置要求 |
|---|---|---|
| 运行时 | 纯 Python stdlib；无第三方 pip 运行依赖；开发 / 红队最终在 macOS 26.3 arm64、Python 3.14.6 本地；最终 299 tests 0.722s 含 skipped=1 环境性 parity 跳过 | 固定官方 Python 来源 / 版本 / 构建哈希 / stdlib、locale、TZ、文件系统、权限；其他 OS / Python patch 未测 |
| 构建 / 测试 runner | stdlib `unittest discover -s engine/tests -v`；无编译步骤；可选 GTest 文件输入为合成归档运行证据（非执行 GTest） | 记录 CI 镜像、命令、环境、原始日志哈希、目标环境重跑 `[TBD]` |
| 外部 Doxygen 官方二进制 | 仅 macOS 合成 lab 1.18.0；1.9.8 不等价；精确哈希 TBD | **不纳入本次 Engine TCI 资格信用**；若上游原生 XML 入信用链另评估 / 资格；外部 R4 未重跑真实 Doxygen，仅核心引擎 / catalog 哈希与合成候选 |
| 外部 DOORS 8.3 / 9.2 DXL | 模板未真实运行；真实位置 / 版本 / 权限 / 导出包装器 TBD | 现场授权验收后登记；非本 Engine TCI 已验项 |
| 可选 GTest 域 | 最终 engine 内含 `traceweave_engine/gtest/*`、测试 159 dev、demo / build gtest-demo；外部 GoogleTest 1.18.0 执行格式 / 旧 research 28 tests | 最终 R4 红队仅辅助运行自测 + `--include-tests` 前后回归，未独立领域正确性审查；不作为资格信用，范围建议排除或另验；若正式纳入须新增 TOR / 验证 / 责任 |
| 其他前端 / 供应链 | Web / Studio / VS Code / npm Vite 不纳入；其 lock / 漏洞 / SBOM 未审 | 不继承 Engine TCI；另立项评估 |
| 输入 / 运行配置 | 合成 ADM / GTest demo 哈希见上；真实项目批准快照 / 完整 commit / traceweave.json / 时间模式 TBD | 业务输入不作为工具配置项混同；受控归档，不公开真实敏感数据 |

## 6. 最终文档 / 记录清单与批准占位

| 文档 / 数据主题 | 本包位置 / 状态 | 正式批准? | 受控归档哈希 |
|---|---|---|---|
| 策略、TQP、TOR、需求、验证、TAS、记录模板 | 00–10、tc-template 等：DRAFT/TEMPLATE，最终回填 | 否 | `[TBD，批准版归档后计算]` |
| 最终独立红队报告、探针结果与 299 dev tests 原始日志 | `docs/verification/evidence-redteam-report.md`、`verification/redteam/retest-r4/**` | 独立报告事实，不是资格批准 | 见 §3.1 |
| TCI 配置索引 | 本文件 TEMPLATE | 否 | 本文自身不写自引用哈希；打包归档后登记包哈希 |

**有意未包含**：Web / Studio / VS Code 扩展；外部 Doxygen、DOORS DXL 运行时、GoogleTest 框架本身；旧 research 研究原型独立资产（其 28 tests不是最终产品 159）；真实项目数据；第三方版权标准全文；`__pycache__` / 临时产物 / 旧 R1 引擎字节（保留归档但不是当前基线）。正式批准 TCI 未形成，所有责任人 / 签名 TBD，不代签；最终 R4 核心通过不使本文件成为资格批准。

## 7. 变更影响与重建规则

最终冻结 `2026-12-17T04:53:24Z` 后任何源码 / 测试 / 配置 / 依赖 / 环境变化：记录旧→新 TCI / 清单哈希；评估受影响需求 / 用例 / 旧证据 / 消费者；完整回归与独立复测（新增反例重开 PR）；QA / 授权批准人签新基线。旧 R4 证据不得自动贴到新版本。哈希相同不代表环境 / 语义安全；哈希变必然需评估；本包自检只读重算并校验文字，不批准。
