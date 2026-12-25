// Woodlands checkpoint, JB <-> SG. Levels: 0 free, 1 slow, 2 jammed, 3 full.
const DATA = "https://jmc0123.github.io/jb-sg-checkpoint/live.json", PHOTOS = "https://api.data.gov.sg/v1/transport/traffic-images";
const CAMS = "https://onemotoring.lta.gov.sg/content/onemotoring/home/driving/traffic_information/traffic-cameras.html"; // LTA's own page
const DIRS = { w_jb2sg: { name: "JB → SG", cam: "2701" }, w_sg2jb: { name: "SG → JB", cam: "2702" } };
const WORDS = ["顺", "有点慢", "塞", "很塞"], HALF = 1800000, SGT = 8 * 3600000, FULL = { maxWidth: "infinity", maxHeight: "infinity" }, LEFT = { maxWidth: "infinity", frameAlign: "leading" };
const VIEWS = ["自动", "往新加坡", "往 JB"];
const settingsOf = ctx => ctx.settings ?? Object.fromEntries(Object.entries(widget.settings).map(([key, s]) => [key, s.default]));

// One colour for each level, the same in every part: green, lime, amber, red. The ground is a very dark tone of it.
const LEVEL = ["#2DB46B", "#C9E265", "#FFB21A", "#F5313F"], MUTED = "#AEB9C2";
const LOOKS = ["#0C2417", "#1E2410", "#2A1E07", "#300D13", "#1D242B"].map((ground, lv) => ({ ground, ink: "#F3F6F8", gray: MUTED, hero: LEVEL[lv] ?? "#F3F6F8" }));
const system = ({ ground, ink, gray }) => {
  const t = (s, font, weight, o = {}) => Text(String(s), { font, weight, color: ink, lineLimit: 1, ...o });
  return { t, ink, gray, second: (s, font = 13, o = {}) => t(s, font, "regular", { color: gray, ...o }),
    round: (icon, label, action, o) => Button({ action }, Icon(icon, { label, font: 17, color: ink, width: 32, height: 32, ...o })),
    quiet: (label, lv, action, o) => Button({ action }, HStack({ spacing: 6, height: 32, clip: "capsule", padding: { leading: 12, trailing: 16 }, border: { color: { color: ink, opacity: 0.35 }, width: 1 }, ...o }, Icon("swap", { font: 17, weight: "semibold", color: ink }), t(label, 13, "semibold"), WORDS[lv] ? t(WORDS[lv], 13, "bold", { color: LEVEL[lv] }) : null)),
    root: { containerBackground: { linear: [ground, ground] }, tint: ink, color: ink, lineGap: 3, padding: 4, align: "leading", spacing: 0, ...FULL } };
};

// Singapore time, whatever the phone is set to.
const sg = ms => new Date(ms + SGT), slotOf = ms => Math.floor(ms / HALF) * HALF, two = n => String(n).padStart(2, "0");
const clock = ms => two(sg(ms).getUTCHours()) + ":" + two(sg(ms).getUTCMinutes()), dayNo = ms => Math.floor((ms + SGT) / 86400000);
const digit = c => (c >= "0" && c <= "3" ? +c : null);
const when = (ms, now) => (dayNo(ms) > dayNo(now) ? "明天 " : "") + clock(ms);

function dirOf(ctx) {
  const view = VIEWS.indexOf(settingsOf(ctx).defaultView), morning = sg(ctx.now).getUTCHours() < 12;
  const base = view === 1 || (view !== 2 && morning) ? "w_jb2sg" : "w_sg2jb", { flip } = ctx.state;
  // A tap holds until the next noon or midnight, then the usual direction is back.
  return flip === halfDay(ctx.now) ? Object.keys(DIRS).find(k => k !== base) : base;
}
const halfDay = ms => Math.floor((ms + SGT) / 43200000);

