// Last Lantern's spectator chart is presentation only. Plot the host's positions,
// never infer movement or passability from the illustrated streets below.
export const colors: Record<string, string> = {
  Nera: "#ff878e", Torren: "#6be2ce", Lark: "#ffd05e",
  "Princess Elara": "#fff3aa", "Road captain": "#fe725d",
  Serev: "#c4abff", Cinder: "#ffa36c", Vesper: "#72bfff",
};

type Point = { x: number; y: number };
type Sites = Record<string, number[]>;
type Brush = CanvasRenderingContext2D;
type Path = number[][];

function disk(g: Brush, x: number, y: number, r: number, fill: string | CanvasGradient, border?: string, width = 1) {
  g.beginPath();
  g.arc(x, y, r, 0, Math.PI * 2);
  g.fillStyle = fill;
  g.fill();
  if (border) {
    g.strokeStyle = border;
    g.lineWidth = width;
    g.stroke();
  }
}

// Paint the district once per camera framing. A fixed seed keeps details still
// across resizes, seeks, and live updates.
function terrain(g: Brush, scale: number) {
  let seed = 9173;
  function random() {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  function rect(x: number, y: number, w: number, h: number, color: string) {
    g.fillStyle = color;
    g.fillRect(x, y, w, h);
  }
  function line(points: Path, color: string, width: number) {
    g.beginPath();
    points.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y));
    g.strokeStyle = color;
    g.lineWidth = Math.max(width, 1 / scale);
    g.stroke();
  }
  g.lineJoin = "round";
  rect(-100, -100, 200, 200, "#243b36");
  for (let j = -14; j <= 9; j++) {
    for (let i = -16; i <= 22; i++) {
      rect(i - .5, j - .5, 1, 1, ["#29453b", "#30483f", "#2e433b", "#2e473f"][Math.floor(random() * 4)]);
      for (let k = 0; k < 8; k++) {
        disk(g, i + random() - .5, j + random() - .5, random() * .037, "#adc58c22");
      }
    }
  }

  const coast = [[-30, 4], [-6, 4], [-2, 2.5], [2, 2.5], [3, 3.5], [7, 3.5], [9, 2], [30, 2], [30, 30], [-30, 30]];
  const canal = [[4, -20], [4, -5], [5, -3], [5, 2], [4, 4], [4, 16]];
  line(coast, "#142e2f", .42);
  g.fillStyle = "#0f3543";
  g.fill();
  line(coast, "#69998b", .05);
  line(canal, "#152e30", 1.98);
  line(canal, "#547a70", 1.68);
  line(canal, "#123b49", 1.58);
  for (let i = 0; i < 710; i++) {
    const y = random() * 18 - 10;
    const x = y > 4 ? random() * 36 - 16 : (y < -4 ? 4 : 5) + random() * 1.2 - .7;
    rect(x, y, .04 + random() * .29, .016, "#74c3cd3a");
  }
  const roads = [
    [[-17, 0], [2, 0], [3, -1], [8, -1], [12, -4], [19, -4]],
    [[-15, -4], [2, -4], [3, -1]], [[0, -14], [0, 0], [1, 3]],
    [[0, -1], [-5, -1], [-7, 1]], [[7, -1], [10, 1]],
    [[7, -1], [7, 3], [5, 4]], [[-4, -5], [-4, 0]],
  ];
  for (const [color, width] of [["#192e2b", .96], ["#786643", .81], ["#a28b5e", .66]] as const) {
    roads.forEach(road => line(road, color, width));
  }
  for (let i = 0; i < 13; i++) rect(3.8 + i * .188, -1.47, .18, .94, i % 3 ? "#996944" : "#bf935d");
  for (const y of [-1.5, -.55]) rect(3.78, y, 2.44, .07, "#43342c");
  for (const x of [-5, -3, 1, 2, 5, 6, 9, 10]) {
    const y = x < 3 || x > 8 ? 1.8 : 3.1;
    for (let i = 0; i < 16; i++) {
      rect(x - .29, y + i * .115, .58, .108, i % 2 ? "#755d43" : "#836847");
      if (i % 5 === 0) {
        for (const edge of [-.26, .26]) disk(g, x + edge, y + i * .115, .06, "#382e23");
      }
    }
  }

  // Courtyards, roof ridges, lamplight and tree canopies.
  for (let j = -11; j <= 3; j++) {
    for (let i = -12; i < 17; i++) {
      if ((j >= 2 && i >= -5) || (i >= 3 && i <= 6) || [0, -1, -4].includes(j) ||
          [0, -4, 7].includes(i) || (i >= 8 && i <= 12 && j >= -3)) continue;
      const x = i + random() * .25 - .12, y = j + random() * .25 - .12;
      if (random() < .51) {
        for (let k = 0; k < 3; k++) {
          const u = x + random() * .5 - .25, v = y + random() * .5 - .25, r = .14 + random() * .15;
          disk(g, u + .04, v + .08, r, "#142f2a");
          disk(g, u, v, r, "#36583e", "#1b392f", .025);
          disk(g, u - .04, v - .05, r * .68, "#7da45a66");
        }
      } else {
        const w = .47 + random() * .34, h = .37 + random() * .29;
        rect(x - w / 2 + .05, y - h / 2 + .1, w, h, "#182827");
        rect(x - w / 2, y - h / 2, w, h, "#342925");
        rect(x - w / 2 + .025, y - h / 2 + .025, w - .05, h - .05, random() > .45 ? "#93543b" : "#5f6968");
        rect(x - w / 2 + .025, y, w - .05, h / 2 - .025, "#15232662");
        rect(x - w / 2, y, w, .028, "#efc790a3");
        rect(x - .08, y + h / 2, .16, .042, "#ffca6d");
      }
    }
  }
  for (let i = -16; i <= 23; i++) line([[i - .5, -16], [i - .5, 16]], "#cfdbb823", .008);
  for (let j = -15; j <= 16; j++) line([[-19, j - .5], [25, j - .5]], "#cfdbb823", .008);
}

