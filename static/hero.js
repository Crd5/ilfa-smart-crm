// Overview hero: the sum counts up, rows appear one by one, the mascot leans toward the cursor.
export default function ({ parentElement, data }) {
  const root = parentElement.querySelector(".hero");
  root.innerHTML = `
    <div class="text">
      <div class="number"><span class="value">0</span><small>${data.unit}</small></div>
      <p class="caption">${data.caption}</p>
      <table>${data.rows.map(([kind, n, sum]) =>
        `<tr><td>${kind}</td><td class="n">${n}</td><td class="sum">${sum}</td></tr>`).join("")}</table>
    </div>
    <div class="stage"><div class="floor"></div><img src="/app/static/${data.image}" alt="Моляр Молярович"></div>`;

  const value = root.querySelector(".value");
  const figure = root.querySelector("img");
  const floor = root.querySelector(".floor");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const start = performance.now();
  const format = (x) => x.toFixed(data.decimals).replace(".", ",");
  root.querySelectorAll("tr").forEach((row, i) => { row.style.animationDelay = `${300 + i * 90}ms`; });

  const target = { x: 0, y: 0 };
  const now = { x: 0, y: 0 };
  const onMove = (event) => {
    const box = root.getBoundingClientRect();
    target.x = Math.max(-1, Math.min(1, (event.clientX - box.right + box.width / 4) / (window.innerWidth / 2)));
    target.y = Math.max(-1, Math.min(1, (event.clientY - box.top - box.height / 2) / (window.innerHeight / 2)));
  };
  window.addEventListener("pointermove", onMove);

  let frame = 0;
  const tick = (time) => {
    frame = requestAnimationFrame(tick);
    if (document.hidden) return;
    const t = reduced ? 1 : Math.min(1, (time - start) / 1200);
    value.textContent = format(data.total * (1 - Math.pow(1 - t, 4)));
    now.x += (target.x - now.x) * 0.08;
    now.y += (target.y - now.y) * 0.08;
    const lift = reduced ? 0 : Math.sin(time / 900) * 6;
    figure.style.transform = `translateY(${lift}px) rotateY(${now.x * 20}deg) rotateX(${-now.y * 10}deg)`;
    floor.style.transform = `translateX(${now.x * -16}px) scale(${1 - lift / 50})`;
  };
  frame = requestAnimationFrame(tick);

  return () => {
    cancelAnimationFrame(frame);
    window.removeEventListener("pointermove", onMove);
  };
}
