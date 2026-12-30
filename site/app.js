const DESIGN = {
  guideline: ["Рекомендация", "Официальная рекомендация или позиция врачебного общества."],
  review: ["Обзор исследований", "Систематический обзор или метаанализ: авторы собрали и сравнили много работ по одному вопросу."],
  rct: ["Испытание со жребием", "Рандомизированное испытание: группы делили случайно, поэтому можно судить о причине."],
  trial: ["Испытание без жребия", "Вмешательство проверили без случайного деления на группы: вывод о причине слабее."],
  observational: ["Наблюдение", "За людьми наблюдали без вмешательства: видна связь, но не доказана причина."],
  lab: ["Животные или клетки", "Опыт на животных, клетках или тканях: у людей может быть иначе."],
};
const TOPICS = { hormones: "Гормональная терапия", perimenopause: "Симптомы перименопаузы", longevity: "Долголетие", training: "Тренировки",
  nutrition: "Питание", prevention: "Профилактика после 40", supplements: "Добавки", cosmetics: "Уход за кожей", devices: "Аппараты",
  diabetes2: "Диабет 2 типа", neuropathy: "Полинейропатия", osteoporosis: "Остеопороз", afib: "Фибрилляция предсердий",
  kidney: "Почечная недостаточность", heart_failure: "Сердечная недостаточность",
  late_fertility: "Беременность в перименопаузу", birth: "Роды и восстановление", pregnancy: "Беременность после 35" };
const LAST = ["late_fertility", "birth", "pregnancy"];  // личные темы: в конце списка тем и в конце ленты

const view = document.getElementById("view");
const cache = new Map();
let topic = "", query = "";

// ---------- память устройства ----------
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("longevity." + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("longevity." + k, JSON.stringify(v)); } catch { /* память недоступна: работаем без неё */ } },
};
const read = new Set(store.get("read", []));
const saved = new Map(Object.entries(store.get("saved", {})));
const toggleRead = id => {
  read.has(id) ? read.delete(id) : read.add(id);
  store.set("read", [...read].slice(-3000));
  return read.has(id);
};
const toggleSaved = it => {
  saved.has(it.id) ? saved.delete(it.id) : saved.set(it.id, it);
  store.set("saved", Object.fromEntries(saved));
  return saved.has(it.id);
};

// ---------- помощники ----------
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...kids.flat().filter(k => k != null && k !== false && k !== ""));
  return n;
}
const link = (url, text) => /^https?:\/\//.test(url)
  ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text) : document.createTextNode(text);
const plural = (n, a, b, c) => {
  const d = n % 10, h = n % 100;
  return `${n} ${d === 1 && h !== 11 ? a : d > 1 && d < 5 && (h < 12 || h > 14) ? b : c}`;
};
const day = s => new Date(s + "T12:00:00");
const long = s => day(s).toLocaleDateString("ru", { day: "numeric", month: "long", weekday: "long" });
const short = s => day(s).toLocaleDateString("ru", { day: "numeric", month: "short",
  ...(s.slice(0, 4) !== todayISO().slice(0, 4) && { year: "numeric" }) });
const todayISO = () => new Date().toLocaleDateString("sv");

async function json(path) {
  if (cache.has(path)) return cache.get(path);
  const r = await fetch("data/" + path, { cache: "no-cache" });
  if (!r.ok) throw new Error(path + ": " + r.status);
  const d = await r.json();
  cache.set(path, d);
  return d;
}

