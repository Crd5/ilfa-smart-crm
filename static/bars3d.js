// Revenue as 3D bars: months along one axis, treatment directions along the other.
// Turns slowly on its own, hover a bar for the exact sum, legend checkboxes compare several directions.
const asset = (path) => new URL(`app/static/${path}`, window.location.href).href;
const scenes = new WeakMap();
const rubles = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });

export default function (component) {
  const host = component.parentElement.querySelector(".scene");
  let state = scenes.get(host);
  if (!state) {
    state = { data: component.data };
    state.ready = start(host, state);
    scenes.set(host, state);
  }
  state.data = component.data;
  state.update?.();
  return () => {
    state.ready.then((dispose) => dispose());
    scenes.delete(host);
  };
}

async function start(host, state) {
  const THREE = await import(asset("vendor/three.module.min.js"));
  if (!document.createElement("canvas").getContext("webgl2")) {
    host.innerHTML = '<p class="fallback">Браузер не поддерживает WebGL.</p>';
    return () => {};
  }

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  host.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100);
  scene.add(new THREE.HemisphereLight("#DCE3FF", "#0B1233", 1.6));
  const sun = new THREE.DirectionalLight("#FFFFFF", 2.2);
  sun.position.set(3, 6, 4);
  scene.add(sun);
  const world = new THREE.Group();
  scene.add(world);

  const labels = document.createElement("div");
  labels.className = "labels";
  const legend = document.createElement("div");
  legend.className = "legend";
  const tooltip = document.createElement("div");
  tooltip.className = "tip";
  host.append(labels, legend, tooltip);

  const box = new THREE.BoxGeometry(1, 1, 1);
  box.translate(0, 0.5, 0);
  let bars = [];
  let anchors = [];
  let shown = new Set();
  let born = performance.now();
  let version = null;

  state.update = () => {
    // A Streamlit rerun sends the same data again: keep the scene and the chosen directions.
    const signature = JSON.stringify([state.data.months, state.data.categories, state.data.values]);
    if (signature === version) return;
    version = signature;
    const { months, categories, values, colors } = state.data;
    for (const bar of bars) { world.remove(bar); bar.material.dispose(); }
    for (const child of [...world.children]) { world.remove(child); child.geometry?.dispose(); }
    bars = [];
    anchors = [];
    const peak = Math.max(...values.flat(), 1e-9);
    const span = 2.4;
    const stepX = span / months.length;
    const stepZ = Math.min(0.32, 1.9 / categories.length);
    const depth = stepZ * categories.length;
    const x0 = -span / 2 + stepX / 2;
    const z0 = -depth / 2 + stepZ / 2;

    const floor = new THREE.Mesh(new THREE.PlaneGeometry(span + 0.2, depth + 0.2),
      new THREE.MeshStandardMaterial({ color: "#121B4A", roughness: 0.9 }));
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.002;
    world.add(floor);
    const grid = new THREE.GridHelper(span + 0.2, months.length, "#2A3890", "#1C2770");
    grid.scale.z = (depth + 0.2) / (span + 0.2);
    world.add(grid);

    categories.forEach((category, c) => {
      const color = new THREE.Color(colors[c % colors.length]);
      months.forEach((month, m) => {
        const value = values[m][c];
        const material = new THREE.MeshStandardMaterial({ color, roughness: 0.45, metalness: 0.08,
          emissive: color, emissiveIntensity: 0.18, transparent: true, opacity: 1 });
        const bar = new THREE.Mesh(box, material);
        bar.position.set(x0 + m * stepX, 0, z0 + c * stepZ);
        bar.scale.set(stepX * 0.68, Math.max(0.004, value / peak * 1.25), stepZ * 0.68);
        bar.userData = { month, category, value, c, height: bar.scale.y, color: colors[c % colors.length] };
        world.add(bar);
        bars.push(bar);
      });
    });

    labels.innerHTML = "";
    const tick = (text, position, cls = "tick") => {
      const span = document.createElement("span");
      span.className = cls;
      span.textContent = text;
      labels.append(span);
      anchors.push(position);
    };
    months.forEach((month, m) => {
      if (months.length > 8 && m % 2) return;
      tick(month, new THREE.Vector3(x0 + m * stepX, 0, depth / 2 + 0.16));
    });
    tick(`${state.data.axis} ↑`, new THREE.Vector3(-span / 2 - 0.05, 1.42, -depth / 2), "");

    shown = new Set(categories.map((_, c) => c));
    legend.replaceChildren(...categories.map((category, c) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "checkbox");
      button.setAttribute("aria-checked", "true");
      button.style.setProperty("--c", colors[c % colors.length]);
      const name = document.createElement("span");
      name.textContent = category;
      const total = document.createElement("b");
      total.textContent = state.data.totals[c];
      button.append(document.createElement("i"), name, total);
      // Each direction toggles on its own; the last one left cannot be switched off.
      button.addEventListener("click", () => {
        if (shown.has(c) && shown.size > 1) shown.delete(c); else shown.add(c);
        button.setAttribute("aria-checked", String(shown.has(c)));
      });
      return button;
    }));
    born = performance.now();
  };
  state.update();

  const view = { theta: 0.62, phi: 0.5, radius: 4.6, idleSince: -1e9, inside: false };
  const pointer = new THREE.Vector2(9, 9);
  let drag = null;
  const canvas = renderer.domElement;
  canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY }; });
  canvas.addEventListener("pointerenter", () => { view.inside = true; });
  window.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointercancel", () => { drag = null; });
  canvas.addEventListener("pointerleave", () => {
    pointer.set(9, 9);
    tooltip.style.opacity = 0;
    view.inside = false;
    view.idleSince = performance.now();
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    view.radius = Math.min(8, Math.max(2.4, view.radius + e.deltaY * 0.003));
  }, { passive: false });
  function onMove(e) {
    const rect = canvas.getBoundingClientRect();
    pointer.set(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
    view.idleSince = performance.now();
    if (!drag) return;
    view.theta -= (e.clientX - drag.x) * 0.008;
    view.phi = Math.min(1.3, Math.max(0.08, view.phi + (e.clientY - drag.y) * 0.006));
    drag.x = e.clientX;
    drag.y = e.clientY;
  }
  function onUp() { drag = null; view.idleSince = performance.now(); }

  const raycaster = new THREE.Raycaster();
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
  let frame = 0;
  const render = (time) => {
    frame = requestAnimationFrame(render);
    if (document.hidden) return;
    // Slow turn by default; it pauses while the cursor is over the bars and resumes after it leaves.
    if (!drag && !view.inside && time - view.idleSince > 1500 && !reduced) view.theta += 0.0011;
    camera.position.setFromSphericalCoords(view.radius * Math.max(1, 1.15 / camera.aspect), Math.PI / 2 - view.phi, view.theta);
    camera.lookAt(0, 0.35, 0);

    // Bars grow from the floor once, staggered by month.
    const grown = reduced ? 1 : Math.min(1, (time - born) / 900);
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObjects(bars).find((h) => shown.has(h.object.userData.c));
    const hovered = hit ? hit.object : null;
    bars.forEach((bar, i) => {
      const { height, c } = bar.userData;
      const local = reduced ? 1 : Math.min(1, Math.max(0, grown * 1.6 - (i % 12) * 0.05));
      bar.scale.y = Math.max(0.004, height * (1 - (1 - local) ** 3));
      const faded = !shown.has(c);
      bar.material.opacity += ((faded ? 0.07 : 1) - bar.material.opacity) * 0.15;
      bar.material.emissiveIntensity = bar === hovered ? 0.7 : 0.18;
    });
    [...legend.children].forEach((button, c) => button.classList.toggle("off", !shown.has(c)));
    canvas.style.cursor = drag ? "grabbing" : hovered ? "pointer" : "grab";

    if (hovered) {
      const { month, category, value, unit } = hovered.userData;
      const title = document.createElement("b");
      title.textContent = `${category}, ${month}`;
      tooltip.replaceChildren(title, `${rubles.format(value * 1_000_000)} ₽`);
      const screen = hit.point.clone().project(camera);
      const x = (screen.x + 1) / 2 * host.clientWidth;
      const y = (1 - screen.y) / 2 * host.clientHeight;
      tooltip.style.left = `${Math.max(8, Math.min(x + 14, host.clientWidth - tooltip.offsetWidth - 8))}px`;
      tooltip.style.top = `${Math.max(8, Math.min(y - tooltip.offsetHeight - 8, host.clientHeight - tooltip.offsetHeight - 8))}px`;
      tooltip.style.opacity = 1;
    } else {
      tooltip.style.opacity = 0;
    }

    [...labels.children].forEach((label, i) => {
      const screen = anchors[i].clone().applyMatrix4(world.matrixWorld).project(camera);
      const x = (screen.x + 1) / 2 * host.clientWidth;
      const y = (1 - screen.y) / 2 * host.clientHeight;
      const halfWidth = label.offsetWidth / 2 + 6;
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
    bars.forEach((bar) => bar.material.dispose());
    box.dispose();
    renderer.dispose();
    host.replaceChildren();
  };
}
