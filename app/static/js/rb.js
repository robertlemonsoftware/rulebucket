/*
 * Rule Bucket shared helpers: JSON fetch with CSRF, a polite poller, the bucket's slip
 * pile, particle bursts and the "decode" text effect. User text is only ever set with
 * textContent. Every animation checks RB.reduced and skips straight to the end state.
 */
(function () {
  "use strict";

  const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  const meta = document.querySelector('meta[name="csrf-token"]');
  const csrf = meta ? meta.getAttribute("content") : "";

  const RB = {
    get reduced() { return motionQuery.matches; },

    wait(ms) { return new Promise((resolve) => setTimeout(resolve, RB.reduced ? 0 : ms)); },

    async request(url, options) {
      const opts = Object.assign({ credentials: "same-origin", headers: {} }, options || {});
      opts.headers = Object.assign({ Accept: "application/json" }, opts.headers);
      let resp;
      try {
        resp = await fetch(url, opts);
      } catch (err) {
        return { ok: false, status: 0, data: { error: "Can't reach the server. Check your connection." } };
      }
      let data = {};
      try { data = await resp.json(); } catch (err) { data = {}; }
      if (!resp.ok && !data.error) {
        data.error = resp.status === 400 ? "That didn't go through. Reload the page and try again."
          : "Something went wrong. Try again.";
      }
      return { ok: resp.ok, status: resp.status, data: data };
    },

    get(url) { return RB.request(url, { method: "GET", cache: "no-store" }); },

    post(url, fields) {
      return RB.request(url, {
        method: "POST",
        headers: { "X-CSRFToken": csrf, "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams(fields || {}).toString(),
      });
    },

    /* Calls `tick` every `every` ms (four times slower while the tab is hidden), backing
       off after errors. `tick` returns false to stop. */
    poll(tick, every) {
      let failures = 0;
      let timer = null;
      const run = async () => {
        let result;
        try { result = await tick(); failures = 0; } catch (err) { failures += 1; }
        if (result === false) return;
        const base = document.hidden ? every * 4 : every;
        timer = setTimeout(run, Math.min(base * Math.pow(2, failures), 30000));
      };
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden && timer) { clearTimeout(timer); run(); }
      });
      timer = setTimeout(run, every);
    },

    readJson(id) {
      const el = document.getElementById(id);
      try { return el ? JSON.parse(el.textContent) : null; } catch (err) { return null; }
    },

    center(el) {
      const r = el.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height, top: r.top };
    },

    /* Where slips enter a bucket: the middle of its rim, in viewport pixels. */
    mouth(bucketEl) {
      const svg = bucketEl.querySelector("svg");
      const r = svg.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height * (42 / 230), w: r.width };
    },

    /* Sparks flying out from (x, y), in a fixed layer. */
    burst(layer, x, y, opts) {
      if (RB.reduced || !layer) return;
      const o = Object.assign({ count: 18, spread: 120, kind: "", size: 6, up: false }, opts || {});
      for (let i = 0; i < o.count; i += 1) {
        const s = document.createElement("span");
        s.className = "spark" + (o.kind ? " spark--" + o.kind : "");
        const angle = o.up ? (-Math.PI / 2) + (Math.random() - 0.5) * Math.PI * 0.9 : Math.random() * Math.PI * 2;
        const dist = o.spread * (0.45 + Math.random() * 0.55);
        const dx = Math.cos(angle) * dist;
        const dy = Math.sin(angle) * dist;
        const size = o.size * (0.5 + Math.random());
        s.style.setProperty("width", size + "px");
        s.style.setProperty("height", size + "px");
        s.style.setProperty("left", x + "px");
        s.style.setProperty("top", y + "px");
        layer.appendChild(s);
        const anim = s.animate([
          { transform: "translate(-50%, -50%) scale(1)", opacity: 1 },
          { transform: "translate(calc(-50% + " + dx + "px), calc(-50% + " + dy + "px)) scale(.2) rotate(" + (Math.random() * 360) + "deg)", opacity: 0 },
        ], { duration: 650 + Math.random() * 500, easing: "cubic-bezier(.2, .8, .2, 1)", fill: "forwards" });
        anim.onfinish = () => s.remove();
      }
    },

    /* Ripple ring + squash on the bucket when something lands in it. */
    gulp(bucketEl) {
      if (!bucketEl || RB.reduced) return;
      bucketEl.classList.remove("is-gulp");
      void bucketEl.offsetWidth; // restart the CSS animation
      bucketEl.classList.add("is-gulp");
    },

    /* Text that resolves from random glyphs, left to right. */
    decode(el, text, duration) {
      if (RB.reduced) { el.textContent = text; return Promise.resolve(); }
      const glyphs = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&*+=<>/\\";
      const total = duration || Math.min(1500, 450 + text.length * 9);
      const start = performance.now();
      return new Promise((resolve) => {
        const frame = (now) => {
          const p = Math.min(1, (now - start) / total);
          const fixed = Math.floor(text.length * p);
          let out = text.slice(0, fixed);
          for (let i = fixed; i < text.length; i += 1) {
            const ch = text[i];
            out += ch === " " ? " " : glyphs[(Math.random() * glyphs.length) | 0];
          }
          el.textContent = out;
          if (p < 1) requestAnimationFrame(frame); else { el.textContent = text; resolve(); }
        };
        requestAnimationFrame(frame);
      });
    },

    /* Counts a number up or down to `to`. */
    countTo(el, to) {
      const from = parseInt(el.textContent, 10) || 0;
      if (from === to || RB.reduced) { el.textContent = String(to); return; }
      el.classList.remove("is-bump");
      void el.offsetWidth;
      el.classList.add("is-bump");
      const start = performance.now();
      const dur = 420;
      const frame = (now) => {
        const p = Math.min(1, (now - start) / dur);
        el.textContent = String(Math.round(from + (to - from) * p));
        if (p < 1) requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    },

    toast(slot, message, status) {
      if (!slot) return;
      const t = document.createElement("div");
      t.className = "toast toast--" + (status || "success");
      t.setAttribute("role", "status");
      t.textContent = message;
      slot.replaceChildren(t);
      setTimeout(() => t.remove(), 4200);
    },
  };

  /* --- the slip pile inside a bucket ------------------------------------------- */

  const SVG_NS = "http://www.w3.org/2000/svg";
  const KIND_ORDER = ["rule", "consequence", "question", "dare", "other"];
  const MAX_SHOWN = 42;

  // Fixed pseudo-random layout so the pile doesn't jump around between updates.
  function slot(i) {
    const seed = Math.sin(i * 12.9898 + 4.1414) * 43758.5453;
    const r = seed - Math.floor(seed);
    const row = Math.floor(i / 7);
    const col = i % 7;
    const y = 192 - row * 15 - r * 6;
    const half = 64 + row * 3.2; // the bucket widens towards the top
    const x = 120 - half + (col + 0.5) * (half * 2 / 7) + (r - 0.5) * 10;
    return { x: x, y: y, rot: (r - 0.5) * 70 };
  }

  RB.fillBucket = function (bucketEl, count, kinds) {
    const g = bucketEl && bucketEl.querySelector("[data-bucket-slips]");
    if (!g) return;
    const shown = Math.min(count, MAX_SHOWN);
    while (g.children.length > shown) g.lastChild.remove();
    for (let i = g.children.length; i < shown; i += 1) {
      const p = slot(i);
      const kind = kinds && kinds[i] ? kinds[i] : KIND_ORDER[i % 3 === 0 ? 1 : i % 5 === 0 ? 2 : 0];
      const rect = document.createElementNS(SVG_NS, "rect");
      rect.setAttribute("class", "bk__slip bk__slip--" + kind);
      rect.setAttribute("x", String(-11));
      rect.setAttribute("y", String(-5));
      rect.setAttribute("width", "22");
      rect.setAttribute("height", "10");
      rect.setAttribute("transform", "translate(" + p.x.toFixed(1) + " " + p.y.toFixed(1) + ") rotate(" + p.rot.toFixed(1) + ")");
      g.appendChild(rect);
    }
    if (kinds) {
      for (let i = 0; i < g.children.length; i += 1) {
        g.children[i].setAttribute("class", "bk__slip bk__slip--" + (kinds[i] || "other"));
      }
    }
    bucketEl.setAttribute("data-bucket-fill", String(count));
  };

  /* A stable, mixed-up list of kinds from {kind: count}, for coloring the pile. */
  RB.pileKinds = function (byKind) {
    const out = [];
    KIND_ORDER.forEach((k) => { for (let i = 0; i < (byKind[k] || 0); i += 1) out.push(k); });
    for (let i = out.length - 1; i > 0; i -= 1) {
      const seed = Math.sin((i + 1) * 78.233) * 43758.5453;
      const j = Math.floor((seed - Math.floor(seed)) * (i + 1));
      const t = out[i]; out[i] = out[j]; out[j] = t;
    }
    return out;
  };

  // Static buckets on the page (home, join) fill from their data attribute.
  document.querySelectorAll("[data-bucket]").forEach((el) => {
    RB.fillBucket(el, parseInt(el.getAttribute("data-bucket-fill"), 10) || 0);
  });

  // Confirm dangerous forms (delete, end, remove).
  document.addEventListener("submit", (ev) => {
    const form = ev.target;
    const msg = form && form.getAttribute && form.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) ev.preventDefault();
  });

  window.RB = RB;
})();
