# Decisions

Questions only Rob can answer, and the recorded answers. Anything touching auth,
tokens, cookies, redirects, entitlements or deployment is logged here, never guessed.
Platform-wide decisions live in the portal (`P:D-xxx`). Do not delete entries; close
them with a status and date. Format: P:DESIGN.md §11.2.

Status key: open | answered | superseded

---

<!-- Copy for a new entry:
### D-007: <the question>
- Status: open
- Raised: YYYY-MM-DD by <who> during <task>
- Blocking: yes (<what>) | no
- Context:
- Options: A) ... B) ...
- AI recommendation:
- Decision:
- Decided on:
-->

### D-001: App name, slug, subdomain, dev port, accent, folder
- Status: answered
- Raised: 2026-11-24 by Claude during the first build
- Blocking: no (built with the recommendation; changing it means a fresh copier run)
- Context: Rob asked for a "random bucket" app. The portal already has a tile "Rule Bucket",
  `https://rulebucket.roblemon.net`, accent `pink` (`roblemon-portal/app/public/service.py`).
  The template requires the accent to match the tile. SquadStream uses 5001, Boardsmith 5002.
- Options: A) slug `rulebucket`, title "Rule Bucket", port 5003, accent `pink` (matches the
  tile, no portal change) B) slug `randombucket` (portal tile changes too)
