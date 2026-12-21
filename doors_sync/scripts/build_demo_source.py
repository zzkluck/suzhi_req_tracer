#!/usr/bin/env python3
"""Regenerate the fully synthetic DOORS demo source tree (no real DOORS data).

Run from anywhere:  python3 doors_sync/scripts/build_demo_source.py
Outputs UTF-8 BOM + CRLF + RFC-4180 quoted CSV under doors_sync/demo/doors-source/.
This is synthetic demo data explicitly labelled as such; it is NOT exported
from Rational DOORS.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "demo" / "doors-source"
BOM = b"\xef\xbb\xbf"
REQ_HEADER = "ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified"
LINK_HEADER = "LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status"


def q(value: object) -> str:
    return '"' + str(value).replace('"', '""') + '"'


def write_csv(path: Path, header: str, rows: list[list[object]]) -> None:
    lines = [header]
    for row in rows:
        lines.append(",".join(q(value) for value in row))
    data = BOM + ("\r\n".join(lines) + "\r\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


TOP = [
    ("TOP-001", "飞行模式与显示", "顶层需求：系统应连续判定当前飞行阶段并显示飞行模式；合成演示数据，非真实项目需求。", "Approved"),
    ("TOP-002", "进近与着陆引导", "顶层需求：系统应提供进近与着陆引导能力，并保持告警一致性。", "Approved"),
    ("TOP-003", "告警与完整性", "顶层需求：当引导能力降级或数据完整性不足时，系统应产生可辨识告警。", "Approved"),
]
HLR_12 = [
    ("HLR-001", "飞行阶段判定", "高级需求：依据空地信号与高度状态判定飞行阶段；阶段切换不得出现未定义状态。", "Approved"),
    ("HLR-002", "模式切换与显示同步", "高级需求：飞行模式切换后，应在规定周期内同步飞行模式显示。", "Approved"),
    ("HLR-003", "进近引导计算", "高级需求：按批准的引导律计算横向与垂直偏差。", "Approved"),
    ("HLR-004", "着陆拉平提示", "高级需求：低于拉平高度时，应产生拉平提示。", "Approved"),
    ("HLR-005", "完整性告警", "高级需求：引导数据超出完整性限制时，应降级显示并告警。", "Approved"),
]
HLR_13 = [list(r) for r in HLR_12]
HLR_13[2][2] = "高级需求：按 1.3 修订后的引导律计算横向与垂直偏差，并保留完整性监控。"
HLR_13.append(("HLR-006", "复飞决断提示", "高级需求：满足复飞条件时，应提示机组复飞并显示复飞模式。", "Approved"))

LLR_12 = [
    ("LLR-001", "模式判定输入采集", "低级需求：以 20 ms 周期采集空地离散量、无线电高度和惯导有效性；不得对缺失输入作默认有效处理。", "Approved"),
    ("LLR-002", "模式切换防抖", '低级需求：模式候选在 200 ms 内抖动时，应保持当前模式并记录事件；"防抖窗口"不得跨越飞行阶段边界，且必须处理逗号、引号与换行。\n注：合成演示数据，含嵌入换行。', "Approved"),
    ("LLR-003", "FMA 显示更新", "低级需求：飞行模式切换确认后 ≤ 200 ms 更新 FMA 显示；显示源应唯一。", "Approved"),
    ("LLR-004", "进近下滑道偏差计算", "低级需求：按 20 ms 周期计算下滑道偏差，并进行合理性限幅。", "Approved"),
    ("LLR-005", "拉平提示触发", "低级需求：无线电高度低于 50 ft 且下降率有效时，置位拉平提示。", "Approved"),
    ("LLR-006", "超限告警输出", "低级需求：当垂直偏差超过限制持续 500 ms 时，输出超限告警。", "Approved"),
    ("LLR-007", "显示源一致性检查", "低级需求：每个显示周期比对 FMA 显示源标识，不一致时记录故障。", "Approved"),
]
LLR_13 = [list(r) for r in LLR_12]
LLR_13[1][2] = '低级需求：模式候选在 150 ms 内抖动时，应保持当前模式并记录事件；"防抖窗口"不得跨越飞行阶段边界，且必须处理逗号、引号与换行。\n注：合成演示数据，1.3 修订；含嵌入换行。'
LLR_13[4][2] = "低级需求：无线电高度低于 60 ft 且下降率有效时，置位拉平提示，并允许复飞模式接管。"
LLR_13.append(("LLR-008", "复飞模式触发", "低级需求：检测到复飞条件且复飞开关置位时，在 100 ms 内请求复飞模式并通知显示。", "Approved"))

HLR_CURRENT = [list(r) for r in HLR_13]
HLR_CURRENT[2][1] = "进近引导计算（工作草案）"
HLR_CURRENT[2][2] = "高级需求（工作草案）：按修订后的引导律计算横向与垂直偏差，并增加复飞预测监控。未批准。"
HLR_CURRENT[2][3] = "In Review"
LLR_CURRENT = [list(r) for r in LLR_13]
LLR_CURRENT[1][2] = '低级需求（工作草案）：模式候选在 250 ms 内抖动时，应保持当前模式并记录事件；"防抖窗口"不得跨越飞行阶段边界。\n注：工作预览草案，未批准，仅用于演示 CURRENT。'
LLR_CURRENT[1][3] = "In Review"
LLR_CURRENT.append(("LLR-009", "复飞确认对话（草案）", "工作草案：向机组显示复飞确认。该行未获批准，仅用于演示 CURRENT 工作预览，不得作为证据。", "Draft"))

TOP_PATH = "/Demo/SSY/TOP"
HLR_PATH = "/Demo/SSY/HLR"
LLR_PATH = "/Demo/SSY/LLR"
LINK_PATH = "/Demo/SSY/TRACE_LINKS"


def requirement_rows(module_prefix: str, module_path: str, rows: list[tuple], version: str) -> list[list[object]]:
    out: list[list[object]] = []
    for absno, (req_id, title, text, status) in enumerate(rows, start=1):
        modified = 1765000000 + absno * 37
        out.append([req_id, title, text, module_path, version, absno, f"DEMO-{module_prefix}-{absno:04d}", status, modified])
    return out


def link_row(link_id: str, source: str, target: str, source_module: str, target_module: str, status: str = "Approved") -> list[object]:
    return [link_id, source, target, "refines", source_module, target_module, LINK_PATH, "traceability", status]


def links_for(hlr_rows: list[tuple], llr_rows: list[tuple], extra: list[list[object]] | None = None, status_override: dict[str, str] | None = None) -> list[list[object]]:
    rows: list[list[object]] = []
    top_of = {"HLR-001": "TOP-001", "HLR-002": "TOP-001", "HLR-003": "TOP-002", "HLR-004": "TOP-002", "HLR-005": "TOP-003", "HLR-006": "TOP-003", "HLR-007": "TOP-003"}
    for hlr_id, *_ in hlr_rows:
        rows.append(link_row(f"LNK-{int(hlr_id.split('-')[1]):03d}", hlr_id, top_of[hlr_id], HLR_PATH, TOP_PATH))
    hlr_of = {"LLR-001": "HLR-001", "LLR-002": "HLR-002", "LLR-003": "HLR-002", "LLR-004": "HLR-003", "LLR-005": "HLR-004", "LLR-006": "HLR-005", "LLR-007": "HLR-002", "LLR-008": "HLR-006", "LLR-009": "HLR-006"}
    for llr_id, *_ in llr_rows:
        rows.append(link_row(f"LNK-{100 + int(llr_id.split('-')[1]):03d}", llr_id, hlr_of[llr_id], LLR_PATH, HLR_PATH))
    if extra:
        rows.extend(extra)
    if status_override:
        for row in rows:
            if row[0] in status_override:
                row[8] = status_override[row[0]]
    return rows


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    for label, dirname, version, hlr_rows, llr_rows, link_status in (
        ("1.2", "baseline-1.2", "1.2", HLR_12, LLR_12, "Approved"),
        ("1.3", "baseline-1.3", "1.3", HLR_13, LLR_13, "Approved"),
    ):
        d = ROOT / dirname
        write_csv(d / "TOP.doors.csv", REQ_HEADER, requirement_rows("TOP", TOP_PATH, TOP, version))
        write_csv(d / "HLR.doors.csv", REQ_HEADER, requirement_rows("HLR", HLR_PATH, hlr_rows, version))
        write_csv(d / "LLR.doors.csv", REQ_HEADER, requirement_rows("LLR", LLR_PATH, llr_rows, version))
        links = links_for(hlr_rows, llr_rows)
        assert all(row[8] == link_status for row in links)
        write_csv(d / "TRACE_LINKS.doors.csv", LINK_HEADER, links)
    d = ROOT / "working-preview"
    write_csv(d / "TOP.doors.csv", REQ_HEADER, requirement_rows("TOP", TOP_PATH, TOP, "CURRENT"))
    write_csv(d / "HLR.doors.csv", REQ_HEADER, requirement_rows("HLR", HLR_PATH, HLR_CURRENT, "CURRENT"))
    write_csv(d / "LLR.doors.csv", REQ_HEADER, requirement_rows("LLR", LLR_PATH, LLR_CURRENT, "CURRENT"))
    links = links_for(HLR_CURRENT, LLR_CURRENT, status_override={"LNK-102": "In Review", "LNK-109": "Draft"})
    write_csv(d / "TRACE_LINKS.doors.csv", LINK_HEADER, links)
    # The source index is written separately as a checked-in file.  It is
    # intentionally NOT derived from exchange/config.json (the export station
    # keeps its own approved-baseline view).


if __name__ == "__main__":
    main()
