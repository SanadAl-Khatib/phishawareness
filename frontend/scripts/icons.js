// The console's app icons (Phase 8, O2a): its mark - the same paths as components/icons.jsx `Mark` and
// public/favicon.svg, white on the teal tile - drawn into PNG files with nothing but Node (no image tool installed).
// Run from frontend/ after the mark changes:   node scripts/icons.js   (src/manifest.test.js finds a stale file).
// - The paths are read as SVG reads them (the commands the mark uses: M L H V A Z, absolute and relative); a stroke
//   is round at its joins and ends, so a pixel's sample is inside it when it lies within half the stroke's width of
//   the path - an arc is followed in short straight steps. A circle is a ring.
// - Each pixel is the share of its 6 x 6 samples inside the tile and the mark; only + - * / and the square root are
//   used where a sample is tested, and the arc's steps are rounded, so the pixels come out the same on every machine.
// - Written straight RGBA, each row unfiltered, at the strongest compression.
import { Buffer } from "node:buffer";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";
import { crc32, deflateSync } from "node:zlib";

export const MARK = {
  stroke: 1.75,
  paths: ["M12 3 21.5 20h-19Z", "M12.8 10.2v5a2.4 2.4 0 0 1-4.8 0v-1.3l1.2 1"],
  dots: [{ cx: 12.8, cy: 9.3, r: 0.9 }],
};
export const TILE = "#0a5f67";
// `mark`: the share of the icon the mark's 24-unit box spans - the favicon's 24 of 32; less where the system masks
// the icon (its safe circle is 80 % of the square)
export const ICONS = [
  { file: "icon-192.png", size: 192, shape: "rounded", mark: 24 / 32 },
  { file: "icon-512.png", size: 512, shape: "rounded", mark: 24 / 32 },
  { file: "maskable-512.png", size: 512, shape: "square", mark: 0.6 },
  { file: "apple-touch-icon.png", size: 180, shape: "square", mark: 24 / 32 },
];
const SAMPLES = 6;
const ROUNDED = 7 / 32;                                         // the favicon's corner: rx 7 of 32
const ARC_STEPS = 32;

const fixed = (n) => Math.round(n * 1e9) / 1e9;

// an arc's points, by the SVG specification's conversion from its end points to its centre (F.6.5)
function arcPoints([x1, y1], [rx, ry, turn, large, sweep, x2, y2]) {
  const phi = (turn * Math.PI) / 180;
  const cos = Math.cos(phi);
  const sin = Math.sin(phi);
  const dx = (x1 - x2) / 2;
  const dy = (y1 - y2) / 2;
  const px = cos * dx + sin * dy;
  const py = -sin * dx + cos * dy;
  let a = Math.abs(rx);
  let b = Math.abs(ry);
  const grow = (px * px) / (a * a) + (py * py) / (b * b);
  if (grow > 1) {
    a *= Math.sqrt(grow);
    b *= Math.sqrt(grow);
  }
  const top = a * a * b * b - a * a * py * py - b * b * px * px;
  const coef = (large !== sweep ? 1 : -1) * Math.sqrt(Math.max(0, top / (a * a * py * py + b * b * px * px)));
  const qx = (coef * a * py) / b;
  const qy = (-coef * b * px) / a;
  const cx = cos * qx - sin * qy + (x1 + x2) / 2;
  const cy = sin * qx + cos * qy + (y1 + y2) / 2;
  const angle = (ux, uy, vx, vy) => Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy);
  const start = angle(1, 0, (px - qx) / a, (py - qy) / b);
  let span = angle((px - qx) / a, (py - qy) / b, (-px - qx) / a, (-py - qy) / b);
  if (!sweep && span > 0) span -= 2 * Math.PI;
  if (sweep && span < 0) span += 2 * Math.PI;
  const points = [];
  for (let k = 1; k <= ARC_STEPS; k += 1) {
    const t = start + (span * k) / ARC_STEPS;
    points.push(k === ARC_STEPS ? [x2, y2]
      : [fixed(cx + a * Math.cos(t) * cos - b * Math.sin(t) * sin), fixed(cy + a * Math.cos(t) * sin + b * Math.sin(t) * cos)]);
  }
  return points;
}

// a path's strokes as straight pieces [x1, y1, x2, y2] - the commands the mark uses
export function pieces(d) {
  const tokens = d.match(/[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)/g);
  const out = [];
  let i = 0;
  let command = null;
  let at = [0, 0];
  let begin = [0, 0];
  const number = () => Number(tokens[i++]);
  const to = (point) => {
    out.push([at[0], at[1], point[0], point[1]]);
    at = point;
  };
  while (i < tokens.length) {
    if (/[A-Za-z]/.test(tokens[i])) command = tokens[i++];
    const rel = command === command.toLowerCase();
    const base = rel ? at : [0, 0];
    switch (command.toUpperCase()) {
      case "M":
        at = [base[0] + number(), base[1] + number()];
        begin = at;
        command = rel ? "l" : "L";                              // later pairs are lines
        break;
      case "L": to([base[0] + number(), base[1] + number()]); break;
      case "H": to([(rel ? at[0] : 0) + number(), at[1]]); break;
      case "V": to([at[0], (rel ? at[1] : 0) + number()]); break;
      case "A": {
        const [rx, ry, turn, large, sweep, x, y] = [number(), number(), number(), number(), number(), number(), number()];
        for (const point of arcPoints(at, [rx, ry, turn, large, sweep, base[0] + x, base[1] + y])) to(point);
        break;
      }
      case "Z": to(begin); break;
      default: throw new Error(`a path command the mark does not use: ${command}`);
    }
  }
  return out;
}