// 48 half hours from now on: {at, lv}. The live forecast while it is fresh, else the usual week.
function outlook(ctx, dir) {
  const d = ctx.state.live, r = d?.routes?.[dir], start = slotOf(ctx.now);
  if (!r) return { list: [], tag: ctx.loadError ? "暂时没有数据" : "正在看镜头" };
  const age = ctx.now - Date.parse(d.updated), from = Date.parse(d.from);
  const usual = ms => digit(r.week[((dayNo(ms) + 3) % 7) * 48 + sg(ms).getUTCHours() * 2 + (sg(ms).getUTCMinutes() >= 30 ? 1 : 0)]);
  const list = Array.from({ length: 48 }, (_, k) => {
    const at = start + k * HALF, i = Math.round((at - from) / HALF);
    return { at, lv: (age < 6 * 3600000 && i >= 0 ? digit(r.next[i]) : null) ?? usual(at) };
  });
  const seen = age < 45 * 60000 && r.now !== null;
  if (seen) list[0].lv = r.now;
  return { list, tag: seen ? "现在" : age < 6 * 3600000 && Date.parse(d.from) <= start ? "预计" : "按平时估计" };
}

// "19:30 起有点慢": the first calm hour ahead, or how long the calm lasts.
function advice(list, now) {
  const cur = list[0]?.lv;
  if (cur === undefined || cur === null) return "";
  if (cur <= 1) { const end = list.find(p => p.lv >= 2); return end ? when(end.at, now) + " 起会塞" : "24 小时内都不塞"; }
  const calm = windows(list, 1)[0], less = cur === 3 ? windows(list, 2)[0] : undefined;
  // On a day that stays jammed, an hour that is only a bit better is worth naming too.
  if (less && (!calm || calm.from - less.from > 3 * 3600000)) return when(less.from, now) + " 起好一点";
  return calm ? when(calm.from, now) + " 起" + (calm.lv ? "没那么塞" : "比较顺") : "24 小时内都塞";
}
// Runs of an hour or more at this level or a lower one.
function windows(list, max) {
  const out = [];
  for (let i = 1; i < list.length; i++) {
    let j = i;
    while (j < list.length && list[j].lv !== null && list[j].lv <= max) j++;
    if (j - i >= 2) out.push({ from: list[i].at, to: list[j - 1].at + HALF, lv: list[i].lv });
    i = j;
  }
  return out;
}

// The 4 levels side by side, the one of now lit. It is the key to every colour below it.
function scale(ui, lv, w, words = true) {
  const cell = (w - 9) / 4;
  return HStack({ spacing: 3, width: w, height: words ? 26 : 8 }, ["顺", "慢", "塞", "很塞"].map((s, i) => VStack({ spacing: 2, width: cell, height: words ? 26 : 8 },
    RoundedRectangle({ radius: 3, fill: LEVEL[i], opacity: i === lv ? 1 : 0.3, width: cell, height: 8 }),
    words ? ui.t(s, 13, i === lv ? "bold" : "regular", { color: i === lv ? ui.ink : ui.gray, height: 16 }) : null)));
}

// 12 hours ahead, 1 bar for each half hour, so that the bars turn when the words say so.
function hours(ui, list, w, h) {
  const cell = w / 24, at = k => (list[k] ? clock(list[k].at) : "");
  return VStack({ spacing: 4, width: w }, HStack({ align: "bottom", spacing: 0, height: h }, Array.from({ length: 24 }, (_, k) => { const v = list[k]?.lv ?? null; return VStack({ width: cell, height: h, frameAlign: "bottom" },
    RoundedRectangle({ radius: 2, fill: LEVEL[v] ?? ui.gray, opacity: v === null ? 0.3 : 1, width: cell - 2, height: v === null ? 3 : 8 + (h - 8) * v / 3 })); })),
    HStack({ spacing: 0, width: w }, [0, 8, 16].map(k => ui.second(at(k), 13, { monospacedDigit: true, width: w / 3, frameAlign: "leading" }))));
}

