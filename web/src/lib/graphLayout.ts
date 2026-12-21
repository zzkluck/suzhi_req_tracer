import type { ModelIndex, RawCodeLocation, RawRequirement, RequirementStatus, TraceModel } from './model';

/**
 * Deterministic layered layout for the evidence graph.
 *
 *   Layer 01  DOORS LLR nodes      2 balanced columns (6 rows each for 12 LLRs)
 *   Layer 02  code symbol nodes    file groups packed into two balanced lanes
 *   Unresolved                    ghost LLR nodes under the code lanes, dashed
 *
 * The right ~300 units of the viewBox are intentionally kept free of nodes so
 * the node-inspector dock can sit there without covering evidence. Layouts are
 * purely arithmetic (no DOM measurement) and scale to larger models by adding
 * rows/columns rather than letting nodes collide.
 */
export interface ReqGraphNode {
  kind: 'requirement';
  graphId: string;
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  req: RawRequirement;
  status: RequirementStatus;
}
export interface LocGraphNode {
  kind: 'location';
  graphId: string;
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  loc: RawCodeLocation;
  status: 'linked' | 'orphan';
}
export interface GhostGraphNode {
  kind: 'ghost';
  graphId: string;
  id: string;
  requirementId: string;
  orphanUid: string;
  x: number;
  y: number;
  w: number;
  h: number;
}
export type GraphNodeItem = ReqGraphNode | LocGraphNode | GhostGraphNode;

export interface GraphEdge {
  id: string;
  from: string;
  to: string;
  path: string;
  status: 'linked' | 'orphan';
  requirementId: string;
  locationUid: string;
}

export interface GraphHeader {
  id: string;
  kind: 'column' | 'file' | 'ghost';
  title: string;
  meta: string;
  x: number;
  y: number;
  width: number;
}

export interface GraphLayout {
  width: number;
  height: number;
  nodes: GraphNodeItem[];
  edges: GraphEdge[];
  headers: GraphHeader[];
}

const cx = (x: number, y: number) => `${x.toFixed(1)} ${y.toFixed(1)}`;