const HALF = MARK.stroke / 2;
// each straight piece with its box - half a stroke wider all round: a sample outside it is not near the piece
const SEGMENTS = MARK.paths.flatMap(pieces).map(([ax, ay, bx, by]) => ({ at: [ax, ay, bx, by],
  box: [Math.min(ax, bx) - HALF, Math.min(ay, by) - HALF, Math.max(ax, bx) + HALF, Math.max(ay, by) + HALF] }));
// ... and each dot (a ring) with its own
const DOTS = MARK.dots.map(({ cx, cy, r }) => ({ at: [cx, cy, r],
  box: [cx - r - HALF, cy - r - HALF, cx + r + HALF, cy + r + HALF] }));
const near = (u0, v0, u1, v1) => ({ box: [x0, y0, x1, y1] }) => !(u1 < x0 || u0 > x1 || v1 < y0 || v0 > y1);

// a sample of the mark's box inside the mark: within half a stroke of a piece, or on a ring - of those near its pixel
function inMark(u, v, pieces, dots) {
  for (const { at: [cx, cy, r] } of dots) {
    const d = Math.sqrt((u - cx) * (u - cx) + (v - cy) * (v - cy));
    if (d >= r - HALF && d <= r + HALF) return true;
  }
  for (const { at: [ax, ay, bx, by] } of pieces) {
    const ex = bx - ax;
    const ey = by - ay;
    const length = ex * ex + ey * ey;
    let t = length === 0 ? 0 : ((u - ax) * ex + (v - ay) * ey) / length;
    t = t < 0 ? 0 : t > 1 ? 1 : t;
    const qx = ax + t * ex - u;
    const qy = ay + t * ey - v;
    if (qx * qx + qy * qy <= HALF * HALF) return true;
  }
  return false;
}

function inTile(x, y, size, shape) {
  if (shape !== "rounded") return true;
  const r = size * ROUNDED;
  const cx = x < r ? r : x > size - r ? size - r : x;
  const cy = y < r ? r : y > size - r ? size - r : y;
  return (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r;
}

// an icon's pixels, straight RGBA
export function draw({ size, shape, mark }) {
  const tile = [1, 3, 5].map((k) => parseInt(TILE.slice(k, k + 2), 16));
  const scale = (size * mark) / 24;                             // pixels per unit of the mark's box
  const offset = (size - 24 * scale) / 2;
  const pixels = Buffer.alloc(size * size * 4);
  const all = SAMPLES * SAMPLES;
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      // only the pieces and dots whose boxes meet this pixel can hold one of its samples
      const close = near((x - offset) / scale, (y - offset) / scale, (x + 1 - offset) / scale, (y + 1 - offset) / scale);
      const pieces = SEGMENTS.filter(close);
      const dots = DOTS.filter(close);
      let covered = 0;
      let white = 0;
      for (let j = 0; j < SAMPLES; j += 1) {
        for (let i = 0; i < SAMPLES; i += 1) {
          const sx = x + (i + 0.5) / SAMPLES;
          const sy = y + (j + 0.5) / SAMPLES;
          if (!inTile(sx, sy, size, shape)) continue;
          covered += 1;
          if ((pieces.length || dots.length) && inMark((sx - offset) / scale, (sy - offset) / scale, pieces, dots)) {
            white += 1;
          }
        }
      }
      const at = (y * size + x) * 4;
      if (covered === 0) continue;                              // clear
      for (let c = 0; c < 3; c += 1) pixels[at + c] = Math.round((tile[c] * (covered - white) + 255 * white) / covered);
      pixels[at + 3] = Math.round((255 * covered) / all);
    }
  }
  return pixels;
}

const SIGNATURE = Buffer.from("89504e470d0a1a0a", "hex");
function chunk(type, data) {
  const head = Buffer.alloc(8);
  head.writeUInt32BE(data.length, 0);
  head.write(type, 4, "latin1");
  const tail = Buffer.alloc(4);
  tail.writeUInt32BE(crc32(Buffer.concat([head.subarray(4), data])), 0);
  return Buffer.concat([head, data, tail]);
}
export function png(size, pixels) {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(size, 0);
  header.writeUInt32BE(size, 4);
  header.set([8, 6, 0, 0, 0], 8);                               // 8 bits, RGBA, deflate, no filter set, no interlace
  const row = size * 4;
  const raw = Buffer.alloc((row + 1) * size);
  for (let y = 0; y < size; y += 1) pixels.copy(raw, y * (row + 1) + 1, y * row, (y + 1) * row);   // filter 0
  return Buffer.concat([SIGNATURE, chunk("IHDR", header), chunk("IDAT", deflateSync(raw, { level: 9 })),
    chunk("IEND", Buffer.alloc(0))]);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const out = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "icons");
  mkdirSync(out, { recursive: true });
  for (const icon of ICONS) {
    writeFileSync(join(out, icon.file), png(icon.size, draw(icon)));
    process.stdout.write(`${icon.file}\n`);
  }
}