// The usual week: 7 days by 24 hours, in the same colours. Calm hours step back a little, which also tells them apart on a tinted Home Screen.
const FADE = ["A6", "BF", "D9", "FF"];
function week(ui, r, today, w, corner) {
  const at = (d, h) => { const a = digit(r?.week[d * 48 + h * 2]), b = digit(r?.week[d * 48 + h * 2 + 1]); return a === null && b === null ? null : LEVEL[Math.max(a ?? 0, b ?? 0)] + FADE[Math.max(a ?? 0, b ?? 0)]; };
  return VStack({ spacing: 6, ...LEFT }, HStack({ height: corner ? 32 : 18, maxWidth: "infinity" }, ui.t("平时一星期，几点塞", 15, "semibold", LEFT), corner),
    ["一", "二", "三", "四", "五", "六", "日"].map((n, d) => HStack({ spacing: 8 }, ui.t(n, 13, d === today ? "bold" : "regular", { width: 16, color: d === today ? ui.ink : ui.gray }),
      Dots({ data: Array.from({ length: 24 }, (_, h) => at(d, h)), columns: 24, gap: 0.12, shape: "rounded", width: w - 24, height: 11 }))),
    HStack({ spacing: 0, padding: { leading: 24 }, width: w }, ["0 点", "6 点", "12 点", "18 点"].map(s => ui.second(s, 13, { width: (w - 24) / 4, frameAlign: "leading" }))));
}