function background(width: number, height: number, ratio: number, scale: number, cx: number, cy: number) {
  const image = document.createElement("canvas");
  image.width = Math.ceil((width + 2 * scale) * ratio);
  image.height = Math.ceil((height + 2 * scale) * ratio);
  const g = image.getContext("2d")!;
  g.translate(image.width / 2, image.height / 2);
  g.scale(ratio * scale, ratio * scale);
  g.translate(-cx, -cy);
  terrain(g, scale);
  return { image, cx, cy, scale, width, height, ratio };
}

const backgrounds = new WeakMap<HTMLCanvasElement, ReturnType<typeof background>>();

export function drawHarbor(
  canvas: HTMLCanvasElement,
  sites: Sites,
  roster: (Point & { name: string; hp: number })[],
  trails: Record<string, Point[]>,
  focus: string,
  voice?: { name: string; heardBy?: string[] },
  bubble?: HTMLDivElement | null,
) {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (!width || !height) return;
  const g = canvas.getContext("2d");
  if (!g) return;
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(width * ratio)) canvas.width = Math.round(width * ratio);
  if (canvas.height !== Math.round(height * ratio)) canvas.height = Math.round(height * ratio);
  g.setTransform(ratio, 0, 0, ratio, 0, 0);
  const selected = roster.find(p => p.name === focus);
  const bounds = selected ? [[selected.x, selected.y]] : roster.map(p => [p.x, p.y]);
  if (!selected) {
    bounds.push([-3, -3], [6, 1]);
    if (focus === "district") bounds.push(...Object.values(sites));
  }
  const xs = bounds.map(p => p[0]), ys = bounds.map(p => p[1]);
  const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
  const cx = (left + right) / 2, cy = (top + bottom) / 2;
  const scale = Math.max(1, Math.min(112, Math.floor(Math.min(
    (width - 54) / (right - left + 2),
    (height - 56) / (bottom - top + 3),
  ))));
  const x = (u: number) => width / 2 + (u - cx) * scale;
  const y = (v: number) => height / 2 + (v - cy) * scale;
  let bg = backgrounds.get(canvas);
  if (!bg || bg.width !== width || bg.height !== height || bg.ratio !== ratio ||
      bg.scale !== scale || Math.abs(bg.cx - cx) > .95 || Math.abs(bg.cy - cy) > .95) {
    bg = background(width, height, ratio, scale, cx, cy);
    backgrounds.set(canvas, bg);
  }
  const w = bg.image.width / ratio, h = bg.image.height / ratio;
  g.drawImage(bg.image, x(bg.cx) - w / 2, y(bg.cy) - h / 2, w, h);
  const shade = g.createRadialGradient(width / 2, height / 2, 0, width / 2, height / 2, Math.hypot(width, height) / 2);
  shade.addColorStop(.32, "#07191d04");
  shade.addColorStop(1, "#04141bbf");
  g.fillStyle = shade;
  g.fillRect(0, 0, width, height);
  g.textAlign = "center";
  g.textBaseline = "middle";
  g.fillStyle = "#f3d696";
  g.font = "bold 14px Georgia";
  g.fillText("N", width - 28, 20);
  g.beginPath();
  g.moveTo(width - 28, 30);
  g.lineTo(width - 36, 56);
  g.lineTo(width - 28, 49);
  g.lineTo(width - 20, 56);
  g.fill();

  // Spread stacked figures around their true tile, never altering their trails.
  const tokens = roster.map(p => {
    const stack = roster.filter(other => other.x === p.x && other.y === p.y);
    const theta = stack.indexOf(p) * 2 * Math.PI / stack.length - Math.PI / 2;
    const r = Math.max(9, Math.min(21, scale * (stack.length > 1 ? .18 : .34)));
    const orbit = stack.length > 1 ? (r + 2) / Math.sin(Math.PI / stack.length) : 0;
    const color = colors[p.name] ?? "#eee1bc";
    g.beginPath();
    for (const point of trails[p.name] ?? []) g.lineTo(x(point.x), y(point.y));
    g.lineTo(x(p.x), y(p.y));
    g.lineJoin = "round";
    g.lineWidth = 2.5;
    g.strokeStyle = color + "a6";
    g.stroke();
    return { name: p.name, u: x(p.x) + orbit * Math.cos(theta), v: y(p.y) + orbit * Math.sin(theta),
      anchorX: x(p.x), anchorY: y(p.y), r, color };
  });

  // Adjacent tiles can be smaller than a token on phones. Resolve overlaps
  // in screen space and tether displaced initials to the actual square.
  for (let pass = 0; pass < 8; pass++) {
    let moved = false;
    for (let i = 0; i < tokens.length; i++) {
      const a = tokens[i];
      for (let j = 0; j < i; j++) {
        const b = tokens[j];
        const dx = a.u - b.u, dy = a.v - b.v;
        const distance = Math.hypot(dx, dy);
        const shift = (a.r + b.r + 4 - distance) / 2;
        if (shift < .1) continue;
        const du = distance ? dx * shift / distance : shift;
        const dv = distance ? dy * shift / distance : 0;
        a.u += du;
        b.u -= du;
        a.v += dv;
        b.v -= dv;
        moved = true;
      }
    }
    if (!moved) break;
  }
  for (const { u, v, anchorX, anchorY, r, color } of tokens) {
    if (Math.hypot(anchorX - u, anchorY - v) <= r) continue;
    g.beginPath();
    g.moveTo(anchorX, anchorY);
    g.lineTo(u, v);
    g.lineWidth = 1.5;
    g.strokeStyle = color + "ae";
    g.stroke();
  }
  const occupied = [{ u: width - 28, v: 34, half: 16, height: 27 },
    ...Object.values(sites).map(([a, b]) => ({ u: x(a), v: y(b), half: 7, height: 7 })),
    ...tokens.map(t => ({ u: t.u, v: t.v, half: t.r + 3, height: t.r + 3 }))];
  for (const [name, [a, b]] of Object.entries(sites)) {
    const u = x(a), v = y(b);
    if (u < 0 || u > width || v < 0 || v > height) continue;
    const special = name === "East Causeway" || name === "Last Lantern Hearth";
    const hue = special ? "#ffcf79" : "#e4dec0";
    const radius = Math.max(12, scale * .68);
    const glow = g.createRadialGradient(u, v, 2, u, v, radius);
    glow.addColorStop(0, "#ffb34a89");
    glow.addColorStop(1, "#ffd87f00");
    disk(g, u, v, radius, glow);
    disk(g, u, v, Math.max(5, Math.min(scale * .23, 15)), "#372e25", hue, 1.8);
    disk(g, u, v, Math.min(5, scale * .1), hue);
    const label = name === "Last Lantern Hearth" ? "Last Lantern" : name;
    g.font = (special ? "bold " : "") + (scale < 40 ? 12 : 15) + "px Georgia";
    const half = g.measureText(label).width / 2 + 8;
    const tx = Math.min(width - half - 4, Math.max(half + 4, u));
    const offset = Math.min(48, Math.max(23, scale * .68 + 8)) * (b >= 0 || name === "East Culvert" ? 1 : -1);
    const ty = [v + offset, v - offset, v + 1.65 * offset, v - 1.65 * offset].find(j =>
      j >= 13 && j <= height - 13 &&
      !occupied.some(box => Math.abs(box.u - tx) < box.half + half + 3 && Math.abs(box.v - j) < box.height + 13));
    if (ty === undefined) continue;
    occupied.push({ u: tx, v: ty, half, height: 12 });
    g.fillStyle = "#0c1c1ff2";
    g.beginPath();
    g.roundRect(tx - half, ty - 11, half * 2, 22, 5);
    g.fill();
    g.fillStyle = hue;
    g.fillText(label, tx, ty + 1);
  }
  // Audience is frozen at the speech event. Never infer hearing from distance.
  const speaker = tokens.find(t=>t.name===voice?.name);
  if (voice && bubble) {
    const x0 = speaker?.u ?? width/2, y0 = speaker?.v ?? height;
    const w = bubble.offsetWidth, h = bubble.offsetHeight;
    const left = Math.min(width-w-9,Math.max(9,x0-w/2));
    const above = y0 > height/2;
    const top = above ? 9 : height-h-9;
    bubble.style.left = left+"px";
    bubble.style.top = top+"px";
    g.save();
    g.lineCap="round";
    const u=speaker?.u ?? left+w/2, v=speaker?.v ?? top+h;
    const accent=speaker?.color ?? "#ffe4a4";
    if(speaker) {
      g.beginPath();
      g.moveTo(Math.max(left+12,Math.min(left+w-12,u)),above?top+h:top);
      g.lineTo(u,v);
      g.strokeStyle=accent;
      g.lineWidth=1.5;
      g.stroke();
    }
    for (const other of tokens) {
      if (other.name===voice.name || !voice.heardBy?.includes(other.name)) continue;
      g.beginPath();
      g.moveTo(u,v);
      g.lineTo(other.u,other.v);
      g.lineWidth=5;
      g.strokeStyle="#071614cc";
      g.stroke();
      g.setLineDash([5,5]);
      g.lineWidth=2.5;
      g.strokeStyle=accent;
      g.stroke();
      g.setLineDash([]);
      disk(g,other.u,other.v,other.r+4,"#0c191d",accent,1.5);
    }
    if(speaker) disk(g,u,v,speaker.r+6,accent+"45",accent,3);
    g.restore();
  }
  for (const { name, u, v, r, color } of tokens) {
    if (name === focus) disk(g, u, v, r + 6, color + "33", color + "cc", 2);
    disk(g, u, v + 3, r + 3, "#061016b5");
    disk(g, u, v, r, "#0f202a", color, 2.5);
    disk(g, u, v, r - 3, color + "38");
    g.fillStyle = color;
    g.font = "bold " + Math.round(r * 1.24) + "px Georgia";
    g.fillText(name[0], u, v + 1);
  }
}