// ---------- карточка ----------
function card(it) {
  const [evName, evText] = DESIGN[it.design] ?? ["Исследование", ""];
  const section = (h, body) => body && (!Array.isArray(body) || body.length)
    ? [el("h4", {}, h), Array.isArray(body) ? el("ul", {}, body.map(t => el("li", {}, t.head ? [el("b", {}, t.head), " ", el("span", {}, t.text)] : t))) : el("p", {}, body)] : [];
  const heart = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  heart.setAttribute("viewBox", "0 0 24 24");
  heart.setAttribute("aria-hidden", "true");
  const shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
  shape.setAttribute("d", "M12 20.5C5.6 15.9 3 12.7 3 9.1 3 6.3 5.2 4.2 7.8 4.2c1.7 0 3.3.9 4.2 2.4.9-1.5 2.5-2.4 4.2-2.4 2.6 0 4.8 2.1 4.8 4.9 0 3.6-2.6 6.8-9 11.4z");
  heart.append(shape);
  const save = el("button", { type: "button", class: "heart", "aria-label": "Сохранить", title: "Сохранить",
    "aria-pressed": String(saved.has(it.id)),
    onclick: () => save.setAttribute("aria-pressed", String(toggleSaved(it))) }, heart);
  const done = el("button", { type: "button", class: "done", "aria-pressed": String(read.has(it.id)),
    onclick: () => {
      const on = toggleRead(it.id);
      done.setAttribute("aria-pressed", String(on));
      box.classList.toggle("read", on);
      if (on) {  // дочитали: сворачиваем и остаёмся у этой карточки
        box.open = false;
        box.querySelector("summary").focus({ preventScroll: true });
        box.scrollIntoView({ block: "start" });
      }
    } }, "Прочитано");
  const share = navigator.share && el("button", { type: "button",
    onclick: () => navigator.share({ title: it.title_ru, text: it.gist, url: it.url }).catch(() => {}) }, "Поделиться");
  const authors = it.authors?.length ? it.authors.slice(0, 3).join(", ") + (it.authors.length > 3 ? " и другие" : "") + ". " : "";
  const box = el("details", { class: "card" + (read.has(it.id) ? " read" : "") },
    el("summary", {},
      el("div", { class: "meta" }, el("span", { class: "ev " + it.design }, evName), el("span", {}, TOPICS[it.category]), el("span", {}, it.source_name),
        it.date && el("time", { datetime: it.date }, short(it.date)), el("span", { class: "seen" }, "✓ Прочитано")),
      el("h3", {}, it.title_ru),
      el("p", { class: "gist" }, it.gist),
      el("div", { class: "more" }, el("span", {}, "Подробнее"), el("span", {}, "Свернуть"))),
    el("div", { class: "body" },
      section("Что", it.what), section("Зачем", it.why), section("Как", it.how),
      section("Результаты", it.results), section("Нюансы", it.nuances), section("Ограничения", it.limits),
      it.outcome && el("div", { class: "outcome" }, el("h4", {}, "Итог"), el("p", {}, it.outcome)),
      section("Как это использовать", it.practice),
      it.terms?.length ? [el("h4", {}, "Термины"), el("dl", {}, it.terms.flatMap(t => [el("dt", {}, t.term), el("dd", {}, t.meaning)]))] : [],
      el("p", { class: "orig" }, evText + " " + (it.basis === "abstract" ? "Пересказ сделан по аннотации, без полного текста. " : "") + authors + "Оригинал: ", el("span", { lang: "en" }, it.title)),
      el("p", { class: "orig" }, "Пересказ не заменяет врача: лекарства, гормоны, добавки и процедуры обсуждайте с ним."),
      el("div", { class: "acts" }, done, save, link(it.url, "Открыть оригинал"), share)));
  return box;
}

function cards(items) {
  const q = query.trim().toLowerCase();
  const hit = items.filter(i => (!topic || i.category === topic)
    && (!q || [i.title, i.title_ru, i.gist, i.source_name, JSON.stringify([i.what, i.how, i.results, i.nuances, i.outcome])].join(" ").toLowerCase().includes(q)));
  return hit.length ? hit.map(card) : [el("p", { class: "empty" }, q || topic ? "Ничего не нашлось. Попробуйте другую тему или слово." : "Здесь пока пусто.")];
}

function chips(items, redraw) {
  const has = Object.keys(TOPICS).filter(t => items.some(i => i.category === t));
  if (topic && !has.includes(topic)) topic = "";
  if (has.length < 2) return null;
  const row = el("div", { class: "chips", role: "group", "aria-label": "Темы" });
  for (const t of ["", ...has]) row.append(el("button", { type: "button", "aria-pressed": String(t === topic), "data-t": t,
    onclick: () => { topic = t; row.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.t === t))); redraw(); } },
    t ? TOPICS[t] : "Все темы"));
  return row;
}

// ---------- экраны ----------
async function feed(want) {
  const idx = await json("index.json");
  if (!idx.days.length) return [el("p", { class: "empty" }, "Первый выпуск ещё готовится.")];
  const cur = idx.days.find(d => d.day === want) ?? idx.days[0];
  const { items: all } = await json(`days/${cur.day}.json`);
  const items = [...all].sort((a, b) => LAST.includes(a.category) - LAST.includes(b.category));
  for (const i of items) if (saved.has(i.id)) saved.set(i.id, i);  // пересказ мог обновиться
  store.set("saved", Object.fromEntries(saved));
  const box = el("div");
  const redraw = () => box.replaceChildren(...cards(items));
  redraw();
  const late = (Date.now() - new Date(idx.updated)) / 864e5;
  const fresh = cur === idx.days[0];
  const row = el("div", { class: "days", role: "group", "aria-label": "Выпуски" },
    idx.days.slice(0, 60).map(d => el("a", { href: "#/day/" + d.day, "aria-current": d === cur ? "page" : null },
      d.day === todayISO() ? "Сегодня" : short(d.day))));
  requestAnimationFrame(() => { const a = row.querySelector("[aria-current]"); if (a) row.scrollLeft = a.offsetLeft - 60; });
  return [
    idx.days.length > 1 && row,
    el("h2", {}, long(cur.day)[0].toUpperCase() + long(cur.day).slice(1)),
    el("p", { class: "sub" }, plural(items.length, "исследование", "исследования", "исследований")),
    fresh && late > 2.5 && el("p", { class: "notice" }, `Дайджест не обновлялся ${plural(Math.floor(late), "день", "дня", "дней")}. Проверьте вкладку Actions в репозитории.`),
    fresh && late <= 2.5 && cur.day !== todayISO() && el("p", { class: "notice" }, "Сегодняшнего выпуска пока нет: он выходит утром, если появились новые исследования. Вот последний."),
    chips(items, redraw), box];
}