widget = {
  layout: 2,
  initialState: { live: null, photos: {}, flip: null },
  settings: { defaultView: { title: "默认方向", type: "list", choices: VIEWS, default: "自动" } },
  refreshMinutes: 15,
  async load(ctx) {
    const get = async url => { const r = await fetch(url); if (!r.ok) throw new Error("HTTP " + r.status + " for " + (url === DATA ? "levels" : "photos")); return r.json(); };
    const [live, photos] = await Promise.allSettled([get(DATA), get(PHOTOS)]);
    if (photos.status === "fulfilled") {
      const cams = photos.value.items?.[0]?.cameras ?? [], found = {};
      for (const [dir, { cam }] of Object.entries(DIRS)) { const c = cams.find(x => x.camera_id === cam); if (c?.image?.startsWith("https://images.data.gov.sg/")) found[dir] = { url: c.image, at: Date.parse(c.timestamp) }; }
      ctx.state.photos = found;
    }
    if (live.status === "rejected") throw live.reason;
    if (!live.value.routes) throw new Error("bad levels");
    ctx.state.live = live.value;
  },
  actions: {
    flip(ctx) { ctx.state.flip = ctx.state.flip === halfDay(ctx.now) ? null : halfDay(ctx.now); },
    async refresh(ctx) { await widget.load(ctx); },
  },
  leftOut: { small: ["refresh"] },
  timeline(ctx) { return Array.from({ length: 6 }, (_, i) => ({ at: slotOf(ctx.now) + (i + 1) * HALF + 1000, state: {} })); },
  render(ctx) {
    const f = ctx.family, dir = dirOf(ctx), { list, tag } = outlook(ctx, dir), lv = list[0]?.lv ?? null, look = LOOKS[lv ?? 4], ui = system(look), { t, second, round, quiet } = ui;
    const W = (f === "extraWide" ? (ctx.width - 40 - 32) / 2 : ctx.width - 40), word = WORDS[lv] ?? "没数据", tip = advice(list, ctx.now);
    const today = new Date(ctx.now + SGT).toISOString().slice(0, 10), busy = !!ctx.state.live?.busy?.includes(today);
    const other = Object.keys(DIRS).find(k => k !== dir), back = outlook(ctx, other).list[0]?.lv;
    const hero = font => t(word, font, "bold", { color: look.hero, accentable: true, ...LEFT });
    if (f === "small") return VStack(ui.root,
      HStack({ spacing: 0, height: 32, maxWidth: "infinity", margin: { top: -4 } }, t(DIRS[dir].name, 15, "semibold", LEFT), round("swap", "换方向", "flip", { frameAlign: "trailing" })),
      second(busy ? tag + " · 假期" : tag, 13), hero(28), Spacer({ minLength: 0 }), scale(ui, lv, W, false), Spacer({ minLength: 0 }), t(tip.replace("明天 ", ""), 13, "semibold", { height: 16, ...LEFT }));
    const note = busy ? tag + " · 假期" : tag, long = tip + (busy && tip ? "，假期可能更" + (lv <= 1 ? "早" : "久") : "");
    const swap = quiet(DIRS[other].name, back, "flip", { width: 160 }), reload = round("arrow-clockwise", "更新", "refresh", { frameAlign: "trailing" });
    const head = HStack({ spacing: 8, height: 32, maxWidth: "infinity" }, t(DIRS[dir].name, f === "medium" ? 15 : 17, "semibold", LEFT), swap, f === "extraWide" ? null : reload);
    if (f === "medium") return VStack({ ...ui.root, padding: { top: 0, bottom: 4, horizontal: 4 } }, head, Spacer({ minLength: 4 }),
      HStack({ align: "top", spacing: 16, maxWidth: "infinity" },
        VStack({ align: "leading", spacing: 2, width: 126, height: 88 }, second(note, 15), hero(28), Spacer({ minLength: 0 }), scale(ui, lv, 126)),
        VStack({ align: "leading", spacing: 6, width: W - 142, height: 88 }, t(tip, 13, "semibold", LEFT), Spacer({ minLength: 0 }), hours(ui, list, W - 142, 42))));
    const p = ctx.state.photos?.[dir];
    const photo = h => Link(CAMS, VStack({ align: "leading", spacing: 4, ...LEFT },
      p ? Image(p.url, { mode: "fill", media: true, label: "关卡镜头照片", width: W, height: h, cornerRadius: 12 })
        : ZStack({ width: W, height: h, background: { color: look.ink, opacity: 0.12 }, cornerRadius: 12 }, Icon("camera", { font: 28, label: "没有照片", color: look.gray })),
      HStack({ maxWidth: "infinity" }, second(p ? "镜头 " + clock(p.at) : "暂时没有照片", 13, LEFT), second("来源 LTA · data.gov.sg", 13))));
    const top = VStack({ align: "leading", spacing: 0, maxWidth: "infinity" }, head,
      HStack({ align: "bottom", spacing: 16, maxWidth: "infinity", padding: { top: 6 } }, VStack({ align: "leading", spacing: 2, ...LEFT }, second(note, 15), hero(34)), scale(ui, lv, 132)),
      t(long, 15, "semibold", { padding: { top: 6 }, ...LEFT }));
    const root = { ...ui.root, padding: { top: 0, bottom: 4, horizontal: 4 } }, gap = Spacer({ minLength: 8 });
    if (f === "large") return VStack(root, top, gap, hours(ui, list, W, 44), gap, photo(96));
    const usual = week(ui, ctx.state.live?.routes?.[dir], (dayNo(ctx.now) + 3) % 7, W, f === "extraWide" ? reload : null);
    if (f === "extraWide") return HStack({ ...root, align: "top", spacing: 32 }, VStack({ align: "leading", width: W, maxHeight: "infinity", spacing: 0 }, top, gap, hours(ui, list, W, 44), gap, photo(92)), VStack({ align: "leading", width: W, maxHeight: "infinity", spacing: 0 }, usual, gap));
    return VStack(root, top, gap, hours(ui, list, W, 44), gap, photo(84), gap, usual);
  },
  extraWide: ctx => widget.render(ctx),
  lockScreen: {
    circular: ctx => { const { list } = outlook(ctx, dirOf(ctx)), lv = list[0]?.lv ?? null; return Gauge({ value: lv ?? 0, max: 3, valueLabel: lv === null ? "—" : WORDS[lv].slice(-1), label: DIRS[dirOf(ctx)].name, style: "circularCapacity" }); },
    rectangular: ctx => { const dir = dirOf(ctx), { list } = outlook(ctx, dir), lv = list[0]?.lv ?? null;
      return VStack({ align: "leading", spacing: 0, ...LEFT }, Text(DIRS[dir].name, { font: 15, weight: "semibold", lineLimit: 1 }), Text(WORDS[lv] ?? "没有数据", { font: 15, lineLimit: 1 }), Text(advice(list, ctx.now) || "等镜头", { font: 15, lineLimit: 1, color: "secondary" })); },
    inline: ctx => { const dir = dirOf(ctx), lv = outlook(ctx, dir).list[0]?.lv ?? null; return Text(DIRS[dir].name + " " + (WORDS[lv] ?? "没有数据")); },
  },
};
