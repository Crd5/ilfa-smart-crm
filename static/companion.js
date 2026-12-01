// Molar Molyarovich follows the user down the page: each section has its own pose and hint.
// While the page scrolls he leans with it; near the cursor he turns toward it; a click hides the hint.
export default function ({ parentElement, data }) {
  const root = parentElement.querySelector(".companion");
  root.innerHTML = `<div class="bubble"><b>Моляр Молярович</b><span></span></div><img alt="">`;
  const bubble = root.querySelector(".bubble");
  const text = bubble.querySelector("span");
  const figure = root.querySelector("img");
  const poses = new Map(data.steps.map((step) => [step.pose, `/app/static/mascot-${step.pose}.png`]));
  poses.forEach((src) => { new Image().src = src; }); // preload, so a pose change never blinks

  let current = null;
  let hideTimer = 0;
  const show = (step) => {
    if (current === step) return;
    current = step;
    figure.src = poses.get(step.pose);
    text.textContent = step.text;
    root.classList.remove("hop");
    void root.offsetWidth; // restart the hop animation
    root.classList.add("hop", "open");
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => root.classList.remove("open"), 7000);
  };

  // The section whose anchor is closest above the middle of the screen wins.
  const anchors = data.steps.map((step) => [document.getElementById(`sec-${step.anchor}`), step]);
  const pick = () => {
    let best = data.steps[0];
    for (const [element, step] of anchors) {
      if (element && element.getBoundingClientRect().top < window.innerHeight * 0.55) best = step;
    }
    show(best);
  };

  let lean = 0;
  let lastY = null;
  const onScroll = (event) => {
    const y = event.target.scrollTop ?? window.scrollY;
    if (lastY !== null) lean = Math.max(-1, Math.min(1, lean + (y - lastY) / 120));
    lastY = y;
    pick();
  };
  document.addEventListener("scroll", onScroll, { capture: true, passive: true });

  const cursor = { x: 0 };
  const onMove = (event) => {
    const box = figure.getBoundingClientRect();
    const dx = event.clientX - (box.left + box.width / 2);
    const dy = event.clientY - (box.top + box.height / 2);
    cursor.x = Math.hypot(dx, dy) < 320 ? Math.max(-1, Math.min(1, dx / 200)) : 0;
  };
  window.addEventListener("pointermove", onMove);
  figure.addEventListener("click", () => root.classList.toggle("open"));
  figure.addEventListener("pointerenter", () => root.classList.add("open"));

  let turn = 0;
  let frame = 0;
  const tick = () => {
    frame = requestAnimationFrame(tick);
    lean *= 0.92;
    turn += (cursor.x - turn) * 0.1;
    figure.style.transform = `rotate(${lean * 8}deg) rotateY(${turn * 25}deg)`;
  };
  frame = requestAnimationFrame(tick);
  setTimeout(pick, 300);

  return () => {
    cancelAnimationFrame(frame);
    clearTimeout(hideTimer);
    document.removeEventListener("scroll", onScroll, { capture: true });
    window.removeEventListener("pointermove", onMove);
  };
}
