// Today hero: the waiting sum counts up, the split bar shows where it sits, the mascot gives tips on click.
export default function ({ parentElement, data }) {
  const root = parentElement.querySelector(".hero");
  const format = (value) => value.toFixed(data.decimals).replace(".", ",");
  const esc = (text) => String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const total = data.rows.reduce((sum, row) => sum + row[3], 0) || 1;
  root.innerHTML = `
    <div class="text">
      <p class="label">${esc(data.label)}</p>
      <div class="number"><span class="value" aria-label="${format(data.total)}">${format(data.total)}</span><small>${esc(data.unit)}</small></div>
      <p class="caption">${esc(data.caption)}</p>
      <div class="split" aria-hidden="true">${data.rows.map(([, , , amount, color], i) =>
        `<i style="--w:${(amount / total * 100).toFixed(2)};--c:${color};animation-delay:${i * 70}ms"></i>`).join("")}</div>
      <table>${data.rows.map(([kind, n, sum, , color]) =>
        `<tr style="--c:${color}"><td>${esc(kind)}</td><td class="n">${n}</td><td class="sum">${esc(sum)}</td></tr>`).join("")}</table>
    </div>
    <div class="stage">
      <i class="orb orb-wide" aria-hidden="true"></i>
      <i class="orb orb-top" aria-hidden="true"></i>
      <i class="orb orb-low" aria-hidden="true"></i>
      <div class="floor"></div>
      <button class="buddy" type="button" aria-label="Подсказка Моляра Моляровича"><img src="app/static/${data.image}" alt=""></button>
      <p class="say" role="status"></p></div>`;

  const tips = [
    ...data.rows.map(([kind, n, sum]) => `${kind}: ${n} пац., ${sum}. Начните со списка ниже.`),
    "Нажмите «Карточка» в строке, чтобы увидеть историю и готовый текст.",
  ];
  let tip = -1;
  const buddy = root.querySelector(".buddy"), say = root.querySelector(".say");
  buddy.addEventListener("click", () => {
    tip = (tip + 1) % tips.length;
    say.textContent = tips[tip];
    say.classList.remove("on"); void say.offsetWidth; say.classList.add("on");
    buddy.classList.remove("jump"); void buddy.offsetWidth; buddy.classList.add("jump");
  });

  const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
  const value = root.querySelector(".value");
  const figure = buddy.querySelector("img");
  const floor = root.querySelector(".floor");
  const orbs = root.querySelectorAll(".orb");
  const depth = [22, 12, 26];
  const start = performance.now();
  let frame = 0;
  let counting = !preference.matches;
  let x = 0, y = 0, targetX = 0, targetY = 0;

  function schedule() {
    if (!frame) frame = requestAnimationFrame(tick);
  }

  function tick(time) {
    frame = 0;
    if (counting) {
      const progress = preference.matches ? 1 : Math.min(1, (time - start) / 820);
      value.textContent = format(data.total * (1 - (1 - progress) ** 4));
      counting = progress < 1;
    }
    if (preference.matches) {
      x = y = 0;
      figure.style.transform = floor.style.transform = "";
      orbs.forEach((orb) => orb.style.transform = "");
      return;
    }

    x += (targetX - x) * .13;
    y += (targetY - y) * .13;
    const moving = Math.abs(targetX - x) + Math.abs(targetY - y) > .005;
    if (!moving) {
      x = targetX;
      y = targetY;
    }
    figure.style.transform = `translate(${x * 10}px, ${y * 6}px) rotateY(${x * 16}deg) rotateX(${-y * 8}deg)`;
    floor.style.transform = `translateX(${x * 14}px) scaleX(${1 - Math.abs(x) * .12})`;
    orbs.forEach((orb, index) => {
      orb.style.transform = `translate(${x * depth[index]}px, ${y * depth[index]}px)`;
    });
    if (counting || moving) schedule();
  }

  const move = (event) => {
    if (event.pointerType !== "mouse" || preference.matches || !figure.getClientRects().length) return;
    const box = root.getBoundingClientRect();
    targetX = Math.max(-1, Math.min(1, 2 * (event.clientX - box.left) / box.width - 1));
    targetY = Math.max(-1, Math.min(1, 2 * (event.clientY - box.top) / box.height - 1));
    schedule();
  };
  const reset = () => {
    targetX = targetY = 0;
    schedule();
  };
  root.addEventListener("pointermove", move, { passive: true });
  root.addEventListener("pointerleave", reset);
  preference.addEventListener("change", reset);
  if (counting) schedule();
  return () => {
    cancelAnimationFrame(frame);
    root.removeEventListener("pointermove", move);
    root.removeEventListener("pointerleave", reset);
    preference.removeEventListener("change", reset);
  };
}
