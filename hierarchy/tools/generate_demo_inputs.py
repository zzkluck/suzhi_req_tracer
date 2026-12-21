#!/usr/bin/env python3
"""Regenerate the SYNTHETIC three-level demo input CSVs (run from anywhere).

These are authored demo fixtures, not DOORS exports and not certification data.
Outputs only under examples/multi-level-adm/requirements/.
"""
import sys, calendar, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'hierarchy'))
from tw_hierarchy.csvio import render_doors_snapshot, csv_field, BOM

OUT = ROOT / 'examples/multi-level-adm/requirements'
OUT.mkdir(parents=True, exist_ok=True)
TOP_MODULE = '/SSY_TraceWeave/ADM/TopLevelRequirements'
HLR_MODULE = '/SSY_TraceWeave/ADM/HighLevelRequirements'
LLR_MODULE = 'SSY_LowLevelRequirements'
LINK_MODULE = '/SSY_TraceWeave/ADM/TraceLinks'
TOP_VER = 'C.1'
HLR_VER = 'C.1'

def epoch(s):
    return str(calendar.timegm(time.strptime(s, '%Y-%m-%d %H:%M:%S')))

tops = [
 ('SSY-TOP-001', '提供可信的大气数据采样与飞行参数计算',
  '系统应持续获取可信的大气数据输入，对采样新鲜度与压力原始码值进行前置有效性判定，并据此计算压力高度与垂直速度，使飞行参数输出具有确定、可重复且边界清晰的行为。本条为合成演示的顶层任务级需求，经高级需求分解到低级需求与代码实现，不构成适航批准或认证依据。', '2026-11-18 09:00:00'),
 ('SSY-TOP-002', '提供及时、确定的高度超限告警',
  '系统应基于压力高度及时给出可预期、无抖动的高度超限告警与告警等级指示，在告警阈值和迟滞区间附近保持行为唯一，避免告警闪烁或等级跳变误导机组。本条为合成演示的顶层任务级需求，非真实航空器需求，也不作为符合性判定证据。', '2026-11-18 09:04:00'),
 ('SSY-TOP-003', '检测并隔离故障，保证失效安全输出',
  '系统应持续检测运行中的输入、计算与健康异常，对故障进行饱和计数、阈值锁存与受控恢复，并在上电或故障锁存期间把对外输出置于预定义的失效安全状态，防止错误数据继续驱动告警或显示。本条为合成演示的顶层任务级需求，非认证证据。', '2026-11-18 09:08:00'),
 ('SSY-TOP-004', '保障配置完整性与运行可维护性',
  '系统应通过看门狗约束软件执行时序、在加载时校验配置数据完整性，并保留维护诊断与趋势记录能力，使运行异常能够被发现、定位与恢复。本条为合成演示的顶层任务级需求；其中维护诊断能力在本次演示中仅分配到高级需求，未继续分解到低级需求，用于展示层间追溯缺口。', '2026-11-18 09:12:00'),
]

hlrs = [
 ('SSY-HLR-001', '采样有效性与压力输入合理性校验',
  '在每个 ADM 处理周期内，对采样时间戳新鲜度和压力 ADC 原始码值范围执行前置校验；仅当样本既未过期又处于有效量程内时才允许下游解算使用。校验应明确计数器回绕与量程端点行为，并向上支撑可信大气数据采样目标。', '2026-11-18 10:00:00'),
 ('SSY-HLR-002', '气压高度与垂直速度解算',
  '将已通过合理性校验的压力原始码值按 ISA 模型换算为压力高度并规范舍入，同时根据相邻周期高度差解算高度变化率并限幅为垂直速度，向告警与显示提供确定的飞行参数。', '2026-11-18 10:04:00'),
 ('SSY-HLR-003', '高度超限告警迟滞与等级映射',
  '在压力高度越限时产生带迟滞的告警锁存，并按压力高度区间向显示与告警消费者提供确定的告警等级映射，保证阈值边界附近告警不抖动、等级不发散。', '2026-11-18 10:08:00'),
 ('SSY-HLR-004', '故障计数累积、阈值锁存与恢复',
  '对运行中检测到的故障事件进行饱和递增计数，在计数达到阈值时锁存故障状态，并在连续若干个有效周期后按规则清除锁存，以区分瞬时扰动与持续故障，避免故障状态无界增长或永久锁死。', '2026-11-18 10:12:00'),
 ('SSY-HLR-005', '看门狗服务与配置完整性校验',
  '通过看门狗服务窗口约束主循环时序，并在加载配置表时校验其 CRC-16/CCITT 完整性，防止失控执行或损坏配置影响大气数据输出；该高级需求同时受系统可用性与配置完整性两个顶层目标约束。', '2026-11-18 10:16:00'),
 ('SSY-HLR-006', '上电与失效安全输出管理',
  '在上电初始化和故障锁存期间，将告警与输出通道置于预定义的失效安全默认状态，仅当系统进入有效运行状态后才允许输出正常测量值。', '2026-11-18 10:20:00'),
 ('SSY-HLR-007', '告警、故障状态与失效安全输出协调',
  '当高度告警与故障锁存同时出现时，协调告警等级映射与失效安全输出覆写，使最终对外输出一致、可预测，且故障状态不会被误表示为正常测量结果；该高级需求由告警与失效安全两个顶层目标共同约束。', '2026-11-18 10:24:00'),
 ('SSY-HLR-008', '维护诊断记录与趋势上报',
  '聚合运行期故障、告警与恢复事件，为地面维护提供诊断记录与趋势上报接口。该高级需求为合成演示中刻意保留的层间缺口：已被顶层目标分配，但尚未分解到任何低级需求或代码实现，平台应显式报告其下游追溯缺失。', '2026-11-18 10:28:00'),
]

