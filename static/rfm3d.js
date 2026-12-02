// Patients as points in RFM space: how long ago, how often, how much.
// Drag to turn, wheel to zoom, click a point to open the patient card.
const asset = (path) => new URL(`/app/static/${path}`, window.location.href).href;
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

async function start(host, state) {
  const THREE = await import(asset("vendor/three.module.min.js"));
  const canvasTest = document.createElement("canvas");
  if (!canvasTest.getContext("webgl2")) {
    host.innerHTML = '<p class="fallback">Браузер не поддерживает WebGL. Включите плоский вид.</p>';
    return () => {};
  }

  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor("#F6F8FC");
  host.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 100);
  const world = new THREE.Group();
  scene.add(world);

  // A unit cube from -1 to 1: floor grid and three axes.
  const grid = new THREE.GridHelper(2, 8, "#C3CBDD", "#DFE4EE");
  grid.position.y = -1;
  world.add(grid);
  const axisMaterial = new THREE.LineBasicMaterial({ color: "#8A93A8" });
  const axes = [[[-1, -1, 1], [1, -1, 1]], [[-1, -1, 1], [-1, 1, 1]], [[-1, -1, 1], [-1, -1, -1]]];
  for (const [a, b] of axes) {
    world.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...a), new THREE.Vector3(...b)]), axisMaterial));
  }

  // Round soft points from a small canvas texture.
  const dot = Object.assign(document.createElement("canvas"), { width: 64, height: 64 });
  const g = dot.getContext("2d");
  const fill = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  fill.addColorStop(0, "#fff");
  fill.addColorStop(0.6, "#fff");
  fill.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = fill;
  g.arc(32, 32, 32, 0, Math.PI * 2);
  g.fill();
  const material = new THREE.PointsMaterial({
    size: 0.065, vertexColors: true, map: new THREE.CanvasTexture(dot), transparent: true, depthWrite: false,
  });
  const geometry = new THREE.BufferGeometry();
  const points = new THREE.Points(geometry, material);
  world.add(points);

  // Axis captions are HTML, so they stay sharp and use the page font.
  const labels = document.createElement("div");
  labels.className = "labels";
  host.appendChild(labels);
  const tooltip = document.createElement("div");
  tooltip.className = "tip";
  host.appendChild(tooltip);

  let current = new Float32Array(0);
  let target = new Float32Array(0);
  state.update = () => {
    const { points: rows, colors, highlight } = state.data;
    if (geometry.userData.count !== rows.length) {
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(rows.flatMap((p) => [p.x, p.y, p.z]), 3));
      current = new Float32Array(rows.length * 3).fill(0.08);
      geometry.setAttribute("color", new THREE.BufferAttribute(current, 3));
      geometry.userData.count = rows.length;
    }
    target = new Float32Array(rows.length * 3);
    const dim = new THREE.Color("#D3D9E5");
    rows.forEach((p, i) => {
      const color = !highlight || highlight === p.seg ? new THREE.Color(colors[p.seg]) : dim;
      target.set([color.r, color.g, color.b], i * 3);
    });
    labels.innerHTML = state.data.axes.map((text) => `<span>${text}</span>`).join("");
  };
  state.update();

  // Orbit by hand: no extra libraries.
  const view = { theta: -0.75, phi: 0.34, radius: 4.7, auto: true };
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
  canvas.addEventListener("pointerleave", () => { pointer.set(9, 9); tooltip.style.opacity = 0; });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    view.radius = Math.min(7, Math.max(2.4, view.radius + e.deltaY * 0.003));
  }, { passive: false });

  function onMove(e) {
    const box = canvas.getBoundingClientRect();
    pointer.set(((e.clientX - box.left) / box.width) * 2 - 1, -((e.clientY - box.top) / box.height) * 2 + 1);
    if (!drag) return;
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
    view.theta -= dx * 0.008;
    view.phi = Math.min(1.35, Math.max(-0.2, view.phi + dy * 0.006));
    drag.x = e.clientX;
    drag.y = e.clientY;
  }

  function onUp() {
    if (drag && !drag.moved && hovered !== null) state.pick("pick", state.data.points[hovered].id);
    drag = null;
  }

  const raycaster = new THREE.Raycaster();
  raycaster.params.Points.threshold = 0.04;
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

  const ends = [new THREE.Vector3(1.08, -1, 1.08), new THREE.Vector3(-1, 1.12, 1), new THREE.Vector3(-1.08, -1, -1.08)];
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let frame = 0;
  const render = () => {
    frame = requestAnimationFrame(render);
    if (document.hidden) return;
    if (view.auto && !reduced) view.theta += 0.0012;
    camera.position.setFromSphericalCoords(view.radius * Math.max(1, 1.07 / camera.aspect), Math.PI / 2 - view.phi, view.theta);
    camera.lookAt(0, -0.05, 0);

    // Colors ease toward the target, so switching a segment fades instead of jumping.
    let moving = false;
    for (let i = 0; i < current.length; i++) {
      const step = (target[i] - current[i]) * 0.12;
      if (Math.abs(step) > 0.0005) moving = true;
      current[i] += step;
    }
    if (moving) geometry.attributes.color.needsUpdate = true;

    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObject(points)[0];
    hovered = hit ? hit.index : null;
    canvas.style.cursor = hovered !== null ? "pointer" : drag ? "grabbing" : "grab";
    if (hovered !== null) {
      const p = state.data.points[hovered];
      // Names come from the XLS: build the tooltip with textContent, never as HTML.
      const title = document.createElement("b");
      title.textContent = p.name;
      tooltip.replaceChildren(title, p.label, document.createElement("br"), p.text);
      const screen = hit.point.clone().project(camera);
      const x = (screen.x + 1) / 2 * host.clientWidth;
      const y = (1 - screen.y) / 2 * host.clientHeight;
      tooltip.style.left = `${Math.min(x + 12, host.clientWidth - tooltip.offsetWidth - 8)}px`;
      tooltip.style.top = `${Math.max(8, Math.min(y - tooltip.offsetHeight / 2, host.clientHeight - tooltip.offsetHeight - 8))}px`;
      tooltip.style.opacity = 1;
    } else {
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
  render();

  return () => {
    cancelAnimationFrame(frame);
    window.removeEventListener("pointerup", onUp);
    sizeObserver.disconnect();
    geometry.dispose();
    material.dispose();
    renderer.dispose();
    host.replaceChildren();
  };
}
