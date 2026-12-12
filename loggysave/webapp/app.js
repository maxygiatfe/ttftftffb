(() => {
  const tg = window.Telegram && window.Telegram.WebApp;
  if (tg) {
    tg.ready();
    tg.expand();
    try { tg.setHeaderColor("#160e2a"); tg.setBackgroundColor("#120c20"); } catch (e) {}
    try { tg.disableVerticalSwipes(); } catch (e) {}  // чтобы скролл чата не сворачивал мини-апп
  }
  const buzz = (k) => { try { tg && tg.HapticFeedback.impactOccurred(k || "light"); } catch (e) {} };
  const notify = (k) => { try { tg && tg.HapticFeedback.notificationOccurred(k); } catch (e) {} };
  const AUTH = (tg && tg.initData) || "";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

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
    const r = await fetch(url, { method: body ? "POST" : "GET", headers, body: body ? JSON.stringify(body) : undefined });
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
  function paint(el, name) {
    let x = 0;
    for (const c of name || "?") x = (x * 31 + c.charCodeAt(0)) % 360;
    el.style.background = `linear-gradient(135deg,hsl(${x} 65% 55%),hsl(${(x + 40) % 360} 65% 42%))`;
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

  function skeleton(box, n) {
    box.replaceChildren(...Array.from({ length: n || 6 }, () => h("div", { class: "item sk" },
      h("div", { class: "avatar" }),
      h("div", { class: "mid" }, h("div", { class: "l", style: "width:55%" }), h("div", { class: "l", style: "width:85%" })))));
  }
  function emptyBox(title, text, img) {
    return h("div", { class: "empty" },
      h("img", { src: "/static/img/" + (img || "grinch.webp"), alt: "" }), h("b", {}, title), text ? h("p", {}, text) : null);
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
    gToken: 0, cToken: 0,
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
    const items = state.chats.filter((c) => !q || (c.name || "").toLowerCase().includes(q) || (c.username || "").toLowerCase().includes(q));
    if (!items.length) {
      box.append(q ? emptyBox("Ничего не найдено", "Попробуйте другое имя.")
        : emptyBox("Пока нет переписок",
          state.me.connected ? "Бот подключён. Переписки появятся здесь, как только придёт первое сообщение."
            : "Подключите бота через «Автоматизация чатов» в настройках Telegram, и переписки появятся здесь."));
      return;
    }
    items.forEach((c, i) => {
      const av = h("div", { class: "avatar" });
      paint(av, c.name || c.username);
      const last = c.last;
      const prev = h("div", { class: "prev" + (last && last.deleted ? " del" : "") },
        last && last.out ? h("span", { class: "you" }, "Вы: ") : null,
        last && last.deleted ? "Удалено · " : null, preview(last));
      const item = h("button", { class: "item", onclick: () => openChat(c) },
        av,
        h("div", { class: "mid" },
          h("div", { class: "row" }, h("span", { class: "name" }, chatTitle(c)), h("span", { class: "time" }, last ? timeLabel(last.date) : "")),
          h("div", { class: "row" }, prev, c.deleted ? h("span", { class: "badge", title: "Удалённых сообщений" }, String(c.deleted)) : null)));
      item.style.animationDelay = animate ? Math.min(i, 12) * 35 + "ms" : "0ms";
      if (!animate) { item.style.animation = "none"; item.style.opacity = 1; item.style.transform = "none"; }
      box.append(item);
    });
  }
  $("#q").addEventListener("input", () => renderList(false));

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
      field.style.display = "none";
      return lockCard(box, "Переписки, удалённые и изменённые сообщения доступны с Premium.");
    }
    field.style.display = "";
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
    get() { try { return JSON.parse(localStorage.getItem("rq") || "[]"); } catch (e) { return []; } },
    add(q) { try { localStorage.setItem("rq", JSON.stringify([q, ...this.get().filter((x) => x !== q)].slice(0, 8))); } catch (e) {} },
    clear() { try { localStorage.removeItem("rq"); } catch (e) {} },
  };

  function snipNode(r) {
    const t = r.snippet || "", a = Math.max(0, r.hl), b = Math.min(t.length, a + r.hl_len);
    return h("div", { class: "snip" }, t.slice(0, a), h("mark", {}, t.slice(a, b)), t.slice(b));
  }

  function renderResults(box, data, withChat, onPick) {
    box.replaceChildren();
    if (!data.results.length) {
      box.append(emptyBox("Ничего не найдено", data.partial ? "Искали по последним сообщениям. Уточните запрос." : "Попробуйте другое слово."));
      return;
    }
    data.results.forEach((r, i) => {
      const kids = [];
      if (withChat) { const av = h("div", { class: "avatar" }); paint(av, r.chat_name); kids.push(av); }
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
    if (data.partial) box.append(h("div", { class: "hint-line" }, "Просмотрены последние сообщения. Уточните запрос, чтобы найти более старые."));
  }

  function renderRecent() {
    const box = $("#gres"), list = recent.get();
    box.replaceChildren();
    if (!list.length) {
      box.append(emptyBox("Поиск по сообщениям", "Найдёт текст в любом чате, в том числе в удалённых и изменённых сообщениях. От двух букв.", "peppermint.webp"));
      return;
    }
    box.append(h("div", { class: "chips-title" }, h("span", {}, "Недавние запросы"),
      h("button", { class: "link-btn", onclick: () => { recent.clear(); renderRecent(); } }, "Очистить")));
    box.append(h("div", { class: "chips" }, list.map((q) => h("button", { class: "chip", onclick: () => { $("#gq").value = q; runGlobalSearch(); } }, q))));
  }

  async function runGlobalSearch() {
    const q = $("#gq").value.trim(), box = $("#gres");
    if (q.length < 2) return renderRecent();
    const token = ++state.gToken;
    box.replaceChildren(h("div", { class: "hint-line" }, "Ищу…"));
    try {
      const data = await api("/api/search", { q });
      if (token !== state.gToken) return;
      if (data.results.length) recent.add(q);
      renderResults(box, data, true, (r) => openChatById(r.chat_id, r.chat_name, r.id));
    } catch (e) {
      if (token === state.gToken) failBox(box, runGlobalSearch);
    }
  }
  $("#gq").addEventListener("input", debounce(runGlobalSearch, 350));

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
      const next = !sw.classList.contains("on");
      sw.classList.toggle("on", next);
      buzz();
      try { await onChange(next); } catch (e) { sw.classList.toggle("on", !next); }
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
    cards.push(h("div", { class: "card" }, head));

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
        switchRow("Об изменённых сообщениях", null, s.notify_edited, (v) => saveSetting({ notify_edited: v })),
        switchRow("Автоответчик", s.autoreply_text ? null : "Текст задаётся в боте: кнопка «Автоответчик»",
          s.autoreply_on, (v) => saveSetting({ autoreply_on: v }), !s.autoreply_text),
        me.ai_enabled ? switchRow("ИИ-ответы", "Инструкция для ИИ задаётся в боте: «Автоответчик». ИИ отвечает с пометкой",
          s.ai_on, (v) => saveSetting({ ai_on: v })) : null));
    }

    const ref = me.referral;
    const shareText = "Бот, который сохраняет удалённые и изменённые сообщения";
    cards.push(h("div", { class: "card" }, h("h3", {}, "Пригласить друзей"),
      h("div", {}, ref.bonus_per_invite > 0
        ? `Когда приглашённый впервые оплатит Premium, вы получите +${ref.bonus_per_invite} дн.`
        : "Поделитесь ботом с друзьями."),
      h("div", { class: "reflink" }, h("code", {}, ref.link),
        h("button", { class: "mini-btn", onclick: async () => { toast((await copyText(ref.link)) ? "Ссылка скопирована" : "Не удалось скопировать"); buzz(); } }, "Копировать")),
      h("button", { class: "cta green", onclick: () => {
        buzz();
        openLink("https://t.me/share/url?url=" + encodeURIComponent(ref.link) + "&text=" + encodeURIComponent(shareText));
      } }, "Поделиться"),
      h("div", { class: "hint-line" }, `Перешли: ${ref.invited} · Оплатили: ${ref.paid}` + (ref.bonus_per_invite > 0 ? ` · Начислено: ${ref.bonus_days} дн.` : ""))));

    const snow = window.Snow;
    const info = [];
    if (snow) info.push(switchRow("Снег", null, snow.isOn(), (v) => snow.set(v)));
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
      return h("button", { class: "file", onclick: () => openLink(location.origin + src) }, "📎 Открыть файл");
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
    for (const m of state.msgs) {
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
    state.msgs = [];
    state.stamp = null;
    state.detached = !!jumpId;
    paint($("#c-av"), c.name || c.username);
    $("#c-name").textContent = chatTitle(c);
    $("#c-sub").textContent = c.username ? "@" + c.username : "";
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
    if (!state.msgs.length) return;
    try {
      const data = await api("/api/messages", { chat_id: state.cur.id, limit: 50, before: state.msgs[0].id });
      state.more = data.more;
      merge(data.messages);
      renderThread({ keep: "top" });
    } catch (e) { toast("Не удалось загрузить"); }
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

  async function runChatSearch() {
    const q = $("#cq").value.trim(), pane = $("#c-results");
    if (q.length < 2) { pane.classList.remove("on"); return; }
    const token = ++state.cToken;
    pane.classList.add("on");
    pane.replaceChildren(h("div", { class: "hint-line" }, "Ищу…"));
    try {
      const data = await api("/api/search", { q, chat_id: state.cur.id });
      if (token !== state.cToken) return;
      renderResults(pane, data, false, (r) => { closeChatSearch(); jumpTo(r.id); });
    } catch (e) {
      if (token === state.cToken) failBox(pane, runChatSearch);
    }
  }
  $("#cq").addEventListener("input", debounce(runChatSearch, 350));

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
  function closeSheet() { $("#sheet").classList.remove("on"); $("#sheet-bg").classList.remove("on"); $("#lightbox").classList.remove("on"); }
  $("#sheet-bg").addEventListener("click", closeSheet);
  $("#lightbox").addEventListener("click", closeSheet);

  function openSheet(...kids) {
    $("#sheet").replaceChildren(...kids);
    $("#sheet").classList.add("on");
    $("#sheet-bg").classList.add("on");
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
    $("#lightbox").replaceChildren(h("img", { src }));
    $("#lightbox").classList.add("on");
  }

  // ───── автообновление ─────
  async function tick() {
    if (document.hidden || !state.me || !state.me.premium) return;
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
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });

  // ───── старт ─────
  (async function init() {
    try {
      state.me = await api("/api/me");
      state.bot = state.me.bot || state.bot;
      setTab("chats", true);
      state.timer = setInterval(tick, 8000);
    } catch (e) {
      $("#tabbar").style.display = "none";
      $("#list").replaceChildren(h("div", { class: "empty" }, h("b", {}, "Не удалось открыть"),
        h("p", {}, "Откройте мини-апп из бота ещё раз.")));
    }
  })();
})();