- AI recommendation: A. Folder `AI Rebuilding\rulebucket\`.
- Decision: **A** (Rob approved the AI recommendation).
- Decided on: 2026-11-24

### D-002: Who may host and who may play; portal registration
- Status: answered
- Raised: 2026-11-24 by Claude during the first build
- Blocking: yes (portal registration, R-001 step 2)
- Context: Auth. Rob: the host is a logged-in user; players join "logged in or not".
- Options: A) hosting routes `@login_required` (portal `access`), every player route `@public`;
  a signed-in player's `sub` is stored on their player row. Register client ID `rulebucket`,
  visibility `public`, `access` default yes. B) as A, but hosting gated by a new
  `host_buckets` entitlement (default no) C) players must sign in too
- AI recommendation: A (any RobLemon.net user can host; nothing paid to protect yet).
- Decision: **A** (Rob approved the AI recommendation).
- Decided on: 2026-11-24

### D-003: Live updates and how a phone stays "in" a bucket
- Status: answered
- Raised: 2026-11-24 by Claude during the first build
- Blocking: no (built with the recommendation)
- Context: Cookies. Same questions Boardsmith answered (BS:D-003, BS:D-009, BS:D-020).
  Transport: the host screen polls every 1.5 s, phones every 2.5 s (4x slower in a hidden
  tab); `buckets.rev` lets an unchanged poll return a tiny `{"unchanged": true}`.
  Seats: `session["rb_players"]` in the template's signed session cookie maps join code ->
  `[player_id, joined_at]`, max 8 entries, each valid 12 h from joining (no sliding). Every
  player request also checks the `players` row, so a player the host removes is out at once.
  A guest's cookie is a browser-session cookie (not permanent); signing in clears the
  session (template), so a guest who signs in afterwards rejoins under a new name.
- Options: A) as above B) SSE for the host screen C) guest cookie lasts 12 h like BS:D-020
- AI recommendation: A. If phones losing their place turns out to be a problem, C.
- Decision: **A** (Rob approved the AI recommendation).
- Decided on: 2026-11-24

### D-004: Animations longer than the platform's motion rules
- Status: answered
- Raised: 2026-11-24 by Claude during the first build
- Blocking: no
- Context: Rob asked for "a cool animation" on draw and on submit. P:D-033 allows motion only
  in response to an action or to show live state, with 120-240 ms durations. The draw
  sequence runs about 3 s (shake, rise, unfold, decode text), a submit about 1.5 s. Both
  respond to an action; nothing loops at rest. All of it is off under
  `prefers-reduced-motion` (vendored CSS rule plus a check in `rb.js`).
- Options: A) scoped exception for the bucket, slips, sparks and reveal (like BS:D-011)
  B) cut everything to 240 ms
- AI recommendation: A; the design-language test already passes because the vendored
  CSS is untouched.
- Decision: **A** (Rob approved the AI recommendation).
- Decided on: 2026-11-24

### D-005: Limits (hard-coded for now, not entitlements)
- Status: answered
- Raised: 2026-11-24 by Claude during the first build
- Blocking: no
- Context: Entitlements. Players are mostly anonymous, so per-player limits can't come from
  the portal. Current values in `app/buckets/service.py`: a bucket lives 24 h; 10 live
  buckets per host; 100 players, 500 slips per bucket; 50 slips per player; 2 s between a
  player's slips; slip 280 characters, nickname 16, bucket name 60. Join code: 5 characters
  from 31 (no 0/O/1/I/L), about 28.6 million codes.
- Options: A) keep hard-coded B) make `max_live_buckets` a portal entitlement now
- AI recommendation: A; revisit if hosting ever becomes a paid feature (R-003).
- Decision: **A** (Rob approved the AI recommendation).
- Decided on: 2026-11-24

### D-006: Optional `JOIN_BASE_URL` and the `segno` dependency
- Status: answered
- Raised: 2026-11-24 by Claude during the first build
- Blocking: no
- Context: Deployment. The QR code and join link are built from the address the host page
  was opened on. On a dev PC that is `localhost`, which phones can't reach, so an optional
  env var `JOIN_BASE_URL` (scheme + host[:port], validated in `app/config.py`) overrides it.
  In production behind the proxy it can stay unset once the proxy passes the right Host
  (P:D-005). QR codes come from `segno` (pure Python, server-side SVG), as BS:D-012.
- Options: A) as above B) no override; test phones only after deployment
- AI recommendation: A.
- Decision: **A** (Rob approved the AI recommendation).
- Decided on: 2026-11-24

### D-007: Slips are anonymous by default
- Status: answered
- Raised: 2026-11-24 by Rob after the first build
- Blocking: no
- Context: The first build showed each slip's author on the big screen (arrivals and the
  draw reveal) unless the host turned it off.
- Options: A) anonymous by default; the host can turn names on in Manage B) names by default
- AI recommendation: A, as Rob asked. The Manage page still shows authors to the host so
  they can moderate; phones never showed authors.
- Decision: **A.** `DEFAULT_SHOW_AUTHORS = False` in `app/buckets/service.py`; the
  `show_authors` column default is 0 (migration 0002, not yet deployed).
- Decided on: 2026-11-24

### D-008: Dark theme by default
- Status: answered
- Raised: 2026-11-24 by Rob after the first build
- Blocking: no
- Context: The vendored `ui/theme.js` follows the device's light/dark setting until the
  user picks a theme, so a laptop in light mode showed the big screen light. It is
  template-owned, so the app can't change it.
- Options: A) app script `static/js/theme-default.js`, loaded right after `theme.js` on
  every page (layout and error pages), sets dark when no theme is stored; the theme
  button still works and is remembered B) change the template (cross-app)
- AI recommendation: A now; B proposed to the portal as P:R-029 (template option
  `default_theme`), after which this script can go.
- Decision: **A** (Rob: "the default needs to be dark theme").
- Decided on: 2026-11-24

### D-009: Host chooses which kinds of slip players can add
- Status: answered
- Raised: 2026-11-24 by Rob after the first build
- Blocking: no
- Context: Every bucket took all five kinds (Rule, Consequence, Question, Dare, Other).
- Options: A) a per-bucket setting in Manage with one checkbox per kind, all on by
  default, at least one kept on; phones hide turned-off kinds live and the server refuses
  them; slips already in the bucket stay drawable, and the stage keeps a turned-off kind's
  filter chip while slips of it remain B) choose kinds only when creating the bucket
- AI recommendation: A, as Rob asked ("a bucket setting that allows toggling the types").
- Decision: **A.** Stored as `buckets.kinds` (comma-separated, migration 0003).
- Decided on: 2026-11-24

### D-010: Players edit their own slips and keep a saved list
- Status: answered
- Raised: 2026-11-24 by Rob
- Blocking: no
- Context: Rob asked for a "My slips" button that opens a modal to edit or delete what a
  player put in, and an optional saved list to reuse slips in later buckets. Players may
  be guests, who have no account to keep a list on.
- Options: A) edit and take back only while a slip is still in a live bucket (drawn slips
  and ended buckets stay as they were; edits allowed while the host has paused new slips;
  a turned-off kind may be kept but not chosen). Saved list: signed-in players keep it on
  their account (`saved_slips`, keyed by `sub`, 200 max, same text saved again moves to
  the top); guests keep it in their browser's localStorage (`rb-saved`), on that device
  only B) saved list for signed-in players only C) also let drawn slips be edited
- AI recommendation: A. Most players join by QR as guests, so a device-only list still
  helps them; nothing about a guest's list reaches the server. Sign-in is not offered on
  the phone page because signing in mid-game could drop the player's seat; merging a
  guest's list into an account on sign-in is R-005.
- Decision: **A.** Guests keep their saved list on their device.
- Decided on: 2026-11-24

### D-011: Production deploy: port, proxy headers, workers
- Status: answered
- Raised: 2026-11-24 by Rob while adding the deploy files (P:D-005 answered, P:R-030)
- Blocking: no
- Context: Deployment. P:D-005 put every app behind nginx with systemd and gunicorn on one
  Oracle VPS; the portal is on 8000 and SquadStream on 8001. The template's stub bound
  `127.0.0.1:8001` (clashes with SquadStream) with 2 sync workers, and the app had no
  `ProxyFix`, so behind nginx `url_for(..., _external=True)` built `http://` join links
  and QR codes, and `request.remote_addr` was always 127.0.0.1.
- Options: A) port 8002 (the one `roblemon-deploy` and the portal runbook §13 already use);
  SquadStream's optional `PROXY_FIX_HOPS` (0 default, 1 in production), which wraps the
  app in `ProxyFix(x_for=hops, x_proto=hops)` and leaves `Host` to nginx; one gunicorn
  worker, `gthread` with 16 threads for the polling host screen and phones; systemd unit
  and nginx site copied from SquadStream's (same sandboxing, no `add_header`: the app
  sends its own security headers) B) as A with several workers
- AI recommendation: A. One worker keeps the server's memory and the SQLite writers to one
  process; threads cover the 1.5 s and 2.5 s polls (D-003). nginx sets (not appends)
  `X-Forwarded-For` and `X-Forwarded-Proto` (`roblemon-proxy.conf`), so trusting one hop
  can't be spoofed. `JOIN_BASE_URL` stays unset in production.
- Decision: **A** (Rob's instruction).
- Decided on: 2026-11-24
