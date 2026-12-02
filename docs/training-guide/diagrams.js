// Small SVG generators for the training guide. Run in the page before printing (Chromium).
// Each <div data-seq="name">, <div data-states="name">, <div data-chart="name"> is replaced by an inline SVG.
const NS = 'http://www.w3.org/2000/svg';
const C = { prod: '#2e7d32', scp: '#d9822b', cnp: '#1c5fa8', wm: '#c2477d', erp: '#6b7a6d', user: '#3d4a3f', ink: '#1d2a1f', ink2: '#4a5a4c', ink3: '#7a887b', rule: '#d9e2d6', wash: '#f4f7f1' };
const FONT = 'Nimbus Sans, DejaVu Sans, sans-serif';
const PFONT = 'Poppins, Nimbus Sans, sans-serif';

function el(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs || {}) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}
function text(parent, x, y, str, o = {}) {
  const t = el('text', { x, y, 'font-family': o.font || FONT, 'font-size': o.size || 11, fill: o.fill || C.ink, 'text-anchor': o.anchor || 'start', 'font-weight': o.weight || 400 }, parent);
  const lines = String(str).split('\n');
  lines.forEach((ln, i) => { const s = el('tspan', { x, dy: i ? (o.lh || (o.size || 11) * 1.25) : 0 }, t); s.textContent = ln; });
  return t;
}
function wrap(str, max) { // naive word wrap by char count
  const out = []; let cur = '';
  for (const w of String(str).split(' ')) { if ((cur + ' ' + w).trim().length > max && cur) { out.push(cur); cur = w; } else cur = (cur + ' ' + w).trim(); }
  if (cur) out.push(cur); return out.join('\n');
}
function arrowDefs(svg) {
  const defs = el('defs', {}, svg);
  for (const [id, col] of Object.entries({ a: C.ink2, ap: C.prod, as: C.scp, ac: C.cnp, aw: C.wm, ae: C.erp })) {
    const m = el('marker', { id: 'm' + id, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' }, defs);
    el('path', { d: 'M0,1 L10,5 L0,9 z', fill: col }, m);
  }
  const p = el('pattern', { id: 'hatch', width: 6, height: 6, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' }, defs);
  el('rect', { width: 6, height: 6, fill: '#fff' }, p);
  el('line', { x1: 0, y1: 0, x2: 0, y2: 6, stroke: '#000', 'stroke-width': 2.4, 'stroke-opacity': 0.35 }, p);
  return defs;
}
const mk = col => ({ [C.prod]: 'url(#map)', [C.scp]: 'url(#mas)', [C.cnp]: 'url(#mac)', [C.wm]: 'url(#maw)', [C.erp]: 'url(#mae)' }[col] || 'url(#ma)');

// ---------------------------------------------------------------- sequence diagrams
function seq(host, spec) {
  const W = 760, top = 14, headH = 34, rowH = spec.rowH || 30;
  const n = spec.actors.length, colW = W / n;
  const xs = spec.actors.map((a, i) => colW * i + colW / 2);
  const idx = Object.fromEntries(spec.actors.map((a, i) => [a.id, i]));
  const noteLines = m => { const i1 = idx[m.over[0]], i2 = idx[m.over[m.over.length - 1]]; const w = Math.abs(xs[i2] - xs[i1]) + colW * 0.84; return wrap(m.note, Math.floor(w / 5.4)).split('\n').length; };
  for (const m of spec.msgs) if (!m.note && m.from === m.to && !m.h) m.h = 1.35;
  for (const m of spec.msgs) if (m.note) m.h = Math.max(m.h || 0, (noteLines(m) * 11.5 + 16) / rowH);
  let rows = 0;
  for (const m of spec.msgs) rows += m.note ? (m.h || 1.25) : (m.h || 1);
  const H = top + headH + 16 + rows * rowH + 22;
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img' });
  arrowDefs(svg);
  spec.actors.forEach((a, i) => {
    const x = xs[i], bw = Math.min(colW - 12, 168);
    el('line', { x1: x, y1: top + headH, x2: x, y2: H - 8, stroke: a.color || C.ink3, 'stroke-width': 1, 'stroke-dasharray': '3 3', 'stroke-opacity': 0.7 }, svg);
    el('rect', { x: x - bw / 2, y: top, width: bw, height: headH, rx: 7, fill: a.color || C.user }, svg);
    text(svg, x, top + (a.sub ? 14 : 21), a.label, { anchor: 'middle', fill: '#fff', size: 10.5, font: PFONT, weight: 600 });
    if (a.sub) text(svg, x, top + 27, a.sub, { anchor: 'middle', fill: '#fff', size: 8.5 });
  });
  let y = top + headH + 22;
  spec.msgs.forEach((m, k) => {
    if (m.note) {
      const i1 = idx[m.over[0]], i2 = idx[m.over[m.over.length - 1]];
      const x1 = xs[Math.min(i1, i2)] - colW * 0.42, x2 = xs[Math.max(i1, i2)] + colW * 0.42;
      const h = (m.h || 1.25) * rowH - 6;
      el('rect', { x: x1, y: y - 12, width: x2 - x1, height: h, rx: 5, fill: m.warn ? '#fff5e1' : C.wash, stroke: m.warn ? '#e6c48a' : '#c9d9c3', 'stroke-width': 0.8 }, svg);
      text(svg, (x1 + x2) / 2, y + 2, wrap(m.note, Math.floor((x2 - x1) / 5.4)), { anchor: 'middle', size: 9.2, fill: C.ink2, lh: 11.5 });
      y += (m.h || 1.25) * rowH;
      return;
    }
    const a = xs[idx[m.from]], b = xs[idx[m.to]];
    const col = m.color || spec.actors[idx[m.from]].color || C.ink2;
    if (a === b) { // self call; drawn to the left on the last lifeline
      const left = idx[m.from] === n - 1;
      el('path', { d: left ? `M${a},${y} h-34 v12 h32` : `M${a},${y} h34 v12 h-32`, fill: 'none', stroke: col, 'stroke-width': 1.5, 'marker-end': mk(col) }, svg);
      text(svg, left ? a - 40 : a + 40, y + 9, m.label, { size: 9.5, fill: C.ink, anchor: left ? 'end' : 'start' });
    } else {
      el('line', { x1: a, y1: y, x2: b + (b > a ? -3 : 3), y2: y, stroke: col, 'stroke-width': 1.6, 'stroke-dasharray': m.dashed ? '5 4' : '', 'marker-end': mk(col) }, svg);
      const mid = (a + b) / 2;
      text(svg, mid, y - 5, m.label, { anchor: 'middle', size: 9.5, fill: C.ink, lh: 11 });
    }
    y += (m.h || 1) * rowH;
  });
  host.replaceWith(svg);
}

// ---------------------------------------------------------------- state diagrams (manual grid)
function states(host, spec) {
  const gx = spec.gx || 132, gy = spec.gy || 70, bw = spec.bw || 112, bh = 34;
  const cols = Math.max(...spec.nodes.map(n => n.x)) + 1, rowsN = Math.max(...spec.nodes.map(n => n.y)) + 1;
  const padTop = spec.labelsAbove ? 26 : 0;
  const W = Math.max(760, cols * gx + 20), H = rowsN * gy + 20 + padTop;
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}` });
  arrowDefs(svg);
  const off = (W - cols * gx) / 2;
  const pos = {};
  spec.nodes.forEach(n => { pos[n.id] = { x: off + n.x * gx + gx / 2, y: 14 + padTop + n.y * gy + bh / 2, n }; });
  const col = spec.color || C.prod;
  for (const e of spec.edges) {
    const A = pos[e.from], B = pos[e.to];
    let x1 = A.x, y1 = A.y, x2 = B.x, y2 = B.y;
    const dx = x2 - x1, dy = y2 - y1;
    if (Math.abs(dy) < 2) { x1 += Math.sign(dx) * bw / 2; x2 -= Math.sign(dx) * bw / 2; }
    else if (Math.abs(dx) < 2) { y1 += Math.sign(dy) * bh / 2; y2 -= Math.sign(dy) * bh / 2; }
    else { y1 += Math.sign(dy) * bh / 2; x2 -= Math.sign(dx) * bw / 2 * 0.0; y2 -= Math.sign(dy) * bh / 2; }
    let d, lx, ly;
    if (e.bend) { // curved back-edge
      const cy = Math.min(y1, y2) - e.bend;
      d = `M${x1},${A.y - bh / 2} C${x1},${cy} ${x2},${cy} ${x2},${B.y - bh / 2}`;
      lx = (x1 + x2) / 2; ly = A.y - 8.5 - 0.75 * e.bend;
    } else if (e.under) {
      const cy = Math.max(A.y, B.y) + e.under;
      d = `M${A.x},${A.y + bh / 2} C${A.x},${cy} ${B.x},${cy} ${B.x},${B.y + bh / 2}`;
      lx = (A.x + B.x) / 2; ly = A.y + bh / 2 + 0.75 * e.under + 12;
    } else if (Math.abs(dy) < 2 && spec.labelsAbove) { d = `M${x1},${y1} L${x2},${y2}`; lx = (x1 + x2) / 2; ly = y1 - bh / 2 - 6 - (String(e.label || '').split('\n').length - 1) * 10; }
    else { d = `M${x1},${y1} L${x2},${y2}`; lx = (x1 + x2) / 2; ly = (y1 + y2) / 2 - 5; }
    const ecol = e.color || C.ink2;
    el('path', { d, fill: 'none', stroke: ecol, 'stroke-width': 1.4, 'stroke-dasharray': e.dashed ? '4 3' : '', 'marker-end': mk(ecol) }, svg);
    if (e.label) {
      const vertical = Math.abs(dx) < 2 && !e.bend && !e.under;
      text(svg, vertical ? lx + 6 : lx, vertical ? ly + 8 : ly, e.label, { anchor: vertical ? 'start' : 'middle', size: 8.6, fill: C.ink2, lh: 10 });
    }
  }
  for (const k in pos) {
    const { x, y, n } = pos[k];
    const fill = n.kind === 'end' ? col : n.kind === 'bad' ? '#fbeaea' : n.kind === 'start' ? '#fff' : C.wash;
    el('rect', { x: x - bw / 2, y: y - bh / 2, width: bw, height: bh, rx: 17, fill, stroke: n.kind === 'bad' ? '#c0504d' : col, 'stroke-width': n.kind === 'start' ? 1.8 : 1.1 }, svg);
    text(svg, x, y + (n.sub ? -2 : 3.5), n.label, { anchor: 'middle', size: 9.6, font: PFONT, weight: 600, fill: n.kind === 'end' ? '#fff' : C.ink });
    if (n.sub) text(svg, x, y + 10, n.sub, { anchor: 'middle', size: 7.6, fill: n.kind === 'end' ? '#e8f5e9' : C.ink3 });
  }
  host.replaceWith(svg);
}

// ---------------------------------------------------------------- charts
function barDoctypes(host, data) {
  const W = 760, rowH = 40, left = 150, right = 70, top = 30;
  const H = top + data.length * rowH + 30;
  const max = 140, sx = v => (W - left - right) * v / max;
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}` });
  arrowDefs(svg);
  for (let v = 0; v <= max; v += 20) {
    const x = left + sx(v);
    el('line', { x1: x, y1: top - 6, x2: x, y2: H - 26, stroke: C.rule, 'stroke-width': 0.8 }, svg);
    text(svg, x, H - 12, v, { anchor: 'middle', size: 8.5, fill: C.ink3 });
  }
  data.forEach((d, i) => {
    const y = top + i * rowH;
    text(svg, left - 10, y + 13, d.label, { anchor: 'end', size: 10.5, font: PFONT, weight: 600 });
    text(svg, left - 10, y + 25, d.sub, { anchor: 'end', size: 8, fill: C.ink3 });
    const w1 = sx(d.docs), w2 = sx(d.child);
    el('rect', { x: left, y, width: w1, height: 24, rx: 3, fill: d.color }, svg);
    el('rect', { x: left + w1 + 2, y, width: w2, height: 24, rx: 3, fill: d.color }, svg);
    el('rect', { x: left + w1 + 2, y, width: w2, height: 24, rx: 3, fill: 'url(#hatch)', opacity: 0.55 }, svg);
    text(svg, left + w1 / 2, y + 16, d.docs, { anchor: 'middle', size: 9.5, fill: '#fff', weight: 700 });
    text(svg, left + w1 + 2 + w2 + 8, y + 16, `${d.docs + d.child} total`, { size: 9.5, fill: C.ink2 });
  });
  host.replaceWith(svg);
}

function radar(host, spec) {
  const W = 760, H = 440, cx = 380, cy = 220, R = 165, axes = spec.axes, n = axes.length;
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}` });
  const pt = (i, v) => { const a = -Math.PI / 2 + i * 2 * Math.PI / n; return [cx + Math.cos(a) * R * v / 3, cy + Math.sin(a) * R * v / 3]; };
  for (let lv = 1; lv <= 3; lv++) {
    el('polygon', { points: axes.map((_, i) => pt(i, lv).join(',')).join(' '), fill: lv === 3 ? '#fafcf9' : 'none', stroke: C.rule, 'stroke-width': 0.9 }, svg);
  }
  axes.forEach((a, i) => {
    const [x, y] = pt(i, 3);
    el('line', { x1: cx, y1: cy, x2: x, y2: y, stroke: C.rule, 'stroke-width': 0.9 }, svg);
    const [lx, ly] = pt(i, 3.42);
    text(svg, lx, ly + 3, a, { anchor: Math.abs(lx - cx) < 10 ? 'middle' : lx > cx ? 'start' : 'end', size: 9.8, font: PFONT, weight: 600, fill: C.ink2 });
  });
  [1, 2, 3].forEach(lv => text(svg, cx + 4, cy - R * lv / 3 + 10, ['', 'reads / touches', 'shares', 'owns'][lv], { size: 7.5, fill: C.ink3 }));
  spec.series.forEach(s => {
    const pts = s.values.map((v, i) => pt(i, Math.max(v, 0.15)));
    el('polygon', { points: pts.map(p => p.join(',')).join(' '), fill: s.color, 'fill-opacity': 0.08, stroke: s.color, 'stroke-width': 2, 'stroke-linejoin': 'round' }, svg);
    pts.forEach(p => el('circle', { cx: p[0], cy: p[1], r: 4, fill: s.color, stroke: '#fff', 'stroke-width': 2 }, svg));
  });
  host.replaceWith(svg);
}

window.addEventListener('DOMContentLoaded', () => {
  const S = window.SPECS || {};
  document.querySelectorAll('[data-seq]').forEach(h => seq(h, S[h.dataset.seq]));
  document.querySelectorAll('[data-states]').forEach(h => states(h, S[h.dataset.states]));
  document.querySelectorAll('[data-chart="doctypes"]').forEach(h => barDoctypes(h, S.doctypes));
  document.querySelectorAll('[data-chart="radar"]').forEach(h => radar(h, S.radar));
  document.body.dataset.ready = '1';
});
