// Lay out linked records in open space, then fit the finished geometry inside the viewport.
export function placeNodes(nodes, edges, width, height) {
  const ideal = Math.max(32, Math.min(112, Math.sqrt(width * height / nodes.length) * .7));
  for (const [i, node] of nodes.entries()) {
    const angle = i * 2.39996, radius = ideal * Math.sqrt(i + 1);
    node.x = Math.cos(angle) * radius;
    node.y = Math.sin(angle) * radius;
  }
  const rounds = Math.min(150, Math.ceil(5e6 / (nodes.length * nodes.length)));
  for (let k = 0; k < rounds; k++) {
    for (const n of nodes) {
      n.dx = -.08 * n.x;
      n.dy = -.08 * n.y;
    }
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i], b = nodes[j];
        const dx = a.x - b.x || .1, dy = a.y - b.y;
        const force = ideal * ideal / Math.max(36, dx * dx + dy * dy);
        a.dx += dx * force; a.dy += dy * force;
        b.dx -= dx * force; b.dy -= dy * force;
      }
    }
    for (const [a, b] of edges) {
      const dx = b.x - a.x, dy = b.y - a.y, length = Math.hypot(dx, dy) || 1;
      const force = .65 * (length - ideal) / length;
      a.dx += dx * force; a.dy += dy * force;
      b.dx -= dx * force; b.dy -= dy * force;
    }
    const step = ideal * (.26 * (1 - k / rounds) + .01);
    for (const n of nodes) {
      const scale = Math.min(1, step / (Math.hypot(n.dx, n.dy) || 1));
      n.x += n.dx * scale;
      n.y += n.dy * scale;
    }
  }
  let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
  for (const n of nodes) {
    left = Math.min(left, n.x); right = Math.max(right, n.x);
    top = Math.min(top, n.y); bottom = Math.max(bottom, n.y);
  }
  const x = (left + right) / 2, y = (top + bottom) / 2;
  const pad = Math.min(48, width * .13);
  const fit = Math.min(1.7, (width - pad * 2) / (right - left || 1), (height - pad * 2) / (bottom - top || 1));
  for (const n of nodes) {
    n.x = width / 2 + (n.x - x) * fit;
    n.y = height / 2 + (n.y - y) * fit;
  }
}

export function mapLabels(nodes, width, height, measure, focus) {
  const boxes = nodes.map(n => [n.x - 9, n.y - 9, n.x + 9, n.y + 9]);
  const placed = new Map();
  const order = [...nodes].sort((a, b) => Number(b.id === focus) - Number(a.id === focus)
    || Number(b.type === "topic") - Number(a.type === "topic") || b.degree - a.degree);
  const overlaps = (a, b) => a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];
  for (const n of order) {
    const title = n.label.length > 29 ? n.label.slice(0, 28) + "…" : n.label;
    const w = measure(title), gap = 13;
    const positions = [[n.x + gap, n.y + 4], [n.x - gap - w, n.y + 4], [n.x - w / 2, n.y - gap], [n.x - w / 2, n.y + gap + 10]];
    for (const [x, y] of positions) {
      const box = [x - 2, y - 12, x + w + 2, y + 4];
      if (box[0] < 8 || box[1] < 8 || box[2] > width - 8 || box[3] > height - 8 || boxes.some(other => overlaps(box, other))) continue;
      boxes.push(box);
      placed.set(n.id, {x, y, title});
      break;
    }
  }
  return placed;
}
