(() => {
  const tg = window.Telegram && window.Telegram.WebApp;
  if (tg) {
    tg.ready();
    tg.expand();
    try { tg.setHeaderColor("#190f28"); tg.setBackgroundColor("#190f28"); } catch (e) {}
    try { tg.disableVerticalSwipes(); } catch (e) {}  // чтобы скролл чата не сворачивал мини-апп
  }
  const buzz = (k) => { try { tg && tg.HapticFeedback.impactOccurred(k || "light"); } catch (e) {} };
  const notify = (k) => { try { tg && tg.HapticFeedback.notificationOccurred(k); } catch (e) {} };
  const AUTH = (tg && tg.initData) || "";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  function icon(name) {
    const paths = {
      archive: "M4 8h16v12H4z M3 4h18v4H3z M9 12h6",
      search: "M21 21l-5-5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
      shield: "M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6z M8 12l3 3 5-6",
    };
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", paths[name] || paths.archive);
    svg.append(path);
    return svg;
  }

  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (v !== false && v != null) el.setAttribute(k, v);
    }
    for (const kid of kids.flat()) {
      if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(kid));
    }
    return el;
  }

  async function call(path, params, body) {
    const url = new URL(path, location.origin);
    for (const [k, v] of Object.entries(params || {})) if (v != null) url.searchParams.set(k, v);
    const headers = { "X-Init-Data": AUTH };
    if (body) headers["Content-Type"] = "application/json";
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    let r;
    try { r = await fetch(url, { method: body ? "POST" : "GET", headers, signal: controller.signal, body: body ? JSON.stringify(body) : undefined }); }
    finally { clearTimeout(timeout); }
    if (!r.ok) {
      let data = null;
      try { data = await r.json(); } catch (e) {}
      if (r.status === 403 && data && data.error === "premium") throw { premium: true };
      throw Object.assign(new Error("http " + r.status), { status: r.status, data });
    }
    return r.json();
  }
  const api = (path, params) => call(path, params);
  const post = (path, body) => call(path, null, body || {});

  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  function toast(text) {
    const el = h("div", { class: "toast" }, text);
    $("#toast").append(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 320); }, 2300);
  }
  async function copyText(t) {
    try { await navigator.clipboard.writeText(t); return true; } catch (e) {}
    try {
      const ta = h("textarea", { style: "position:fixed;opacity:0" });
      ta.value = t;
      document.body.append(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch (e) { return false; }
  }
  function openLink(url) {
    if (!url) return;
    if (tg) { if (/^https:\/\/t\.me\//.test(url)) tg.openTelegramLink(url); else tg.openLink(url); } else window.open(url, "_blank");
  }
  function openBot(start) {
    const link = `https://t.me/${state.bot}?start=${start}`;
    if (tg) { tg.openTelegramLink(link); setTimeout(() => tg.close(), 250); } else location.href = link;
  }

  // ───── оформление ─────
  const initials = (n) => (n || "?").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("") || "?";
  const AVATAR_PALETTE = [[152, 40, 31], [350, 44, 36], [40, 60, 38], [205, 42, 35], [268, 36, 37], [172, 38, 30]];
  function paint(el, name) {
    let x = 0;
    for (const c of name || "?") x = (x * 31 + c.charCodeAt(0)) % 360;
    const [hue, sat, lum] = AVATAR_PALETTE[x % AVATAR_PALETTE.length]; // новогодняя палитра: ель, ягоды, золото, лёд, слива
    el.style.background = `linear-gradient(145deg,hsl(${hue} ${sat}% ${lum + 5}%),hsl(${(hue + 22) % 360} ${sat}% ${lum - 7}%))`;
    el.textContent = initials(name);
  }
  const sameDay = (a, b) => a.toDateString() === b.toDateString();
  function timeLabel(iso) {
    const d = new Date(iso), now = new Date();
    if (sameDay(d, now)) return d.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
    if (d.getFullYear() === now.getFullYear()) return d.toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
    return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "2-digit" });
  }
  function dayLabel(d) {
    const now = new Date(), y = new Date(Date.now() - 864e5);
    if (sameDay(d, now)) return "Сегодня";
    if (sameDay(d, y)) return "Вчера";
    const o = { day: "numeric", month: "long" };
    if (d.getFullYear() !== now.getFullYear()) o.year = "numeric";
    return d.toLocaleDateString("ru-RU", o);
  }
  const hhmm = (iso) => new Date(iso).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  const fmtDate = (iso) => new Date(iso).toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });
  const TYPE = { photo: "Фото", video: "Видео", voice: "Голосовое", video_note: "Видеосообщение", audio: "Аудио",
    document: "Файл", animation: "GIF", sticker: "Стикер", other: "Сообщение" };
  function preview(last) {
    if (!last) return "";
    if (last.type === "text") return last.text;
    const base = TYPE[last.type] || "Сообщение";
    return last.text ? `${base}: ${last.text}` : base;
  }
  const chatTitle = (c) => c.name || (c.username ? "@" + c.username : "Без имени");
  const num = (n) => new Intl.NumberFormat("ru-RU").format(n || 0);

  // Ленивая очередь: не создаём сотни запросов к Telegram при открытии списка.
  const avatarCache = new Map();
  const avatarQueue = [];
  let avatarActive = 0;
  function avatarPhoto(el, id) {
    if (!id) return;
    el.dataset.avatarId = String(id);
    const attach = (url) => {
      if (!url || !el.isConnected || el.dataset.avatarId !== String(id)) return;
      const img = h("img", { src: url, alt: "", class: "avatar-photo" });
      img.onload = () => el.classList.add("has-photo");
      el.append(img);
    };
    avatarObserver.observe(el);
    el._loadPhoto = () => {
      if (!avatarCache.has(id)) {
        avatarCache.set(id, new Promise((resolve) => { avatarQueue.push({ id, resolve }); drainAvatars(); }));
      }
      avatarCache.get(id).then(attach);
    };
  }
  const avatarObserver = new IntersectionObserver((entries) => entries.forEach(({ target, isIntersecting }) => {
    if (isIntersecting) { avatarObserver.unobserve(target); target._loadPhoto?.(); }
  }), { rootMargin: "60px" });
  function drainAvatars() {
    while (avatarActive < 4 && avatarQueue.length) {
      const job = avatarQueue.shift();
      avatarActive++;
      (async () => {
        let url = null, retry = false;
        try {
          const r = await fetch("/api/avatar?chat_id=" + encodeURIComponent(job.id), {
            headers: { "X-Init-Data": AUTH }, signal: AbortSignal.timeout(20000),
          });
          if (r.ok && r.headers.get("Content-Type")?.startsWith("image/")) url = URL.createObjectURL(await r.blob());
          else retry = r.status >= 500 || r.status === 429;
        } catch (e) { retry = true; }
        avatarActive--;
        if (!url && retry && (job.tries = (job.tries || 0) + 1) <= 3) {
          setTimeout(() => { avatarQueue.push(job); drainAvatars(); }, 1500 * job.tries);
        } else {
          if (!url && retry) avatarCache.delete(job.id); // позже, при следующем показе, попробуем снова
          job.resolve(url);
        }
        drainAvatars();
      })();
    }
  }

  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  document.addEventListener("pointerdown", (event) => {
    const button = event.target.closest("button");
    if (!button || button.disabled || reduceMotion.matches) return;
    const bounds = button.getBoundingClientRect();
    button.style.setProperty("--press-x", `${event.clientX - bounds.left}px`);
    button.style.setProperty("--press-y", `${event.clientY - bounds.top}px`);
    button.classList.remove("glass-press");
    void button.offsetWidth;
    button.classList.add("glass-press");
  }, { passive: true });
  document.addEventListener("animationend", (event) => {
    if (event.animationName === "glassRipple") event.target.classList.remove("glass-press");
  });

  function skeleton(box, n) {
    box.replaceChildren(...Array.from({ length: n || 6 }, () => h("div", { class: "item sk" },
      h("div", { class: "avatar" }),
      h("div", { class: "mid" }, h("div", { class: "l", style: "width:55%" }), h("div", { class: "l", style: "width:85%" })))));
  }
  function emptyBox(title, text, img) {
    return h("div", { class: "empty" },
      h("img", { class: "empty-art", src: "/static/img/" + (img || "grinch.webp"), alt: "" }),
      h("b", {}, title), text ? h("p", {}, text) : null);
  }
  function failBox(box, retry) {
    box.replaceChildren(h("div", { class: "empty" }, h("b", {}, "Не удалось загрузить"),
      h("p", {}, "Проверьте интернет и повторите."), h("button", { class: "cta ghost", onclick: retry }, "Повторить")));
  }

  // ───── состояние и вкладки ─────
  const state = {
    bot: "LoggySavebot", me: null, tab: "chats",
    chats: [], chatsLoaded: false, chatsStamp: null,
    cur: null, msgs: [], more: false, stamp: null, detached: false, timer: null,
    gToken: 0, cToken: 0, chatFilter: "all", messageFilter: "all", olderLoading: false, polling: false,
  };

  function lockCard(box, what) {
    const me = state.me;
    const kids = [
      h("div", { class: "hero-wrap" }, h("img", { class: "hero", src: "/static/img/gingerbread.webp", alt: "" })),
      h("h2", {}, "Нужен Premium"),
      h("p", {}, what + (me.connected ? "" : " Сначала подключите бота: «Автоматизация чатов» в настройках Telegram.")),
    ];
    if (me.trial && me.trial.available) {
      kids.push(h("button", { class: "cta green", onclick: startTrial }, `Попробовать бесплатно: ${me.trial.days} дн.`));
    }
    kids.push(h("button", { class: "cta", onclick: () => openBot("premium") }, "Получить Premium"));
    box.replaceChildren(h("div", { class: "lockcard" }, kids));
  }

  async function startTrial() {
    try {
      state.me = await post("/api/trial");
      notify("success");
      toast("Пробный период включён");
      state.chatsLoaded = false;
      setTab(state.tab, true);
    } catch (e) {
      toast("Пробный период недоступен");
      try { state.me = await api("/api/me"); setTab(state.tab, true); } catch (e2) {}
    }
  }

  const SHOW = {};
  function setTab(name, silent) {
    state.tab = name;
    $$(".tab").forEach((el) => el.classList.toggle("on", el.dataset.tab === name));
    $$(".tabbtn").forEach((b) => b.classList.toggle("on", b.dataset.go === name));
    $$(".tab").forEach((el) => { el.inert = el.dataset.tab !== name; });
    $$(".tabbtn").forEach((b) => b.setAttribute("aria-current", b.dataset.go === name ? "page" : "false"));
    if (!silent) buzz();
    SHOW[name]();
  }
  $$(".tabbtn").forEach((b) => b.addEventListener("click", () => {
    if (state.tab === b.dataset.go) {
      const sc = $(`.tab[data-tab="${state.tab}"] .scroll`);
      if (sc) sc.scrollTo({ top: 0, behavior: "smooth" });
      return buzz();
    }
    setTab(b.dataset.go);
  }));

  function attachPull(el, onRefresh) {
    let y0 = null, dy = 0;
    el.addEventListener("touchstart", (e) => { y0 = el.scrollTop <= 0 ? e.touches[0].clientY : null; dy = 0; }, { passive: true });
    el.addEventListener("touchmove", (e) => { if (y0 != null) dy = e.touches[0].clientY - y0; }, { passive: true });
    el.addEventListener("touchend", async () => {
      if (y0 != null && dy > 90) {
        buzz("medium");
        toast("Обновляю…");
        try { await onRefresh(); } catch (e) {}
      }
      y0 = null; dy = 0;
    });
  }

  // ───── вкладка «Чаты» ─────
  function renderList(animate) {
    const q = $("#q").value.trim().toLowerCase();
    const box = $("#list");
    box.replaceChildren();
    $("#chat-count").textContent = state.chats.length;
    const items = state.chats.filter((c) => (state.chatFilter !== "deleted" || c.deleted > 0)
      && (!q || (c.name || "").toLowerCase().includes(q) || (c.username || "").toLowerCase().includes(q)));
    if (!items.length) {
      box.append(state.chatFilter === "deleted" && !q ? emptyBox("Удалённых пока нет", "Здесь появятся чаты с сохранёнными удалёнными сообщениями.") : q ? emptyBox("Ничего не найдено", "Попробуйте другое имя.")
        : emptyBox("Пока нет переписок",
          state.me.connected ? "Бот подключён. Переписки появятся здесь, как только придёт первое сообщение."
            : "Подключите бота через «Автоматизация чатов» в настройках Telegram, и переписки появятся здесь."));
      return;
    }
    items.forEach((c, i) => {
      const av = h("div", { class: "avatar" });
      paint(av, c.name || c.username);
      avatarPhoto(av, c.id);
      const last = c.last;
      const prev = h("div", { class: "prev" + (last && last.deleted ? " del" : "") },
        last && last.out ? h("span", { class: "you" }, "Вы: ") : null,
        last && last.deleted ? "Удалено · " : null, preview(last));
      const item = h("button", { class: "item", onclick: () => openChat(c) },
        av,
        h("div", { class: "mid" },
          h("div", { class: "row" }, h("span", { class: "name" }, chatTitle(c)), h("span", { class: "time" }, last ? timeLabel(last.date) : "")),
          h("div", { class: "row" }, prev)),
        c.deleted ? h("span", { class: "badge", title: "Сохранённые удалённые сообщения", "aria-label": `Удалено сообщений: ${c.deleted}` }, icon("archive"), String(c.deleted)) : null);
      item.style.animationDelay = animate ? Math.min(i, 12) * 35 + "ms" : "0ms";
      if (!animate) { item.style.animation = "none"; item.style.opacity = 1; item.style.transform = "none"; }
      box.append(item);
    });
  }
  $("#q").addEventListener("input", () => renderList(false));
  $$("[data-filter]").forEach((button) => button.addEventListener("click", () => {
    state.chatFilter = button.dataset.filter;
    $$("[data-filter]").forEach((b) => {
      b.classList.toggle("on", b === button);
      b.setAttribute("aria-pressed", String(b === button));
    });
    buzz();
    renderList(false);
  }));

  async function loadChats(animate) {
    const data = await api("/api/chats");
    state.chats = data.chats;
    state.chatsStamp = data.stamp;
    state.chatsLoaded = true;
    if (state.tab === "chats") renderList(animate);
  }

  SHOW.chats = async () => {
    const box = $("#list"), field = $("#q").parentElement;
    if (!state.me.premium) {
      $("#chat-filters").hidden = true;
      field.style.display = "none";
      return lockCard(box, "Переписки, удалённые и изменённые сообщения доступны с Premium.");
    }
    field.style.display = "";
    $("#chat-filters").hidden = false;
    if (state.chatsLoaded) return renderList(false);
    skeleton(box);
    try { await loadChats(true); } catch (e) {
      if (e.premium) { state.me.premium = false; return SHOW.chats(); }
      failBox(box, SHOW.chats);
    }
  };
  attachPull($("#list"), () => loadChats(false));

  // ───── вкладка «Поиск» ─────
  const recent = {
    get() { try { const value = JSON.parse(localStorage.getItem("rq") || "[]"); return Array.isArray(value) ? value.filter((q) => typeof q === "string").slice(0, 8) : []; } catch (e) { return []; } },
    add(q) { try { localStorage.setItem("rq", JSON.stringify([q, ...this.get().filter((x) => x !== q)].slice(0, 8))); } catch (e) {} },
    clear() { try { localStorage.removeItem("rq"); } catch (e) {} },
  };

  function snipNode(r) {
    const t = Array.from(r.snippet || ""), a = Math.max(0, r.hl), b = Math.min(t.length, a + r.hl_len);
    return h("div", { class: "snip" }, t.slice(0, a).join(""), h("mark", {}, t.slice(a, b).join("")), t.slice(b).join(""));
  }

  function renderResults(box, data, withChat, onPick) {
    data.results.forEach((r, i) => {
      const kids = [];
      if (withChat) { const av = h("div", { class: "avatar" }); paint(av, r.chat_name); avatarPhoto(av, r.chat_id); kids.push(av); }
      kids.push(h("div", { class: "mid" },
        h("div", { class: "row" },
          h("span", { class: "name" }, withChat ? r.chat_name : (r.out ? "Вы" : "Собеседник")),
          h("span", { class: "time" }, timeLabel(r.date))),
        snipNode(r),
        r.deleted ? h("span", { class: "tagdel" }, "удалено") : null));
      const item = h("button", { class: "item res", onclick: () => { buzz(); onPick(r); } }, kids);
      item.style.animationDelay = Math.min(i, 10) * 25 + "ms";
      box.append(item);
    });
  }

  function searchHistory(box, params, isCurrent, onPick) {
    const results = h("div"), footer = h("div");
    box.replaceChildren(results, footer);

    async function load(before) {
      if (!isCurrent()) return;
      footer.replaceChildren(h("div", { class: "hint-line" }, "Ищу…"));
      try {
        const data = await api("/api/search", { ...params, before });
        if (!isCurrent()) return;
        if (data.results.length && !params.chat_id) recent.add(params.q);
        renderResults(results, data, params.chat_id == null, (r) => { if (isCurrent()) onPick(r); });
        footer.replaceChildren();
        if (data.next_before != null) {
          if (!data.results.length) footer.append(h("div", { class: "hint-line" }, "В этой части архива совпадений нет."));
          footer.append(h("button", { class: "cta", onclick: () => load(data.next_before) }, "Искать дальше"));
        } else if (!results.childElementCount) {
          footer.append(emptyBox("Ничего не найдено", "Попробуйте другое слово."));
        }
      } catch (e) {
        if (isCurrent()) failBox(footer, () => load(before));
      }
    }

    load(null);
  }

  function renderRecent() {
    const box = $("#gres"), list = recent.get();
    box.replaceChildren();
    if (!list.length) {
      box.append(emptyBox("Ничего не теряется", "Ищите по сохранённому тексту, даже если сообщение удалили. Введите хотя бы две буквы.", "peppermint.webp"));
      return;
    }
    box.append(h("div", { class: "chips-title" }, h("span", {}, "Недавние запросы"),
      h("button", { class: "link-btn", onclick: () => { recent.clear(); renderRecent(); } }, "Очистить")));
    box.append(h("div", { class: "chips" }, list.map((q) => h("button", { class: "chip", onclick: () => { $("#gq").value = q; runGlobalSearch(); } }, q))));
  }

  function runGlobalSearch() {
    const q = $("#gq").value.trim(), box = $("#gres");
    const token = ++state.gToken;
    if (q.length < 2) return renderRecent();
    searchHistory(box, { q }, () => token === state.gToken,
      (r) => openChatById(r.chat_id, r.chat_name, r.id));
  }
  const globalSearchSoon = debounce(runGlobalSearch, 350);
  $("#gq").addEventListener("input", () => { state.gToken++; globalSearchSoon(); });

  SHOW.search = () => {
    const box = $("#gres"), field = $("#gq").parentElement;
    if (!state.me.premium) {
      field.style.display = "none";
      return lockCard(box, "Поиск по всей переписке доступен с Premium.");
    }
    field.style.display = "";
    if ($("#gq").value.trim().length >= 2) return;
    renderRecent();
  };

  function openChatById(chatId, name, jumpId) {
    const c = state.chats.find((x) => x.id === chatId) || { id: chatId, name, username: null };
    openChat(c, jumpId);
  }

  // ───── вкладка «Важные» ─────
  SHOW.important = async () => {
    const box = $("#imp");
    if (!state.me.premium) return lockCard(box, "Раздел «Важные» доступен с Premium.");
    skeleton(box, 4);
    try {
      const data = await api("/api/important");
      if (state.tab !== "important") return;
      box.replaceChildren();
      if (!data.items.length) {
        box.append(emptyBox("Пока пусто", "Нажмите на сообщение в переписке и выберите «В важные».", "peppermint.webp"));
        return;
      }
      data.items.forEach((m, i) => {
        const av = h("div", { class: "avatar" });
        paint(av, m.chat_name);
        avatarPhoto(av, m.chat_id);
        const text = m.text || TYPE[m.type] || "Сообщение";
        const star = h("button", { class: "mini-btn", "aria-label": "Убрать из важных", onclick: async (e) => {
          e.stopPropagation();
          try { await post("/api/bookmark", { id: m.id }); item.remove(); buzz(); toast("Убрано из важных"); } catch (err) { toast("Не получилось"); }
        } }, "★");
        const item = h("div", { class: "item res", role: "button", tabindex: "0", onclick: () => { buzz(); openChatById(m.chat_id, m.chat_name, m.id); } },
          av,
          h("div", { class: "mid" },
            h("div", { class: "row" }, h("span", { class: "name" }, m.chat_name), h("span", { class: "time" }, timeLabel(m.date))),
            h("div", { class: "snip" }, text), m.deleted ? h("span", { class: "tagdel" }, "удалено") : null),
          star);
        item.style.animationDelay = Math.min(i, 10) * 25 + "ms";
        box.append(item);
      });
    } catch (e) {
      if (e.premium) { state.me.premium = false; return SHOW.important(); }
      failBox(box, SHOW.important);
    }
  };

  // ───── вкладка «Профиль» ─────
  function switchRow(title, sub, on, onChange, disabled) {
    const sw = h("button", { class: "switch" + (on ? " on" : ""), role: "switch", "aria-checked": String(!!on), "aria-label": title });
    if (disabled) sw.disabled = true;
    sw.addEventListener("click", async () => {
      sw.disabled = true;
      const next = !sw.classList.contains("on");
      sw.classList.toggle("on", next);
      buzz();
      try { await onChange(next); } catch (e) { sw.classList.toggle("on", !next); }
      finally { sw.disabled = false; sw.setAttribute("aria-checked", String(sw.classList.contains("on"))); }
    });
    return h("div", { class: "setrow" }, h("div", { class: "t" }, title, sub ? h("small", {}, sub) : null), sw);
  }

  async function saveSetting(patch) {
    try {
      state.me = await post("/api/settings", patch);
    } catch (e) {
      toast(e.status === 409 && e.data && e.data.error === "no_text"
        ? "Сначала задайте текст автоответа в боте" : "Не удалось сохранить");
      throw e;
    }
  }

  function linkRow(label, url) {
    return h("button", { class: "linkrow", onclick: () => { buzz(); openLink(url); } }, h("span", {}, label), h("span", {}, "›"));
  }

  SHOW.profile = () => {
    const me = state.me, box = $("#prof");
    const av = h("div", { class: "avatar" });
    paint(av, me.name || me.username || "?");
    avatarPhoto(av, me.id);
    const status = me.premium
      ? h("span", { class: "pill ok" }, me.forever ? "Premium навсегда" : "Premium до " + fmtDate(me.until))
      : h("span", { class: "pill no" }, "Premium не активен");
    const cards = [];

    const head = [h("div", { class: "me" }, av,
      h("div", {}, h("b", {}, me.name || "Без имени"), h("small", {}, me.username ? "@" + me.username : "ID " + me.id), status))];
    if (me.trial && me.trial.available) head.push(h("button", { class: "cta green", onclick: startTrial }, `Попробовать бесплатно: ${me.trial.days} дн.`));
    if (!me.premium) head.push(h("button", { class: "cta", onclick: () => openBot("premium") }, "Получить Premium"));
    else if (!me.forever) head.push(h("button", { class: "cta ghost", onclick: () => openBot("premium") }, "Продлить Premium"));
    if (!me.connected) head.push(h("p", { class: "hint-line" }, "Бот ещё не подключён: Настройки Telegram → Автоматизация чатов."));
    cards.push(h("div", { class: "card profile-hero" }, head));
    cards.push(h("div", { class: "card connection-card" },
      h("div", { class: "connection-symbol" }, icon("shield")),
      h("div", {}, h("b", {}, me.connected ? "Бот подключён" : "Нужно подключение"),
        h("p", {}, me.connected ? "Состояние подключения к Telegram. Права бота проверяются в настройках автоматизации."
          : "Откройте настройки Telegram → Автоматизация чатов и подключите бота."))));

    if (me.premium && me.stats) {
      const st = me.stats;
      cards.push(h("div", { class: "card" }, h("h3", {}, "Статистика"), h("div", { class: "stats" },
        [["Сохранено", st.saved], ["Удалено собеседниками", st.deleted], ["Изменено", st.edits], ["В важных", st.bookmarks]]
          .map(([t, v]) => h("div", { class: "stat" }, h("b", {}, num(v)), h("span", {}, t))))));
    }

    if (me.premium) {
      const s = me.settings;
      cards.push(h("div", { class: "card" }, h("h3", {}, "Уведомления в боте"),
        switchRow("Об удалённых сообщениях", null, s.notify_deleted, (v) => saveSetting({ notify_deleted: v })),
        switchRow("Об изменённых сообщениях", null, s.notify_edited, (v) => saveSetting({ notify_edited: v }))));
    }

    const ref = me.referral;
    const shareText = "Бот, который сохраняет удалённые и изменённые сообщения";
    cards.push(h("div", { class: "card" }, h("h3", {}, "Пригласить друзей"),
      h("div", {}, ref.bonus_per_invite > 0
        ? `Когда приглашённый впервые оплатит Premium, вы получите +${ref.bonus_per_invite} дн.`
        : "Поделитесь ботом с друзьями."),
      h("div", { class: "reflink" },
        h("button", { class: "cta ghost", onclick: async () => { toast((await copyText(ref.link)) ? "Ссылка скопирована" : "Не удалось скопировать"); buzz(); } }, "Скопировать ссылку")),
      h("button", { class: "cta green", onclick: () => {
        buzz();
        openLink("https://t.me/share/url?url=" + encodeURIComponent(ref.link) + "&text=" + encodeURIComponent(shareText));
      } }, "Поделиться"),
      h("div", { class: "hint-line" }, `Перешли: ${ref.invited} · Оплатили: ${ref.paid}` + (ref.bonus_per_invite > 0 ? ` · Начислено: ${ref.bonus_days} дн.` : ""))));

    const info = [];
    if (window.Snow) info.push(switchRow("Снег на фоне", "Не перекрывает сообщения и кнопки", window.Snow.isOn(), (v) => window.Snow.set(v)));
    if (me.retention_days > 0) {
      info.push(h("p", { class: "hint-line" }, `Переписки хранятся ${me.retention_days} дн., затем удаляются. «Важные» остаются.`));
    }
    const L = me.links || {};
    if (L.privacy) info.push(linkRow("Политика конфиденциальности", L.privacy));
    if (L.terms) info.push(linkRow("Пользовательское соглашение", L.terms));
    if (L.support) info.push(linkRow("Поддержка", L.support));
    if (info.length) cards.push(h("div", { class: "card" }, h("h3", {}, "Ещё"), info));

    cards.push(h("div", { class: "foot" }, "LoggySave"));
    box.replaceChildren(...cards);
  };

  // ───── переписка ─────
  const chatView = $("#v-chat"), thread = $("#thread");

  function setChatVisible(v) {
    chatView.classList.toggle("off-right", !v);
    chatView.inert = !v;
    $$(".tab").forEach((el) => { el.inert = v || el.dataset.tab !== state.tab; });
    $("#tabbar").inert = v;
    $("#app").classList.toggle("in-chat", v);
    if (tg) { if (v) tg.BackButton.show(); else tg.BackButton.hide(); }
  }

  function mediaNode(m) {
    const src = m.url;  // подписанная короткоживущая ссылка с сервера, без initData в адресе
    if (!src) return h("div", { class: "nofile" }, "Файл недоступен");
    const fail = (el) => el.replaceWith(h("div", { class: "nofile" }, "Файл недоступен"));
    let el;
    if (m.type === "photo") {
      el = h("img", { class: "media", src, loading: "lazy", alt: "" });
      el.addEventListener("click", () => openLightbox(src));
    } else if (m.type === "video") {
      el = h("video", { class: "media", src, controls: "", playsinline: "", preload: "metadata" });
    } else if (m.type === "video_note") {
      el = h("video", { class: "media round", src, controls: "", playsinline: "", preload: "metadata" });
    } else if (m.type === "animation") {
      el = h("video", { class: "media", src, autoplay: "", loop: "", muted: "", playsinline: "" });
      el.muted = true;
    } else if (m.type === "voice" || m.type === "audio") {
      el = h("audio", { class: "media", src, controls: "", preload: "none" });
    } else {
      return h("button", { class: "file", onclick: () => openLink(location.origin + src) }, "Открыть файл ↗");
    }
    el.addEventListener("error", () => fail(el));
    return el;
  }

  function bubble(m, tight) {
    const isSticker = m.type === "sticker";
    const kids = [];
    if (m.media && !isSticker) kids.push(mediaNode(m));
    if (m.text) kids.push(h("div", { class: "txt" + (isSticker ? " big" : "") }, m.text));
    if (!kids.length) kids.push(h("div", { class: "txt" }, "Сообщение без текста"));
    const meta = h("div", { class: "meta" },
      m.star ? h("span", { class: "tag star" }, "★") : null,
      m.deleted ? h("span", { class: "tag del" }, "удалено") : null,
      m.edited ? h("button", { class: "tag edit", onclick: () => openHistory(m) }, "изменено") : null,
      h("span", {}, hhmm(m.date)));
    const el = h("div", { class: "msg" + (m.out ? " out" : "") + (m.deleted ? " deleted" : "") + (tight ? " tight" : ""), "data-id": String(m.id) }, kids, meta);
    el.addEventListener("click", (e) => {
      if (e.target.closest("button, audio, video, a") || e.target.matches("img.media")) return;
      openActions(m);
    });
    return el;
  }

  function renderThread(opts) {
    opts = opts || {};
    const prevH = thread.scrollHeight, prevTop = thread.scrollTop;
    const nearBottom = prevH - prevTop - thread.clientHeight < 140;
    thread.replaceChildren();
    if (state.more) thread.append(h("button", { class: "more", onclick: loadOlder }, "Показать ранние"));
    let day = null, prev = null;
    const visible = state.msgs.filter((m) => state.messageFilter === "all"
      || (state.messageFilter === "deleted" && m.deleted)
      || (state.messageFilter === "edited" && m.edited)
      || (state.messageFilter === "media" && m.media));
    if (state.messageFilter !== "all") thread.append(h("div", { class: "filter-note" }, "Фильтр по загруженным сообщениям. Ранние можно загрузить выше."));
    if (!visible.length) thread.append(emptyBox("Пока нет сообщений", state.messageFilter === "all" ? "Сообщения появятся после сохранения." : "В загруженной части переписки нет совпадений."));
    for (const m of visible) {
      const d = new Date(m.date);
      const newDay = !day || !sameDay(day, d);
      if (newDay) { day = d; thread.append(h("div", { class: "day" }, dayLabel(d))); }
      const tight = !newDay && prev && prev.out === m.out && (d - new Date(prev.date)) < 180000;
      thread.append(bubble(m, tight));
      prev = m;
    }
    if (opts.focus) {
      const el = thread.querySelector(`[data-id="${opts.focus}"]`);
      if (el) { el.scrollIntoView({ block: "center" }); el.classList.add("flash"); }
    } else if (opts.keep === "top") thread.scrollTop = thread.scrollHeight - prevH + prevTop;
    else if (opts.keep === "bottom" || (nearBottom && !state.detached)) thread.scrollTop = thread.scrollHeight;
    else thread.scrollTop = prevTop;
    updateFab();
  }

  function updateFab() {
    const far = thread.scrollHeight - thread.scrollTop - thread.clientHeight > 500;
    $("#fab").classList.toggle("on", far || state.detached);
  }
  thread.addEventListener("scroll", updateFab, { passive: true });
  $("#fab").addEventListener("click", () => {
    buzz();
    if (state.detached) return openChat(state.cur);  // вернуться к последним сообщениям
    thread.scrollTo({ top: thread.scrollHeight, behavior: "smooth" });
  });

  function merge(list) {
    const map = new Map(state.msgs.map((m) => [m.id, m]));
    for (const m of list) map.set(m.id, m);
    state.msgs = [...map.values()].sort((a, b) => a.id - b.id);
  }

  async function openChat(c, jumpId) {
    buzz();
    state.cur = c;
    state.messageFilter = "all";
    syncMessageFilters();
    state.msgs = [];
    state.stamp = null;
    state.detached = !!jumpId;
    paint($("#c-av"), c.name || c.username);
    avatarPhoto($("#c-av"), c.id);
    $("#c-name").textContent = chatTitle(c);
    $("#c-sub").textContent = c.username ? "@" + c.username : "Сохранённая переписка";
    closeChatSearch();
    skeleton(thread, 5);
    setChatVisible(true);
    try {
      const data = await api("/api/messages", jumpId ? { chat_id: c.id, around: jumpId } : { chat_id: c.id, limit: 50 });
      if (state.cur !== c) return;
      state.msgs = data.messages;
      state.more = data.more;
      state.stamp = data.stamp;
      renderThread(jumpId ? { focus: jumpId } : { keep: "bottom" });
    } catch (e) {
      if (e.premium) { state.me.premium = false; closeChat(); return setTab("chats", true); }
      toast("Не удалось открыть переписку");
      closeChat();
    }
  }

  async function loadOlder() {
    if (!state.msgs.length || state.olderLoading || !state.cur) return;
    const cur = state.cur;
    state.olderLoading = true;
    try {
      const data = await api("/api/messages", { chat_id: cur.id, limit: 50, before: state.msgs[0].id });
      if (state.cur !== cur) return;
      state.more = data.more;
      merge(data.messages);
      renderThread({ keep: "top" });
    } catch (e) { toast("Не удалось загрузить"); }
    finally { state.olderLoading = false; }
  }

  function closeChat() {
    state.cur = null;
    state.detached = false;
    closeChatSearch();
    closeSheet();
    setChatVisible(false);
    if (state.tab === "chats" && state.chatsLoaded) renderList(false);
  }
  $("#back").addEventListener("click", closeChat);
  function syncMessageFilters() {
    $$("[data-message-filter]").forEach((button) => {
      const on = button.dataset.messageFilter === state.messageFilter;
      button.classList.toggle("on", on);
      button.setAttribute("aria-pressed", String(on));
    });
  }
  $$("[data-message-filter]").forEach((button) => button.addEventListener("click", () => {
    state.messageFilter = button.dataset.messageFilter;
    syncMessageFilters();
    buzz();
    renderThread({ keep: "top" });
  }));

  function goBack() {
    if ($("#sheet").classList.contains("on") || $("#lightbox").classList.contains("on")) return closeSheet();
    if ($("#c-search").classList.contains("on")) return closeChatSearch();
    if (state.cur) closeChat();
  }
  if (tg) tg.BackButton.onClick(goBack);

  // ───── поиск внутри переписки ─────
  function openChatSearch() { $("#c-search").classList.add("on"); $("#cq").focus(); }
  function closeChatSearch() {
    state.cToken++;
    $("#c-search").classList.remove("on");
    $("#cq").value = "";
    $("#cq").blur();
    $("#c-results").classList.remove("on");
    $("#c-results").replaceChildren();
  }
  $("#c-find").addEventListener("click", () => { buzz(); $("#c-search").classList.contains("on") ? closeChatSearch() : openChatSearch(); });
  $("#cq-x").addEventListener("click", closeChatSearch);

  function runChatSearch() {
    const q = $("#cq").value.trim(), pane = $("#c-results");
    const token = ++state.cToken;
    if (q.length < 2 || !state.cur) { pane.classList.remove("on"); return; }
    pane.classList.add("on");
    searchHistory(pane, { q, chat_id: state.cur.id }, () => token === state.cToken,
      (r) => { closeChatSearch(); jumpTo(r.id); });
  }
  const chatSearchSoon = debounce(runChatSearch, 350);
  $("#cq").addEventListener("input", () => { state.cToken++; chatSearchSoon(); });

  function jumpTo(id) {
    const el = thread.querySelector(`[data-id="${id}"]`);
    if (el) {
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      el.classList.remove("flash");
      void el.offsetWidth;
      el.classList.add("flash");
      return;
    }
    openChat(state.cur, id);
  }

  // ───── шторка с действиями, история правок, просмотр фото ─────
  let sheetFocus = null;
  function closeSheet() {
    $("#sheet").classList.remove("on"); $("#sheet-bg").classList.remove("on"); $("#lightbox").classList.remove("on");
    $("#sheet").inert = true; $("#lightbox").inert = true;
    if (sheetFocus && sheetFocus.isConnected) sheetFocus.focus();
  }
  $("#sheet-bg").addEventListener("click", closeSheet);
  $("#lightbox").addEventListener("click", closeSheet);

  function openSheet(...kids) {
    sheetFocus = document.activeElement;
    $("#sheet").inert = false;
    $("#sheet").replaceChildren(h("button", { class: "sheet-close", onclick: closeSheet, "aria-label": "Закрыть" }, "Закрыть"), ...kids);
    $("#sheet").classList.add("on");
    $("#sheet-bg").classList.add("on");
    $("#sheet button").focus();
  }

  function act(label, fn, danger) {
    return h("button", { class: "act" + (danger ? " danger" : ""), onclick: fn }, label);
  }

  function openActions(m) {
    buzz();
    const kids = [h("h3", {}, "Сообщение")];
    const body = m.text || TYPE[m.type] || "Сообщение";
    kids.push(h("div", { class: "quote" }, body.length > 200 ? body.slice(0, 200) + "…" : body));
    kids.push(act(m.star ? "★ Убрать из важных" : "☆ В важные", async () => {
      try {
        const r = await post("/api/bookmark", { id: m.id });
        m.star = r.star;
        closeSheet();
        notify("success");
        toast(r.star ? "Добавлено в важные" : "Убрано из важных");
        renderThread();
      } catch (e) {
        toast(e.status === 409 ? "Достигнут лимит важных сообщений" : "Не получилось");
      }
    }));
    if (m.text) kids.push(act("Копировать текст", async () => {
      closeSheet();
      toast((await copyText(m.text)) ? "Скопировано" : "Не удалось скопировать");
    }));
    if (m.edited || m.versions > 0) kids.push(act("История правок", () => openHistory(m)));
    if (m.media && m.url && m.type !== "sticker") kids.push(act("Открыть файл", () => { closeSheet(); openLink(location.origin + m.url); }));
    openSheet(...kids);
  }

  async function openHistory(m) {
    try {
      const data = await api("/api/history", { id: m.id });
      const items = data.items, total = items.length;
      openSheet(h("h3", {}, "История правок"),
        ...items.map((t, i) => h("div", { class: "ver" },
          h("small", {}, i === 0 ? "Оригинал" : i === total - 1 ? "Сейчас" : `Правка ${i}`),
          h("div", {}, t || "—"))));
    } catch (e) { toast("Не удалось загрузить историю"); }
  }
  function openLightbox(src) {
    sheetFocus = document.activeElement;
    $("#lightbox").inert = false;
    $("#lightbox").replaceChildren(h("button", { class: "lightbox-close", onclick: closeSheet, "aria-label": "Закрыть фото" }, "Закрыть"), h("img", { src, alt: "Сохранённое фото" }));
    $("#lightbox").classList.add("on");
    $("#lightbox button").focus();
  }

  // ───── автообновление ─────
  async function tick() {
    if (document.hidden || !state.me || !state.me.premium || state.polling) return;
    state.polling = true;
    try {
      if (state.cur) {
        if (state.detached) return;
        const cur = state.cur;
        const data = await api("/api/messages", { chat_id: cur.id, limit: 50, stamp: state.stamp });
        if (data.same || state.cur !== cur) return;  // ничего не менялось: не качаем и не перерисовываем
        state.stamp = data.stamp;
        merge(data.messages);
        renderThread();
      } else if (state.tab === "chats" && state.chatsLoaded) {
        const data = await api("/api/chats", { stamp: state.chatsStamp });
        if (data.same) return;
        state.chatsStamp = data.stamp;
        state.chats = data.chats;
        renderList(false);
      }
    } catch (e) {}
    finally { state.polling = false; }
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });

  // ───── старт ─────
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { if ($("#advent.on")) closeAdvent(); else goBack(); }
    if (e.key !== "Tab") return;
    const modal = $("#advent.on") || $("#lightbox.on") || $("#sheet.on");
    if (!modal) return;
    const controls = [...modal.querySelectorAll("button, a, input, [tabindex='0']")].filter((el) => !el.disabled);
    const first = controls[0], last = controls[controls.length - 1];
    if (!first) return;
    if (e.shiftKey && (document.activeElement === first || !modal.contains(document.activeElement))) {
      e.preventDefault(); last.focus();
    } else if (!e.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) {
      e.preventDefault(); first.focus();
    }
  });
  setChatVisible(false);
  skeleton($("#list"), 5);

  // ---------- Адвент-календарь ----------
  const advent = { data: null, busy: false };
  const MONTH_NOUN = "декабря";
  const daysWord = (n) => (n % 10 === 1 && n % 100 !== 11 ? "день" : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? "дня" : "дней");

  async function loadAdvent() {
    try { advent.data = await api("/api/advent"); } catch (e) { advent.data = null; }
    paintAdventFab();
  }
  function paintAdventFab() {
    const fab = $("#advent-fab"), d = advent.data;
    if (!d || !d.enabled || !d.today) { fab.hidden = true; return; }
    const ready = d.doors.some((x) => x.state === "today");
    fab.hidden = false;
    fab.classList.toggle("ready", ready);
    $("#advent-hint").textContent = ready ? "Открыть" : "Завтра новый";
  }
  function doorEl(d, justOpened) {
    const label = d.state === "opened" ? `${d.day} декабря, открыто, +${d.reward}` : `${d.day} декабря`;
    const el = h("button", { class: "door " + d.state + (justOpened === d.day ? " pop" : ""), type: "button", "aria-label": label },
      h("span", { class: "n" }, String(d.day)),
      h("span", { class: "r" }, d.state === "opened" ? "+" + d.reward : d.state === "today" ? "🎁" : d.reward > 1 ? "✦" : ""));
    el.onclick = () => {
      if (d.state === "today") return openToday();
      buzz("light");
      toast(d.state === "opened" ? "Подарок уже забран" : d.state === "missed" ? "Этот день пропущен" : `Эта дверца откроется ${d.day} ${MONTH_NOUN}`);
    };
    return el;
  }
  function renderAdvent(justOpened) {
    const d = advent.data, box = $("#advent");
    if (!d) return;
    const ready = d.doors.some((x) => x.state === "today");
    box.replaceChildren(
      h("button", { class: "sheet-close", onclick: closeAdvent, "aria-label": "Закрыть" }, "Закрыть"),
      h("div", { class: "adv-head" },
        h("h3", {}, "Адвент-календарь"),
        h("p", {}, `Открыто ${d.opened} из ${d.doors.filter((x) => x.day <= 31).length} · получено ${d.total_days} ${daysWord(d.total_days)} Premium`)),
      h("div", { class: "adv-lights", "aria-hidden": "true" }, ...["#ff6b8b", "#ffd166", "#7ad7f0", "#7be0a7", "#b69cff", "#ff6b8b", "#ffd166", "#7ad7f0", "#7be0a7", "#b69cff"].map((c, i) => {
        const el = h("i", {}); el.style.cssText = `--c:${c};--d:${(i % 5) * .3}s`; return el; })),
      h("div", { class: "doors" }, ...d.doors.map((x) => doorEl(x, justOpened))),
      ready ? h("button", { class: "cta adv-cta", onclick: openToday }, "Открыть сегодняшний подарок")
            : h("p", { class: "adv-note" }, "Сегодняшний подарок уже забран. Новая дверца — завтра."));
  }
  function openAdvent() {
    if (!advent.data) return;
    advent.focus = document.activeElement;
    renderAdvent();
    $("#advent").inert = false;
    $("#advent").classList.add("on"); $("#advent-bg").classList.add("on");
    buzz("light");
    const b = $("#advent button.cta, #advent .door.today") || $("#advent button");
    if (b) b.focus();
  }
  function closeAdvent() {
    $("#advent").classList.remove("on"); $("#advent-bg").classList.remove("on");
    $("#advent").inert = true;
    if (advent.focus && advent.focus.isConnected) advent.focus.focus();
    if (advent.premiumChanged) { advent.premiumChanged = false; if (state.tab === "profile") setTab("profile", true); }
  }
  function confetti(target) {
    if (reduceMotion.matches) return;
    const box = target || $("#advent"), colors = ["#ffd166", "#ff6b8b", "#7ad7f0", "#b69cff", "#fff"];
    const wrap = h("div", { class: "confetti", "aria-hidden": "true" });
    for (let i = 0; i < 36; i++) {
      const p = h("i", {});
      p.style.cssText = `left:${50 + (Math.random() - .5) * 20}%;background:${colors[i % colors.length]};--dx:${(Math.random() - .5) * 320}px;--dy:${-120 - Math.random() * 200}px;--r:${Math.random() * 720}deg;animation-delay:${Math.random() * .12}s`;
      wrap.append(p);
    }
    box.append(wrap);
    setTimeout(() => wrap.remove(), 1600);
  }

  function showReveal(r) {
    const box = h("div", { id: "adv-reveal", role: "status" });
    const NS = "http://www.w3.org/2000/svg";
    const gift = h("div", { class: "gift", "aria-hidden": "true" });
    gift.innerHTML = '<svg viewBox="0 0 150 150" width="150" height="150"><defs><linearGradient id="gb" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff6b8b"/><stop offset="1" stop-color="#c2274e"/></linearGradient></defs>'
      + '<rect x="22" y="62" width="106" height="76" rx="10" fill="url(#gb)"/><rect x="67" y="62" width="16" height="76" fill="#ffd166"/>'
      + '<g class="lid"><rect x="14" y="42" width="122" height="26" rx="9" fill="#ff8aa4"/><rect x="67" y="42" width="16" height="26" fill="#ffe08a"/>'
      + '<path d="M75 42C58 14 28 22 42 40 50 48 68 44 75 42zM75 42C92 14 122 22 108 40 100 48 82 44 75 42z" fill="#ffd166" stroke="#d9941a" stroke-width="2"/></g></svg>';
    const prize = h("div", { class: "prize" }, h("b", {}, "+" + r.reward), h("span", {}, `${daysWord(r.reward)} Premium`), h("small", {}, `Подарок за ${r.today} декабря`));
    const close = () => { box.classList.add("out"); setTimeout(() => box.remove(), 300); };
    const go = h("button", { class: "cta go", type: "button", onclick: close }, "Забрать");
    box.append(h("div", { class: "rays" }), h("div", { class: "flash" }), gift, prize, go);
    if (!reduceMotion.matches) for (let i = 0; i < 14; i++) {
      const s = h("i", { class: "spark" }), a = (i / 14) * Math.PI * 2, d = 110 + Math.random() * 90;
      s.style.cssText = `--dx:${Math.cos(a) * d}px;--dy:${Math.sin(a) * d}px;animation-delay:${1.05 + Math.random() * .1}s`;
      box.append(s);
    }
    $("#app").append(box);
    setTimeout(() => { buzz("heavy"); notify("success"); if (!reduceMotion.matches) confetti(box); }, reduceMotion.matches ? 0 : 1050);
    go.focus();
    return close;
  }
  async function openToday() {
    if (advent.busy) return;
    advent.busy = true;
    try {
      const r = await post("/api/advent/open");
      advent.data = r;
      advent.premiumChanged = true;
      renderAdvent(r.today);
      showReveal(r);
      paintAdventFab();
      try { state.me = await api("/api/me"); } catch (e) {}
    } catch (e) {
      const code = e.data && e.data.error;
      toast(code === "already" ? "Сегодня уже открыто" : code === "unavailable" ? "Сначала запустите бота" : "Не получилось открыть, попробуйте позже");
      loadAdvent().then(() => { if ($("#advent").classList.contains("on")) renderAdvent(); });
    } finally { advent.busy = false; }
  }
  $("#advent-fab").addEventListener("click", openAdvent);
  $("#advent-bg").addEventListener("click", closeAdvent);
  let adventDay = 0;
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && advent.data && advent.data.today && new Date().getDate() !== adventDay) { adventDay = new Date().getDate(); loadAdvent(); }
  });

  (async function init() {
    try {
      state.me = await api("/api/me");
      state.bot = state.me.bot || state.bot;
      $("#connection").textContent = state.me.connected ? "Подключён" : "Не подключён";
      $("#connection").classList.toggle("ok", state.me.connected);
      setTab("chats", true);
      adventDay = new Date().getDate(); loadAdvent();
      state.timer = setInterval(tick, 8000);
    } catch (e) {
      $("#tabbar").style.display = "none";
      $("#connection").textContent = "Нет подключения";
      $("#list").replaceChildren(emptyBox(e.data && e.data.error === "banned" ? "Доступ ограничен" : "Не удалось открыть архив",
        e.status === 401 ? "Откройте мини-приложение из бота в Telegram." : "Проверьте подключение или откройте приложение из бота ещё раз."),
        h("button", { class: "cta retry", onclick: () => location.reload() }, "Попробовать снова"));
    }
  })();
})();
