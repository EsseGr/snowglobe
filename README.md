# Snowglobe

A tiny web app: upload a photo, put it inside a glass snow globe, shake it, and share a read-only link.

- Frontend: vanilla JS + [three.js](https://threejs.org) (vendored locally, no CDN), installable PWA
- Backend: Python 3 standard library only (`app/server.py`), no `pip install`
- UI languages: Greek (default) and English, easy to extend (`app/static/i18n.js`)

## Quick start

```sh
./scripts/vendor-three.sh        # only needed if app/static/vendor/three.module.min.js is missing
python3 app/server.py
# open http://localhost:8000
```

Requires Python 3.8+. Shake works with device motion on phones (on iOS the first touch on the globe asks for motion permission) and with drag/mouse movement elsewhere. Note that device motion and service workers need HTTPS (or `localhost`).

## Configuration (environment variables)

| Variable        | Default  | Meaning                                                        |
|-----------------|----------|----------------------------------------------------------------|
| `PORT`          | `8000`   | Listen port                                                    |
| `HOST`          | `0.0.0.0`| Bind address                                                   |
| `DATA_DIR`      | `./data` | Where photos and settings JSON are stored                      |
| `MAX_UPLOAD_MB` | `5`      | Maximum accepted photo size                                    |
| `BASE_PATH`     | empty    | URL prefix behind a reverse proxy, e.g. `/snow`                |
| `RATE_LIMIT`    | `10`     | Max uploads per IP per window                                  |
| `RATE_WINDOW`   | `60`     | Rate-limit window in seconds                                   |
| `MAX_GLOBES`    | `10000`  | Max stored globes (protects disk)                              |
| `TRUST_PROXY`   | unset    | Set to `1` to take the client IP from `X-Forwarded-For`        |
| `DEFAULT_LANG`  | `el`     | Default UI language (`el`, `en`, or any you add)               |

## Reverse proxy

Strip nothing: forward `/snow/...` as-is and set `BASE_PATH=/snow`. Enable `TRUST_PROXY=1` only if the proxy sets `X-Forwarded-For` itself, otherwise the rate limit can be bypassed. The app has no authentication: anyone who can reach it can upload (within the limits) and anyone with a link can view.

## Docker

```sh
docker build -t snowglobe .
docker run -p 8000:8000 -v snowglobe-data:/data snowglobe
```

## How it works

- The browser resizes/compresses the photo (max 1280px JPEG) before upload.
- **Figures** (`cutout` shape): after choosing a photo, people are cut out in the browser with MediaPipe selfie segmentation (main thread, no worker) and shown as a standing figure without background. Only the cut-out image (WebP with alpha, PNG where the browser cannot encode WebP) is uploaded; the viewer runs no ML. If fewer than 3% of the picture is a person the app says "no people found" and keeps the plaque. The runtime (~15 MB wasm) and model (~16 MB) are loaded lazily on first use, are not precached by the service worker, and are served with `Cache-Control: immutable`.
- `POST /api/globes?config=<json>` with the raw image as body. The server checks the declared type, the file's magic bytes, the size and the rate limit, validates settings against a whitelist, and stores `<id>.<ext>` + `<id>.json` in `DATA_DIR`. For `shape=cutout` the PNG/WebP header must declare an alpha channel.
- **Editor**: the globe opens into an exploded view (glass, figure, ring, base). Tap a piece, or its button, to see its options; "Done" closes it again.
- **Engraved ring**: a metal ring between glass and base carries optional text (`engraving`, up to 30 characters), visible in the 3D view and on the gift page.
- **Premium**: each option is free or premium, defined once in `PREMIUM` in `app/server.py` (also served at `GET /api/options` for the badges). Free: sign, sphere, wood, all snow settings. Premium: figures, gold, ice, engraving. The server computes `premium` (true/false) from the validated settings, stores it with the globe and returns it from `GET /api/globes/<id>` and the 201 response of the POST; a `premium` sent by the client is ignored. There is no payment yet: premium options are only labelled, and every globe is created normally.
- The id is `secrets.token_urlsafe(12)`; the share link is `/g/<id>` (read-only viewer).
- Stored files are never executed; photos are served with a fixed image content type and `nosniff`.

## Adding a language

Copy a block in `app/static/i18n.js`, translate the values and give it a new key (e.g. `de`). It shows up in the selector automatically.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

## Third-party

three.js is MIT licensed; its license is kept next to the vendored file in `app/static/vendor/`.

`@mediapipe/tasks-vision` 1.2.3 (Apache-2.0) and the `selfie_multiclass_256x256` model live in `app/static/vendor/mediapipe/` (with `LICENSE` and `MODEL_CARD.md`). They are pinned and re-creatable with `./scripts/vendor-mediapipe.sh`, which verifies the npm sha512 integrity of the tarball and the sha256 of every file, and fails closed. The CSP only gains `'wasm-unsafe-eval'` in `script-src`. The bundle contains an unused telemetry URL (`odml.pa.googleapis.com`); `connect-src 'self'` keeps it from being contacted.

## Gift experience

- The editor has an optional **From** field (sender name, up to 40 characters). It is stored with the globe as plain text; the server strips control and invisible characters and collapses spaces.
- Opening `/g/<id>` shows the glass frosted; wipe it with a finger or the mouse. At about half cleared it fades away and a **Save to shelf** button appears (only if the globe is not on the shelf yet) next to "Make one too". The frost shows on every visit, also for globes already on the shelf. Links without a name show "A gift for you".
- `/` is the home page: a scrolling row of thumbnails of the shelf (received and outgoing, newest first, with an "All" link to `/shelf`; hidden when the shelf is empty) above a large empty snowglobe and the button that opens the creator at `/new` (the 5 steps).
- `/shelf` shows the saved globes as a grid of thumbnails (the globe's icon, or its photo for old globes), grouped by sender. The shelf lives only in the recipient's browser (`localStorage`, key `sg-shelf`: id, name, date); nothing about it is sent to the server.

## Home-screen app per globe

Every globe can be added to the home screen as its own app, with its own icon.

- **Icons**: after "Create link" succeeds and the link is shown, the browser crops a square from the canvas where the globe is drawn and uploads two PNGs, 192×192 and 512×512, with separate `POST /api/globes/<id>/icon?size=192|512` requests (body = the PNG, `Content-Type: image/png`). `GET /api/globes/<id>/icon?size=…` serves them (immutable cache, 404 if the globe has none).
- **Token**: the 201 response of `POST /api/globes` also carries `icon_token`. It goes in the `X-Icon-Token` header (not the URL, so it stays out of logs). Only its SHA-256 and an expiry (10 minutes) are stored. It allows one upload per size; once both sizes are in, or after it expires, it is gone. A rejected file (wrong type, size or dimensions) does not use it up. Errors: 403 bad/expired token, 409 size already uploaded, 400/415 invalid file, 413 too large, 429 rate limit (icons have their own limiter).
- **Size limit**: each icon is limited like the photo, by `MAX_UPLOAD_MB`; the server answers 413, and the client skips icons over 4.5 MB and shows a note instead of failing silently. The server only checks that the file is a PNG of exactly the requested size; it does not resize anything.
- **If the upload fails**, the link still works. The globe keeps the generic icon and the editor shows a short note.
- **Page**: `/g/<id>` links its own manifest (`/g/<id>/manifest.webmanifest`: `start_url` and `scope` are that globe, name "Χιονόμπαλα από <sender>" or "Χιονόμπαλα", its own 192/512 icons) and its own 512 as `apple-touch-icon`. Globes created before this feature, or without icons, get the generic icons.
- **Generic icons**: `app/static/icon-180.png`, `icon-192.png`, `icon-512.png` (iPhone does not accept SVG). They are committed; regenerate them with `python3 scripts/make_icons.py` (standard library only).
- **Button**: once the frost is gone, a small link "Βάλε την στην οθόνη του κινητού" / "Put it on your phone's home screen" appears. Where the browser offers `beforeinstallprompt` (Chromium/Android) it opens the install dialog; on iPhone/iPad it shows the instruction Share → Add to Home Screen; elsewhere, and when the page already runs from the home screen, it stays hidden.
- Installing needs HTTPS (or `localhost`), like the service worker. The crop of the globe is only checked by eye, not by the tests.
