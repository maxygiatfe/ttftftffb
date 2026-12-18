(() => {
  const tg = window.Telegram && window.Telegram.WebApp;
  if (tg) {
    tg.ready();
    tg.expand();
    try { tg.setHeaderColor("#1c2444"); tg.setBackgroundColor("#1c2444"); } catch (e) {}
    try { tg.disableVerticalSwipes(); } catch (e) {}  // чтобы скролл чата не сворачивал мини-апп
  }
  const buzz = (k) => { try { !looks.quiet && tg && tg.HapticFeedback.impactOccurred(k || "light"); } catch (e) {} };
  const notify = (k) => { try { !looks.quiet && tg && tg.HapticFeedback.notificationOccurred(k); } catch (e) {} };
  const AUTH = (tg && tg.initData) || "";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  function icon(name) {
    const paths = {
      history: "M3 5v5h5 M3 10a9 9 0 1 1 2 8 M12 7v5l3 2",
      copy: "M9 8h11v13H9z M5 16H3V3h11v2",
      star: "M12 3l3 6 6.5 1-4.7 4.5 1.1 6.4-5.9-3-5.9 3 1.1-6.4L2.5 10 9 9Z",
      file: "M5 3h9l5 5v13H5Z M14 3v6h5 M9 13h6 M9 17h4",
      photo: "M3 4h18v16H3Z M3 17l6-6 4 4 3-3 5 5 M15 8h1",
      trash: "M3 6h18 M9 6V3h6v3 M5 6l1 15h12l1-15 M10 10v7 M14 10v7",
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
  const AVATAR_PALETTE = [[152, 40], [350, 44], [40, 60], [205, 42], [268, 36], [172, 38]];
  function paint(el, name) {
    let x = 0;
    for (const c of name || "?") x = (x * 31 + c.charCodeAt(0)) % 360;
    const [hue, sat] = AVATAR_PALETTE[x % AVATAR_PALETTE.length];
    el.classList.remove("has-photo");
    el.style.setProperty("--glow", `hsl(${hue} 90% 68% / .28)`);
    el.style.background = `hsl(${hue} ${sat}% 21%)`;
    el.style.color = `hsl(${hue} 72% 82%)`;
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
  function skeleton(box, n) {
    box.replaceChildren(...Array.from({ length: n || 6 }, () => h("div", { class: "item sk" },
      h("div", { class: "avatar" }),
      h("div", { class: "mid" }, h("div", { class: "l", style: "width:55%" }), h("div", { class: "l", style: "width:85%" })))));
  }
  function emptyBox(title, text, symbol = "archive") {
    return h("div", { class: "empty" },
      h("div", { class: "symbol" }, icon(symbol)),
      h("b", {}, title), text ? h("p", {}, text) : null);
  }
  function failBox(box, retry) {
    box.replaceChildren(h("div", { class: "empty" }, h("b", {}, "Не удалось загрузить"),
      h("p", {}, "Проверьте интернет и повторите."), h("button", { class: "cta ghost", onclick: retry }, "Повторить")));
  }

  // ───── состояние и вкладки ─────
  const state = {
    bot: "foxysaveapp", me: null, tab: "chats",
    chats: [], chatsLoaded: false, chatsStamp: null,
    cur: null, msgs: [], more: false, stamp: null, detached: false, timer: null,
    gToken: 0, cToken: 0, chatFilter: "all", messageFilter: "all", olderLoading: false, polling: false,
  };

  const premiumScreen = $("#premium");
  // Eyelids use the coordinates of the archive illustration at 800 × 400.
  const foxTap = document.createElement("button");
  foxTap.type = "button";
  foxTap.className = "fox-tap";
  foxTap.setAttribute("aria-label", "Поздороваться с Фокси");
  foxTap.innerHTML = `<svg viewBox="400 0 400 400" aria-hidden="true">
    <defs>
      <linearGradient id="lid" x2="0.22" y2="1"><stop stop-color="#ff780f"/><stop offset=".68" stop-color="#ffac46"/><stop offset="1" stop-color="#ffe2a0"/></linearGradient>
    </defs>
    <g class="lids">
      <path fill="url(#lid)" d="M507 148Q513 126 538 126Q565 126 562 169Q535 176 510 173Z M599 156Q595 90 648 107L662 142Q625 149 602 161Z"/>
      <path fill="#381526" d="M511 151Q533 172 560 151Q539 181 511 151M601 140Q623 151 655 123Q635 159 601 140"/>
    </g>
    <g class="woven">
      <path fill="#343ca2" stroke="#151b66" stroke-width="3" d="M532 229Q579 216 610 230Q642 211 667 228L674 247Q646 240 616 253L575 253L565 243L535 245Z"/>
      <path d="M541 231L553 238L562 229L573 237L581 229L592 236L600 232M635 229L644 235L653 226L665 233" stroke="#ffc777" stroke-width="4" fill="none"/>
      <path d="M549 242Q581 237 600 245M630 241Q651 232 669 238" fill="none" stroke="#969fff" stroke-width="3"/>
      <circle cx="622" cy="254" r="18" fill="#ffb535" stroke="#853a0d" stroke-width="3"/>
      <path fill="#fff3ac" d="M622 238L626 250L637 254L626 258L622 270L618 258L607 254L618 250Z"/>
    </g>
    <g class="nap" fill="none" stroke="#d7faff" stroke-width="5" stroke-linejoin="round">
      <path d="M710 119h16l-16 17h17M728 82h24l-24 25h25"/>
    </g>
    <g class="wake" fill="none" stroke="#ffe697" stroke-width="6">
      <path d="M434 110l-20-10M443 94l-13-19M425 125h-18"/>
    </g>
    <g class="play" stroke="#f4ffff" fill="none" stroke-width="3.5">
      <path d="M439 132v42m-18-32 36 22m-36 0 36-22M431 137l8 7 8-7M431 169l8-7 8 7"/>
    </g>
    <g transform="translate(390 0)"><g class="fox-love" fill="#ff5574" stroke="#fff1d5" stroke-width="4"><path d="M352 175C309 152 338 127 352 145C370 121 397 150 352 175Z"/></g></g>
  </svg>`;
  $("#cover").append(foxTap);
  for(let i=0;i<14;i++){
    const u=((i%7)+.5)/7;
    const drop=Math.round(1+47*u*(1-u));
    $(".garland").append(h("i",{style:`left:${(i+.5)*100/14}%;top:${drop}px;--delay:-${(i*1.73)%4}s`}));
  }
  function sparks(host,count){
    if(looks.still || reduceMotion.matches)return;
    const burst=h("div",{class:"sparks","aria-hidden":"true"});
    for(let i=0;i<count;i++){
      const a=i*2*Math.PI/count, dist=42+(i%4)*13;
      burst.append(h("i",{style:`--dx:${Math.cos(a)*dist}px;--dy:${Math.sin(a)*dist-22}px;--lag:${i%5*29}ms`}));
    }
    host.append(burst);
    setTimeout(()=>burst.remove(),1400);
  }
  foxTap.onclick = () => {
    if (foxTap.classList.contains("happy")) return;
    buzz("light");
    foxTap.classList.add("happy");
    sparks(foxTap,10);
    setTimeout(() => foxTap.classList.remove("happy"), 1000);
  };

  function foxReward(gift) {
    const node = document.createElement("div");
    node.className = "fox-reward " + (gift ? "fox-gift" : "fox-royal");
    node.setAttribute("aria-hidden", "true");
    const id = gift ? "giftFox" : "royalFox";
    node.innerHTML = `<svg viewBox="0 0 240 240">
      <defs>
        <linearGradient id="${id}fur" x2="0.25" y2="1"><stop stop-color="#ffdd70"/><stop offset=".38" stop-color="#ff9526"/><stop offset="1" stop-color="#dc3a07"/></linearGradient>
        <linearGradient id="${id}gold" x2=".28" y2="1"><stop stop-color="#ffffce"/><stop offset=".42" stop-color="#ffcd3c"/><stop offset="1" stop-color="#fa8216"/></linearGradient>
        <linearGradient id="${id}box" x2=".25" y2="1"><stop stop-color="#ff6979"/><stop offset="1" stop-color="#ae134c"/></linearGradient>
        <path id="${id}star" d="M0 -12Q2 -2 10 0Q2 2 0 12Q-2 2 -10 0Q-2 -2 0 -12Z"/>
        <g id="${id}ear"><path d="M62 112Q35 73 47 27Q52 17 102 63" fill="url(#${id}fur)" stroke="#6b2823" stroke-width="4"/>
        <path d="M65 93Q48 62 54 39Q76 51 84 68" fill="#882838"/><path d="M71 88L58 65L68 70L64 57L87 77" fill="#ffb38b"/></g>
      </defs>
      <ellipse cx="120" cy="219" rx="85" ry="11" fill="#0c083b" opacity=".36"/>
      <g class="fox-burst" fill="#ffe478">
        <use href="#${id}star" x="21" y="106"/><use href="#${id}star" x="212" y="46"/>
        <use href="#${id}star" x="26" y="39"/><use href="#${id}star" x="222" y="146"/>
        <circle cx="19" cy="70" r="3" fill="#81fff8"/><circle cx="213" cy="84" r="4" fill="#ff9297"/>
      </g>
      <g class="fox-pop">
        <path d="M67 198Q66 130 120 135Q174 130 173 198Z" fill="url(#${id}fur)"/>
        <path d="M72 142Q120 162 168 142L161 172Q121 193 79 172Z" fill="#2258ca" stroke="#142d7e" stroke-width="4"/>
        <g class="fox-head">
          <use href="#${id}ear"/><use href="#${id}ear" transform="translate(240 0) scale(-1 1)"/>
          <path d="M120 159Q71 158 34 121L46 120L31 109Q50 108 59 87Q72 55 107 52L97 42L119 46L115 36Q135 40 142 54Q165 56 181 87Q190 108 209 109L194 120L206 121Q169 158 120 159Z" fill="url(#${id}fur)" stroke="#6b2823" stroke-width="4"/>
          <path d="M120 157Q75 155 43 123L56 121L45 114Q71 107 93 118Q120 99 147 118Q170 107 195 114L184 121L197 123Q166 154 120 157Z" fill="#fff3d4"/>
          <path d="M72 102Q85 81 99 99M141 99Q155 81 168 102" stroke="#391631" stroke-width="7"/>
          <path d="M74 81Q80 73 90 77M150 77Q160 73 166 81" stroke="#872a22" stroke-width="4"/>
          <ellipse cx="69" cy="111" rx="10" ry="5" fill="#ff8a75"/><ellipse cx="171" cy="111" rx="10" ry="5" fill="#ff8a75"/>
          <path d="M108 117Q106 109 120 109T132 117Q120 133 108 117" fill="#421a27"/>
          <path d="M104 127Q120 135 136 127Q120 159 104 127" fill="#56172a"/><path d="M112 137Q120 132 128 137Q120 146 112 137" fill="#ff777d"/>
          ${gift ? "" : `<path d="M94 51L85 17L107 30L120 6L133 30L155 17L146 51Q120 44 94 51Z" fill="url(#${id}gold)" stroke="#b6560a" stroke-width="3"/><path d="M120 23L127 33L120 42L113 33Z" fill="#ec305b"/>`}
        </g>
      </g>
      ${gift ? `<rect x="49" y="168" width="142" height="51" rx="10" fill="url(#${id}box)" stroke="#791444" stroke-width="3"/>
        <rect class="present-lid" x="42" y="156" width="156" height="21" rx="6" fill="#ff5268" stroke="#95143b" stroke-width="3"/>
        <path d="M109 168H131V219H109Z" fill="url(#${id}gold)"/>
        <path d="M120 185C78 145 77 203 120 185C163 145 163 203 120 185Z" fill="#de7614" stroke="#ffdb55" stroke-width="7"/>` :
        `<path d="M120 155L131 176L155 180L138 197L142 220L120 209L98 220L102 197L85 180L109 176Z" fill="url(#${id}gold)" stroke="#ffef97" stroke-width="4"/>`}
      <g class="fox-paws" fill="#74342b" stroke="#481c28" stroke-width="3">
        <rect x="58" y="144" rx="13" width="31" height="26"/><rect x="151" y="144" rx="13" width="31" height="26"/>
      </g>
    </svg>`;
    sparks(node,18);
    return node;
  }
  function celebratePremium(message) {
    if ((reduceMotion.matches || looks.still)) return toast(message);
    document.querySelector(".fox-notice")?.remove();
    const notice = h("div", {class:"fox-notice", role:"status"},
      foxReward(false), h("div", {}, h("b", {}, "Foxy Premium"), h("p", {}, message)));
    $("#app").append(notice);
    setTimeout(() => notice.remove(), 2700);
  }

  const checkout = {selected:"month", data:null, busy:false, invoice:null};
  const demoMode = false;
  function closePremium() {
    if (premiumScreen.hidden) return;
    premiumScreen.hidden = true;
    $("#v-" + state.tab).inert = false;
    $("#tabbar").inert = false;
    if (tg) tg.BackButton.hide();
    if (checkout.focus?.isConnected) checkout.focus.focus({preventScroll:true});
  }
  function showPurchaseState(note="") {
    const me = state.me, buy = $("#plus-buy"), trial = $("#plus-trial");
    $("#plus-status").textContent = note;
    $("#plus-until").textContent = me.forever ? "Доступ навсегда" :
      me.premium && me.until ? "Активен до " + fmtDate(me.until) : "Полный доступ к архиву";
    $("#plus-options").hidden = me.forever;
    trial.hidden = me.forever || !me.trial?.available || !!checkout.invoice;
    trial.disabled = checkout.busy;
    if (!trial.hidden) trial.textContent = "Попробовать бесплатно · " + me.trial.days + " дн.";
    const plan = checkout.data?.plans.find(p=>p.code===checkout.selected);
    const verb = me.premium ? "Продлить" : "Подключить";
    buy.disabled = checkout.busy;
    buy.textContent = checkout.busy ? "Подождите…" : me.forever ? "Готово" :
      checkout.invoice ? "Проверить оплату" : !plan ? "Повторить загрузку" :
      (demoMode ? "Демо" : plan.days ? verb : "Купить навсегда") + " · ★ " + num(plan.stars);
    $("#plan-note").textContent = plan ? (!plan.days ? "Бессрочный доступ. Разовая оплата." :
      me.premium ? "Срок добавится к текущему. Без автопродления." : "Разовая оплата без автопродления.") : "";
    $$("#plan-list button").forEach(button=>{
      button.setAttribute("aria-pressed",String(button.dataset.code===checkout.selected));
      button.disabled = checkout.busy || !!checkout.invoice;
    });
  }
  function renderPlans(data) {
    checkout.data = data;
    if (!data.plans.some(p=>p.code===checkout.selected)) checkout.selected = data.plans[0].code;
    $("#plus-discount").textContent = data.discount ? "Скидка " + data.discount + "%" : "Telegram Stars";
    const timed=data.plans.filter(p=>p.days>0);
    const best=timed.length>1 ? Math.min(...timed.map(p=>p.stars/p.days)) : null;
    $("#plan-list").replaceChildren(...data.plans.map(p=>h("button",{
      class:"plan-option","data-code":p.code,onclick:()=>{
        checkout.selected = p.code;
        showPurchaseState();
        buzz();
      }},
      h("span",{class:"radio-dot","aria-hidden":"true"}),
      h("b",{},p.title),
      h("span",{class:"rate"+(p.days&&p.stars/p.days===best?" best":"")},
        p.days ? (p.stars/p.days===best?"Лучшая цена · ":"")+"★ "+(p.stars/p.days).toLocaleString("ru-RU",{maximumFractionDigits:2})+" в день" : "Один платёж"),
      h("small",{},p.days ? p.days+" дн." : "Без срока"),
      h("span",{class:"plan-cost"},p.base>p.stars ? h("s",{},num(p.base)) : null,"★ "+num(p.stars)))));
  }
  async function openPremium() {
    if (premiumScreen.hidden) {
      checkout.focus = document.activeElement;
      premiumScreen.hidden = false;
      $("#plus-scroll").scrollTop = 0;
      $("#v-" + state.tab).inert = true;
      $("#tabbar").inert = true;
      if (tg) tg.BackButton.show();
      $("#plus-back").focus({preventScroll:true});
      buzz();
    }
    if (checkout.busy) return;
    const links = state.me.links || {};
    $("#plus-links").replaceChildren(...[
      ["Условия использования",links.terms],["Помощь",links.support]
    ].filter(x=>x[1]).map(([title,url])=>linkRow(title,url)));
    if (state.me.forever || checkout.invoice) return showPurchaseState();
    checkout.busy = true;
    checkout.data = null;
    $("#plan-list").replaceChildren();
    showPurchaseState();
    let note = "";
    try { renderPlans(await api("/api/plans")); }
    catch { note = "Не удалось загрузить тарифы."; }
    checkout.busy = false;
    showPurchaseState(note);
  }
  async function finishInvoice(status) {
    let note = "";
    try {
      if (status==="cancelled" || status==="failed") {
        checkout.invoice = null;
        note = status==="cancelled" ? "Оплата отменена." : "Оплата не прошла.";
        return;
      }
      showPurchaseState("Ждём подтверждения от бота…");
      for (const delay of [0,900,1700,3200]) {
        if (delay) await new Promise(resolve=>setTimeout(resolve,delay));
        const result = await api("/api/invoice/status",{id:checkout.invoice});
        if (result.status==="paid") {
          state.me = await api("/api/me");
          checkout.invoice = null;
          state.chatsLoaded = false;
          if (!state.cur) SHOW[state.tab]();
          if (!premiumScreen.hidden) closePremium();
          notify("success");
          if (state.me.premium) celebratePremium("Оплата подтверждена. Подписка активна");
          else toast("Платёж получен. Обновите профиль");
          return;
        }
        if (result.status!=="pending") {
          checkout.invoice = null;
          note = "Счёт больше не активен.";
          return;
        }
      }
      note = "Платёж обрабатывается. Проверьте статус чуть позже.";
    } catch { note = "Не удалось проверить платёж. Повторите проверку."; }
    finally { checkout.busy = false; showPurchaseState(note); }
  }
  async function buyPlan() {
    if (checkout.busy) return;
    if (state.me.forever) return closePremium();
    if (checkout.invoice) {
      checkout.busy = true;
      return finishInvoice("pending");
    }
    if (!checkout.data) return openPremium();
    const plan = checkout.data.plans.find(p=>p.code===checkout.selected);
    if (demoMode) celebratePremium("Демо · Подписка активна. Списаний нет");
    if (demoMode) return showPurchaseState("Демо · " + plan.title + " за " + plan.stars + " Stars. Списаний нет.");
    if (!tg?.openInvoice || !tg.isVersionAtLeast("6.1")) return showPurchaseState("Откройте Mini App в обновлённом Telegram.");
    checkout.busy = true;
    showPurchaseState("Готовим счёт…");
    try {
      const order = await post("/api/invoice",{plan:plan.code,stars:plan.stars});
      checkout.invoice = order.id;
      tg.openInvoice(order.url,finishInvoice);
    } catch (e) {
      checkout.invoice = null;
      checkout.busy = false;
      if (e.data?.error==="price_changed") {
        await openPremium();
        showPurchaseState("Цена изменилась. Проверьте сумму перед оплатой.");
      } else showPurchaseState(e.data?.error==="unavailable" ? "Покупка недоступна. Обновите профиль в боте." : "Не удалось открыть счёт. Попробуйте ещё раз.");
    }
  }
  $("#plus-back").addEventListener("click",closePremium);
  $("#plus-buy").addEventListener("click",buyPlan);
  $("#plus-trial").addEventListener("click",async()=>{
    if (checkout.busy) return;
    checkout.busy = true;
    showPurchaseState();
    await startTrial();
    checkout.busy = false;
    if (state.me.premium) closePremium();
    showPurchaseState();
  });

  function lockCard(box, what) {
    const me = state.me;
    const kids = [
      box.id === "list" ? null :
        h("div", { class: "symbol" }, icon("shield")),
      h("h2", {}, "Архив с Premium"),
      h("p", {}, what + (me.connected ? "" : " Сначала подключите бота: «Автоматизация чатов» в настройках Telegram.")),
    ];
    if (me.trial && me.trial.available) {
      kids.push(h("button", { class: "cta green", onclick: startTrial }, `Попробовать бесплатно: ${me.trial.days} дн.`));
    }
    kids.push(h("button", { class: "cta", onclick: () => openPremium() }, "Получить Premium"));
    box.replaceChildren(h("div", { class: "lockcard" }, kids));
  }

  async function startTrial() {
    try {
      state.me = await post("/api/trial");
      notify("success");
      if (state.me.premium) celebratePremium("Пробный период включён");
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
    const target=$$(".tabbtn").findIndex(button=>button.dataset.go===name);
    $("#tabbar").style.setProperty("--glide",Math.max(0,target)*100+"%");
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
      if (sc) sc.scrollTo({ top: 0, behavior: looks.still || reduceMotion.matches ? "auto" : "smooth" });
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
    const q = $("#q").value.trim().replace(/^@/, "").toLowerCase();
    const box = $("#list");
    box.replaceChildren();
    $("#chat-count").textContent = state.chats.length;
    $("#del-count").textContent = state.chats.filter(c => c.deleted > 0).length;
    const items = state.chats.filter((c) => (state.chatFilter !== "deleted" || c.deleted > 0)
      && (!q || (c.name || "").toLowerCase().includes(q) || (c.username || "").toLowerCase().includes(q)));
    if (!items.length) {
      box.append(state.chatFilter === "deleted" && !q ? emptyBox("Удалённых пока нет", "Здесь появятся чаты с сохранёнными удалёнными сообщениями.") : q ? emptyBox("Ничего не найдено", "Попробуйте другое имя.")
        : emptyBox("Пока нет переписок",
          state.me.connected ? "Бот подключён. Переписки появятся здесь, как только придёт первое сообщение."
            : "Подключите бота через «Автоматизация чатов» в настройках Telegram, и переписки появятся здесь."));
      return;
    }
    items.sort((a,b)=>Number(pinned(b))-Number(pinned(a)));
    const hidePreview = preference("hide");
    items.forEach((c, i) => {
      const av = h("div", { class: "avatar" });
      paint(av, c.name || c.username);
      avatarPhoto(av, c.id);
      const last = c.last;
      const prev = hidePreview ? h("div",{class:"prev"},"Текст скрыт") : h("div", { class: "prev" + (last && last.deleted ? " del" : "") },
        last && last.out ? h("span", { class: "you" }, "Вы: ") : null,
        last && last.deleted ? "Удалено · " : null, preview(last));
      const item = h("button", { class: "item", onclick: () => openChat(c,null,state.chatFilter==="deleted"?"deleted":"all") },
        av,
        h("div", { class: "mid" },
          h("div", { class: "row" }, h("span", { class: "name" }, chatTitle(c)), h("span", { class: "time" }, last ? timeLabel(last.date) : "")),
          h("div", { class: "row" }, prev,
        c.deleted ? h("span", { class: "badge", title: "Сохранённые удалённые сообщения", "aria-label": `Удалено сообщений: ${c.deleted}` }, icon("trash"), String(c.deleted)) : null)));

      if(pinned(c)){
        item.classList.add("pinned");
        const pin=$("#pin-chat svg").cloneNode(true);
        pin.setAttribute("aria-label","Закреплено");
        item.querySelector(".name").before(pin);
      }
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

  // Нативный скролл оставляет вертикальный жест списку переписок.
  const rail = $("#slide-track");
  const banners = Array.from(rail.children);
  const dots = Array.from($("#slide-dots").children);
  let currentBanner = banners[0];

  function setCurrent(slide) {
    currentBanner = slide;
    banners.forEach((card, i) => {
      const current = card === slide;
      card.classList.toggle("snow-visible",current);
      dots[i].setAttribute("aria-current", String(current));
      card.querySelectorAll("button").forEach(button => button.tabIndex = current ? 0 : -1);
    });
  }
  function moveTo(slide, smooth = true) {
    if (slide.hidden) return;
    rail.scrollTo({left: slide.offsetLeft, behavior: smooth && !(reduceMotion.matches || looks.still) ? "smooth" : "auto"});
    setCurrent(slide);
  }
  dots.forEach((dot, i) => dot.addEventListener("click", () => moveTo(banners[i])));
  rail.addEventListener("scroll", () => {
    const visible = banners.filter(card => !card.hidden);
    const distance = card => Math.abs(card.offsetLeft - rail.scrollLeft);
    const nearest = visible.reduce((a,b) => distance(a) <= distance(b) ? a : b);
    if (nearest !== currentBanner) setCurrent(nearest);
  }, {passive:true});
  $("#carousel").addEventListener("keydown", event => {
    if (!["ArrowLeft","ArrowRight"].includes(event.key)) return;
    const visible = banners.filter(card => !card.hidden);
    const next = visible[visible.indexOf(currentBanner) + (event.key === "ArrowRight" ? 1 : -1)];
    if (!next) return;
    event.preventDefault();
    moveTo(next);
    dots[banners.indexOf(next)].focus({preventScroll:true});
  });
  function seasonalSlide(active, ready) {
    const card = $("#gift-slide");
    $("#gift-copy").textContent = ready ? "Подарок ждёт" : "Уже получен";
    if (card.hidden === !active) return;
    card.hidden = dots[banners.indexOf(card)].hidden = !active;
    moveTo(currentBanner.hidden ? banners[0] : currentBanner, false);
  }
  function updateCarousel(me) {
    $("#carousel").hidden = false;
    $("#volume").textContent = !me.premium ? "Доступ с Premium" :
      me.stats ? savedLabel(me.stats.saved) : "Поиск по сообщениям";
    $("#archive-action").textContent = me.premium ? "Найти" : "Тарифы";
    $("#plan-copy").textContent = me.forever ? "Навсегда" : me.premium && me.until ?
      "До " + new Date(me.until).toLocaleDateString("ru-RU") : "Условия доступа";
    $("#invite-copy").textContent = me.referral.bonus_per_invite > 0 ?
      "+" + me.referral.bonus_per_invite + " дн. за оплату" : "Ссылка на бота";
    setCurrent(currentBanner);
  }
  $("#gift-action").addEventListener("click", openAdvent);
  const friendsView = $("#friends");
  const friendsState = {seq:0, offset:null, focus:null};
  function renderFriends(ref) {
    const n = ref.bonus_per_invite;
    $("#friends-reward").textContent = n > 0 ? "+" + n + " " + daysWord(n) : "FoxySave";
    $("#friends-caption").textContent = n > 0 ? "Premium за первую оплату друга" : "Пригласите друзей в архив";
    $("#friend-url").value = ref.link;
    $("#friends-totals").replaceChildren(...[
      [ref.invited,"Приглашено"],[ref.paid,"Бонусов"],[ref.bonus_days,"Дней Premium"]
    ].map(([v,label])=>h("div",{},h("b",{},num(v)),h("small",{},label))));
    const progress = $("#friend-progress");
    progress.hidden = n <= 0;
    const waiting = Math.max(0,ref.invited-ref.paid);
    const step = (done,index,title,caption) => h("div",{class:"milestone"+(done?" reached":"")},
      h("b",{},done?"✓":index),h("div",{},h("strong",{},title),h("p",{},caption)));
    progress.replaceChildren(h("h3",{},"До следующего бонуса"),
      step(waiting>0,1,waiting?"Ссылка сработала":"Пригласите нового пользователя",
        waiting ? "Приглашений в ожидании первой оплаты: " + num(waiting) + "." :
          "Друг должен впервые запустить бота по вашей ссылке."),
      step(false,2,"Первая оплата Premium","Вы получите ещё " + n + " " + daysWord(n) + ". Один бонус за каждого друга."));
    $("#friend-legacy").hidden = !ref.legacy;
    $("#friend-legacy").textContent = ref.legacy ?
      "Ранее начислено бонусов без записи даты и срока: " + num(ref.legacy) + ". В сумму дней они не входят." : "";
  }
  async function loadFriends(more=false) {
    const seq = ++friendsState.seq;
    const note = $("#friend-note"), next = $("#friend-more"), rows = $("#friend-rows");
    note.textContent = "Обновляем…";
    next.disabled = $("#friends-update").disabled = true;
    try {
      const data = await api("/api/referrals",{offset:more ? friendsState.offset : 0});
      if (seq!==friendsState.seq) return;
      if (more && data.paid!==state.me.referral.paid) return loadFriends();
      const {items,next:offset,...summary} = data;
      state.me.referral=summary;
      renderFriends(summary);
      if (!more) rows.replaceChildren();
      for (const r of items) {
        rows.append(h("div",{class:"bonus-row"},
          h("span",{class:"bonus-star","aria-hidden":"true"},"★"),
          h("div",{},h("b",{},"Первая оплата друга"),h("small",{},fmtDate(r.date)+" · "+hhmm(r.date))),
          h("strong",{},"+" + r.days + " дн.")));
      }
      friendsState.offset=offset;
      next.hidden=offset==null;
      note.textContent = !rows.childElementCount && !summary.legacy ? "Здесь появятся начисления за приглашения." : "";
      const summaryText = $("#invite-summary");
      if (summaryText) summaryText.textContent = inviteSummary(summary);
    } catch {
      if (seq===friendsState.seq) note.textContent = "Не удалось обновить историю. Нажмите ↻ вверху.";
    } finally {
      if (seq===friendsState.seq) next.disabled=$("#friends-update").disabled=false;
    }
  }
  function inviteSummary(ref) {
    return ref.bonus_per_invite>0 ? "+" + ref.bonus_per_invite + " дн. за первую оплату друга" : "Пригласить по ссылке";
  }
  function openFriends() {
    if (demoMode) $("#friends .friends-head h2").textContent="Друзья · Демо";
    friendsState.focus=document.activeElement;
    friendsView.hidden=false;
    $("#v-"+state.tab).inert=$("#tabbar").inert=true;
    $("#friend-rows").replaceChildren();
    $("#friend-more").hidden=true;
    $("#friends-body").scrollTop=0;
    renderFriends(state.me.referral);
    $("#friends-back").focus({preventScroll:true});
    if (tg) tg.BackButton.show();
    buzz();
    loadFriends();
  }
  function closeFriends() {
    ++friendsState.seq;
    friendsView.hidden=true;
    $("#v-"+state.tab).inert=$("#tabbar").inert=false;
    if (tg) tg.BackButton.hide();
    if (friendsState.focus?.isConnected) friendsState.focus.focus({preventScroll:true});
  }
  $("#friends-back").addEventListener("click",closeFriends);
  $("#friends-update").addEventListener("click",()=>loadFriends());
  $("#friend-more").addEventListener("click",()=>loadFriends(true));
  $("#friend-url").addEventListener("click",e=>e.target.select());
  $("#friend-copy").addEventListener("click",async()=>{
    if (await copyText(state.me.referral.link)) {
      buzz(); toast(demoMode?"Пример ссылки скопирован":"Ссылка скопирована");
    } else {
      $("#friend-url").focus(); $("#friend-url").select(); toast("Скопируйте выделенную ссылку");
    }
  });
  $("#friend-share").addEventListener("click",()=>{
    if (demoMode) return toast("Демо · Отправка приглашений отключена");
    const link = encodeURIComponent(state.me.referral.link);
    const text = encodeURIComponent("Попробуй FoxySave — личный архив переписок в Telegram.");
    openLink("https://t.me/share/url?url="+link+"&text="+text);
  });
  document.addEventListener("visibilitychange",()=>{
    if (!document.hidden && !friendsView.hidden) loadFriends();
  });
  $("#plan-action").addEventListener("click", openPremium);
  $("#invite-action").addEventListener("click", openFriends);

  function savedLabel(n) {
    const digit = n % 10, pair = n % 100;
    const word = pair >= 11 && pair <= 14 ? "сообщений" :
      digit === 1 ? "сообщение" : digit >= 2 && digit <= 4 ? "сообщения" : "сообщений";
    return num(n) + " " + word;
  }
  $("#find-text").addEventListener("click", () => {
    if (!state.me.premium) return openPremium();
    setTab("search");
    $("#gq").focus();
  });
  $("#find-name").addEventListener("click", () => {
    const field = $("#name-field");
    field.hidden = !field.hidden;
    $("#find-name").setAttribute("aria-expanded", String(!field.hidden));
    if (field.hidden) {
      $("#q").value = "";
      renderList(false);
    } else $("#q").focus();
    buzz();
  });

  SHOW.chats = async () => {
    const box = $("#list"), me = state.me;
    updateCarousel(me);
    $("#archive-tools").hidden = !me.premium;
    if (!me.premium) {
      return lockCard(box, "Переписки, удалённые и изменённые сообщения доступны с Premium.");
    }

    if (state.chatsLoaded) return renderList(false);
    skeleton(box);
    try { await loadChats(true); } catch (e) {
      if (e.premium) { state.me.premium = false; return SHOW.chats(); }
      failBox(box, SHOW.chats);
    }
  };
  attachPull($("#archive-scroll"), () => state.me?.premium && loadChats(false));

  // ───── вкладка «Поиск» ─────
  const recent = {
    get() { if (preference("forget")) return []; try { const value = JSON.parse(localStorage.getItem(prefKey("rq")) || "[]"); return Array.isArray(value) ? value.filter((q) => typeof q === "string").slice(0, 8) : []; } catch (e) { return []; } },
    add(q) { if (preference("forget")) return; try { localStorage.setItem(prefKey("rq"), JSON.stringify([q, ...this.get().filter((x) => x !== q)].slice(0, 8))); } catch (e) {} },
    clear() { try { localStorage.removeItem(prefKey("rq")); localStorage.removeItem("rq"); } catch (e) {} },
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
    const results = h("div"), footer = h("div", { class: "search-footer" });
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
      box.append(emptyBox("Поиск по архиву", "Введите хотя бы два символа. Поиск учитывает и удалённые сообщения.", "search"));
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

  // Открытая лента обновляется общим таймером приложения.
  const feed = { mode:"all", token:0, busy:false, stamp:null, next:null, items:[], pending:null };
  const eventBox = $("#event-list");
  function liveStatus(value, ok) {
    $("#live-status").textContent = value;
    $("#live-status").classList.toggle("ok", ok);
  }
  function eventCard(e, fresh) {
    const deleted = e.kind === "deleted";
    const av = h("div", {class:"avatar"});
    paint(av, e.chat_name);
    avatarPhoto(av, e.chat_id);
    const title = h("div",{class:"event-heading"},av,
      h("div",{class:"event-identity"},h("b",{class:"name"},e.chat_name),
        h("span",{class:"event-kind"},deleted ? "Сообщение удалено" : "Сообщение изменено")),
      h("time",{datetime:e.date},hhmm(e.date)),h("span",{class:"event-arrow","aria-hidden":"true"},"›"));
    const text = e.text || TYPE[e.type] || "Без текста";
    const body = deleted ? h("div",{class:"event-text"},text) :
      h("div",{class:"event-diff"},versionText(e.previous,text,"del"),versionText(text,e.previous,"ins"));
    return h("button",{class:"event-card " + e.kind + (fresh?" incoming":""),
      onclick:()=>openChatById(e.chat_id,e.chat_name,e.id)},title,body);
  }
  function drawEvents(fresh = new Set()) {
    const fragment = document.createDocumentFragment();
    let lastDay;
    for (const e of feed.items) {
      const day = dayLabel(new Date(e.date));
      if (day !== lastDay) fragment.append(h("h2",{class:"event-day"},day));
      lastDay = day;
      fragment.append(eventCard(e,fresh.has(e.key)));
    }
    if (!feed.items.length) fragment.append(emptyBox("Пока нет событий",
      "Здесь появятся правки и удаления из сохранённых переписок."));
    if (feed.next) fragment.append(h("button",{class:"more",onclick:()=>readEvents("older")},"Показать ещё"));
    eventBox.replaceChildren(fragment);
  }
  function acceptEvents(data, older=false) {
    const known = new Set(feed.items.map(e=>e.key));
    const fresh = new Set(!older && feed.stamp !== null ? data.items.filter(e=>!known.has(e.key)).map(e=>e.key) : []);
    if (older) feed.items.push(...data.items.filter(e=>!known.has(e.key)));
    else {
      feed.stamp = data.stamp;
      feed.items = data.items;
      eventBox.scrollTop = 0;
      feed.pending = null;
      $("#event-new").hidden = true;
    }
    feed.next = data.next;
    drawEvents(fresh);
  }
  $("#event-new").addEventListener("click", () => {
    if (feed.pending) acceptEvents(feed.pending);
  });
  async function readEvents(action) {
    if (feed.busy || state.tab !== "events" || !state.me.premium) return;
    const token = feed.token;
    feed.busy = true;
    const params = {mode:feed.mode};
    if (action === "older") params.before = feed.next;
    if (action === "poll") params.stamp = feed.stamp;
    try {
      const data = await api("/api/events",params);
      if (token !== feed.token || state.tab !== "events") return;
      liveStatus("LIVE",true);
      if (data.same) return;
      if (action === "poll" && (eventBox.scrollTop > 40 || state.cur || eventBox.contains(document.activeElement))) {
        feed.pending = data;
        $("#event-new").hidden = false;
      } else acceptEvents(data,action==="older");
    } catch (e) {
      if (token !== feed.token || state.tab !== "events") return;
      if (e.premium) { state.me.premium = false; SHOW.events(); return; }
      liveStatus("Нет связи",false);
      if (feed.stamp === null) failBox(eventBox,SHOW.events);
      else if (action === "older") toast("Не удалось загрузить события");
    } finally { if (token === feed.token) feed.busy = false; }
  }
  SHOW.events = () => {
    feed.token++;
    Object.assign(feed,{items:[],busy:false,next:null,stamp:null,pending:null});
    $("#event-new").hidden = true;
    $("#event-filters").hidden = !state.me.premium;
    eventBox.scrollTop = 0;
    if (!state.me.premium) {
      liveStatus("",false);
      return lockCard(eventBox,"Лента правок и удалений доступна с Premium.");
    }
    liveStatus("Обновляем…",false);
    skeleton(eventBox,4);
    readEvents("first");
  };
  $$("[data-event]").forEach(b=>b.addEventListener("click",()=>{
    if (feed.mode === b.dataset.event) return;
    feed.mode=b.dataset.event;
    $$("[data-event]").forEach(x=>{
      x.classList.toggle("on",x===b);
      x.setAttribute("aria-pressed",String(x===b));
    });
    buzz();
    SHOW.events();
  }));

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
        box.append(emptyBox("Пока пусто", "Нажмите на сообщение в переписке и выберите «В важные»."));
        return;
      }
      data.items.forEach((m, i) => {
        const av = h("div", { class: "avatar" });
        paint(av, m.chat_name);
        avatarPhoto(av, m.chat_id);
        const text = m.text || TYPE[m.type] || "Сообщение";
        const star = h("button", { class: "mini-btn", "aria-label": "Убрать из важных", onclick: async (e) => {
          e.stopPropagation();
          try { await post("/api/bookmark", { id: m.id }); item.remove(); if (!box.querySelector(".item")) SHOW.important(); buzz(); toast("Убрано из важных"); } catch (err) { toast("Не получилось"); }
        } }, "★");
        const item = h("div", { class: "item res", role: "button", tabindex: "0", onclick: () => { buzz(); openChatById(m.chat_id, m.chat_name, m.id); } },
          av,
          h("div", { class: "mid" },
            h("div", { class: "row" }, h("span", { class: "name" }, m.chat_name), h("span", { class: "time" }, timeLabel(m.date))),
            h("div", { class: "snip" }, text), m.deleted ? h("span", { class: "tagdel" }, "удалено") : null),
          star);
        item.addEventListener("keydown", e => {
          if (e.target === item && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            item.click();
          }
        });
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

  // Настройки относятся только к текущему аккаунту в этом браузере.
  const prefKey = name => "loggy:" + state.me.id + ":" + name;
  function preference(key) {
    try { return localStorage.getItem(prefKey(key)) === "1"; }
    catch { return key === "forget"; }
  }
  function changePref(key, on) {
    try { localStorage.setItem(prefKey(key), on ? "1" : "0"); }
    catch (e) { toast("Не удалось сохранить настройку на устройстве"); throw e; }
  }
  const themes = [
    ["winter","Зима","#1c2444","#a6bcff"],
    ["berry","Закат","#381f36","#ffad85"],
    ["pine","Хвоя","#103331","#75e4c4"]
  ];
  const looks = {theme:"winter",wall:"glow",large:false,quiet:false,still:false,wide:false,snow:true,magic:true,phase:"auto",pins:[]};
  function skyTime(hour){
    return hour<6 || hour>=22 ? "night" : hour<11 ? "morning" : hour<17 ? "day" : "evening";
  }
  function updateSky(){
    const root=document.documentElement;
    root.dataset.phase=looks.phase==="auto" ? skyTime(new Date().getHours()) : looks.phase;
    root.classList.toggle("magic",looks.magic);
  }
  function applyLooks(){
    updateSky();
    const root=document.documentElement;
    const palette=themes.find(t=>t[0]===looks.theme)||themes[0];
    root.dataset.theme=palette[0];
    root.dataset.wall=looks.wall;
    root.classList.toggle("snow-on",looks.snow);
    for(const k of ["large","still","wide"]) root.classList.toggle(k,!!looks[k]);
    $("meta[name=theme-color]").content=palette[2];
    try { tg?.setHeaderColor(palette[2]); tg?.setBackgroundColor(palette[2]); } catch {}
  }
  function saveLook(key,value){
    looks[key]=value;
    applyLooks();
    try {localStorage.setItem(prefKey("looks"),JSON.stringify(looks));}
    catch {toast("Настройки действуют до закрытия приложения");}
  }
  function snowLayer(){
    return h("div",{class:"snowfall","aria-hidden":"true"},h("span",{}));
  }
  $("#v-chats").prepend(snowLayer());
  for(const slide of banners) slide.querySelector("img").after(snowLayer());
  function appearance(){
    const panel=h("div",{class:"looks"});
    function options(key,title,values){
      const group=h("div",{class:"choices "+key,role:"group","aria-label":title});
      for(const [id,label,base,accent] of values){
        const button=h("button",{"aria-pressed":String(looks[key]===id),onclick:()=>{
          saveLook(key,id);
          for(const b of group.children)b.setAttribute("aria-pressed",String(b===button));
          buzz();
        }},base?h("i",{style:"--base:"+base+";--sample:"+accent}):null,label);
        group.append(button);
      }
      panel.append(h("h3",{},title),group);
    }
    options("theme","Цвета",themes);
    options("phase","Время суток",[["auto","Авто"],["morning","Утро"],["day","День"],["evening","Вечер"],["night","Ночь"]]);
    options("wall","Фон переписки",[["glow","Сияние"],["sky","Звёзды"],["plain","Однотонный"]]);
    panel.append(h("div",{class:"sample"},
      h("span",{},"Встретимся у катка?"),h("span",{},"Да, в семь!")),
      ...[["magic","Сияние и гирлянда"],["snow","Снег"],["large","Крупный текст сообщений"],["wide","Крупные фото в галерее"],["still","Меньше анимаций"],["quiet","Отключить вибрацию"]].map(
        ([key,label])=>switchRow(label,null,looks[key],v=>saveLook(key,v))),
      h("p",{class:"hint-line"},"Настройки сохраняются на этом устройстве."));
    openSheet("Оформление",panel);
    tg?.BackButton.show();
  }
  const pinned = c => looks.pins.includes(String(c.id));
  function paintPin(c){
    $("#pin-chat").setAttribute("aria-pressed",String(pinned(c)));
    $("#pin-chat").setAttribute("aria-label",pinned(c)?"Открепить чат":"Закрепить чат");
  }
  $("#pin-chat").onclick=()=>{
    if(!state.cur)return;
    const c=state.cur, id=String(c.id);
    saveLook("pins",pinned(c)?looks.pins.filter(x=>x!==id):[id,...looks.pins]);
    paintPin(c);
    if(state.chatsLoaded)renderList(false);
    buzz();toast(pinned(c)?"Чат закреплён в архиве":"Чат откреплён");
  };
  function privacyCard(me) {
    const clearSearch = () => {
      recent.clear();
      $("#gq").value = "";
      state.gToken++;
      $("#gres").replaceChildren();
      toast("История поиска очищена");
    };
    const command = (title, cmd) => h("button",{class:"linkrow",onclick:async()=>{
      toast(await copyText(cmd) ? "Команда скопирована. Отправьте её боту." : cmd);
    }},h("span",{},title),h("code",{},cmd));
    return h("div",{class:"card privacy-card",id:"privacy-card",tabindex:"-1"},
      h("h3",{},"Конфиденциальность"),
      switchRow("Скрывать текст в списке чатов",null,preference("hide"),v=>{
        changePref("hide",v);
        if (state.chatsLoaded && state.me.premium) renderList(false);
      }),
      switchRow("Сохранять историю поиска",null,!preference("forget"),v=>{
        changePref("forget",!v);
        if (!v) clearSearch();
      }),
      h("p",{class:"hint-line"},"Эти настройки действуют на этом устройстве."),
      h("button",{class:"linkrow clear-recent",onclick:clearSearch},"Очистить историю поиска"),
      h("h3",{},"Хранение данных"),
      h("p",{class:"hint-line"},me.retention_days > 0 ?
        "Переписки хранятся " + me.retention_days + " дн. Важные сообщения остаются." :
        "Автоматическое удаление по сроку отключено."),
      h("p",{class:"hint-line"},"Нажмите, чтобы скопировать команду, и отправьте её боту. Удаление требует подтверждения."),
      command("Экспорт","/export"),command("Очистка архива","/delete_my_data"));
  }

  let profilePeriod = 7;
  function activityCard() {
    const card = h("div",{class:"card activity"});
    const plot = h("div",{class:"activity-body"});
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    let days = [], zone;
    const dateOf = d => new Date(d.date+"T12:00:00");
    const count = d => d.incoming + d.outgoing;
    const short = d => dateOf(d).toLocaleDateString("ru-RU",{day:"numeric",month:"short"});
    const range = h("div",{class:"period",role:"group","aria-label":"Период активности"},
      [7,30].map(n=>h("button",{"data-period":n,onclick:()=>{
        if (days.length) { profilePeriod=n; buzz(); draw(); }
      }},n+" дн.")));
    function draw() {
      const rows = days.slice(-profilePeriod);
      const total = rows.reduce((acc,r)=>acc+count(r),0);
      const high = Math.max(1,...rows.map(count));
      for (const b of range.children) b.setAttribute("aria-pressed", String(+b.dataset.period===profilePeriod));
      const detail = h("div",{class:"activity-detail","aria-live":"polite"});
      const chart = h("div",{class:"columns",role:"group","aria-label":"По дням"});
      const describe = row => short(row) + ", получено " + row.incoming + ", отправлено " + row.outgoing;
      function choose(row,index) {
        Array.from(chart.children).forEach((el,i)=>el.setAttribute("aria-pressed",String(i===index)));
        detail.replaceChildren(h("b",{},short(row)),h("span",{class:"received"},"Входящие ",h("b",{},num(row.incoming))),
          h("span",{class:"sent"},"Исходящие ",h("b",{},num(row.outgoing))));
      }
      rows.forEach((r,i)=>{
        const bar = h("span",{class:"day-bar",style:"height:"+Math.max(3,100*count(r)/high)+"%"},
          h("i",{style:"height:"+(count(r)?100*r.outgoing/count(r):0)+"%"}));
        const day = dateOf(r);
        const label = rows.length===7 ? day.toLocaleDateString("ru-RU",{weekday:"short"}) : day.getDate();
        chart.append(h("button",{"aria-label":describe(r),title:describe(r),onclick:()=>choose(r,i)},
          h("span",{class:"bar-rail"},bar),h("small",{},label)));
      });
      const time = short(rows[0]) + " — " + short(rows[rows.length-1]);
      plot.replaceChildren(h("div",{class:"period-total"},h("b",{},savedLabel(total)),h("small",{},time)),
        chart,detail);
      if(total){
        const peak=rows.reduce((a,b)=>count(a)>=count(b)?a:b);
        const i=rows.indexOf(peak);
        plot.append(h("button",{class:"peak",onclick:()=>{
          choose(peak,i);chart.children[i].scrollIntoView({block:"nearest",inline:"center"});buzz();
        }},h("span",{},"Пик · "+short(peak)),h("b",{},num(count(peak))+" сообщ."), "›"));
      }
      if (zone && zone!==tz) plot.append(h("small",{class:"hint-line"},"Часовой пояс: "+zone));
      choose(rows[rows.length-1],rows.length-1);
      chart.scrollLeft=chart.scrollWidth;
    }
    async function load() {
      plot.replaceChildren(h("p",{class:"hint-line"},"Загружаем статистику…"));
      try {
        const data = await api("/api/activity",{tz});
        if (!card.isConnected) return;
        days = data.days;
        zone = data.tz;
        draw();
      } catch {
        plot.replaceChildren(h("button",{class:"cta ghost",onclick:load},"Загрузить статистику снова"));
      }
    }
    card.append(h("div",{class:"activity-head"},h("h3",{},"Активность"),range),plot);
    load();
    return card;
  }

  SHOW.profile = () => {
    const me=state.me, box=$("#prof"), cards=[];
    const av=h("div",{class:"avatar"});
    paint(av,me.name||me.username);
    avatarPhoto(av,me.id);
    $("#profile-connection").textContent=demoMode?"Демо":me.connected?"Подключён":"Не подключён";
    $("#profile-connection").classList.toggle("ok",me.connected);
    const status = me.forever ? "Навсегда" : me.premium && me.until ?
      "До " + fmtDate(me.until) : me.trial?.available ? "Бесплатно " + me.trial.days + " дн." : "Все тарифы";
    cards.push(h("div",{class:"card account"+(me.premium?" golden":"")},
      h("div",{class:"sky"},h("img",{src:"/static/img/stargazer.webp",alt:""}),snowLayer(),
        h("div",{class:"identity"},me.premium?h("div",{class:"regalia"},av,
          h("img",{class:"diadem",src:"/static/img/diadem.svg",alt:"Premium"})):av,h("b",{},me.name||"Без имени"),h("small",{},me.username?"@"+me.username:"ID "+me.id))),
      h("button",{class:"manage-plan",onclick:openPremium},
        h("b",{},"★ Premium"),h("span",{},status),h("span",{"aria-hidden":"true"},"›"))));
    if (!me.connected) cards.push(h("p",{class:"card"},"Чтобы сохранять сообщения, подключите бота в настройках Telegram → Автоматизация чатов."));
    if (me.premium && me.stats) {
      cards.push(activityCard());
      const st=me.stats;
      cards.push(h("div",{class:"card totals"},h("h3",{},"Весь архив"),
        h("div",{class:"stats"},[
          ["Сохранено",st.saved,"chats"],["Удалено",st.deleted,"deleted"],
          ["Изменено",st.edits,"edited"],["Важные",st.bookmarks,"important"]
        ].map(([label,n,target])=>h("button",{class:"stat",onclick:()=>{
          if (target==="edited" || target==="deleted") {
            feed.mode=target;
            $$("[data-event]").forEach(b=>{
              b.classList.toggle("on",b.dataset.event===target);
              b.setAttribute("aria-pressed",String(b.dataset.event===target));
            });
            setTab("events");
          } else setTab(target);
        }},h("b",{},num(n)),h("span",{},label)))),
        h("p",{class:"hint-line"},"Удаления и правки считаются по входящим сообщениям. Каждое сообщение учитывается один раз.")));
    }
    cards.push(privacyCard(me));
    if (me.premium) cards.push(h("div",{class:"card"},h("h3",{},"Уведомления в боте"),
      switchRow("Об удалённых сообщениях",null,me.settings.notify_deleted,v=>saveSetting({notify_deleted:v})),
      switchRow("Об изменённых сообщениях",null,me.settings.notify_edited,v=>saveSetting({notify_edited:v}))));
    cards.splice(1,0,h("button",{class:"card personalize",onclick:appearance},
      h("span",{class:"paint-dot"}),h("b",{},"Оформление"),h("span",{},"›")));
    cards.splice(2,0,h("button",{class:"card",id:"invite-card",onclick:openFriends},
      h("img",{src:"/static/img/friends.webp",alt:""}),
      h("span",{},h("b",{},"Друзья"),h("small",{id:"invite-summary"},inviteSummary(me.referral))),
      h("span",{"aria-hidden":"true"},"›")));
    const info = [];
    const L = me.links || {};
    if (L.privacy) info.push(linkRow("Политика конфиденциальности", L.privacy));
    if (L.terms) info.push(linkRow("Пользовательское соглашение", L.terms));
    if (L.support) info.push(linkRow("Поддержка", L.support));
    if (info.length) cards.push(h("div", { class: "card" }, h("h3", {}, "Данные и помощь"), info));

    cards.push(h("div", { class: "foot" }, "FoxySave"));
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
      el.addEventListener("click", () => openLightbox(m));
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

  function eventTime(date) {
    return date ? dayLabel(new Date(date)) + " · " + hhmm(date) : "";
  }
  function bubble(m, tight) {
    const kids = [];
    if (m.deleted) kids.push(h("div", {class:"removed-line"}, icon("trash"), "Удалено",
      m.deleted_at ? h("span",{}, eventTime(m.deleted_at)) : null));
    if (m.media && m.type !== "sticker") kids.push(mediaNode(m));
    if (m.text) kids.push(h("div", {class:"txt" + (m.type === "sticker" ? " big" : "")}, m.text));
    else if (!m.media || m.type === "sticker") kids.push(h("div",{class:"txt"},TYPE[m.type] || "Без текста"));
    const meta = h("div", {class:"meta"},
      m.star ? h("span",{class:"tag star","aria-label":"В важных"},"★") : null,
      m.edited ? h("button",{class:"tag edit",onclick:()=>openHistory(m)},
        icon("history"),m.versions > 1 ? "Правки · " + m.versions : "Изменено") : null,
      h("span",{},hhmm(m.date)),
      h("button",{class:"msg-more","aria-label":"Действия с сообщением",onclick:()=>openActions(m)},"•••"));
    const el = h("div",{class:"msg"+(m.out?" out":"")+(m.deleted?" deleted":"")+(tight?" tight":""),"data-id":m.id},kids,meta);
    if(m.deleted && state.messageFilter==="deleted"){
      el.append(h("button",{class:"context-link",onclick:()=>openChat(state.cur,m.id)},"Показать в переписке ›"));
    }
    const interactive = e => e.target.closest("button,audio,video,a,img");
    el.addEventListener("click", e=>{
      if (!interactive(e) && !window.getSelection()?.toString()) openActions(m);
    });
    el.addEventListener("contextmenu", e=>{
      if (!interactive(e)) { e.preventDefault(); openActions(m); }
    });
    return el;
  }

  function mediaTile(m) {
    const label = TYPE[m.type] || "Файл";
    const photo = m.type === "photo" && m.url;
    const fallback = () => h("span",{class:"file-symbol"},icon("file"),label);
    const preview = photo ? h("img",{src:m.url,loading:"lazy",alt:""}) : fallback();
    if (photo) preview.onerror = () => preview.replaceWith(fallback());
    return h("button",{class:"media-tile","data-id":m.id,"aria-label":label+" · "+eventTime(m.date),
      onclick:()=> photo ? openLightbox(m) : openActions(m,true)},preview,
      h("span",{class:"tile-time"},m.deleted ? icon("trash") : null,m.star ? "★ " : "",hhmm(m.date)));
  }

  function renderThread(opts) {
    opts = opts || {};
    const prevH = thread.scrollHeight, prevTop = thread.scrollTop;
    const nearBottom = prevH - prevTop - thread.clientHeight < 140;
    thread.replaceChildren();
    if (state.more) thread.append(h("button", { class: "more", onclick: loadOlder }, "Показать ранние"));
    let day = null, prev = null;
    const visible = state.msgs;
    const gallery=state.messageFilter==="media";
    let grid;
    if (!visible.length) {
      const title={all:"Пока нет сообщений",deleted:"Нет удалённых сообщений",edited:"Нет правок",media:"Пока нет медиа"};
      thread.append(emptyBox(title[state.messageFilter], "Здесь появятся сохранённые сообщения этого чата."));
    }
    for (const m of visible) {
      const d = new Date(m.date);
      const newDay = !day || !sameDay(day, d);
      if (newDay) { day = d; thread.append(h("div", { class: "day" }, dayLabel(d))); }
      if (gallery) {
        if (newDay) { grid=h("div",{class:"media-grid"}); thread.append(grid); }
        grid.append(mediaTile(m));
        continue;
      }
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
    thread.scrollTo({ top: thread.scrollHeight, behavior: looks.still || reduceMotion.matches ? "auto" : "smooth" });
  });

  function merge(list) {
    const map = new Map(state.msgs.map((m) => [m.id, m]));
    for (const m of list) map.set(m.id, m);
    state.msgs = [...map.values()].sort((a, b) => a.id - b.id);
  }

  async function openChat(c, jumpId, mode="all") {
    c = {...c}; // unique request identity even when switching filters in the same chat
    buzz();
    state.cur = c;
    paintPin(c);
    state.messageFilter = mode;
    state.more = false;
    syncMessageFilters();
    state.msgs = [];
    state.stamp = null;
    state.detached = !!jumpId;
    paint($("#c-av"), c.name || c.username);
    avatarPhoto($("#c-av"), c.id);
    $("#c-name").textContent = chatTitle(c);
    $("#c-sub").textContent = c.username ? "@" + c.username : "Сохранённая переписка";
    closeChatSearch();
    thread.classList.remove("thread-enter");
    skeleton(thread, 5);
    setChatVisible(true);
    try {
      const data = await api("/api/messages", jumpId ? { chat_id: c.id, around: jumpId } : { chat_id: c.id, mode, limit: 50 });
      if (state.cur !== c) return;
      if (jumpId && !data.messages.some(m => m.id === jumpId)) {
        closeChat();
        toast("Сообщения уже нет в архиве");
        return;
      }
      state.msgs = data.messages;
      state.more = data.more;
      state.stamp = data.stamp;
      if (!jumpId) thread.classList.add("thread-enter");
      setTimeout(()=>{if(state.cur===c) thread.classList.remove("thread-enter");},300);
      renderThread(jumpId ? { focus: jumpId } : { keep: "bottom" });
    } catch (e) {
      if (state.cur !== c) return;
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
      const data = await api("/api/messages", { chat_id: cur.id, mode: state.messageFilter, limit: 50, before: state.msgs[0].id });
      if (state.cur !== cur) return;
      state.more = data.more;
      merge(data.messages);
      renderThread({ keep: "top" });
    } catch (e) { toast("Не удалось загрузить"); }
    finally { state.olderLoading = false; }
  }

  function closeChat() {
    thread.querySelectorAll("video,audio").forEach(el => el.pause());
    setTimeout(()=>{if (!state.cur) thread.replaceChildren();}, 300);
    state.cur = null;
    state.detached = false;
    closeChatSearch();
    closeSheet();
    setChatVisible(false);
    if (state.tab === "chats" && state.chatsLoaded) renderList(false);
    if (state.tab === "important") SHOW.important();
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
    if (state.cur && state.messageFilter !== button.dataset.messageFilter) openChat(state.cur, null, button.dataset.messageFilter);
  }));

  function goBack() {
    if (!friendsView.hidden) return closeFriends();
    if (!premiumScreen.hidden) return closePremium();
    if (advent.visible) return closeAdvent();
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
      el.scrollIntoView({ block: "center", behavior: looks.still || reduceMotion.matches ? "auto" : "smooth" });
      el.classList.remove("flash");
      void el.offsetWidth;
      el.classList.add("flash");
      return;
    }
    openChat(state.cur, id);
  }

  // ───── шторка с действиями, история правок, просмотр фото ─────
  let sheetFocus = null, sheetTicket = 0;
  function closeSheet() {
    ++sheetTicket;
    for (const id of ["#sheet","#lightbox"]) {
      const box = $(id);
      box.classList.remove("on");
      box.inert = true;
      box.querySelectorAll("video,audio").forEach(el => el.pause());
    }
    $("#sheet-bg").classList.remove("on");
    $("#lightbox").onkeydown = null;
    $("#lightbox").replaceChildren();
    setTimeout(()=>{if ($("#sheet").inert) $("#sheet").replaceChildren();},300);
    if (sheetFocus?.isConnected) sheetFocus.focus({preventScroll:true});
    sheetFocus = null;
    if(!state.cur && premiumScreen.hidden && friendsView.hidden && !advent.visible) tg?.BackButton.hide();
  }
  $("#sheet-bg").addEventListener("click", closeSheet);
  function openSheet(title, ...kids) {
    ++sheetTicket;
    const box = $("#sheet");
    if (box.inert) sheetFocus = document.activeElement;
    box.inert = false;
    box.setAttribute("aria-label",title);
    box.replaceChildren(h("div",{class:"sheet-head"},h("h3",{},title),
      h("button",{class:"sheet-close",onclick:closeSheet,"aria-label":"Закрыть"},"×")),...kids);
    box.classList.add("on");
    $("#sheet-bg").classList.add("on");
    box.scrollTop = 0;
    box.querySelector("button").focus({preventScroll:true});
  }
  function act(symbol,label,fn) {
    return h("button",{class:"act",onclick:fn},icon(symbol),label);
  }
  function openActions(m, preview=false) {
    buzz();
    const chat = state.cur;
    const kids = [h("div",{class:"quote"},h("small",{},m.out?"Вы":chatTitle(chat)," · ",eventTime(m.date)),
      m.deleted ? h("strong",{},"Удалено",m.deleted_at ? " · "+eventTime(m.deleted_at):"") : null,
      m.text || TYPE[m.type] || "Без текста")];
    if (preview && m.url && !["document","sticker"].includes(m.type)) kids.push(mediaNode(m));
    if (m.edited || m.versions) kids.push(act("history","История правок",()=>openHistory(m)));
    if (m.text) kids.push(act("copy","Копировать текст",async()=>{
      closeSheet();
      toast(await copyText(m.text) ? "Скопировано" : "Не удалось скопировать");
    }));
    kids.push(act("star",m.star?"Убрать из важных":"В важные",async e=>{
      const btn=e.currentTarget, ticket=sheetTicket;
      if (btn.disabled) return;
      btn.disabled=true;
      try {
        const r=await post("/api/bookmark",{id:m.id});
        if (state.cur!==chat) return;
        const row=state.msgs.find(x=>x.id===m.id);
        if (row) row.star=r.star;
        if (ticket===sheetTicket) closeSheet();
        notify("success");
        toast(r.star?"Добавлено в важные":"Убрано из важных");
        renderThread();
      } catch(e) { toast(e.status===409?"Достигнут лимит важных сообщений":"Не получилось"); }
      finally {btn.disabled=false;}
    }));
    if (m.media && m.url && m.type==="photo") kids.push(act("photo","Посмотреть фото",()=>{closeSheet();openLightbox(m);}));
    if (m.media && m.url && m.type!=="sticker" && !demoMode) kids.push(act("file","Открыть файл",()=>{closeSheet();openLink(location.origin+m.url);}));
    if (state.messageFilter!=="all") kids.push(act("archive","Показать в чате",()=>{closeSheet();openChat(chat,m.id);}));
    openSheet("Сообщение",...kids);
  }

  // Подсвечиваем фрагмент между общими началом и концом двух редакций.
  function versionText(text, other, tag) {
    const words = s => (s || "").split(/(\s+)/u);
    const a = words(text), b = words(other);
    let l = 0, r = 0;
    const n = Math.min(a.length, b.length);
    while (l < n && a[l] === b[l]) l++;
    while (r < n - l && a[a.length - r - 1] === b[b.length - r - 1]) r++;
    const changed = a.slice(l, a.length - r).join("");
    return h("div", {}, a.slice(0, l).join(""), changed ? h(tag, {}, changed) : null,
      a.slice(a.length - r).join(""), text ? null : "Без текста");
  }

  async function openHistory(m) {
    const chat=state.cur;
    openSheet("История правок",h("p",{class:"filter-note"},"Загружаем версии…"));
    const ticket=sheetTicket;
    try {
      const {items,dates=[]}=await api("/api/history",{id:m.id});
      if (ticket!==sheetTicket || state.cur!==chat) return;
      const n=items.length;
      const versions=items.map((text,i)=>{
        const title=i===n-1 ? (m.deleted?"До удаления":"Последняя версия") : i ? "Правка "+i : "Оригинал";
        const copy=h("button",{"aria-label":"Копировать · "+title,onclick:async()=>toast(await copyText(text)?"Скопировано":"Не удалось скопировать")},icon("copy"));
        return h("div",{class:"ver"+(i===n-1?" current":"")},
          h("header",{},h("b",{},title),h("small",{},eventTime(dates[i])),text?copy:null),
          n===1 ? h("div",{},text||"Без текста") : versionText(text,items[i?i-1:1],i?"ins":"del"));
      });
      openSheet("История правок",...versions.reverse());
    } catch {
      if (ticket===sheetTicket) openSheet("История правок",act("history","Повторить загрузку",()=>openHistory(m)));
    }
  }

  function openLightbox(m) {
    const photos=state.msgs.filter(x=>x.type==="photo" && x.url);
    let pos=photos.findIndex(x=>x.id===m.id);
    if (pos<0) return;
    sheetFocus=document.activeElement;
    const box=$("#lightbox");
    const count=h("b",{"aria-live":"polite"});
    const stage=h("div",{class:"photo-stage"});
    const caption=h("div",{class:"photo-caption"});
    const prev=h("button",{"aria-label":"Предыдущее фото",onclick:()=>step(-1)},"‹");
    const next=h("button",{"aria-label":"Следующее фото",onclick:()=>step(1)},"›");
    function step(delta) {
      if (!photos[pos+delta]) return;
      pos+=delta;
      const photo=photos[pos];
      const img=h("img",{src:photo.url,alt:photo.text||"Фото из архива"});
      img.onerror=()=>img.replaceWith(h("p",{},"Фото недоступно"));
      stage.replaceChildren(img);
      count.textContent=(pos+1)+" из "+photos.length;
      caption.replaceChildren(h("small",{},photo.deleted?"Удалено · ":"",eventTime(photo.date)),photo.text||"");
      prev.disabled=pos===0;
      next.disabled=pos===photos.length-1;
    }
    let touch;
    stage.ontouchstart=e=>{ touch=e.touches.length===1 ? e.touches[0] : null; };
    stage.ontouchend=e=>{
      if (!touch || e.touches.length || window.visualViewport?.scale>1) return;
      const dx=e.changedTouches[0].clientX-touch.clientX, dy=e.changedTouches[0].clientY-touch.clientY;
      if (Math.abs(dx)>Math.max(45,Math.abs(dy)*1.5)) step(dx<0?1:-1);
    };
    box.onkeydown=e=>{
      if (e.key==="ArrowLeft") step(-1);
      if (e.key==="ArrowRight") step(1);
    };
    const close=h("button",{onclick:closeSheet,"aria-label":"Закрыть фото"},"×");
    const actions=h("button",{"aria-label":"Действия с фото",onclick:()=>{
      closeSheet();
      openActions(photos[pos]);
    }},"•••");
    box.inert=false;
    box.replaceChildren(h("header",{},actions,count,close),stage,h("footer",{},prev,caption,next));
    box.classList.add("on");
    step(0);
    close.focus();
  }

  // ───── автообновление ─────
  async function tick() {
    if (document.hidden || !state.me || !state.me.premium || state.polling) return;
    state.polling = true;
    try {
      if (state.cur) {
        if (state.detached || !state.stamp || $("#sheet.on") || $("#lightbox.on")) return;
        if ([...thread.querySelectorAll("video,audio")].some(el=>!el.autoplay && !el.paused)) return;
        const cur = state.cur;
        const data = await api("/api/messages", { chat_id: cur.id, mode: state.messageFilter, limit: 50, stamp: state.stamp });
        if (data.same || state.cur !== cur) return;  // ничего не менялось: не качаем и не перерисовываем
        state.stamp = data.stamp;
        merge(data.messages);
        renderThread();
      } else if (state.tab === "events") {
        await readEvents("poll");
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
    const modal = !friendsView.hidden ? friendsView : !premiumScreen.hidden ? premiumScreen : $("#advent.on") || $("#lightbox.on") || $("#sheet.on");
    if (!modal) return;
    const controls = [...modal.querySelectorAll("button, a, input, [tabindex='0']")].filter((el) => !el.disabled && el.getClientRects().length);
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

  // Календарь использует дату и награды сервера.
  const advent = { data: null, busy: false, ticket: 0, visible: false };
  const daysWord = n => n % 10 === 1 && n % 100 !== 11 ? "день" :
    [2,3,4].includes(n % 10) && ![12,13,14].includes(n % 100) ? "дня" : "дней";
  const rewardText = n => "+" + n + " " + daysWord(n) + " Premium";
  const available = d => d?.enabled && d.today && d.doors?.length;
  function paintAdventFab() {
    const d = advent.data, active = !!available(d);
    $("#winter-dock").hidden = $("#advent-fab").hidden = !active;
    $("#app").classList.toggle("winter", active);
    const ready = active && d.doors.some(x => x.state === "today");
    seasonalSlide(active, ready);
    if (!active) return;
    $("#winter-date").textContent = d.today + " декабря";
    $("#winter-count").textContent = "Открыто " + d.opened + " из " + d.doors.length;
    $("#winter-bubble").classList.toggle("ready", ready);
    $("#winter-hint").textContent = $("#advent-hint").textContent =
      ready ? "Открыть подарок" : "Подарок получен";
  }
  async function loadAdvent() {
    if (advent.busy) return;
    const ticket = ++advent.ticket;
    try {
      const d = await api("/api/advent");
      if (ticket !== advent.ticket) return;
      const prev = advent.data;
      advent.data = d;
      paintAdventFab();
      if (advent.visible && !available(d)) closeAdvent();
      else if (advent.visible && (prev?.today !== d.today || prev?.opened !== d.opened)) renderAdvent();
    } catch { /* Сохраняем последнюю известную дату до следующего обновления. */ }
  }
  function sticker(index) {
    return h("span", { class:"winter-art", "aria-hidden":"true",
      style:"background-position:" + (index % 4 * 100 / 3) + "% " + (Math.floor(index / 4) * 100 / 3) + "%" });
  }
  const artOrder = [8,3,1,6,13,5,4,0,9,10,7,12,11,2,15,3,6,1,13,4,8,7,12,14,2,5,9,10,11,0,15];
  function doorEl(d) {
    const opened = d.state === "opened", today = d.day === advent.data.today;
    const label = {opened:"получено " + rewardText(d.reward),missed:"пропущено",locked:"ещё закрыто",today:"открыть подарок"};
    return h("button", {
      class:"door " + d.state + ([7,14,21,24,31].includes(d.day) ? " wide" : ""),
      "data-day":d.day, "aria-current":today ? "date" : null,
      "aria-label":d.day + " декабря, " + label[d.state],
      onclick:() => {
        if (d.state === "today") return openToday();
        toast(opened ? "Получено " + rewardText(d.reward) :
          d.state === "missed" ? "Этот день пропущен" : "Откроется " + d.day + " декабря");
      }
    }, h("b", {}, d.day), sticker(artOrder[d.day - 1]),
    opened ? h("span", {class:"earned"}, "✓ +" + d.reward) :
      d.state === "today" ? h("small", {}, "Сегодня") :
      d.reward > 1 ? h("small", {}, "+" + d.reward + " дн.") : null);
  }
  function renderAdvent(prize) {
    const d = advent.data, box = $("#advent");
    if (!available(d)) return;
    const ready = d.doors.some(x => x.state === "today");
    const close = h("button", {class:"winter-close", "aria-label":"Закрыть календарь", onclick:closeAdvent}, "×");
    const grid = h("div", {class:"doors"}, d.doors.map(doorEl));
    const area = h("div", {class:"winter-scroll"}, grid);
    const action = ready ? h("button", {class:"claim", onclick:openToday}, "Открыть подарок") :
      h("p", {class:"claimed"}, d.today === 31 ? "Декабрь завершён. С Новым годом!" : "Подарок получен. Следующий — завтра.");
    box.replaceChildren(
      h("div", {class:"winter-header"}, h("h2", {}, "Новогодний адвент"), close),
      h("div", {class:"winter-banner"}, snowLayer(), h("div", {}, h("b", {}, d.today + " декабря"),
        h("p", {}, "Открыто " + d.opened + " из " + d.doors.length),
        h("strong", {}, rewardText(d.total_days))), sticker(2)),
      area, h("div", {class:"winter-footer"}, action));
    close.focus({preventScroll:true});
    requestAnimationFrame(() => {
      if (!area.isConnected) return;
      const day = grid.querySelector('[aria-current="date"]');
      if (day) area.scrollTop = day.offsetTop - (area.clientHeight - day.offsetHeight) / 2;
    });
    if (prize) {
      const done = h("button", {class:"claim", onclick:() => renderAdvent()}, "К календарю");
      box.replaceChildren(h("div", {class:"winter-prize"}, foxReward(true),
        h("p", {}, "Подарок за " + d.today + " декабря"),
        h("h2", {role:"status"}, rewardText(prize)), done));
      done.focus();
    }
  }
  function openAdvent() {
    if (!available(advent.data)) return;
    advent.visible = true;
    advent.focus = document.activeElement;
    $("#advent").inert = false;
    $("#advent").classList.add("on");
    $("#advent-bg").classList.add("on");
    $("#tabbar").inert = true;
    $("#v-" + state.tab).inert = true;
    if (tg) tg.BackButton.show();
    renderAdvent();
    buzz();
    loadAdvent();
  }
  function closeAdvent() {
    advent.visible = false;
    $("#advent").classList.remove("on");
    $("#advent-bg").classList.remove("on");
    $("#advent").inert = true;
    $("#tabbar").inert = false;
    $("#v-" + state.tab).inert = false;
    if (tg) tg.BackButton.hide();
    if (advent.focus?.isConnected) advent.focus.focus({preventScroll:true});
  }
  async function openToday() {
    if (advent.busy || !advent.data?.doors.some(x => x.state === "today")) return;
    advent.busy = true;
    ++advent.ticket;
    const btn = $("#advent .claim");
    if (btn) { btn.disabled = true; btn.textContent = "Открываем…"; }
    try {
      const r = await post("/api/advent/open");
      advent.data = r;
      paintAdventFab();
      if (advent.visible) renderAdvent(r.reward);
      else toast(rewardText(r.reward));
      notify("success");
      try {
        state.me = await api("/api/me");
        if (!state.cur) SHOW[state.tab]();
      } catch { toast("Для обновления Premium откройте приложение заново"); }
    } catch (e) {
      const code = e.data?.error;
      toast(code === "already" ? "Сегодня уже открыто" : code === "closed" ? "Адвент завершён" :
        code === "unavailable" ? "Сначала запустите бота" : "Не удалось открыть. Попробуйте ещё раз.");
      advent.busy = false;
      if (advent.visible) renderAdvent();
      await loadAdvent();
      return;
    }
    advent.busy = false;
  }
  $("#advent-fab").addEventListener("click", openAdvent);
  $("#winter-bubble").addEventListener("click", openAdvent);
  $("#advent-bg").addEventListener("click", closeAdvent);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && state.me) loadAdvent(); });
  setInterval(() => { if (!document.hidden && state.me) loadAdvent(); }, 180000);

  setInterval(()=>{if(!document.hidden && looks.phase==="auto")updateSky();},60000);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)updateSky();});
  const welcome=$("#welcome");
  const started=performance.now();
  function finishWelcome(){
    welcome.classList.add("gone");
    setTimeout(()=>welcome.remove(),350);
  }
  const ceiling=setTimeout(finishWelcome,1700);
  (async function init() {
    try {
      state.me = await api("/api/me");
      try {
        const saved=JSON.parse(localStorage.getItem(prefKey("looks")));
        if(saved) for(const key of Object.keys(looks)) if(typeof saved[key]===typeof looks[key] && (key!=="pins"||Array.isArray(saved.pins)))looks[key]=saved[key];
      } catch {}
      applyLooks();
      state.bot = state.me.bot || state.bot;
      $("#connection").textContent = demoMode ? "Демо" : state.me.connected ? "Подключён" : "Не подключён";
      $("#connection").classList.toggle("ok", state.me.connected);
      setTab("chats", true);
      loadAdvent();
      state.timer = setInterval(tick, 8000);
    } catch (e) {
      $("#tabbar").style.display = "none";
      $("#connection").textContent = "Нет подключения";
      $("#list").replaceChildren(emptyBox(e.data && e.data.error === "banned" ? "Доступ ограничен" : "Не удалось открыть архив",
        e.status === 401 ? "Откройте мини-приложение из бота в Telegram." : "Проверьте подключение или откройте приложение из бота ещё раз."),
        h("button", { class: "cta retry", onclick: () => location.reload() }, "Попробовать снова"));
    } finally {
      clearTimeout(ceiling);
      setTimeout(finishWelcome,looks.still || reduceMotion.matches ? 0 : Math.max(0,600-(performance.now()-started)));
    }
  })();
})();
