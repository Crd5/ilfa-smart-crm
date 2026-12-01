export default function ({ parentElement, data }) {
  const root = parentElement.querySelector(".companion");
  root.innerHTML = `
    <div class="bubble" id="companion-hint"><b>Моляр Молярович</b><span></span></div>
    <button class="trigger" type="button" aria-label="Подсказка Моляра Моляровича"
      aria-expanded="false" aria-controls="companion-hint"><img alt=""></button>`;
  const text = root.querySelector(".bubble span");
  const trigger = root.querySelector("button");
  const figure = root.querySelector("img");
  const poses = new Map(data.steps.map((step) => [step.pose, `/app/static/mascot-${step.pose}.png`]));
  poses.forEach((src) => { new Image().src = src; });

  let current = null;
  let pinned = false;
  let hoverStep = null;
  const wide = window.matchMedia("(min-width: 1600px) and (hover: hover)");
  let hideTimer = 0;
  function show(open) {
    root.classList.toggle("open", open);
    trigger.setAttribute("aria-expanded", String(open));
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
    text.textContent = step.text;
    if (pinned || hoverStep || (changed && wide.matches)) {
      show(true);
      clearTimeout(hideTimer);
      if (!pinned && !hoverStep) hideTimer = setTimeout(() => show(false), 5200);
    }
  }

  function onPointer(event) {
    const target = event.type === "pointerover" ? event.target : event.relatedTarget;
    const hovered = event.pointerType === "mouse" && target instanceof Element
      ? data.steps.find((step) => step.hover && target.closest(step.hover))
      : null;
    if (hoverStep === (hovered ?? null)) return;
    hoverStep = hovered ?? null;
    pick();
    show(pinned || !!hoverStep);
  }

  trigger.addEventListener("click", () => {
    pinned = !pinned;
    clearTimeout(hideTimer);
    pick();
    show(pinned);
  });
  const onKey = (event) => {
    if (event.key !== "Escape") return;
    pinned = false;
    clearTimeout(hideTimer);
    show(false);
  };
  document.addEventListener("keydown", onKey);
  document.addEventListener("scroll", pick, { capture: true, passive: true });
  document.addEventListener("pointerover", onPointer);
  document.addEventListener("pointerout", onPointer);
  pick();

  return () => {
    clearTimeout(hideTimer);
    document.removeEventListener("keydown", onKey);
    document.removeEventListener("scroll", pick, { capture: true });
    document.removeEventListener("pointerover", onPointer);
    document.removeEventListener("pointerout", onPointer);
  };
}
