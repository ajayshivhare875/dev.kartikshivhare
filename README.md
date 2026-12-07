# dev.kartikshivhare — Links

The links website for the **dev.kartikshivhare** Instagram tech channel
([@dev.kartikshivhare](https://www.instagram.com/dev.kartikshivhare)).

Visitors get one clean page listing every website, tool and resource
featured in the channel's videos, with a live search bar. The channel
owner manages all the links from a built-in admin panel — no code edits
needed to add a new video's links.

## What's inside

- `app.py` — the whole Flask app (public page + admin panel)
- `data/links.json` — the links, as JSON. The admin panel edits this file.
- `requirements.txt` — Flask + gunicorn

## Run locally

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

ADMIN_PASSWORD=choose-a-strong-password SECRET_KEY=some-random-string python app.py
```

Open http://127.0.0.1:5000 — the public page.
Open http://127.0.0.1:5000/admin and sign in with the admin password to
add, edit or delete links.

## Environment variables

| Variable | Required | What it does |
| --- | --- | --- |
| `ADMIN_PASSWORD` | yes | Password for the `/admin` panel. If unset, the admin page shows a setup message instead of a login form. No password is hardcoded. |
| `SECRET_KEY` | yes (production) | Flask session secret. If unset, a dev-only fallback is used — never ship with that. |
| `PORT` | no | Port to listen on (default `5000`). The host sets this. |

## Deploy on Voroa

1. Push this folder to a GitHub repo.
2. In the Voroa dashboard, create a new service from that repo.
3. Start command: `gunicorn app:app --bind 0.0.0.0:$PORT`
4. No build step is needed.
5. Set `ADMIN_PASSWORD` and `SECRET_KEY` in the service's environment
   variables, then deploy.

The site gets a free `https://<your-app>.onvoroa.com` address.

## Adding links

Sign in at `/admin`, fill in title, URL, a short description, comma-separated
tags and (optionally) the video the link is from, then save. Tags are
clickable filters on the public page, and the search box matches title,
description, tags and video label.

Links are stored in `data/links.json` and survive restarts (it is tracked in
git as the content file). One note: on a free host with an ephemeral disk,
redeploys may reset `data/links.json` to the version in git — re-adding a
link from the admin panel takes seconds.
