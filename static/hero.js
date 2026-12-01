// Porcelain molar on the overview page. It turns slowly and leans toward the cursor.
// Model: "Molar tooth study model" by Innerscene, CC0 (converted by scripts/convert_model.py).
const asset = (path) => new URL(`/app/static/${path}`, window.location.href).href;
const scenes = new WeakMap();

export default function (component) {
  const host = component.parentElement.querySelector(".scene");
  if (!scenes.has(host)) scenes.set(host, start(host));
  return () => {
    scenes.get(host)?.then((dispose) => dispose());
    scenes.delete(host);
  };
}

async function start(host) {
  const THREE = await import(asset("vendor/three.module.min.js"));
  const buffer = await (await fetch(asset("molar.bin"))).arrayBuffer();
  const [vertexCount, indexCount] = new Uint32Array(buffer, 0, 2);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(buffer, 8, vertexCount * 3), 3));
  geometry.setIndex(new THREE.BufferAttribute(new Uint16Array(buffer, 8 + vertexCount * 12, indexCount), 1));
  geometry.computeVertexNormals();

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.25;
  host.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(28, 1, 0.1, 50);
  camera.position.set(0, 0.25, 5.2);

  const enamel = new THREE.MeshPhysicalMaterial({
    color: "#FBF6EC", roughness: 0.34, clearcoat: 1, clearcoatRoughness: 0.22,
    sheen: 0.5, sheenColor: "#FFF4E0", sheenRoughness: 0.6,
  });
  const tooth = new THREE.Mesh(geometry, enamel);
  tooth.rotation.x = -Math.PI / 2; // the STL lies on its side
  const pivot = new THREE.Group();
  pivot.add(tooth);
  scene.add(pivot);

  scene.add(new THREE.HemisphereLight("#FFFFFF", "#CBBFAE", 1.1));
  const key = new THREE.DirectionalLight("#FFF1DD", 2.4);
  key.position.set(-3, 4, 3);
  const rim = new THREE.DirectionalLight("#F59AB3", 1.4); // pink rim separates enamel from the pink panel
  rim.position.set(3, 1, -4);
  scene.add(key, rim);

  // Soft contact shadow: a radial gradient on a plane under the tooth.
  const canvas = Object.assign(document.createElement("canvas"), { width: 128, height: 128 });
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createRadialGradient(64, 64, 4, 64, 64, 64);
  gradient.addColorStop(0, "rgba(60,48,32,0.32)");
  gradient.addColorStop(1, "rgba(60,48,32,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 128, 128);
  const shadow = new THREE.Mesh(
    new THREE.PlaneGeometry(2.4, 2.4),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(canvas), transparent: true, depthWrite: false }),
  );
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = -1.15;
  scene.add(shadow);

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const pointer = { x: 0, y: 0 };
  const onMove = (event) => {
    const box = host.getBoundingClientRect();
    pointer.x = Math.max(-1, Math.min(1, (event.clientX - box.left - box.width / 2) / (window.innerWidth / 2)));
    pointer.y = Math.max(-1, Math.min(1, (event.clientY - box.top - box.height / 2) / (window.innerHeight / 2)));
  };
  window.addEventListener("pointermove", onMove);

  const resize = () => {
    const { width, height } = host.getBoundingClientRect();
    renderer.setSize(width, height, false);
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = `${height}px`;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };
  const sizeObserver = new ResizeObserver(resize);
  sizeObserver.observe(host);
  resize();

  let visible = true;
  const viewObserver = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; });
  viewObserver.observe(host);

  let frame = 0;
  let spin = 0;
  const clock = new THREE.Clock();
  const render = () => {
    frame = requestAnimationFrame(render);
    const dt = Math.min(clock.getDelta(), 0.05);
    if (!visible || document.hidden) return;
    if (!reduced) spin += dt * 0.25;
    pivot.rotation.y += (spin + pointer.x * 0.7 - pivot.rotation.y) * 0.06;
    pivot.rotation.x += (pointer.y * 0.35 - pivot.rotation.x) * 0.06;
    pivot.position.y = reduced ? 0 : Math.sin(clock.elapsedTime * 0.9) * 0.04;
    renderer.render(scene, camera);
  };
  render();

  return () => {
    cancelAnimationFrame(frame);
    window.removeEventListener("pointermove", onMove);
    sizeObserver.disconnect();
    viewObserver.disconnect();
    geometry.dispose();
    renderer.dispose();
    renderer.domElement.remove();
  };
}
