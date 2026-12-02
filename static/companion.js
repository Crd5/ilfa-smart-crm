// Моляр Молярович: едет по правому полю за прокруткой, смотрит на курсор,
// по клику отвечает на готовые вопросы страницы (без LLM, ответы считает Python).
export default function ({ parentElement, data }) {
  const root = parentElement.querySelector(".companion");
  const faq = data.faq ?? [];
  root.innerHTML = `
    <div class="bubble" id="companion-hint" role="status">
      <b>Моляр Молярович</b><span></span>
      ${faq.length ? '<div class="chips"></div>' : ""}
    </div>
    <button class="trigger" type="button" aria-label="Спросить Моляра Моляровича"
      aria-expanded="false" aria-controls="companion-hint"><img alt=""></button>`;
  const text = root.querySelector(".bubble span");
  const chips = root.querySelector(".chips");
  const trigger = root.querySelector("button");
  const figure = root.querySelector("img");
  const poses = new Map(data.steps.map((step) => [step.pose, `/app/static/mascot-${step.pose}.png`]));
  poses.forEach((src) => { new Image().src = src; });

  faq.forEach(([question, answer]) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.textContent = question;
    chip.addEventListener("click", () => {
      chips.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === chip));
      text.textContent = answer;
      hop();
    });
    chips.append(chip);
  });

  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  const rail = window.matchMedia("(min-width: 1360px) and (hover: hover)");
  const wide = window.matchMedia("(min-width: 1600px) and (hover: hover)");
  let current = null, pinned = false, hoverStep = null, hideTimer = 0;

  function show(open) {
    root.classList.toggle("open", open);
    trigger.setAttribute("aria-expanded", String(open));
  }

  function hop() {
    if (still.matches) return;
    figure.animate(
      [{ translate: "0 0" }, { translate: rail.matches ? "0 -10px" : "0 -3px" }, { translate: "0 0" }],
      { duration: 420, easing: "cubic-bezier(.3,1.6,.5,1)", composite: "add" },
    );
  }

  function pick() {
    let step = data.steps[0];
    for (const candidate of data.steps) {
      const anchor = document.getElementById(`sec-${candidate.anchor}`);
      if (anchor && anchor.getBoundingClientRect().top < window.innerHeight * .52) step = candidate;
    }
    step = hoverStep ?? step;
    if (step === current) return;
    const changed = current !== null;
    current = step;
    figure.src = poses.get(step.pose);
    if (!pinned || !chips?.querySelector(".on")) text.textContent = step.text;
    if (changed) hop();
    if (pinned || hoverStep || (changed && wide.matches)) {
      show(true);
      clearTimeout(hideTimer);
      if (!pinned && !hoverStep) hideTimer = setTimeout(() => show(false), 4200);
    }
  }

  // Движение: позиция по прокрутке, крен от скорости, наклон к курсору. Один rAF, пока есть разница.
  let y = null, targetY = 0, tilt = 0, lean = 0, lastScroll = 0, velocity = 0, frame = 0;
  function measure(scroller) {
    const el = scroller instanceof Element ? scroller : document.scrollingElement;
    const max = el.scrollHeight - el.clientHeight;
    velocity = el.scrollTop - lastScroll;
    lastScroll = el.scrollTop;
    const top = 96, bottom = Math.max(top, window.innerHeight - root.offsetHeight - 16);
    targetY = top + (bottom - top) * (max > 0 ? Math.min(1, el.scrollTop / max) : 0);
  }
  function loop() {
    frame = 0;
    if (!rail.matches) { root.style.transform = ""; figure.style.rotate = ""; return; }
    const ease = still.matches ? 1 : .12;
    y = y === null ? targetY : y + (targetY - y) * ease;
    velocity *= .85;
    tilt += ((still.matches ? 0 : Math.max(-10, Math.min(10, velocity * .6))) - tilt) * .2;
    root.style.transform = `translateY(${y.toFixed(1)}px)`;
    figure.style.rotate = `${(tilt + lean).toFixed(2)}deg`;
    if (Math.abs(targetY - y) > .3 || Math.abs(tilt) > .05) frame = requestAnimationFrame(loop);
  }
  const kick = () => { if (!frame) frame = requestAnimationFrame(loop); };

  function onScroll(event) { measure(event.target); pick(); kick(); }
  function onMove(event) {
    if (still.matches || !rail.matches) return;
    const box = figure.getBoundingClientRect();
    const dx = event.clientX - (box.left + box.width / 2);
    const near = Math.hypot(dx, event.clientY - (box.top + box.height / 2)) < 220;
    lean = Math.max(-9, Math.min(9, dx / 40)) * (near ? 1.4 : .5);
    kick();
  }

  function onPointer(event) {
    const target = event.type === "pointerover" ? event.target : event.relatedTarget;
    const hovered = event.pointerType === "mouse" && target instanceof Element
      ? data.steps.find((step) => step.hover && target.closest(step.hover)) : null;
    if (hoverStep === (hovered ?? null)) return;
    hoverStep = hovered ?? null;
    pick();
    show(pinned || !!hoverStep);
  }

  trigger.addEventListener("click", () => {
    pinned = !pinned;
    root.classList.toggle("chat", pinned);
    clearTimeout(hideTimer);
    if (pinned) hop();
    show(pinned);
  });
  const onKey = (event) => {
    if (event.key !== "Escape") return;
    pinned = false;
    root.classList.remove("chat");
    show(false);
  };
  const onResize = () => { measure(document.querySelector('[data-testid="stMain"]')); kick(); };
  document.addEventListener("keydown", onKey);
  document.addEventListener("scroll", onScroll, { capture: true, passive: true });
  document.addEventListener("pointerover", onPointer);
  document.addEventListener("pointerout", onPointer);
  window.addEventListener("pointermove", onMove, { passive: true });
  window.addEventListener("resize", onResize);
  rail.addEventListener("change", onResize);
  pick();
  requestAnimationFrame(onResize);

  return () => {
    clearTimeout(hideTimer);
    cancelAnimationFrame(frame);
    document.removeEventListener("keydown", onKey);
    document.removeEventListener("scroll", onScroll, { capture: true });
    document.removeEventListener("pointerover", onPointer);
    document.removeEventListener("pointerout", onPointer);
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("resize", onResize);
    rail.removeEventListener("change", onResize);
  };
}
