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
  const mineCount = $("[data-mine-count]");
  const saveCheck = form.querySelector('input[name="save"]');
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
      mineCount.textContent = String(feed.mine);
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
    RB.countTo(mineCount, feed.mine);
    RB.fillBucket(bucketEl, feed.in_count);
    rev = Math.min(rev, feed.rev - 1); // let the next poll pick up anything else that changed
    setOpen(feed);
    syncKinds(feed.kinds);
    let saveNote = "";
    if (saveCheck && saveCheck.checked) {
      // Signed in: the server saved it with the slip. Guest: keep it in this browser.
      const kept = Saved.remote ? (res.data.saved ? {} : { error: "full" }) : await Saved.add(kind, text);
      saveNote = kept.error ? " Your saved list is full, so it wasn't saved." : " Saved to your list too.";
    }
    RB.toast(toastSlot, label + " dropped in. Nobody can see it until it's drawn." + saveNote, "success");
  });

  /* --- saved slips: the account's list when signed in, else this browser's (D-010) -- */

  const labels = {};
  form.querySelectorAll("[data-kind-chip]").forEach((chip) => {
    labels[chip.dataset.kindChip] = chip.textContent.trim();
  });
  const savedUrl = root.dataset.savedUrl;
  const savedMax = Number(root.dataset.savedMax) || 200;
  const bodyMax = Number(root.dataset.bodyMax) || 280;
  const LOCAL_KEY = "rb-saved";
  const tidy = (text) => text.replace(/\s+/g, " ").trim();
  const fullMsg = "Your saved list is full (" + savedMax + "). Delete some to save more.";

  const Local = {
    read() {
      try {
        const list = JSON.parse(window.localStorage.getItem(LOCAL_KEY) || "[]");
        if (!Array.isArray(list)) return [];
        return list.filter((x) => x && typeof x.id === "string" && labels[x.kind]
          && typeof x.body === "string" && x.body.length > 0 && x.body.length <= bodyMax);
      } catch (err) { return []; }
    },
    write(list) {
      try { window.localStorage.setItem(LOCAL_KEY, JSON.stringify(list)); return true; } catch (err) { return false; }
    },
  };

  const answer = (res) => (res.ok ? { list: res.data.saved } : { error: res.data.error });

  const Saved = savedUrl ? {
    remote: true,
    async list() { return answer(await RB.get(savedUrl)); },
    async add(kind, text) { return answer(await RB.post(savedUrl, { kind: kind, body: text })); },
    async remove(id) { return answer(await RB.post(savedUrl + "/" + id + "/delete")); },
  } : {
    remote: false,
    async list() { return { list: Local.read() }; },
    async add(kind, text) {
      const clean = tidy(text);
      const list = Local.read().filter((x) => x.body !== clean);
      if (list.length >= savedMax) return { error: fullMsg };
      list.unshift({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 7), kind: kind, body: clean });
      if (!Local.write(list)) return { error: "This browser won't keep saved slips (private browsing?)." };
      return { list: list };
    },
    async remove(id) {
      const list = Local.read().filter((x) => x.id !== id);
      Local.write(list);
      return { list: list };
    },
  };

  /* --- bottom sheets ------------------------------------------------------------- */

  function sheetMsg(sheet, text, status) {
    const msg = sheet.querySelector("[data-sheet-msg]");
    msg.hidden = !text;
    msg.className = "alert alert--" + (status || "warning");
    msg.textContent = text || "";
  }

  function wireSheet(dialog) {
    dialog.querySelector("[data-close-sheet]").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (ev) => { // a tap on the backdrop closes it
      if (ev.target !== dialog) return;
      const r = dialog.getBoundingClientRect();
      if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) dialog.close();
    });
  }

  function openSheet(dialog) {
    sheetMsg(dialog, "");
    dialog.showModal();
    if (!RB.reduced) {
      dialog.animate([{ transform: "translateY(32px)", opacity: 0 }, { transform: "none", opacity: 1 }],
        { duration: 240, easing: "cubic-bezier(.2, .8, .2, 1)" });
    }
  }

  function pickButton(item, note) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pick pick--" + item.kind;
    const tag = document.createElement("span");
    tag.className = "tag kind-tag--" + item.kind;
    tag.textContent = labels[item.kind] || item.kind_label || "Slip";
    const text = document.createElement("span");
    text.className = "pick__body";
    text.textContent = item.body;
    btn.append(tag, text);
    if (note) {
      const state = document.createElement("span");
      state.className = "pick__state";
      state.textContent = note;
      btn.append(state);
    }
    return btn;
  }

  function iconButton(icon, label) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn--icon btn--ghost";
    btn.setAttribute("aria-label", label);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#i-" + icon);
    svg.append(use);
    btn.append(svg);
    return btn;
  }

  function flash(el) {
    if (!el || RB.reduced) return;
    el.classList.remove("is-flash");
    void el.offsetWidth;
    el.classList.add("is-flash");
  }

  async function slideOut(el) {
    if (!el || RB.reduced) return;
    await el.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateX(32px)" }],
      { duration: 220, easing: "ease-in", fill: "forwards" }).finished.catch(() => {});
  }

  /* --- "My slips": change or take back what you put in --------------------------- */

  const mineDialog = document.getElementById("mine-sheet");
  const mineSheet = mineDialog.querySelector("[data-mine-sheet]");
  const mineView = mineSheet.querySelector("[data-mine-view]");
  const mineList = mineSheet.querySelector("[data-mine-list]");
  const editForm = mineSheet.querySelector("[data-edit-form]");
  const editBody = editForm.querySelector("[data-edit-body]");
  const editChars = editForm.querySelector("[data-edit-chars]");
  const editSave = editForm.querySelector("[data-edit-save]");
  const editDelete = editForm.querySelector("[data-edit-delete]");
  const slipUrl = root.dataset.slipUrl;
  let mySlips = [];
  let live = true;
  let editing = null;
  let armTimer = null;

  function disarm() {
    clearTimeout(armTimer);
    delete editDelete.dataset.armed;
    editDelete.textContent = "Take it back";
  }

  function renderMine(focusId) {
    mineList.replaceChildren();
    mineSheet.querySelector("[data-mine-empty]").hidden = mySlips.length > 0;
    let focusEl = null;
    mySlips.forEach((s) => {
      const li = document.createElement("li");
      const btn = pickButton(s, s.in ? "In the bucket" : "Drawn");
      if (!s.in) btn.classList.add("is-out");
      btn.dataset.slipId = String(s.id);
      btn.addEventListener("click", () => showEdit(s));
      li.append(btn);
      mineList.append(li);
      if (s.id === focusId) focusEl = btn;
    });
    return focusEl;
  }

  function showList(focusId) {
    editing = null;
    disarm();
    editForm.hidden = true;
    mineView.hidden = false;
    const el = renderMine(focusId);
    if (el) { el.focus(); flash(el); }
  }

  function showEdit(s) {
    editing = s;
    disarm();
    const canChange = s.in && live;
    const enabled = Array.from(form.querySelectorAll('input[name="kind"]:not(:disabled)')).map((i) => i.value);
    editForm.querySelectorAll("[data-kind-chip]").forEach((chip) => {
      const key = chip.dataset.kindChip;
      const on = key === s.kind || (canChange && enabled.indexOf(key) >= 0);
      const input = chip.querySelector("input");
      chip.hidden = !on;
      input.disabled = !on || !canChange;
      input.checked = key === s.kind;
    });
    editBody.value = s.body;
    editBody.readOnly = !canChange;
    editChars.textContent = String(s.body.length);
    editSave.hidden = !canChange;
    editDelete.hidden = !canChange;
    sheetMsg(mineSheet, canChange ? "" : (live
      ? "This one has been drawn, so it stays as it is. You can still save it to your list."
      : "This bucket has ended. You can still save your slips to your list."), "info");
    mineView.hidden = true;
    editForm.hidden = false;
    if (canChange) editBody.focus();
  }

  function useMine(data) {
    mySlips = data.slips;
    live = data.live;
    const feed = data.feed;
    rev = Math.min(rev, feed.rev - 1);
    RB.countTo(inCount, feed.in_count);
    RB.fillBucket(bucketEl, feed.in_count);
    mine.textContent = String(feed.mine);
    mineCount.textContent = String(feed.mine);
    setOpen(feed);
    syncKinds(feed.kinds);
  }

  async function loadMine() {
    const res = await RB.get(root.dataset.mineUrl);
    if (res.status === 403 && res.data.rejoin) { window.location.assign(res.data.rejoin); return false; }
    if (!res.ok) { sheetMsg(mineSheet, res.data.error); return false; }
    useMine(res.data);
    return true;
  }

  editBody.addEventListener("input", () => { editChars.textContent = String(editBody.value.length); });

  editForm.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (!editing) return;
    const id = editing.id;
    editSave.disabled = true;
    editSave.classList.add("btn--loading");
    const res = await RB.post(slipUrl + "/" + id, new FormData(editForm));
    editSave.disabled = false;
    editSave.classList.remove("btn--loading");
    if (!res.ok) {
      if (res.status === 409 && await loadMine()) showList(id);
      sheetMsg(mineSheet, res.data.error);
      return;
    }
    useMine(res.data);
    showList(id);
    sheetMsg(mineSheet, "Changed. It stays secret until it's drawn.", "success");
  });

  editDelete.addEventListener("click", async () => {
    if (!editing) return;
    if (!editDelete.dataset.armed) { // two taps, so a stray one can't lose a slip
      editDelete.dataset.armed = "1";
      editDelete.textContent = "Tap again to take it back";
      armTimer = setTimeout(disarm, 3500);
      return;
    }
    const id = editing.id;
    disarm();
    editDelete.disabled = true;
    const res = await RB.post(slipUrl + "/" + id + "/delete");
    editDelete.disabled = false;
    if (!res.ok) {
      if (await loadMine()) showList();
      sheetMsg(mineSheet, res.data.error);
      return;
    }
    showList();
    await slideOut(mineList.querySelector('[data-slip-id="' + id + '"]'));
    useMine(res.data);
    showList();
    sheetMsg(mineSheet, "Taken back out of the bucket.", "success");
  });

  editForm.querySelector("[data-edit-back]").addEventListener("click", () => {
    const id = editing ? editing.id : null;
    sheetMsg(mineSheet, "");
    showList(id);
  });

  editForm.querySelector("[data-edit-keep]").addEventListener("click", async () => {
    const checked = editForm.querySelector('input[name="kind"]:checked');
    const text = tidy(editBody.value);
    if (!checked || !text) return;
    const kept = await Saved.add(checked.value, text);
    sheetMsg(mineSheet, kept.error || "Saved to your list.", kept.error ? "warning" : "success");
  });

  /* --- saved list: tap one to put it in the slip box ----------------------------- */

  const savedDialog = document.getElementById("saved-sheet");
  const savedSheet = savedDialog.querySelector("[data-saved-sheet]");
  const savedList = savedSheet.querySelector("[data-saved-list]");

  function kindOn(kind) {
    return form.querySelector('input[name="kind"][value="' + kind + '"]:not(:disabled)') !== null;
  }

  function renderSaved(list) {
    savedList.replaceChildren();
    savedSheet.querySelector("[data-saved-empty]").hidden = list.length > 0;
    list.forEach((item) => {
      const li = document.createElement("li");
      const off = !kindOn(item.kind);
      const pick = pickButton(item, off ? "Turned off here: you'll pick another kind" : null);
      pick.addEventListener("click", () => useSaved(item, off));
      const del = iconButton("x", "Delete from your list");
      del.addEventListener("click", async () => {
        del.disabled = true;
        const kept = await Saved.remove(item.id);
        if (kept.error) { del.disabled = false; sheetMsg(savedSheet, kept.error); return; }
        await slideOut(li);
        renderSaved(kept.list);
      });
      li.append(pick, del);
      savedList.append(li);
    });
  }

  function useSaved(item, off) {
    if (!off) {
      const radio = form.querySelector('input[name="kind"][value="' + item.kind + '"]');
      if (radio) radio.checked = true;
    }
    body.value = item.body;
    chars.textContent = String(item.body.length);
    savedDialog.close();
    body.focus();
    flash(body);
    if (off) RB.toast(toastSlot, "The host turned " + (labels[item.kind] || "that kind") + " off. Pick another kind.", "warning");
  }

  wireSheet(mineDialog);
  wireSheet(savedDialog);
  const openMine = $("[data-open-mine]");
  const openSaved = form.querySelector("[data-open-saved]");
  openMine.hidden = false;
  openSaved.hidden = false;
  openMine.addEventListener("click", async () => {
    mySlips = [];
    showList();
    openSheet(mineDialog);
    if (await loadMine()) showList();
  });
  openSaved.addEventListener("click", async () => {
    renderSaved([]);
    savedSheet.querySelector("[data-saved-empty]").hidden = true;
    openSheet(savedDialog);
    const got = await Saved.list();
    if (got.error) { sheetMsg(savedSheet, got.error); return; }
    renderSaved(got.list);
  });
})();