export function buildGraphLayout(model: TraceModel, index: ModelIndex): GraphLayout {
  const reqs = model.requirements;
  const reqCount = reqs.length;
  const rowsPerCol = reqCount <= 12 ? 6 : reqCount <= 24 ? 8 : 10;
  const reqCols = Math.max(1, Math.ceil(Math.max(1, reqCount) / rowsPerCol));
  const rowsUsed = Math.max(1, Math.min(rowsPerCol, reqCount));

  const x0 = 30;
  const reqW = 164;
  const reqH = 46;
  const colGap = 14;
  const reqTop = 136;
  const rowStep = 71;
  const reqBlockW = reqCols * reqW + (reqCols - 1) * colGap;
  const reqBlockH = (rowsUsed - 1) * rowStep + reqH;

  const nodes: GraphNodeItem[] = [];
  const nodeById = new Map<string, GraphNodeItem>();

  reqs.forEach((req, i) => {
    const col = Math.floor(i / rowsPerCol);
    const row = i % rowsPerCol;
    const status: RequirementStatus = (index.linkedByReq.get(req.id)?.length ?? 0) > 0 ? 'covered' : 'gap';
    const node: ReqGraphNode = {
      kind: 'requirement',
      graphId: `req:${req.id}`,
      id: req.id,
      x: x0 + col * (reqW + colGap),
      y: reqTop + row * rowStep,
      w: reqW,
      h: reqH,
      req,
      status,
    };
    nodes.push(node);
    nodeById.set(node.graphId, node);
  });

  // ---------------------------------------------------------------- code lanes
  const rightStart = x0 + reqBlockW + 52;
  const codeW = 200;
  const codeH = 36;
  const laneOffset = 8; // keep a small stroke/glow gutter inside each lane
  const lanePitch = 224;
  const codeRowStep = 44;
  const groupHeaderH = 28;
  const groupGap = 16;

  const fileNames: string[] = [];
  for (const loc of model.codeLocations) if (!fileNames.includes(loc.file)) fileNames.push(loc.file);
  for (const f of model.sources.codeFiles.map((c) => c.file)) if (!fileNames.includes(f) && model.codeLocations.some((l) => l.file === f)) fileNames.push(f);

  interface FileGroup {
    file: string;
    locs: RawCodeLocation[];
    height: number;
    originalIndex: number;
  }
  const groups: FileGroup[] = fileNames.map((file, originalIndex) => {
    const locs = model.codeLocations
      .filter((l) => l.file === file)
      .slice()
      .sort((a, b) => a.tagLine - b.tagLine || a.anchorLine - b.anchorLine);
    return { file, locs, height: groupHeaderH + (Math.max(1, locs.length) - 1) * codeRowStep + codeH, originalIndex };
  }).filter((g) => g.locs.length > 0);

  const laneCount = groups.length <= 1 ? Math.max(1, groups.length) : 2;
  const lanes: Array<{ groups: FileGroup[]; load: number }> = Array.from({ length: laneCount }, () => ({ groups: [], load: 0 }));
  if (laneCount === 1) {
    lanes[0].groups = groups.slice();
  } else {
    // Longest-processing-time greedy packing balances group heights across lanes.
    [...groups]
      .sort((a, b) => b.height - a.height || a.originalIndex - b.originalIndex)
      .forEach((g) => {
        let best = 0;
        for (let i = 1; i < lanes.length; i++) if (lanes[i].load < lanes[best].load) best = i;
        lanes[best].groups.push(g);
        lanes[best].load += g.height + groupGap;
      });
    lanes.forEach((lane) => lane.groups.sort((a, b) => a.originalIndex - b.originalIndex));
    // Stable reading order left→right by the first file each lane contains.
    lanes.sort((a, b) => Math.min(...a.groups.map((g) => g.originalIndex)) - Math.min(...b.groups.map((g) => g.originalIndex)));
  }
  const laneHeights = lanes.map((l) =>
    l.groups.reduce((sum, g, i) => sum + g.height + (i > 0 ? groupGap : 0), 0),
  );
  const maxLaneH = Math.max(0, ...laneHeights);
  const lanesTop = reqTop + Math.max(0, Math.round((reqBlockH - maxLaneH) / 2));

  const headers: GraphHeader[] = [];
  headers.push({
    id: 'hdr-req',
    kind: 'column',
    title: '需求 · DOORS LLR',
    meta: `${reqCount} 条`,
    x: x0,
    y: reqTop - 32,
    width: reqBlockW,
  });
  headers.push({
    id: 'hdr-code',
    kind: 'column',
    title: '代码符号',
    meta: `${model.codeLocations.length} 处`,
    x: rightStart,
    y: reqTop - 32,
    width: 424,
  });

  lanes.forEach((lane, laneIdx) => {
    const laneX = rightStart + laneIdx * lanePitch;
    let y = lanesTop;
    for (const group of lane.groups) {
      headers.push({
        id: `hdr-file-${laneIdx}-${group.file}`,
        kind: 'file',
        title: group.file,
        meta: `${group.locs.length} 处标注`,
        x: laneX + laneOffset,
        y,
        width: codeW,
      });
      group.locs.forEach((loc, li) => {
        const node: LocGraphNode = {
          kind: 'location',
          graphId: `loc:${loc.uid}`,
          id: loc.uid,
          x: laneX + laneOffset,
          y: y + groupHeaderH + li * codeRowStep,
          w: codeW,
          h: codeH,
          loc,
          status: loc.status,
        };
        nodes.push(node);
        nodeById.set(node.graphId, node);
      });
      y += group.height + groupGap;
    }
  });

  const maxBottom = Math.max(reqTop + reqBlockH, ...nodes.map((n) => n.y + n.h));

  // ---------------------------------------------------------------- ghost LLR nodes for unresolved references
  const linkedEdges: GraphEdge[] = [];
  const orphanEdges: GraphEdge[] = [];
  const ghostsByReq = new Map<string, { locs: LocGraphNode[]; first: LocGraphNode }>();

  for (const loc of model.codeLocations) {
    const locNode = nodeById.get(`loc:${loc.uid}`) as LocGraphNode | undefined;
    if (!locNode) continue;
    if (loc.status === 'linked') {
      const reqNode = nodeById.get(`req:${loc.requirementId}`) as ReqGraphNode | undefined;
      if (!reqNode) continue;
      const x1 = reqNode.x + reqNode.w;
      const y1 = reqNode.y + reqNode.h / 2;
      const x2 = locNode.x;
      const y2 = locNode.y + locNode.h / 2;
      const dx = Math.max(46, (x2 - x1) * 0.5);
      linkedEdges.push({
        id: `e-${loc.uid}-${loc.requirementId}`,
        from: reqNode.graphId,
        to: locNode.graphId,
        path: `M ${cx(x1, y1)} C ${cx(x1 + dx, y1)}, ${cx(x2 - dx, y2)}, ${cx(x2, y2)}`,
        status: 'linked',
        requirementId: loc.requirementId,
        locationUid: loc.uid,
      });
    } else {
      const entry = ghostsByReq.get(loc.requirementId) ?? { locs: [], first: locNode };
      entry.locs.push(locNode);
      ghostsByReq.set(loc.requirementId, entry);
    }
  }

  let ghostX = rightStart + laneOffset;
  const ghostW = 204;
  const ghostH = 40;
  const ghostTop = maxBottom + 54;
  const ghostCols = Math.max(1, Math.floor((laneCount * lanePitch) / (ghostW + 18)));
  let gCount = 0;
  for (const [reqId, entry] of ghostsByReq) {
    const col = gCount % ghostCols;
    const row = Math.floor(gCount / ghostCols);
    const x = ghostX + col * (ghostW + 18);
    const y = ghostTop + row * (ghostH + 44);
    const ghostNode: GhostGraphNode = {
      kind: 'ghost',
      graphId: `ghost:${reqId}`,
      id: reqId,
      requirementId: reqId,
      orphanUid: entry.first.id,
      x,
      y,
      w: ghostW,
      h: ghostH,
    };
    nodes.push(ghostNode);
    nodeById.set(ghostNode.graphId, ghostNode);
    headers.push({
      id: `hdr-ghost-${reqId}`,
      kind: 'ghost',
      title: '未解析引用 · 不在 DOORS 基线中',
      meta: '',
      x,
      y: y - 21,
      width: ghostW,
    });
    for (const locNode of entry.locs) {
      const x1 = locNode.x + locNode.w;
      const y1 = locNode.y + locNode.h / 2;
      const x2 = x;
      const y2 = y + ghostH / 2;
      const dx = Math.max(34, Math.abs(x2 - x1) * 0.42);
      orphanEdges.push({
        id: `eo-${locNode.id}-${reqId}`,
        from: locNode.graphId,
        to: ghostNode.graphId,
        path: `M ${cx(x1, y1)} C ${cx(x1 + dx, y1)}, ${cx(x2 - dx, y2)}, ${cx(x2, y2)}`,
        status: 'orphan',
        requirementId: reqId,
        locationUid: locNode.id,
      });
    }
    gCount++;
  }

  const bottom = ghostTop + Math.ceil(gCount / ghostCols) * (ghostH + 44);
  const height = Math.max(636, Math.round((gCount > 602 ? 0 : bottom) + (gCount > 0 ? 22 : 56)));
  const width = Math.max(1160, rightStart + (laneCount - 1) * lanePitch + laneOffset + codeW + 300);

  return { width, height, nodes, edges: [...linkedEdges, ...orphanEdges], headers };
}