async function savedView() {
  const box = el("div");
  const items = [...saved.values()].reverse();
  const redraw = () => box.replaceChildren(...cards(items));
  if (!items.length) return [el("h2", {}, "Сохранённое"),
    el("p", { class: "empty" }, "Откройте карточку в ленте и нажмите на сердечко в конце — она появится здесь.")];
  redraw();
  return [el("h2", {}, "Сохранённое"), el("p", { class: "sub" }, "Хранится на этом устройстве."),
    el("input", { class: "find", type: "search", placeholder: "Поиск", "aria-label": "Поиск по сохранённому", value: query,
      oninput: e => { query = e.target.value; redraw(); } }), chips(items, redraw), box];
}

async function sourcesView() {
  const [src, idx] = await Promise.all([json("sources.json"), json("index.json")]);
  const fold = (t, sub, rows, open) => el("details", { class: "fold", open }, el("summary", {}, `${t} — ${rows.length}`),
    sub && el("p", { class: "sub" }, sub), el("ul", { class: "list" }, rows));
  const groups = [...new Set(src.active.map(s => s.group))];
  return [el("h2", {}, "Источники"),
    el("p", { class: "sub" }, "Только рецензируемые журналы из этого списка: статью до публикации проверили независимые учёные. Новые статьи беру из PubMed — базы Национальной медицинской библиотеки США."),
    groups.map((g, n) => fold(g, "", src.active.filter(s => s.group === g).map(s =>
      el("li", {}, el("b", {}, link(s.home, s.name)), el("p", {}, s.about))), n === 0)),
    fold("Темы", "По ним каждый день идёт поиск.", src.topics.map(t => {
      const h = idx.health?.[t.id];
      return el("li", {}, el("b", {}, t.name), el("p", {}, t.about), h && !h.ok && el("p", { class: "bad" }, "В последний раз поиск не удался."));
    })),
    fold("Что не беру", "", src.excluded.map(p => el("li", {}, el("b", {}, p.name), el("p", {}, p.reason + "."))))].flat();
}

let ticket = 0;
async function route(focus = true) {
  const mine = ++ticket, [, a = "", b = ""] = location.hash.split("/");
  const tab = a === "saved" || a === "sources" ? a : "feed";
  document.querySelectorAll(".tabs a").forEach(t => t.dataset.tab === tab ? t.setAttribute("aria-current", "page") : t.removeAttribute("aria-current"));
  if (tab !== "saved") query = "";
  let out;
  try {
    out = await (tab === "saved" ? savedView() : tab === "sources" ? sourcesView() : feed(b));
  } catch {
    out = [el("p", { class: "empty" }, "Не удалось загрузить дайджест. Проверьте интернет и попробуйте ещё раз."),
      el("div", { class: "acts" }, el("button", { type: "button", onclick: () => route() }, "Повторить"))];
  }
  if (mine !== ticket) return;
  view.replaceChildren(...out.filter(Boolean));
  if (focus) { scrollTo(0, 0); view.focus({ preventScroll: true }); }
}
addEventListener("hashchange", () => route());
let hiddenAt = 0;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) hiddenAt = Date.now();
  else if (Date.now() - hiddenAt > 36e5) { cache.clear(); route(false); }  // вернулись через час и больше: берём свежее
});
route(false);

// ---------- установка на телефон ----------
const btn = document.getElementById("install");
let ask;
addEventListener("beforeinstallprompt", e => { e.preventDefault(); ask = e; btn.hidden = false; });
btn.addEventListener("click", async () => { btn.hidden = true; await ask?.prompt(); });
addEventListener("appinstalled", () => { btn.hidden = true; });

// ---------- обновление самого приложения ----------
if ("serviceWorker" in navigator) {
  const had = Boolean(navigator.serviceWorker.controller);
  let stale = false;
  // Перезагружаемся на новую версию, но не посреди чтения открытой статьи.
  const swap = () => { if (stale && (document.hidden || !document.querySelector(".card[open]"))) { stale = false; location.reload(); } };
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (had) { stale = true; swap(); } });
  navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).then(reg => {
    document.addEventListener("visibilitychange", () => { swap(); if (!document.hidden) reg.update().catch(() => {}); });
  }).catch(() => {});
}
