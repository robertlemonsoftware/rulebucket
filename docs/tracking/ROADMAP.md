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
  - [ ] 5. **Authorization**: gate routes on yes/no entitlements, enforce number limits by
    counting in the app, least-privileged default for missing keys (template helpers;
    apply them to this app's own routes).
  - [ ] 6. **Data**: app-local tables keyed by portal `sub`; no cross-app database access.
  - [ ] 7. **UI**: extend `layout.html`; tokens and shared macros only.
  - [ ] 8. **DNS and TLS**: subdomain (wildcard cert), Gunicorn service and proxy route
    (`deploy/`, pending P:D-005).
  - [ ] 9. **Verify**: sign-in handoff, a user without access is handled, expired token
    rejected, logout behaves, accessibility check passes.
  - [ ] 10. **Publish** a tile on the landing page by setting the app visibility in the portal.
  - [ ] Delete the example feature (`README.md` "Delete the example feature").
- Depends on: —
- Acceptance criteria: every item ticked; anything reusable by another app proposed for
  a shared package and logged in the portal ROADMAP.
