/*
 * The host's big screen: polls the bucket, flies new slips into it, and plays the draw.
 * Slip text arrives only in a draw response (or the current draw in the state).
 */
(function () {
  "use strict";
  const RB = window.RB;
  const root = document.querySelector("[data-stage]");
  if (!root || !RB) return;

  const $ = (sel) => root.querySelector(sel);
  const $$ = (sel) => Array.from(root.querySelectorAll(sel));
  const urls = {
    state: root.dataset.stateUrl,
    draw: root.dataset.drawUrl,
    dismiss: root.dataset.dismissUrl,
    accepting: root.dataset.acceptingUrl,
    putBack: (id) => root.dataset.returnUrl.replace(/\/0\/return$/, "/" + id + "/return"),
  };

  const bucketEl = $("[data-bucket]");
  const fx = $("[data-fx]");
  const drawBtn = $("[data-draw]");
  const inCount = $("[data-in-count]");
  const inWord = $("[data-in-word]");
  const feed = $("[data-feed]");
  const feedEmpty = $("[data-feed-empty]");
  const toastSlot = $("[data-toast-slot]");
  const reveal = $("[data-reveal]");
  const card = $("[data-reveal-card]");
  const acceptBtn = $("[data-accepting]");

  const init = RB.readJson("stage-state") || {};
  let rev = init.rev || 0;
  let lastSlip = init.last_slip_id || 0;
  let live = init.status === "live";
  let current = init.current || null; // the draw on screen
  let kindFilter = "";
  let busy = false;
  let inFlight = 0;
  let pendingCounts = null;
  let shownIn = (init.counts && init.counts.in) || 0;
  let pile = RB.pileKinds((init.counts && init.counts.by_kind) || {});
  let enabledKinds = init.kinds || [];

  /* --- counts, roster, status ----------------------------------------------- */

  function setIn(n) {
    RB.countTo(inCount, n);
    inWord.textContent = n === 1 ? "slip in the bucket" : "slips in the bucket";
  }

  function renderCounts(c) {
    shownIn = c.in;
    pile = RB.pileKinds(c.by_kind);
    setIn(c.in);
    RB.fillBucket(bucketEl, c.in, pile);
    $$("[data-kind-count]").forEach((el) => {
      const k = el.getAttribute("data-kind-count");
      const n = k ? c.by_kind[k] || 0 : c.in;
      el.textContent = String(n);
      const chip = el.closest(".kind-chip");
      if (!k) return;
      chip.disabled = n === 0;
      // A kind that's turned off stays visible while slips of it are still in the bucket.
      chip.hidden = enabledKinds.indexOf(k) < 0 && n === 0;
      if (chip.hidden && kindFilter === k) selectFilter(root.querySelector('.kind-filter [data-kind=""]'));
    });
    $("[data-player-count]").textContent = String(c.players);
    $("[data-player-word]").textContent = c.players === 1 ? "player" : "players";
  }

  function renderRoster(names) {
    const list = $("[data-roster]");
    const seen = new Set(Array.from(list.children).map((li) => li.textContent));
    list.replaceChildren();
    names.forEach((name) => {
      const li = document.createElement("li");
      li.textContent = name;
      if (!seen.has(name)) li.classList.add("is-new");
      list.appendChild(li);
    });
  }

  function renderStatus(state) {
    live = state.status === "live";
    drawBtn.disabled = !live;
    const pill = $("[data-live]");
    pill.replaceChildren();
    const span = document.createElement("span");
    span.className = "pill " + (live ? "pill--success" : "pill--danger");
    span.textContent = live ? "Live" : "Ended";
    pill.appendChild(span);
    $("[data-paused]").hidden = !live || state.accepting;
    setAcceptButton(state.accepting);
    $("[data-title]").textContent = state.title;
  }

  function setAcceptButton(accepting) {
    acceptBtn.dataset.accepting = accepting ? "1" : "0";
    acceptBtn.replaceChildren();
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", accepting ? "#i-pause" : "#i-play");
    svg.appendChild(use);
    acceptBtn.append(svg, accepting ? "Pause submissions" : "Resume submissions");
  }

  /* --- activity feed ---------------------------------------------------------- */

  function feedItem(kind, label, text) {
    feedEmpty.hidden = true;
    const li = document.createElement("li");
    li.className = "feed__item";
    const tag = document.createElement("span");
    tag.className = "tag kind-tag--" + kind;
    tag.textContent = label;
    const msg = document.createElement("span");
    msg.className = "feed__text";
    msg.textContent = text;
    const time = document.createElement("time");
    time.className = "mono";
    time.textContent = new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    li.append(tag, msg, time);
    feed.prepend(li);
    while (feed.children.length > 30) feed.lastChild.remove();
  }

  /* --- arrivals: a slip flies in from the top and drops into the bucket --------- */

  async function fly(a) {
    const who = a.author ? a.author : "Someone";
    if (RB.reduced || document.hidden) { // hidden tabs pause animations: don't queue them up
      feedItem(a.kind, a.kind_label, who + " added a slip");
      if (inFlight === 0 && pendingCounts) { renderCounts(pendingCounts); pendingCounts = null; }
      return;
    }
    inFlight += 1;
    const m = RB.mouth(bucketEl);
    const el = document.createElement("div");
    el.className = "fly-slip fly-slip--" + a.kind;
    const tag = document.createElement("span");
    tag.className = "fly-slip__kind";
    tag.textContent = a.kind_label;
    const by = document.createElement("span");
    by.className = "fly-slip__by";
    by.textContent = who;
    el.append(tag, by);
    fx.appendChild(el);
    const sx = window.innerWidth * (0.2 + Math.random() * 0.6);
    const sy = -80;
    const px = (sx + m.x) / 2 + (Math.random() - 0.5) * 200;
    const py = Math.max(60, m.y - 260);
    const spin = (Math.random() - 0.5) * 40;
    const at = (x, y, rot, s) => "translate(" + x + "px, " + y + "px) translate(-50%, -50%) rotate(" + rot + "deg) scale(" + s + ")";
    const anim = el.animate([
      { transform: at(sx, sy, spin, 1.15), opacity: 0 },
      { transform: at(px, py, -spin / 2, 1.2), opacity: 1, offset: 0.45 },
      { transform: at(m.x, m.y - 30, 0, 0.8), opacity: 1, offset: 0.8 },
      { transform: at(m.x, m.y + 50, 0, 0.25), opacity: 0 },
    ], { duration: 1400, easing: "cubic-bezier(.45, .05, .35, 1)", fill: "forwards" });
    await anim.finished.catch(() => {});
    el.remove();
    RB.gulp(bucketEl);
    RB.burst(fx, m.x, m.y, { up: true, count: 22, spread: m.w * 0.35, kind: a.kind });
    pile.push(a.kind);
    shownIn += 1;
    setIn(shownIn);
    RB.fillBucket(bucketEl, shownIn, pile);
    feedItem(a.kind, a.kind_label, who + " added a slip");
    inFlight -= 1;
    if (inFlight === 0 && pendingCounts) { renderCounts(pendingCounts); pendingCounts = null; }
  }

  async function arrive(list) {
    for (const a of list) {
      fly(a);
      await RB.wait(450);
    }
  }

  /* --- the draw ---------------------------------------------------------------- */

  const isOpen = () => !reveal.hidden;

  function fillCard(d) {
    const kind = $("[data-reveal-kind]");
    kind.className = "tag reveal__kind kind-tag--" + d.kind;
    kind.textContent = d.kind_label;
    $("[data-reveal-number]").textContent = "Draw #" + d.number;
    $("[data-reveal-author]").textContent = d.author ? "from " + d.author : "";
    $("[data-put-back]").hidden = d.in_bucket;
    card.className = "reveal__card reveal__card--" + d.kind;
    const body = $("[data-reveal-body]");
    body.className = "reveal__body" + (d.body.length > 140 ? " reveal__body--lg" : d.body.length > 60 ? " reveal__body--md" : "");
  }

  async function showReveal(d, quick) {
    current = d;
    fillCard(d);
    const body = $("[data-reveal-body]");
    reveal.hidden = false;
    document.body.classList.add("has-reveal");
    if (quick || RB.reduced) {
      body.textContent = d.body;
      card.classList.add("is-shown");
      $("[data-draw-again]").focus();
      return;
    }
    body.textContent = "";
    reveal.classList.add("is-entering");
    // A folded slip rises out of the bucket and flies to the middle of the screen.
    const m = RB.mouth(bucketEl);
    const slip = document.createElement("div");
    slip.className = "fly-slip fly-slip--" + d.kind + " fly-slip--folded";
    fx.appendChild(slip);
    const cx = window.innerWidth / 2;
    const cy = window.innerHeight / 2;
    const at = (x, y, rot, s) => "translate(" + x + "px, " + y + "px) translate(-50%, -50%) rotate(" + rot + "deg) scale(" + s + ")";
    const rise = slip.animate([
      { transform: at(m.x, m.y + 40, 0, 0.4), opacity: 0 },
      { transform: at(m.x, m.y - 110, -14, 1), opacity: 1, offset: 0.45 },
      { transform: at(cx, cy, 540, 2.2), opacity: 1 },
    ], { duration: 1000, easing: "cubic-bezier(.6, 0, .2, 1)", fill: "forwards" });
    await rise.finished.catch(() => {});
    slip.remove();
    reveal.classList.remove("is-entering");
    card.classList.add("is-shown", "is-unfolding");
    RB.burst(fx, cx, cy, { count: 56, spread: Math.min(window.innerWidth, 1200) * 0.45, size: 8, kind: d.kind });
    await RB.wait(420);
    await RB.decode(body, d.body);
    card.classList.remove("is-unfolding");
    $("[data-draw-again]").focus();
  }

  async function hideReveal() {
    if (!isOpen()) return;
    card.classList.add("is-leaving");
    await RB.wait(260);
    card.classList.remove("is-leaving", "is-shown", "is-unfolding");
    reveal.hidden = true;
    document.body.classList.remove("has-reveal");
    drawBtn.focus();
  }

  async function closeReveal() {
    if (!isOpen() || busy) return;
    current = null;
    hideReveal();
    const res = await RB.post(urls.dismiss);
    if (!res.ok) RB.toast(toastSlot, res.data.error, "warning");
  }

  async function putBack() {
    if (!isOpen() || busy || !current || current.in_bucket) return;
    busy = true;
    const res = await RB.post(urls.putBack(current.slip_id));
    busy = false;
    if (!res.ok) { RB.toast(toastSlot, res.data.error || "That slip is gone.", "warning"); return; }
    const kind = current.kind;
    current = null;
    await hideReveal();
    const m = RB.mouth(bucketEl);
    RB.gulp(bucketEl);
    RB.burst(fx, m.x, m.y, { up: true, count: 14, spread: m.w * 0.3, kind: kind });
    RB.toast(toastSlot, "Back in the bucket.", "info");
  }

  async function draw() {
    if (busy || !live) return;
    busy = true;
    drawBtn.disabled = true;
    if (isOpen()) await hideReveal();
    bucketEl.classList.add("is-drawing");
    const fields = kindFilter ? { kind: kindFilter } : {};
    const [res] = await Promise.all([RB.post(urls.draw, fields), RB.wait(1200)]);
    bucketEl.classList.remove("is-drawing");
    if (!res.ok) {
      RB.toast(toastSlot, res.data.error, "warning");
      busy = false;
      drawBtn.disabled = !live;
      return;
    }
    const d = res.data.draw;
    if (!d.in_bucket) {
      shownIn = Math.max(0, shownIn - 1);
      setIn(shownIn);
      const i = pile.lastIndexOf(d.kind);
      if (i >= 0) pile.splice(i, 1);
      RB.fillBucket(bucketEl, shownIn, pile);
    }
    feedItem(d.kind, d.kind_label, "Drew slip #" + d.number);
    await showReveal(d, false);
    busy = false;
    drawBtn.disabled = !live;
  }

  /* --- polling ----------------------------------------------------------------- */

  function apply(state) {
    if (state.unchanged) return;
    rev = state.rev;
    enabledKinds = state.kinds || enabledKinds;
    renderStatus(state);
    renderRoster(state.players);
    if (state.arrivals.length) {
      pendingCounts = state.counts;
      lastSlip = state.last_slip_id;
      arrive(state.arrivals);
    } else {
      lastSlip = Math.max(lastSlip, state.last_slip_id);
      if (inFlight === 0) renderCounts(state.counts); else pendingCounts = state.counts;
    }
    if (busy) return;
    const now = state.current;
    if (!now) {
      if (isOpen()) { current = null; hideReveal(); }
    } else if (!current || now.draw_id !== current.draw_id) {
      showReveal(now, true); // drawn or changed from another tab
    } else {
      current.in_bucket = now.in_bucket;
      $("[data-put-back]").hidden = now.in_bucket;
    }
  }

  RB.poll(async () => {
    const res = await RB.get(urls.state + "?rev=" + rev + "&after=" + lastSlip);
    if (res.status === 404 || res.status === 401) {
      RB.toast(toastSlot, "This bucket is no longer available.", "danger");
      return false;
    }
    if (!res.ok) throw new Error("poll failed");
    apply(res.data);
    return true;
  }, 1500);

  /* --- controls ------------------------------------------------------------------ */

  drawBtn.addEventListener("click", draw);
  $("[data-draw-again]").addEventListener("click", draw);
  $("[data-put-back]").addEventListener("click", putBack);
  $$("[data-reveal-close]").forEach((el) => el.addEventListener("click", closeReveal));

  function selectFilter(chip) {
    kindFilter = chip.dataset.kind || "";
    $$(".kind-filter .kind-chip").forEach((c) => c.setAttribute("aria-checked", String(c === chip)));
    const label = chip.firstChild.textContent.trim().toLowerCase();
    drawBtn.lastChild.textContent = !kindFilter ? "Draw a slip"
      : kindFilter === "other" ? "Draw an other slip" : "Draw a " + label;
  }
  $$(".kind-filter .kind-chip").forEach((chip) => {
    chip.addEventListener("click", () => selectFilter(chip));
  });

  acceptBtn.addEventListener("click", async () => {
    const next = acceptBtn.dataset.accepting === "1" ? "0" : "1";
    const res = await RB.post(urls.accepting, { accepting: next });
    if (!res.ok) { RB.toast(toastSlot, res.data.error, "warning"); return; }
    setAcceptButton(res.data.accepting);
    $("[data-paused]").hidden = res.data.accepting || !live;
    RB.toast(toastSlot, res.data.accepting ? "Taking new slips again." : "New slips paused.", "info");
  });

  function toggleFullscreen() {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (document.documentElement.requestFullscreen) document.documentElement.requestFullscreen().catch(() => {});
  }
  $("[data-fullscreen]").addEventListener("click", toggleFullscreen);
  document.addEventListener("fullscreenchange", () => {
    document.body.classList.toggle("is-fullscreen", Boolean(document.fullscreenElement));
  });

  document.addEventListener("keydown", (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const t = ev.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    if (ev.key === " " || ev.code === "Space") {
      if (t && t.tagName === "BUTTON" && t !== drawBtn) return; // let Space press that button
      ev.preventDefault();
      draw();
    } else if (ev.key === "Escape") {
      closeReveal();
    } else if (ev.key === "b" || ev.key === "B") {
      putBack();
    } else if (ev.key === "f" || ev.key === "F") {
      toggleFullscreen();
    }
  });

  // First paint: the pile, and the slip on screen if the page was reloaded mid-reveal.
  if (init.counts) renderCounts(init.counts);
  if (current) showReveal(current, true);
})();