top_rows = []
for i, (rid, title, text, mod) in enumerate(tops):
    top_rows.append([rid, title, text, TOP_MODULE, TOP_VER, str(2011 + i), str(682011 + i), 'Synthetic-Demo', epoch(mod)])
hlr_rows = []
SYNTH_NOTE = '（合成演示高级需求，非真实适航需求，不构成批准或认证证据。）'
for i, (rid, title, text, mod) in enumerate(hlrs):
    if SYNTH_NOTE not in text:
        text = text + SYNTH_NOTE
    hlr_rows.append([rid, title, text, HLR_MODULE, HLR_VER, str(3011 + i), str(783011 + i), 'Synthetic-Demo', epoch(mod)])
HEADER = 'ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified'.split(',')
(OUT / 'TOP_Snapshot.doors.csv').write_bytes(render_doors_snapshot(HEADER, top_rows))
(OUT / 'HLR_Snapshot.doors.csv').write_bytes(render_doors_snapshot(HEADER, hlr_rows))

# (raw Source, raw Target, Relation, LinkType)
raw_links = [
 ('SSY-TOP-001','SSY-HLR-001','derives','Derives'),
 ('SSY-TOP-001','SSY-HLR-002','derives','Derives'),
 ('SSY-TOP-002','SSY-HLR-003','derives','Derives'),
 ('SSY-TOP-002','SSY-HLR-007','derives','Derives'),
 ('SSY-TOP-003','SSY-HLR-004','derives','Derives'),
 ('SSY-TOP-003','SSY-HLR-005','derives','Derives'),
 ('SSY-TOP-003','SSY-HLR-006','derives','Derives'),
 ('SSY-TOP-003','SSY-HLR-007','derives','Derives'),
 ('SSY-HLR-005','SSY-TOP-004','derives','Derives'),   # exported low->high; normalized to TOP-004 -> HLR-005
 ('SSY-TOP-004','SSY-HLR-008','derives','Derives'),
 ('SSY-HLR-001','SSY-LLR-001','refines','Refines'),
 ('SSY-HLR-001','SSY-LLR-002','refines','Refines'),
 ('SSY-HLR-002','SSY-LLR-003','refines','Refines'),
 ('SSY-HLR-002','SSY-LLR-004','refines','Refines'),
 ('SSY-HLR-003','SSY-LLR-005','refines','Refines'),
 ('SSY-HLR-003','SSY-LLR-011','refines','Refines'),
 ('SSY-HLR-004','SSY-LLR-006','refines','Refines'),
 ('SSY-HLR-004','SSY-LLR-007','refines','Refines'),
 ('SSY-HLR-004','SSY-LLR-012','refines','Refines'),
 ('SSY-HLR-005','SSY-LLR-008','refines','Refines'),
 ('SSY-HLR-005','SSY-LLR-009','refines','Refines'),
 ('SSY-LLR-012','SSY-HLR-005','refines','Refines'),   # exported low->high; normalized to HLR-005 -> LLR-012
 ('SSY-HLR-006','SSY-LLR-010','refines','Refines'),
 ('SSY-HLR-007','SSY-LLR-011','refines','Refines'),
 ('SSY-HLR-007','SSY-LLR-010','refines','Refines'),
]
module_of = {}
for i, rid in enumerate(r[0] for r in top_rows): module_of[rid] = TOP_MODULE
for i, rid in enumerate(r[0] for r in hlr_rows): module_of[rid] = HLR_MODULE
for i in range(1, 13): module_of[f'SSY-LLR-{i:03d}'] = LLR_MODULE
LINK_HEADER = ['LinkID','SourceID','TargetID','Relation','SourceModule','TargetModule','LinkModule','LinkType','Status']
link_rows = []
for i, (src, tgt, rel, lt) in enumerate(raw_links, start=1):
    link_rows.append([f'LNK-{i:04d}', src, tgt, rel, module_of[src], module_of[tgt], LINK_MODULE, lt, 'active'])
body = '\r\n'.join([','.join(LINK_HEADER)] + [','.join(csv_field(c) for c in row) for row in link_rows]) + '\r\n'
(OUT / 'TRACE_LINKS.doors.csv').write_bytes(BOM + body.encode('utf-8'))
print('generated', len(top_rows), len(hlr_rows), len(link_rows))
