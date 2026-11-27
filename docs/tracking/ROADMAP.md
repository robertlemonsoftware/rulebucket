# Roadmap

Features and improvements identified but not yet built. Do not delete entries;
close them with a status and date. Format: P:DESIGN.md §11.2.

Status key: idea | planned | in-progress | done

---

### R-001: Connect the app to the platform (new-app checklist)
- Status: in-progress
- Priority: P0
- Area: infra
- Description: The platform contract for every app (copied from P:DESIGN.md §9).
  Tick each item with a date.
  - [x] 1. **Scaffold** from `roblemon-app-template` (copier; Flask factory, SQLite, auth
    callback, design system, tracking files, AGENTS.md).
  - [ ] 2. **Register** in the portal admin (`/admin/apps/new`): ID, name, description,
    base URL, exact redirect URIs, visibility. Copy the client secret (shown once) into
    `.env`. Add the app's **entitlements** (P:DESIGN §5.5). Walkthrough: P:`docs/APP_ONBOARDING.md`.
  - [ ] 3. **Configure** `.env`: `PORTAL_URL`, `SSO_CLIENT_ID`, `SSO_CLIENT_SECRET`,
    `SSO_REDIRECT_URI`, `SECRET_KEY`, `DATABASE_PATH`. Public keys come from the portal JWKS.
  - [x] 4. **Auth**: `/auth/login`, `/auth/callback`, `/auth/logout` with the code flow
    (template, vendored `portal_client.py` until P:R-012).
  - [x] 5. **Authorization** (2026-11-24): hosting `@login_required`, player routes `@public`
    (D-002); limits counted in the app (D-005).
  - [x] 6. **Data** (2026-11-24): `buckets`, `players`, `slips`, `draws` (migration 0002);
    hosts keyed by `sub`.
  - [x] 7. **UI** (2026-11-24): HUD-lite tokens and macros; app.css adds the bucket, stage
    and animations (D-004).
  - [ ] 8. **DNS and TLS**: subdomain (wildcard cert), Gunicorn service and proxy route.
    Deploy files done 2026-11-24 (`deploy/`, D-011); DNS record and server steps
    pending (P:R-030, `roblemon-portal/deploy/README.md` §13).
  - [ ] 9. **Verify**: sign-in handoff, a user without access is handled, expired token
    rejected, logout behaves, accessibility check passes.
  - [ ] 10. **Publish** a tile on the landing page by setting the app visibility in the portal.
  - [x] Delete the example feature (2026-11-24; `items` dropped in migration 0002).
  - Portal tile: already exists (Rule Bucket, `rulebucket.roblemon.net`, pink); no change.
- Depends on: —
- Acceptance criteria: every item ticked; anything reusable by another app proposed for
  a shared package and logged in the portal ROADMAP.

### R-002: Rate-limit the public endpoints
- Status: idea
- Priority: P2
- Area: infra
- Description: Join and slip submission are open to anyone with the code. Caps (D-005) bound
  the damage, but someone clearing cookies can fill a bucket's 100 player slots. Reuse
  Boardsmith's `app/ratelimit.py` (copied from SquadStream) per IP for `POST /j/<code>`.
- Depends on: P: extraction of the rate limiter into the template, if that happens first.
- Acceptance criteria: more than N joins per IP per minute get a friendly 429.

### R-003: Host-defined slip kinds and paid hosting
- Status: idea
- Priority: P3
- Area: ui
- Description: Let a host rename or add kinds (today fixed: Rule, Consequence, Question,
  Dare, Other; turning kinds on and off per bucket is done, D-009, 2026-11-24). If hosting becomes licensed, move `MAX_LIVE_BUCKETS` to an entitlement.
- Acceptance criteria: kinds stored per bucket; filters and colors follow them.

### R-004: Sound effects on the big screen
- Status: idea
- Priority: P3
- Area: ui
- Description: Optional drum roll on draw and a "plink" when a slip lands, muted by default,
  toggled on the stage.
- Acceptance criteria: no sound until the host turns it on; respects reduced motion.

### R-005: Move a guest's saved slips to their account on sign-in
- Status: idea
- Priority: P3
- Area: ui
- Description: Guests keep saved slips in the browser (D-010). After signing in, offer to
  copy them to the account list so they follow the player to other devices.
- Acceptance criteria: one tap copies them; duplicates merge; the browser copy is cleared.
