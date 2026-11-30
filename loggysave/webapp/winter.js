/* Зимнее оформление: снег на canvas, переключатель снега и обратный отсчёт до Нового года. */
(() => {
  const cv = document.getElementById("snow");
  const btn = document.getElementById("snow-btn");
  const pill = document.getElementById("ny");
  const ctx = cv.getContext("2d");
  const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  let enabled = !reduce;
  try { if (localStorage.getItem("snow") === "0") enabled = false; } catch (e) {}

  // мягкий спрайт снежинки рисуем один раз
  const sprite = document.createElement("canvas");
  sprite.width = sprite.height = 48;
  const sg = sprite.getContext("2d");
  const grad = sg.createRadialGradient(24, 24, 0, 24, 24, 24);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.35, "rgba(255,255,255,.85)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  sg.fillStyle = grad;
  sg.fillRect(0, 0, 48, 48);

  let W = 0, H = 0, flakes = [], raf = 0, last = 0, t = 0;

  function make(initial) {
    const z = Math.random() * Math.random() * 0.4 + Math.random() * 0.6; // больше мелких, меньше крупных
    return {
      x: Math.random() * W, y: initial ? Math.random() * H : -14,
      z, r: 1.2 + z * 4.2, vy: 22 + z * 62, ph: Math.random() * 6.28,
      sw: 0.5 + Math.random() * 1.1, amp: 6 + z * 20, a: 0.4 + z * 0.55,
    };
  }
  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = innerWidth; H = innerHeight;
    cv.width = W * dpr; cv.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const n = Math.round(Math.min(120, Math.max(55, (W * H) / 8500)));
    flakes = Array.from({ length: n }, () => make(true));
  }
  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now; t += dt;
    ctx.clearRect(0, 0, W, H);
    const wind = Math.sin(t * 0.35) * 16 + 7;
    for (const f of flakes) {
      f.y += f.vy * dt;
      f.x += (wind * (0.3 + f.z) + Math.sin(t * f.sw + f.ph) * f.amp * 0.6) * dt;
      if (f.y > H + 14) { f.y = -14; f.x = Math.random() * W; }
      if (f.x > W + 14) f.x = -14; else if (f.x < -14) f.x = W + 14;
      const s = f.r * 2.7;
      ctx.globalAlpha = f.a;
      ctx.drawImage(sprite, f.x - s / 2, f.y - s / 2, s, s);
    }
    raf = requestAnimationFrame(frame);
  }
  function setOn(v, save) {
    enabled = v;
    btn.classList.toggle("off", !v);
    if (v && !raf) { last = performance.now(); raf = requestAnimationFrame(frame); }
    if (!v) { cancelAnimationFrame(raf); raf = 0; ctx.clearRect(0, 0, W, H); }
    if (save) { try { localStorage.setItem("snow", v ? "1" : "0"); } catch (e) {} }
  }

  btn.addEventListener("click", () => {
    setOn(!enabled, true);
    const tg = window.Telegram && window.Telegram.WebApp;
    try { tg && tg.HapticFeedback.impactOccurred("light"); } catch (e) {}
  });
  addEventListener("resize", resize);
  document.addEventListener("visibilitychange", () => { last = performance.now(); });
  resize();
  setOn(enabled, false);

  // до Нового года
  function newYearText() {
    const now = new Date(), m = now.getMonth(), d = now.getDate();
    if (m === 0 && d <= 7) return "С Новым годом!";
    if (m === 11 && d === 31) return "Сегодня Новый год!";
    const days = Math.ceil((new Date(now.getFullYear() + 1, 0, 1) - now) / 864e5);
    return days <= 45 ? `До Нового года: ${days} дн.` : "";
  }
  pill.textContent = newYearText();
  setInterval(() => { pill.textContent = newYearText(); }, 36e5);
})();
