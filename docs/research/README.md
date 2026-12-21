# TraceWeave 调研索引

## 需求管理与追溯平台竞争对标

- **报告：** [requirements-platform-benchmark.md](requirements-platform-benchmark.md)，中文，2026-12-22。
- **范围：** IBM Engineering Requirements Management DOORS Next 深度拆解；Jama Connect、Siemens Polarion ALM、Perforce ALM（原 Helix ALM）、PTC Codebeamer、Visure ALM；StrictDoc、Doorstop、sphinx-needs。覆盖对象模型、追溯／覆盖／suspect、基线／配置、评审／电子签、互操作、部署许可，以及针对 TraceWeave 的分期产品建议。
- **方法：** 公开桌面研究，实际访问并摘取官方文档／帮助／产品页，厂商营销与第三方评论单列；未购买许可、未登录试用、未做逐项实测。正文以 `[S#]`／`[T#]` 对应来源，文末列访问日期、版本与 URL；抓取失败或仅搜索摘要的来源单列。

### 摘要

DOORS Next 是 Jazz／ELM 上的 Web 协作式需求平台，不是 DOORS Classic 的简单网页版。它值得学的是版本化需求对象、显式类型链接、不可变基线与可编辑流的区分、有角色与冻结对象的评审、以及把机器 suspect 与人工 valid／invalid 分开。不宜照搬的是重 Jazz 多组件／全局配置治理、富文本协同编辑、通用工作流／电子签与通用报告基础设施。

对 TraceWeave 最有价值的增量是**可信变更闭环**：不可变快照台账、确定性基线 semantic diff、基于变更与显式链接的 suspect 候选及局部影响、覆盖／缺口多口径分视图、再有认证边界的非权威审阅处置日志和可复现离线证据包。建议 Top 5 中前四项为 P0，审阅责任日志为 P1；不进入通用需求编辑器或电子签章市场。报告成稿时的优先级均为研究建议，未实施、未由本次桌面研究验证并行 Phase1 后端状态。

**落地状态注记（2026-12-22 早晨，晚于报告成稿）：** 后续 Phase1 只读纵向切片已落地调研建议 R1 不可变快照/基本版本、R2 基线 semantic diff、R3 只读 suspect 候选、R4 的只读覆盖与缺口多口径工作台、R6 可复现审阅质量包；不是完整 R4 处置台，也不等于达成全部 benchmark parity。R5 身份绑定评审批注/电子签、R7 profile、R8 GTest 闭环、R9 批量分派及 R10+ 仍为 backlog。逐项映射、真实限制与证据见 [2026-12-22 早晨交接报告](../operations/night-delivery-2026-12-22.md)。
