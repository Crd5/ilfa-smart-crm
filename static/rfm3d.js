// Patients as solid points in RFM space: days since the last visit, visit count, money spent.
// Axes carry real numbers, filters above the stage hide points without rebuilding the scene,
// the nearest point under the cursor gets drop lines to the axes and a tooltip, a click opens the card.
const asset = (path) => new URL(`app/static/${path}`, window.location.href).href;
const scenes = new WeakMap();
const rub = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });

export default function (component) {
  const host = component.parentElement.querySelector(".scene");
  let state = scenes.get(host);
  if (!state) {
    state = { data: component.data, pick: component.setTriggerValue };
    state.ready = start(host, state);
    scenes.set(host, state);
  }
  state.data = component.data;
  state.pick = component.setTriggerValue;
  state.update?.();
  return () => {
    state.ready.then((dispose) => dispose());
    scenes.delete(host);
  };
}

const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
};

const short = (value) => value >= 1e6 ? `${String(value / 1e6).replace(".", ",")} млн` : value >= 1e3 ? `${value / 1e3} тыс.` : String(value);

async function start(host, state) {
  const THREE = await import(asset("vendor/three.module.min.js"));
  if (!document.createElement("canvas").getContext("webgl2")) {
    host.innerHTML = '<p class="fallback">Браузер не поддерживает WebGL. Включите плоский вид.</p>';
    return () => {};
  }

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  host.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100);
  scene.add(new THREE.HemisphereLight("#FFFFFF", "#3A4170", 2.1));
  const sun = new THREE.DirectionalLight("#FFFFFF", 1.4);
  sun.position.set(-2, 4, 3);
  scene.add(sun);
  const world = new THREE.Group();
  scene.add(world);
  const frameGroup = new THREE.Group();
  world.add(frameGroup);

  // Overlay: filters on top, axis labels, tooltip.
  const bar = el("div", "rfm-bar");
  const labels = el("div", "labels");
  const tooltip = el("div", "tip");
  host.append(bar, labels, tooltip);

  const sphere = new THREE.SphereGeometry(1, 14, 10);
  const material = new THREE.MeshLambertMaterial({ color: "#FFFFFF" });
  let points = null;
  let rows = [];
  let scale = new Float32Array(0);
  let goal = new Float32Array(0);
  const radius = 0.0135;

  // Hover marks: a ring that faces the camera and drop lines to the floor and the axes.
  const ring = new THREE.Mesh(new THREE.RingGeometry(1.35, 1.75, 32),
    new THREE.MeshBasicMaterial({ color: "#FFFFFF", depthTest: false, transparent: true }));
  ring.renderOrder = 10;
  ring.visible = false;
  world.add(ring);
  const dropGeometry = new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(new Array(18).fill(0), 3));
  const drop = new THREE.LineSegments(dropGeometry, new THREE.LineBasicMaterial({ color: "#FFFFFF", transparent: true, opacity: 0.7, depthTest: false }));
  drop.renderOrder = 9;
  drop.visible = false;
  world.add(drop);

  let anchors = [];
  let minSum = 0;
  let shown = new Set();
  let version = null;
  let born = performance.now();

  const line = (points, color, opacity) => new THREE.LineSegments(
    new THREE.BufferGeometry().setFromPoints(points.map((p) => new THREE.Vector3(...p))),
    new THREE.LineBasicMaterial({ color, transparent: opacity < 1, opacity }));

  // Box frame, grid at every tick and tick labels; the axes start at the near corner (-1, -1, 1).
  function buildFrame(axes) {
    for (const child of [...frameGroup.children]) { frameGroup.remove(child); child.geometry.dispose(); child.material.dispose(); }
    labels.replaceChildren();
    anchors = [];
    const grid = [];
    for (const [pos] of axes.x.ticks) grid.push([pos, -1, 1], [pos, -1, -1], [pos, -1, -1], [pos, 1, -1]);
    for (const [pos] of axes.y.ticks) grid.push([-1, pos, -1], [1, pos, -1], [1, pos, -1], [1, pos, 1]);
    for (const [pos] of axes.z.ticks) grid.push([-1, -1, pos], [1, -1, pos], [1, -1, pos], [1, 1, pos]);
    frameGroup.add(line(grid, "#3B4A9E", 0.55));
    frameGroup.add(line([[-1, -1, 1], [1, -1, 1], [-1, -1, 1], [-1, 1, 1], [-1, -1, 1], [-1, -1, -1],
      [1, -1, 1], [1, -1, -1], [1, -1, -1], [-1, -1, -1], [1, 1, -1], [-1, 1, -1], [1, 1, -1], [1, -1, -1],
      [-1, 1, -1], [-1, -1, -1], [1, 1, 1], [1, -1, 1], [1, 1, 1], [1, 1, -1]], "#5D6CC4", 0.8));

    // Anchors are functions of the edges nearest to the viewer, so labels never sit on top of the cloud.
    const label = (text, cls, axis, at) => {
      const span = el("span", cls, text);
      span.dataset.axis = axis;
      labels.append(span);
      anchors.push(at);
    };
    for (const [pos, text] of axes.x.ticks) label(text, "tick", "x", (e) => [pos, -1, e.z * 1.13]);
    for (const [pos, text] of axes.y.ticks) label(text, "tick", "y", (e) => [e.yx * 1.1, pos, e.yz * 1.1]);
    for (const [pos, text] of axes.z.ticks) label(text, "tick", "z", (e) => [e.x * 1.14, -1, pos]);
    label(axes.x.title, "axis", "tx", (e) => [0.2, -1, e.z * 1.42]);
    label(axes.y.title, "axis", "ty", (e) => [e.yx, 1.17, e.yz]);
    label(axes.z.title, "axis", "tz", (e) => [e.x * 1.38, -1, 0]);
  }

  function buildBar() {
    const { colors, names, counts, steps } = state.data;
    const sum = el("label", "rfm-sum");
    const caption = el("span", "", "Потратил от");
    const value = el("b", "", "0 ₽");
    const slider = el("input");
    Object.assign(slider, { type: "range", min: 0, max: steps.length - 1, step: 1, value: 0 });
    slider.setAttribute("aria-label", "Минимальная сумма");
    slider.addEventListener("input", () => {
      minSum = steps[Number(slider.value)];
      value.textContent = minSum ? `${short(minSum)} ₽` : "0 ₽";
      filter();
    });
    sum.append(caption, slider, value);
    const chips = el("div", "rfm-chips");
    for (const key of Object.keys(colors)) {
      const chip = el("label", "rfm-chip");
      chip.style.setProperty("--c", colors[key]);
      const box = el("input");
      box.type = "checkbox";
      box.checked = true;
      box.dataset.seg = key;
      box.addEventListener("change", () => {
        box.checked ? shown.add(key) : shown.delete(key);
        filter();
      });
      chip.append(box, el("i"), el("span", "", names[key]), el("b", "", rub.format(counts[key] ?? 0)));
      chips.append(chip);
    }
    const total = el("output", "rfm-total");
    bar.replaceChildren(sum, chips, total);
    shown = new Set(Object.keys(colors));
    minSum = 0;
  }

  function filter() {
    let visible = 0;
    rows.forEach((p, i) => {
      const on = shown.has(p.seg) && p.m >= minSum;
      goal[i] = on ? 1 : 0;
      visible += on;
    });
    const total = bar.querySelector(".rfm-total");
    if (total) total.textContent = `на сцене ${rub.format(visible)} из ${rub.format(rows.length)}`;
  }

  // Rebuild only when the data really changed: a Streamlit rerun sends the same version again.
  state.update = () => {
    if (state.data.version === version) return;
    version = state.data.version;
    rows = state.data.points;
    if (points) { world.remove(points); points.dispose(); }
    points = new THREE.InstancedMesh(sphere, material, Math.max(rows.length, 1));
    points.count = rows.length;
    const color = new THREE.Color();
    rows.forEach((p, i) => points.setColorAt(i, color.set(state.data.colors[p.seg])));
    if (points.instanceColor) points.instanceColor.needsUpdate = true;
    world.add(points);
    scale = new Float32Array(rows.length);
    goal = new Float32Array(rows.length).fill(1);
    buildFrame(state.data.axes);
    buildBar();
    filter();
    born = performance.now();
  };
  state.update();

  // Orbit by hand. Idle motion is a slow sway around the reading angle, so the axes stay in view.
  const home = -0.72;
  const view = { theta: home, phi: 0.34, radius: 5.2, phase: 0, idleSince: -1e9, inside: false };
  const pointer = { x: 0, y: 0, active: false, touch: false };
  let drag = null;
  let hovered = null;
  let tapped = null;
  const canvas = renderer.domElement;
  canvas.addEventListener("pointerdown", (e) => {
    move(e);
    drag = { x: e.clientX, y: e.clientY, moved: false };
  });
  window.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointermove", move);
  canvas.addEventListener("pointerenter", () => { view.inside = true; });
  canvas.addEventListener("pointercancel", () => { drag = null; view.idleSince = performance.now(); });
  canvas.addEventListener("pointerleave", (e) => {
    view.inside = false;
    if (e.pointerType !== "touch") pointer.active = false;
    view.idleSince = performance.now();
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    view.radius = Math.min(7, Math.max(2.4, view.radius + e.deltaY * 0.003));
  }, { passive: false });

  function move(e) {
    const box = canvas.getBoundingClientRect();
    pointer.x = e.clientX - box.left;
    pointer.y = e.clientY - box.top;
    pointer.touch = e.pointerType === "touch";
    pointer.active = true;
    view.idleSince = performance.now();
    if (!drag) return;
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 5) drag.moved = true;
    if (!drag.moved) return;
    view.theta -= dx * 0.008;
    view.phi = Math.min(1.35, Math.max(-0.1, view.phi + dy * 0.006));
    drag.x = e.clientX;
    drag.y = e.clientY;
  }

  function onUp() {
    if (drag && !drag.moved) {
      const index = nearest();
      // On a phone the first tap shows the patient, the second opens the card.
      if (index !== null && (!pointer.touch || tapped === index)) state.pick("pick", rows[index].id);
      tapped = pointer.touch ? index : null;
    }
    drag = null;
    view.idleSince = performance.now();
  }

  // The nearest visible point on screen within a generous radius: small points stay easy to catch.
  const projected = new THREE.Vector3();
  const matrix = new THREE.Matrix4();
  function nearest() {
    if (!pointer.active) return null;
    const width = host.clientWidth;
    const height = host.clientHeight;
    const reach = pointer.touch ? 26 : 16;
    let best = null;
    let bestDistance = reach * reach;
    let bestDepth = Infinity;
    for (let i = 0; i < rows.length; i++) {
      if (scale[i] < 0.5) continue;
      const p = rows[i];
      projected.set(p.x, p.y, p.z).applyMatrix4(world.matrixWorld).project(camera);
      const dx = (projected.x + 1) / 2 * width - pointer.x;
      const dy = (1 - projected.y) / 2 * height - pointer.y;
      const distance = dx * dx + dy * dy;
      // Points closer than 4 px count as one spot: the one nearer to the camera wins.
      if (distance < bestDistance - 16 || (distance < bestDistance + 16 && projected.z < bestDepth)) {
        best = i;
        bestDistance = Math.min(distance, bestDistance);
        bestDepth = projected.z;
      }
    }
    return best;
  }

  function showTip(index) {
    const p = rows[index];
    const { colors, names } = state.data;
    // Names come from the data: build the tooltip with textContent, never as HTML.
    const seg = el("span", "tip-seg", names[p.seg]);
    seg.style.setProperty("--c", colors[p.seg]);
    const facts = el("dl");
    for (const [term, value] of [["Потратил", `${rub.format(p.m)} ₽`], ["Визитов", rub.format(p.f)],
      ["Последний визит", p.r === 0 ? "сегодня" : `${rub.format(p.r)} дн. назад`]]) {
      facts.append(el("dt", "", term), el("dd", "", value));
    }
    tooltip.replaceChildren(el("b", "", p.name), seg, facts,
      el("em", "", pointer.touch ? "Нажмите ещё раз, чтобы открыть карточку" : "Нажмите, чтобы открыть карточку"));
    projected.set(p.x, p.y, p.z).applyMatrix4(world.matrixWorld).project(camera);
    const x = (projected.x + 1) / 2 * host.clientWidth;
    const y = (1 - projected.y) / 2 * host.clientHeight;
    const right = x + 18 + tooltip.offsetWidth < host.clientWidth - 8;
    tooltip.style.left = `${right ? x + 18 : Math.max(8, x - 18 - tooltip.offsetWidth)}px`;
    tooltip.style.top = `${Math.max(8, Math.min(y - tooltip.offsetHeight / 2, host.clientHeight - tooltip.offsetHeight - 8))}px`;
    tooltip.style.opacity = 1;
  }

  const resize = () => {
    const { width, height } = host.getBoundingClientRect();
    renderer.setSize(width, height);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };
  const sizeObserver = new ResizeObserver(resize);
  sizeObserver.observe(host);
  resize();

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const position = new THREE.Vector3();
  const size = new THREE.Vector3();
  const quaternion = new THREE.Quaternion();
  let frame = 0;
  let last = performance.now();
  const render = (time) => {
    frame = requestAnimationFrame(render);
    const dt = Math.min(64, time - last);
    last = time;
    if (document.hidden) return;

    // Sway only when nobody is pointing at the scene, and resume softly a moment later.
    const idle = !drag && !view.inside && time - view.idleSince > 1500 && tapped === null;
    if (idle && !reduced) {
      view.phase += dt * 0.00018;
      const target = home + Math.sin(view.phase) * 0.55;
      view.theta += (target - view.theta) * 0.02;
    }
    // Portrait phones: a closer camera, aimed higher so the cloud clears the taller filter strip.
    const portrait = camera.aspect < 1;
    camera.position.setFromSphericalCoords(view.radius * Math.max(1, 0.92 / camera.aspect), Math.PI / 2 - view.phi, view.theta);
    camera.lookAt(0, portrait ? 0.12 : -0.16, 0);
    world.updateMatrixWorld();
    camera.updateMatrixWorld();
    // Floor edges facing the camera carry the x and z ticks, the leftmost vertical edge carries the sums.
    const edges = { x: camera.position.x >= 0 ? 1 : -1, z: camera.position.z >= 0 ? 1 : -1, yx: -1, yz: 1 };
    let leftmost = Infinity;
    for (const [cx, cz] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) {
      const sx = projected.set(cx, 0, cz).project(camera).x;
      if (sx < leftmost) { leftmost = sx; edges.yx = cx; edges.yz = cz; }
    }

    // Points grow in once and shrink away when a filter hides them.
    const intro = reduced ? 1 : Math.min(1, (time - born) / 700);
    let changed = false;
    for (let i = 0; i < rows.length; i++) {
      const aim = goal[i] * (1 - (1 - intro) ** 3);
      const step = (aim - scale[i]) * 0.18;
      if (Math.abs(aim - scale[i]) < 0.002 && scale[i] === aim) continue;
      scale[i] = Math.abs(aim - scale[i]) < 0.002 ? aim : scale[i] + step;
      changed = true;
    }

    const next = drag?.moved ? null : (pointer.touch ? (tapped ?? null) : nearest());
    if (changed || next !== hovered) {
      for (let i = 0; i < rows.length; i++) {
        const p = rows[i];
        const r = radius * scale[i] * (i === next ? 2.2 : 1);
        position.set(p.x, p.y, p.z);
        size.set(r, r, r);
        points.setMatrixAt(i, matrix.compose(position, quaternion, size));
      }
      points.instanceMatrix.needsUpdate = true;
    }
    hovered = next;
    canvas.style.cursor = hovered !== null ? "pointer" : drag?.moved ? "grabbing" : "grab";

    if (hovered !== null && scale[hovered] > 0.5) {
      const p = rows[hovered];
      ring.position.set(p.x, p.y, p.z);
      ring.quaternion.copy(camera.quaternion);
      ring.scale.setScalar(radius * 2.4);
      ring.material.color.set(state.data.colors[p.seg]);
      ring.visible = true;
      const a = dropGeometry.attributes.position;
      [[p.x, p.y, p.z], [p.x, -1, p.z], [p.x, -1, p.z], [p.x, -1, edges.z], [p.x, -1, p.z], [edges.x, -1, p.z]]
        .forEach((v, i) => a.setXYZ(i, ...v));
      a.needsUpdate = true;
      drop.visible = true;
      showTip(hovered);
    } else {
      ring.visible = false;
      drop.visible = false;
      tooltip.style.opacity = 0;
      if (tapped !== null && (hovered === null)) tapped = null;
    }

    // HTML labels follow their 3D anchors; a tick that would collide with its neighbour hides.
    // Axis titles go first, so a tick under a title hides instead of the title.
    const placed = [];
    const order = [...labels.children].map((label, i) => [label, i]).sort((a, b) => b[0].dataset.axis.length - a[0].dataset.axis.length);
    order.forEach(([label, i]) => {
      const screen = projected.set(...anchors[i](edges)).project(camera);
      const x = (screen.x + 1) / 2 * host.clientWidth;
      const y = (1 - screen.y) / 2 * host.clientHeight;
      const half = label.offsetWidth / 2 + 6;
      const left = Math.max(half, Math.min(x, host.clientWidth - half));
      // Labels never slide under the filter strip: the sum axis title sits right below it at most.
      const top = Math.max(bar.offsetHeight + 4, Math.min(y, host.clientHeight - 12));
      label.style.left = `${left}px`;
      label.style.top = `${top}px`;
      const box = { l: left - half, r: left + half, t: top - 10, b: top + 10 };
      const clash = placed.some((o) => box.l < o.r && box.r > o.l && box.t < o.b && box.b > o.t);
      label.style.visibility = clash ? "hidden" : "visible";
      if (!clash) placed.push(box);
    });
    renderer.render(scene, camera);
  };
  frame = requestAnimationFrame(render);

  return () => {
    cancelAnimationFrame(frame);
    window.removeEventListener("pointerup", onUp);
    sizeObserver.disconnect();
    points?.dispose();
    sphere.dispose();
    material.dispose();
    renderer.dispose();
    host.replaceChildren();
  };
}
