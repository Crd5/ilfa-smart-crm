export default function ({ parentElement, data }) {
  const root = parentElement.querySelector(".hero");
  const format = (value) => value.toFixed(data.decimals).replace(".", ",");
  root.innerHTML = `
    <div class="text">
      <div class="number"><span class="value" aria-label="${format(data.total)}">${format(data.total)}</span><small>${data.unit}</small></div>
      <p class="caption">${data.caption}</p>
      <table>${data.rows.map(([kind, n, sum]) =>
        `<tr><td>${kind}</td><td class="n">${n}</td><td class="sum">${sum}</td></tr>`).join("")}</table>
    </div>
    <div class="stage"><i class="orb"></i><i class="orb"></i><i class="orb"></i><i class="glow"></i>
      <div class="floor"></div>
      <button class="buddy" type="button" aria-label="Подсказка Моляра Моляровича"><img src="/app/static/${data.image}" alt=""></button>
      <p class="say" role="status"></p></div>`;
  // Click the mascot: he jumps and names the next useful fact from the table.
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
  if (preference.matches) return;
  const value = root.querySelector(".value");
  value.textContent = format(0);
  const figure = root.querySelector("img");
  const floor = root.querySelector(".floor");
  const orbs = [...root.querySelectorAll(".orb")];
  const start = performance.now();
  root.querySelectorAll("tr").forEach((row, i) => { row.style.animationDelay = `${i * 60}ms`; });

  let frame = 0;
  let counting = true;
  let x = 0;
  let y = 0;
  let tx = 0;
  let ty = 0;
  const tick = (time) => {
    frame = 0;
    const progress = preference.matches ? 1 : Math.min(1, (time - start) / 820);
    if (counting) {
      value.textContent = format(data.total * (1 - (1 - progress) ** 4));
      counting = progress < 1;
    }
    x += (tx - x) * .13;
    y += (ty - y) * .13;
    figure.style.transform = preference.matches ? "" : `translate(${x * 10}px, ${y * 6}px) rotateY(${x * 16}deg) rotateX(${-y * 8}deg)`;
    floor.style.transform = `translateX(${x * 14}px) scaleX(${1 - Math.abs(x) * .12})`;
    orbs.forEach((orb, index) => {
      const depth = [34, 18, 46][index];
      orb.style.transform = preference.matches ? "" : `translate(${x * depth}px, ${y * depth}px)`;
    });
    if (!preference.matches && (counting || Math.abs(tx - x) + Math.abs(ty - y) > .005)) schedule();
  };
  function schedule() {
    if (!frame) frame = requestAnimationFrame(tick);
  }
  const move = (event) => {
    if (event.pointerType !== "mouse" || preference.matches) return;
    const box = root.getBoundingClientRect();
    tx = 2 * (event.clientX - box.left) / box.width - 1;
    ty = 2 * (event.clientY - box.top) / box.height - 1;
    schedule();
  };
  const reset = () => {
    tx = ty = 0;
    schedule();
  };
  root.addEventListener("pointermove", move);
  root.addEventListener("pointerleave", reset);
  preference.addEventListener("change", reset);
  schedule();
  return () => {
    cancelAnimationFrame(frame);
    root.removeEventListener("pointermove", move);
    root.removeEventListener("pointerleave", reset);
    preference.removeEventListener("change", reset);
  };
}
