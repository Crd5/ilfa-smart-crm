// Streamlit can insert sections and replace facts after this component mounts.
export default function () {
  const app = document.querySelector('[data-testid="stMainBlockContainer"]');
  const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (!app || preference.matches) return;

  const seen = new WeakSet();
  const running = new Map();
  const observer = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (!isIntersecting) continue;
      observer.unobserve(target);
      if (preference.matches) continue;
      if (target.matches(".facts b")) count(target);
      else if (target.getBoundingClientRect().top > window.innerHeight * 0.45) {
        target.animate(
          [{ opacity: 0.55, translate: "0 8px" }, { opacity: 1, translate: "0 0" }],
          { duration: 320, easing: "cubic-bezier(.16,1,.3,1)" },
        );
      }
    }
  }, { rootMargin: "0px 0px -24px 0px" });

  function count(element) {
    const final = element.textContent;
    const parsed = final.match(/^(-?\d+(?:[   ]\d{3})*(?:,\d+)?)([^\d.]*)$/);
    if (!parsed) return;
    const [, digits, suffix] = parsed;
    const amount = Number(digits.replace(/[   ]/g, "").replace(",", "."));
    if (!Number.isFinite(amount) || amount === 0) return;
    const decimals = digits.split(",")[1]?.length ?? 0;
    const format = new Intl.NumberFormat("ru-RU", {
      minimumFractionDigits: decimals, maximumFractionDigits: decimals,
    });
    // Screen readers keep the final value while the visible digits animate.
    element.setAttribute("aria-label", final);
    const start = performance.now();
    function tick(time) {
      const progress = Math.min((time - start) / 640, 1);
      if (progress === 1 || preference.matches || !element.isConnected) {
        element.textContent = final;
        running.delete(element);
      } else {
        element.textContent = format.format(amount * (1 - (1 - progress) ** 3)) + suffix;
        running.set(element, { frame: requestAnimationFrame(tick), final });
      }
    }
    running.set(element, { frame: requestAnimationFrame(tick), final });
  }

  function register() {
    for (const element of app.querySelectorAll('.facts, .facts b, [class*="st-key-card_"]')) {
      if (!seen.has(element)) {
        observer.observe(element);
        seen.add(element);
      }
    }
  }

  const changes = new MutationObserver((records) => {
    if (records.some(({ addedNodes }) => [...addedNodes].some((node) => node.nodeType === Node.ELEMENT_NODE))) {
      register();
    }
  });
  changes.observe(app, { childList: true, subtree: true });
  register();
  return () => {
    changes.disconnect();
    observer.disconnect();
    for (const [element, { frame, final }] of running) {
      cancelAnimationFrame(frame);
      element.textContent = final;
    }
  };
}
