/*
 * The phone screen: the slip folds up and drops into the bucket, then the page keeps up
 * with what the host draws. Without JS the form posts normally.
 */
(function () {
  "use strict";
  const RB = window.RB;
  const root = document.querySelector("[data-play]");
  if (!root || !RB) return;

  const $ = (sel) => root.querySelector(sel);
  const form = $("[data-slip-form]");
  const body = $("[data-slip-body]");
  const chars = $("[data-chars]");
  const dropBtn = $("[data-drop]");
  const bucketEl = root.querySelector(".play__bucket [data-bucket]");
  const fx = $("[data-fx]");
  const toastSlot = $("[data-toast-slot]");
  const inCount = $("[data-in-count]");
  const mine = $("[data-mine]");
  const feedUrl = root.dataset.feedUrl;

  const init = RB.readJson("play-feed") || {};
  let rev = init.rev || 0;
  let open = Boolean(init.open);
  let shownDraw = init.current ? init.current.draw_id : null;
  let busy = false;

  RB.fillBucket(bucketEl, init.in_count || 0);

  body.addEventListener("input", () => { chars.textContent = String(body.value.length); });

  /* --- state from the server ---------------------------------------------------- */

  function setOpen(feed) {
    open = feed.open;
    $("[data-closed]").hidden = open;
    $("[data-closed-text]").textContent = feed.status !== "live" ? "This bucket has ended."
      : "The host paused new slips.";
    dropBtn.disabled = !open || busy;
  }

  function showNow(d) {
    const card = $("[data-now-card]");
    const wait = $("[data-now-wait]");
    if (!d) {
      shownDraw = null;
      card.hidden = true;
      wait.hidden = false;
      return;
    }
    if (d.draw_id === shownDraw) return;
    shownDraw = d.draw_id;
    const kind = $("[data-now-kind]");
    kind.className = "tag kind-tag--" + d.kind;
    kind.textContent = d.kind_label;
    wait.hidden = true;
    card.hidden = false;
    card.className = "now__card now__card--" + d.kind;
    if (!RB.reduced) {
      void card.offsetWidth;
      card.classList.add("is-flip");
      if (navigator.vibrate) navigator.vibrate(30);
    }
    RB.decode($("[data-now-body]"), d.body, 700);
  }

  /* Show only the kinds the host has turned on; keep a valid one selected. */
  function syncKinds(kinds) {
    if (!kinds) return;
    let lostChoice = false;
    form.querySelectorAll("[data-kind-chip]").forEach((chip) => {
      const on = kinds.indexOf(chip.dataset.kindChip) >= 0;
      const input = chip.querySelector("input");
      chip.hidden = !on;
      input.disabled = !on;
      if (!on && input.checked) { input.checked = false; lostChoice = true; }
    });
    if (lostChoice || !form.querySelector('input[name="kind"]:checked')) {
      const first = form.querySelector('input[name="kind"]:not(:disabled)');
      if (first) first.checked = true;
    }
  }

  function apply(feed) {
    if (feed.unchanged) return;
    rev = feed.rev;
    syncKinds(feed.kinds);
    if (!busy) {
      RB.countTo(inCount, feed.in_count);
      RB.fillBucket(bucketEl, feed.in_count);
      mine.textContent = String(feed.mine);
    }
    setOpen(feed);
    showNow(feed.current);
  }

  // Server-rendered draw is already on screen.
  if (init.current) {
    const kind = $("[data-now-kind]");
    kind.className = "tag kind-tag--" + init.current.kind;
    $("[data-now-card]").classList.add("now__card--" + init.current.kind);
  }

  RB.poll(async () => {
    const res = await RB.get(feedUrl + "?rev=" + rev);
    if (res.status === 403 && res.data.rejoin) { window.location.assign(res.data.rejoin); return false; }
    if (res.status === 404) return false;
    if (!res.ok) throw new Error("poll failed");
    apply(res.data);
    return true;
  }, 2500);

  /* --- dropping a slip in -------------------------------------------------------- */

  function paperFor(kind, label, text) {
    const r = body.getBoundingClientRect();
    const slip = document.createElement("div");
    slip.className = "paper-slip paper-slip--" + kind;
    const tag = document.createElement("span");
    tag.className = "paper-slip__kind";
    tag.textContent = label;
    const p = document.createElement("span");
    p.className = "paper-slip__text";
    p.textContent = text.length > 140 ? text.slice(0, 139) + "…" : text;
    slip.append(tag, p);
    slip.style.setProperty("left", r.left + "px");
    slip.style.setProperty("top", r.top + "px");
    slip.style.setProperty("width", r.width + "px");
    slip.style.setProperty("height", r.height + "px");
    fx.appendChild(slip);
    return slip;
  }

  async function bringBucketIntoView() {
    const r = bucketEl.getBoundingClientRect();
    if (r.top >= 0 && r.bottom <= window.innerHeight) return;
    bucketEl.scrollIntoView({ block: "center", behavior: RB.reduced ? "auto" : "smooth" });
    await RB.wait(380);
  }

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (busy || !open) return;
    const text = body.value.trim();
    if (!text) { body.focus(); return; }
    const checked = form.querySelector('input[name="kind"]:checked');
    const kind = checked ? checked.value : "rule";
    const label = checked ? checked.nextElementSibling.textContent : "Slip";
    busy = true;
    dropBtn.disabled = true;
    dropBtn.classList.add("btn--loading");

    const request = RB.post(form.action, new FormData(form));
    let slip = null;
    let fold = Promise.resolve();
    if (!RB.reduced) {
      body.blur();
      slip = paperFor(kind, label, text);
      body.classList.add("is-emptied");
      fold = slip.animate([
        { transform: "none" },
        { transform: "translateY(-16px) rotate(-2deg) scale(1.03)", offset: 0.3 },
        { transform: "translateY(0) scale(.62, .2)" },
      ], { duration: 520, easing: "cubic-bezier(.2, .8, .2, 1)", fill: "forwards" }).finished.catch(() => {});
    }
    const [res] = await Promise.all([request, fold]);
    dropBtn.classList.remove("btn--loading");

    if (!res.ok) {
      if (slip) {
        await slip.animate([
          { transform: "translateY(0) scale(.62, .2)" },
          { transform: "none", offset: 0.5 },
          { transform: "translateX(-10px)", offset: 0.65 },
          { transform: "translateX(10px)", offset: 0.8 },
          { transform: "none", opacity: 0 },
        ], { duration: 600, fill: "forwards" }).finished.catch(() => {});
        slip.remove();
      }
      body.classList.remove("is-emptied");
      RB.toast(toastSlot, res.data.error, "warning");
      if (res.status === 403 && res.data.rejoin) window.location.assign(res.data.rejoin);
      busy = false;
      dropBtn.disabled = !open;
      return;
    }

    body.value = "";
    chars.textContent = "0";
    body.classList.remove("is-emptied");
    if (slip) {
      await bringBucketIntoView();
      const from = RB.center(slip);
      const m = RB.mouth(bucketEl);
      const dx = m.x - from.x;
      const dy = m.y - from.y;
      await slip.animate([
        { transform: "translate(0, 0) scale(.62, .2) rotate(0)" },
        { transform: "translate(" + dx * 0.55 + "px, " + (Math.min(dy, 0) * 0.5 - 70) + "px) scale(.3) rotate(160deg)", offset: 0.45 },
        { transform: "translate(" + dx + "px, " + (dy - 14) + "px) scale(.16) rotate(340deg)", offset: 0.85, opacity: 1 },
        { transform: "translate(" + dx + "px, " + (dy + 30) + "px) scale(.08) rotate(360deg)", opacity: 0 },
      ], { duration: 820, easing: "cubic-bezier(.5, 0, .3, 1)", fill: "forwards" }).finished.catch(() => {});
      slip.remove();
      RB.gulp(bucketEl);
      RB.burst(fx, m.x, m.y, { up: true, count: 20, spread: 90, kind: kind });
      if (navigator.vibrate) navigator.vibrate([12, 40, 18]);
    }
    const feed = res.data.feed;
    busy = false;
    RB.countTo(inCount, feed.in_count);
    RB.countTo(mine, feed.mine);
    RB.fillBucket(bucketEl, feed.in_count);
    rev = Math.min(rev, feed.rev - 1); // let the next poll pick up anything else that changed
    setOpen(feed);
    syncKinds(feed.kinds);
    RB.toast(toastSlot, label + " dropped in. Nobody can see it until it's drawn.", "success");
  });
})();
