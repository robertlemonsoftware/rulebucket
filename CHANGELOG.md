# Changelog

## Unreleased

- Created Rule Bucket from `roblemon-app-template` (version in `.copier-answers.yml`).
- Buckets: hosts start a bucket with a 5-letter join code and QR code; players join as
  guests or signed in, add slips (rule, consequence, question, dare, other) and see each
  draw; the host draws at random (optionally by kind, with or without replacement).
- Big screen with live activity, animated arrivals and an animated draw reveal; phone
  screen with a fold-and-drop submit animation (D-004).
- Host moderation page: delete slips, remove players, put slips back, settings, end/delete.
- Short polling with `rev` (D-003); limits (D-005); optional `JOIN_BASE_URL` and `segno`
  for QR codes (D-006).
- Removed the template's example feature; migration 0002 drops `items`.
- D-001 to D-006 answered: Rob approved option A for each.
- Slips are anonymous by default (D-007): no author names on the big screen unless the
  host turns them on in Manage; join and phone screens say so.
- Dark theme by default (D-008), unless the visitor picked light with the theme button.
- Hosts choose which kinds of slip players can add (Manage, D-009); phones update live.
  Migration 0003 adds `buckets.kinds`.
- Phones get a "My slips" button: a sheet lists everything the player added, and slips
  still in the bucket can be changed or taken back (D-010).
- Saved slips: "Also save to my list" when dropping a slip in, and "From my list" to reuse
  one. Signed-in players keep the list on their account (migration 0004 adds
  `saved_slips`); guests keep it in the browser on that device (D-010).
- Production deploy files (P:D-005, D-011): `deploy/gunicorn.conf.py` on `127.0.0.1:8002`
  with one gthread worker and 16 threads, `rulebucket.service`,
  `nginx-rulebucket.roblemon.net.conf` and `rulebucket.env.example`, modelled on
  SquadStream's; gunicorn is a dependency. Replaces the template's pre-D-005 stubs.
- Optional `PROXY_FIX_HOPS` (0 default, 1 in production) wraps the app in Werkzeug
  `ProxyFix(x_for, x_proto)`, as SquadStream D-042, so join links and QR codes use https
  behind nginx (D-011).
