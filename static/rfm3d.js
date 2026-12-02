// Patients as glowing points in RFM space: how long ago, how often, how much.
// Drag to turn, wheel to zoom, legend filters segments, click a point to open the patient card.
const asset = (path) => new URL(`app/static/${path}`, window.location.href).href;
const scenes = new WeakMap();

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

function glowTexture(THREE) {
  const dot = Object.assign(document.createElement("canvas"), { width: 64, height: 64 });
  const g = dot.getContext("2d");
  const fill = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  fill.addColorStop(0, "rgba(255,255,255,1)");
  fill.addColorStop(0.22, "rgba(255,255,255,.95)");
  fill.addColorStop(0.42, "rgba(255,255,255,.35)");
  fill.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = fill;
  g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(dot);
}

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
  const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
  const world = new THREE.Group();
  scene.add(world);

  // A unit cube from -1 to 1: floor grid, back walls and three axes.
  const grid = new THREE.GridHelper(2, 10, "#3A4AA8", "#1E2A6E");
  grid.position.y = -1;
  world.add(grid);
  const axisMaterial = new THREE.LineBasicMaterial({ color: "#6F7FD8" });
  const axes = [[[-1, -1, 1], [1, -1, 1]], [[-1, -1, 1], [-1, 1, 1]], [[-1, -1, 1], [-1, -1, -1]]];
  for (const [a, b] of axes) {
    world.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...a), new THREE.Vector3(...b)]), axisMaterial));
  }
  const edge = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(2, 2, 2)),
    new THREE.LineBasicMaterial({ color: "#26338A", transparent: true, opacity: 0.55 }));
  world.add(edge);

  const texture = glowTexture(THREE);
  const material = new THREE.PointsMaterial({
    size: 0.11, vertexColors: true, map: texture, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  });
  const geometry = new THREE.BufferGeometry();
  const points = new THREE.Points(geometry, material);
  world.add(points);
  // A larger halo follows the hovered point.
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, color: "#FFFFFF", transparent: true, depthWrite: false,
    blending: THREE.AdditiveBlending }));
  halo.scale.set(0.32, 0.32, 1);
  halo.visible = false;
  world.add(halo);

  const labels = document.createElement("div");
  labels.className = "labels";
  const legend = document.createElement("div");
  legend.className = "legend";
  const tooltip = document.createElement("div");
  tooltip.className = "tip";
  const hint = document.createElement("div");
  hint.className = "hint";
  const title = document.createElement("div");
  title.className = "title";
  host.append(labels, legend, tooltip, hint, title);

  let current = new Float32Array(0);
  let target = new Float32Array(0);
  let hidden = new Set();
  const paint = () => {
    const { points: rows, colors } = state.data;
    target = new Float32Array(rows.length * 3);
    const dim = new THREE.Color("#1A2360");
    rows.forEach((p, i) => {
      const color = hidden.has(p.seg) ? dim : new THREE.Color(colors[p.seg]);
      target.set([color.r, color.g, color.b], i * 3);
    });
    [...legend.children].forEach((button) => button.classList.toggle("off", hidden.has(button.dataset.seg)));
  };
  state.update = () => {
    const { points: rows, colors, names, counts, highlight, axes: axisNames } = state.data;
    if (geometry.userData.count !== rows.length) {
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(rows.flatMap((p) => [p.x, p.y, p.z]), 3));
      current = new Float32Array(rows.length * 3).fill(0.05);
      geometry.setAttribute("color", new THREE.BufferAttribute(current, 3));
      geometry.userData.count = rows.length;
    }
    hidden = new Set(highlight ? Object.keys(colors).filter((key) => key !== highlight) : []);
    legend.replaceChildren(...Object.keys(colors).map((key) => {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.seg = key;
      button.style.setProperty("--c", colors[key]);
      button.setAttribute("aria-pressed", "true");
      const name = document.createElement("span");
      name.textContent = names[key];
      const count = document.createElement("b");
      count.textContent = counts[key] ?? 0;
      button.append(document.createElement("i"), name, count);
      // Click shows only this segment, a second click shows everyone again.
      button.addEventListener("click", () => {
        const solo = hidden.size === Object.keys(colors).length - 1 && !hidden.has(key);
        hidden = new Set(solo ? [] : Object.keys(colors).filter((other) => other !== key));
        [...legend.children].forEach((b) => b.setAttribute("aria-pressed", String(!hidden.has(b.dataset.seg))));
        paint();
      });
      return button;
    }));
    labels.innerHTML = "";
    for (const text of axisNames) {
      const span = document.createElement("span");
      span.textContent = text;
      labels.append(span);
    }
    hint.textContent = state.data.hint || "";
    title.innerHTML = "";
    if (state.data.title) {
      const b = document.createElement("b");
      b.textContent = state.data.title;
      const s = document.createElement("span");
      s.textContent = state.data.subtitle || "";
      title.append(b, s);
    }
    paint();
  };
  state.update();

  // Orbit by hand: no extra libraries. Auto-rotation resumes after a few idle seconds.
  const view = { theta: -0.75, phi: 0.3, radius: 4.4, auto: true, idleSince: 0 };
  const pointer = new THREE.Vector2(9, 9);
  let drag = null;
  const canvas = renderer.domElement;
  canvas.addEventListener("pointerdown", (e) => {
    onMove(e);
    drag = { x: e.clientX, y: e.clientY, moved: false };
    view.auto = false;
  });
  window.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointercancel", () => { drag = null; view.idleSince = performance.now(); });
  canvas.addEventListener("pointerleave", () => { pointer.set(9, 9); tooltip.style.opacity = 0; view.idleSince = performance.now(); });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    view.radius = Math.min(7, Math.max(2.2, view.radius + e.deltaY * 0.003));
  }, { passive: false });

  function onMove(e) {
    const box = canvas.getBoundingClientRect();
    pointer.set(((e.clientX - box.left) / box.width) * 2 - 1, -((e.clientY - box.top) / box.height) * 2 + 1);
    view.auto = false;
    view.idleSince = performance.now();
    if (!drag) return;
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
    view.theta -= dx * 0.008;
    view.phi = Math.min(1.35, Math.max(-0.2, view.phi + dy * 0.006));
    drag.x = e.clientX;
    drag.y = e.clientY;
  }

  function onUp(e) {
    if (drag && !drag.moved && e.target === canvas) {
      const index = pickAt(e);
      if (index !== null) state.pick("pick", state.data.points[index].id);
    }
    drag = null;
    view.idleSince = performance.now();
  }

  const raycaster = new THREE.Raycaster();
  raycaster.params.Points.threshold = 0.045;
  const visibleHit = (hits) => hits.find((hit) => !hidden.has(state.data.points[hit.index].seg));
  function pickAt(e) {
    onMove(e);
    raycaster.setFromCamera(pointer, camera);
    const hit = visibleHit(raycaster.intersectObject(points));
    return hit ? hit.index : null;
  }
  let hovered = null;

  const resize = () => {
    const { width, height } = host.getBoundingClientRect();
    renderer.setSize(width, height);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };
  const sizeObserver = new ResizeObserver(resize);
  sizeObserver.observe(host);
  resize();

  const ends = [new THREE.Vector3(1.1, -1, 1.1), new THREE.Vector3(-1, 1.14, 1), new THREE.Vector3(-1.1, -1, -1.12)];
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let frame = 0;
  const render = (time) => {
    frame = requestAnimationFrame(render);
    if (document.hidden) return;
    if (!view.auto && !drag && time - view.idleSince > 4000) view.auto = true;
    if (view.auto && !reduced) view.theta += 0.0016;
    camera.position.setFromSphericalCoords(view.radius * Math.max(1, 1.1 / camera.aspect), Math.PI / 2 - view.phi, view.theta);
    camera.lookAt(0, -0.08, 0);

    // Colors ease toward the target, so switching a segment fades instead of jumping.
    let moving = false;
    for (let i = 0; i < current.length; i++) {
      const step = (target[i] - current[i]) * 0.12;
      if (Math.abs(step) > 0.0005) moving = true;
      current[i] += step;
    }
    if (moving) geometry.attributes.color.needsUpdate = true;

    raycaster.setFromCamera(pointer, camera);
    const hit = visibleHit(raycaster.intersectObject(points));
    hovered = hit ? hit.index : null;
    canvas.style.cursor = hovered !== null ? "pointer" : drag ? "grabbing" : "grab";
    if (hovered !== null) {
      const p = state.data.points[hovered];
      halo.position.set(p.x, p.y, p.z);
      halo.material.color.set(state.data.colors[p.seg]);
      halo.visible = true;
      // Names come from the data: build the tooltip with textContent, never as HTML.
      const name = document.createElement("b");
      name.textContent = p.name;
      const open = document.createElement("em");
      open.textContent = "Нажмите, чтобы открыть карточку";
      tooltip.replaceChildren(name, p.label, document.createElement("br"), p.text, open);
      const screen = hit.point.clone().project(camera);
      const x = (screen.x + 1) / 2 * host.clientWidth;
      const y = (1 - screen.y) / 2 * host.clientHeight;
      tooltip.style.left = `${Math.max(8, Math.min(x + 14, host.clientWidth - tooltip.offsetWidth - 8))}px`;
      tooltip.style.top = `${Math.max(8, Math.min(y - tooltip.offsetHeight / 2, host.clientHeight - tooltip.offsetHeight - 8))}px`;
      tooltip.style.opacity = 1;
    } else {
      halo.visible = false;
      tooltip.style.opacity = 0;
    }

    [...labels.children].forEach((label, i) => {
      const screen = ends[i].clone().applyMatrix4(world.matrixWorld).project(camera);
      const x = (screen.x + 1) / 2 * host.clientWidth;
      const y = (1 - screen.y) / 2 * host.clientHeight;
      const halfWidth = label.offsetWidth / 2 + 8;
      label.style.left = `${Math.max(halfWidth, Math.min(x, host.clientWidth - halfWidth))}px`;
      label.style.top = `${Math.max(12, Math.min(y, host.clientHeight - 12))}px`;
    });
    renderer.render(scene, camera);
  };
  frame = requestAnimationFrame(render);

  return () => {
    cancelAnimationFrame(frame);
    window.removeEventListener("pointerup", onUp);
    sizeObserver.disconnect();
    geometry.dispose();
    material.dispose();
    texture.dispose();
    renderer.dispose();
    host.replaceChildren();
  };
}
