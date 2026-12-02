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
    <div class="stage"><div class="floor"></div>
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

  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const value = root.querySelector(".value");
  const start = performance.now();
  let frame = requestAnimationFrame(function tick(time) {
    const progress = Math.min(1, (time - start) / 820);
    value.textContent = format(data.total * (1 - (1 - progress) ** 4));
    frame = progress < 1 ? requestAnimationFrame(tick) : 0;
  });
  return () => cancelAnimationFrame(frame);
}
