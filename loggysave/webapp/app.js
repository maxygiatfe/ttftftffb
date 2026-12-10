(() => {
  const tg = window.Telegram && window.Telegram.WebApp;
  if (tg) {
    tg.ready();
    tg.expand();
    try { tg.setHeaderColor("#160e2a"); tg.setBackgroundColor("#120c20"); } catch (e) {}
    try { tg.disableVerticalSwipes(); } catch (e) {}  // чтобы скролл чата не сворачивал мини-апп
  }
  const buzz = () => { try { tg && tg.HapticFeedback.impactOccurred("light"); } catch (e) {} };
  const AUTH = (tg && tg.initData) || "";
  const $ = (s) => document.querySelector(s);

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

  async function api(path, params) {
    const url = new URL(path, location.origin);
    for (const [k, v] of Object.entries(params || {})) if (v != null) url.searchParams.set(k, v);
    const r = await fetch(url, { headers: { "X-Init-Data": AUTH } });
    if (r.status === 403) throw { premium: true };
    if (!r.ok) throw new Error("http " + r.status);
    return r.json();
  }

  // ───── утилиты оформления ─────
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
  const TYPE = { photo: "Фото", video: "Видео", voice: "Голосовое", video_note: "Видеосообщение", audio: "Аудио",
    document: "Файл", animation: "GIF", sticker: "Стикер", other: "Сообщение" };
  function preview(last) {
    if (!last) return "";
    if (last.type === "text") return last.text;
    const base = TYPE[last.type] || "Сообщение";
    return last.text ? `${base}: ${last.text}` : base;
  }

  // ───── экраны ─────
  const views = { list: $("#v-list"), chat: $("#v-chat"), lock: $("#v-lock") };
  function show(name) {
    views.list.classList.toggle("off-right", false);
    views.chat.classList.toggle("off-right", name !== "chat");
    views.lock.classList.toggle("off-fade", name !== "lock");
    $("#app").classList.toggle("in-chat", name === "chat");
    $("#app").classList.toggle("locked", name === "lock");
    if (tg) {
      if (name === "chat") tg.BackButton.show(); else tg.BackButton.hide();
    }
  }

  function lockScreen(premium, connected) {
    if (premium) {
      $("#lock-title").textContent = "Пока нет переписок";
      $("#lock-text").textContent = connected
        ? "Бот подключён. Переписки появятся здесь, как только придёт первое сообщение."
        : "Подключите бота через «Автоматизация чатов» в настройках Telegram, и переписки появятся здесь.";
      $("#lock-btn").style.display = "none";
    } else {
      $("#lock-title").textContent = "Пока нет переписок";
      $("#lock-text").textContent = (connected ? "Бот подключён. Переписки появятся здесь, как только придёт первое сообщение. " : "")
        + "Просмотр переписок доступен только при активном LoggySave PREMIUM.";
      $("#lock-btn").style.display = "";
    }
    show("lock");
  }
  $("#lock-btn").addEventListener("click", () => {
    const link = `https://t.me/${state.bot}?start=premium`;
    if (tg) { tg.openTelegramLink(link); setTimeout(() => tg.close(), 250); } else location.href = link;
  });

  // ───── список чатов ─────
  const state = { bot: "LoggySavebot", chats: [], cur: null, msgs: [], more: false, timer: null, stamp: null, chatsStamp: null };

  function renderList(animate) {
    const q = $("#q").value.trim().toLowerCase();
    const box = $("#list");
    box.replaceChildren();
    const items = state.chats.filter((c) => !q || (c.name || "").toLowerCase().includes(q) || (c.username || "").toLowerCase().includes(q));
    if (!items.length) {
      box.append(h("div", { class: "empty" },
        h("img", { src: "/static/img/grinch.webp", alt: "" }), q ? "Ничего не найдено" : "Пока нет переписок"));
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
          h("div", { class: "row" }, h("span", { class: "name" }, c.name || (c.username ? "@" + c.username : "Без имени")),
            h("span", { class: "time" }, last ? timeLabel(last.date) : "")),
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
    if (!state.chats.length) return lockScreen(true, true);
    show("list");
    renderList(animate);
  }

  // ───── переписка ─────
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
      el = h("button", { class: "file", onclick: () => (tg ? tg.openLink(location.origin + src) : window.open(src)) }, "📎 Открыть файл");
      return el;
    }
    el.addEventListener("error", () => fail(el));
    return el;
  }

  function bubble(m) {
    const isSticker = m.type === "sticker";
    const kids = [];
    if (m.media && !isSticker) kids.push(mediaNode(m));
    if (m.text) kids.push(h("div", { class: "txt" + (isSticker ? " big" : "") }, m.text));
    if (!kids.length) kids.push(h("div", { class: "txt" }, "Сообщение без текста"));
    const meta = h("div", { class: "meta" },
      m.deleted ? h("span", { class: "tag del" }, "удалено") : null,
      m.edited ? h("button", { class: "tag edit", onclick: () => openHistory(m) }, "изменено") : null,
      h("span", {}, hhmm(m.date)));
    return h("div", { class: "msg" + (m.out ? " out" : "") + (m.deleted ? " deleted" : "") }, kids, meta);
  }

  function renderThread(keep) {
    const box = $("#thread");
    const prevH = box.scrollHeight, prevTop = box.scrollTop;
    const nearBottom = prevH - prevTop - box.clientHeight < 140;
    box.replaceChildren();
    if (state.more) box.append(h("button", { class: "more", onclick: loadOlder }, "Показать ранние"));
    let day = null;
    for (const m of state.msgs) {
      const d = new Date(m.date);
      if (!day || !sameDay(day, d)) { day = d; box.append(h("div", { class: "day" }, dayLabel(d))); }
      box.append(bubble(m));
    }
    if (keep === "top") box.scrollTop = box.scrollHeight - prevH + prevTop;
    else if (keep === "bottom" || nearBottom) box.scrollTop = box.scrollHeight;
    else box.scrollTop = prevTop;
  }

  function merge(list) {
    const map = new Map(state.msgs.map((m) => [m.id, m]));
    for (const m of list) map.set(m.id, m);
    state.msgs = [...map.values()].sort((a, b) => a.id - b.id);
  }

  async function openChat(c) {
    buzz();
    state.cur = c;
    state.msgs = [];
    state.stamp = null;
    paint($("#c-av"), c.name || c.username);
    $("#c-name").textContent = c.name || (c.username ? "@" + c.username : "Без имени");
    $("#c-sub").textContent = c.username ? "@" + c.username : "";
    $("#thread").replaceChildren();
    show("chat");
    try {
      const data = await api("/api/messages", { chat_id: c.id, limit: 50 });
      state.msgs = data.messages;
      state.more = data.more;
      state.stamp = data.stamp;
      renderThread("bottom");
    } catch (e) { if (e.premium) return lockScreen(false, true); }
  }

  async function loadOlder() {
    if (!state.msgs.length) return;
    const data = await api("/api/messages", { chat_id: state.cur.id, limit: 50, before: state.msgs[0].id });
    state.more = data.more;
    merge(data.messages);
    renderThread("top");
  }

  function closeChat() { state.cur = null; show("list"); }
  $("#back").addEventListener("click", closeChat);
  if (tg) tg.BackButton.onClick(() => { closeSheet(); if (state.cur) closeChat(); });

  // ───── история правок и просмотр фото ─────
  function closeSheet() { $("#sheet").classList.remove("on"); $("#sheet-bg").classList.remove("on"); $("#lightbox").classList.remove("on"); }
  $("#sheet-bg").addEventListener("click", closeSheet);
  $("#lightbox").addEventListener("click", closeSheet);

  async function openHistory(m) {
    try {
      const data = await api("/api/history", { id: m.id });
      const items = data.items, total = items.length;
      const sheet = $("#sheet");
      sheet.replaceChildren(h("h3", {}, "История правок"),
        ...items.map((t, i) => h("div", { class: "ver" },
          h("small", {}, i === 0 ? "Оригинал" : i === total - 1 ? "Сейчас" : `Правка ${i}`),
          h("div", {}, t || "—"))));
      sheet.classList.add("on");
      $("#sheet-bg").classList.add("on");
    } catch (e) {}
  }
  function openLightbox(src) {
    $("#lightbox").replaceChildren(h("img", { src }));
    $("#lightbox").classList.add("on");
  }

  // ───── автообновление ─────
  async function tick() {
    if (document.hidden) return;
    try {
      if (state.cur) {
        const cur = state.cur;
        const data = await api("/api/messages", { chat_id: cur.id, limit: 50, stamp: state.stamp });
        if (data.same || state.cur !== cur) return;  // ничего не менялось: не качаем и не перерисовываем
        state.stamp = data.stamp;
        merge(data.messages);
        renderThread();
      } else if (!views.list.classList.contains("off-right") && views.lock.classList.contains("off-fade")) {
        const data = await api("/api/chats", { stamp: state.chatsStamp });
        if (data.same) return;
        state.chatsStamp = data.stamp;
        state.chats = data.chats;
        renderList(false);
      }
    } catch (e) {}
  }

  // ───── старт ─────
  (async function init() {
    try {
      const me = await api("/api/me");
      state.bot = me.bot || state.bot;
      if (!me.premium) return lockScreen(false, me.connected);
      await loadChats(true);
      state.timer = setInterval(tick, 8000);
    } catch (e) {
      $("#lock-title").textContent = "Не удалось открыть";
      $("#lock-text").textContent = "Откройте мини-апп из бота ещё раз.";
      $("#lock-btn").style.display = "none";
      show("lock");
    }
  })();
})();
