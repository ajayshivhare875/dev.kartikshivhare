"""dev.kartikshivhare — links website.

Public page (/) lists every website featured in the channel's videos,
with live search. Admin panel (/admin) lets the channel owner add, edit
and delete links. Data lives in data/links.json (JSON file, atomic saves).

Run locally:
    ADMIN_PASSWORD=your-password SECRET_KEY=some-random-string python app.py

Deploy on Voroa (Flask):
    gunicorn app:app --bind 0.0.0.0:$PORT
    with env vars ADMIN_PASSWORD and SECRET_KEY set in the dashboard.
"""

import hmac
import json
import os
import re
import secrets
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import urlparse

from flask import (
    Flask,
    flash,
    get_flashed_messages,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DATA_FILE = os.path.join(DATA_DIR, "links.json")

INSTAGRAM_URL = "https://www.instagram.com/dev.kartikshivhare"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or "dev-only-change-me"
if not os.environ.get("SECRET_KEY"):
    print("[warn] SECRET_KEY not set, using insecure dev fallback. "
          "Set SECRET_KEY in production.")


# ---------------------------------------------------------------- data layer

def load_links():
    """Return the list of link dicts (empty list if file is missing/bad)."""
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def save_links(links):
    """Atomic save: write tmp file in the same dir, then replace."""
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(links, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, DATA_FILE)


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "link"


def unique_id(links, title):
    base = slugify(title)
    candidate, n = base, 2
    taken = {l.get("id") for l in links}
    while candidate in taken:
        candidate = "%s-%d" % (base, n)
        n += 1
    return candidate


def valid_url(url):
    return url.startswith("http://") or url.startswith("https://")


def parse_tags(raw):
    return [t.strip().lower() for t in (raw or "").split(",") if t.strip()]


# ------------------------------------------------------------------- styling

BASE_CSS = """
:root {
  --bg: #0b0e13;
  --surface: #12161f;
  --surface-2: #171d29;
  --border: #232c3b;
  --border-strong: #2f3a4d;
  --text: #e8ebf1;
  --muted: #9aa5b5;
  --faint: #6b7686;
  --accent: #5b8cff;
  --accent-hover: #7ba3ff;
  --danger: #e5534b;
  --radius: 14px;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  background: var(--bg);
  color: var(--text);
  font-family: "Inter", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  font-size: 16px;
  line-height: 1.6;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--accent); text-decoration: none; }
a:hover { color: var(--accent-hover); }
.wrap { max-width: 960px; margin: 0 auto; padding: 0 20px; }

/* header */
header.site { border-bottom: 1px solid var(--border); }
header.site .wrap {
  display: flex; align-items: center; gap: 14px;
  padding-top: 20px; padding-bottom: 20px;
}
.mark {
  width: 44px; height: 44px; border-radius: 50%; flex: none;
  object-fit: cover; border: 1px solid var(--border-strong);
  display: block; background: var(--surface);
}
.brand h1 { font-size: 19px; font-weight: 650; letter-spacing: -.01em; line-height: 1.25; }
.brand p { color: var(--muted); font-size: 13.5px; line-height: 1.4; }
header.site .spacer { flex: 1; }
.btn {
  display: inline-flex; align-items: center; gap: 8px;
  background: var(--surface-2); color: var(--text);
  border: 1px solid var(--border-strong); border-radius: 999px;
  padding: 8px 16px; font-size: 14px; font-weight: 550; cursor: pointer;
  transition: border-color .15s, background .15s;
}
.btn:hover { border-color: var(--accent); color: var(--text); background: var(--surface); }
.btn.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
.btn.primary:hover { background: var(--accent-hover); border-color: var(--accent-hover); }
.btn.danger { color: var(--danger); }
.btn.danger:hover { border-color: var(--danger); }
.btn svg { width: 16px; height: 16px; flex: none; }

/* hero + search */
.hero { padding: 44px 0 8px; }
.hero h2 { font-size: 28px; font-weight: 700; letter-spacing: -.02em; line-height: 1.25; }
.hero p { color: var(--muted); margin-top: 8px; max-width: 560px; font-size: 15.5px; }
.search { position: relative; margin: 28px 0 8px; }
.search svg {
  position: absolute; left: 16px; top: 50%; transform: translateY(-50%);
  width: 18px; height: 18px; color: var(--faint); pointer-events: none;
}
.search input {
  width: 100%; background: var(--surface); color: var(--text);
  border: 1px solid var(--border-strong); border-radius: 12px;
  padding: 13px 16px 13px 46px; font-size: 15.5px; font-family: inherit;
  outline: none; transition: border-color .15s, box-shadow .15s;
}
.search input::placeholder { color: var(--faint); }
.search input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(91, 140, 255, .18); }
.meta { color: var(--faint); font-size: 13.5px; margin: 10px 0 22px; }

/* link cards */
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; padding-bottom: 56px; }
.card {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius); padding: 20px;
  display: flex; flex-direction: column; gap: 10px;
  transition: border-color .15s, transform .15s;
}
.card:hover { border-color: var(--border-strong); transform: translateY(-2px); }
.card h3 { font-size: 17px; font-weight: 650; letter-spacing: -.01em; line-height: 1.35; }
.card .video { color: var(--muted); font-size: 13px; }
.card .desc { color: var(--muted); font-size: 14.5px; line-height: 1.55; flex: 1; }
.tags { display: flex; flex-wrap: wrap; gap: 6px; }
.tag {
  background: var(--surface-2); border: 1px solid var(--border);
  color: var(--muted); border-radius: 999px; padding: 3px 10px;
  font-size: 12.5px; font-family: inherit; cursor: pointer;
  transition: color .15s, border-color .15s;
}
.tag:hover { color: var(--accent-hover); border-color: var(--accent); }
.card-foot {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  border-top: 1px solid var(--border); padding-top: 12px; margin-top: 2px;
}
.domain { color: var(--faint); font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.open { font-size: 14px; font-weight: 600; white-space: nowrap; }
.empty {
  text-align: center; color: var(--muted); padding: 56px 20px;
  border: 1px dashed var(--border-strong); border-radius: var(--radius);
}
.empty strong { display: block; color: var(--text); font-size: 17px; margin-bottom: 6px; }

/* footer */
footer.site { border-top: 1px solid var(--border); }
footer.site .wrap {
  display: flex; flex-wrap: wrap; gap: 8px 24px; align-items: center;
  padding-top: 20px; padding-bottom: 28px;
  color: var(--faint); font-size: 13.5px;
}
footer.site .spacer { flex: 1; }

/* admin */
.narrow { max-width: 680px; }
.panel { padding: 44px 0 64px; }
.panel h2 { font-size: 24px; font-weight: 700; letter-spacing: -.02em; margin-bottom: 6px; }
.panel .sub { color: var(--muted); font-size: 15px; margin-bottom: 28px; }
.card-box {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius); padding: 24px; margin-bottom: 20px;
}
.card-box h3 { font-size: 16px; font-weight: 650; margin-bottom: 16px; }
label { display: block; font-size: 13.5px; font-weight: 600; color: var(--muted); margin: 14px 0 6px; }
label:first-child { margin-top: 0; }
input[type=text], input[type=url], input[type=password], textarea {
  width: 100%; background: var(--bg); color: var(--text);
  border: 1px solid var(--border-strong); border-radius: 10px;
  padding: 10px 12px; font-size: 15px; font-family: inherit; outline: none;
  transition: border-color .15s, box-shadow .15s;
}
input:focus, textarea:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(91, 140, 255, .18); }
textarea { min-height: 84px; resize: vertical; }
.hint { color: var(--faint); font-size: 12.5px; margin-top: 5px; }
.row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.row .spacer { flex: 1; }
.flash {
  border-radius: 10px; padding: 11px 14px; font-size: 14.5px; margin-bottom: 16px;
  background: rgba(91, 140, 255, .12); border: 1px solid rgba(91, 140, 255, .35); color: #b9ccff;
}
.flash.error { background: rgba(229, 83, 75, .1); border-color: rgba(229, 83, 75, .4); color: #ffb4ae; }
.link-row {
  display: flex; gap: 14px; align-items: flex-start;
  padding: 16px 0; border-top: 1px solid var(--border);
}
.link-row:first-of-type { border-top: none; }
.link-row .info { flex: 1; min-width: 0; }
.link-row .info strong { font-size: 15.5px; font-weight: 650; display: block; }
.link-row .info .url { color: var(--faint); font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.link-row .info .tags { margin-top: 6px; }
.link-row .actions { display: flex; gap: 8px; flex: none; }
.link-row .actions .btn { padding: 6px 12px; font-size: 13px; }
@media (max-width: 560px) {
  .hero { padding-top: 32px; }
  .hero h2 { font-size: 23px; }
  .brand p { display: none; }
  .link-row { flex-direction: column; }
}

/* chargedclipper promo popup */
.promo-overlay {
  position: fixed; inset: 0; z-index: 50;
  background: rgba(0, 0, 0, .68);
  display: none; align-items: center; justify-content: center;
  padding: 20px;
}
.promo-overlay.show { display: flex; }
.promo {
  position: relative; width: 100%; max-width: 420px;
  background: var(--surface); border: 1px solid var(--border-strong);
  border-radius: 18px; padding: 30px 28px 26px; text-align: center;
  box-shadow: 0 24px 64px rgba(0, 0, 0, .5);
}
.promo img.cc-logo { width: 188px; height: auto; margin-bottom: 18px; }
.promo h3 { font-size: 21px; font-weight: 700; letter-spacing: -.02em; line-height: 1.3; margin-bottom: 8px; }
.promo p { color: var(--muted); font-size: 15px; line-height: 1.55; margin-bottom: 20px; }
.promo .cta {
  display: block; background: #ff7a1a; color: #fff;
  font-weight: 650; font-size: 15.5px; border-radius: 12px;
  padding: 12px 18px;
}
.promo .cta:hover { background: #f06f0e; color: #fff; }
.promo .dismiss {
  display: inline-block; margin-top: 14px; background: none; border: none;
  color: var(--faint); font-size: 13.5px; cursor: pointer; font-family: inherit;
}
.promo .dismiss:hover { color: var(--muted); }
.promo .close {
  position: absolute; top: 12px; right: 14px; background: none; border: none;
  color: var(--faint); font-size: 22px; line-height: 1; cursor: pointer; padding: 4px;
}
.promo .close:hover { color: var(--text); }
"""

IG_ICON = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" '
    'height="20" rx="5" ry="5"/><path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 '
    '11.37z"/><line x1="17.5" y1="6.5" x2="17.51" y2="6.5"/></svg>'
)
SEARCH_ICON = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/>'
    '<line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>'
)


# -------------------------------------------------------------- public page

PUBLIC_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dev.kartikshivhare — Links from the videos</title>
<meta name="description" content="Every website and tool featured in dev.kartikshivhare's videos, in one place.">
<link rel="icon" type="image/png" href="/static/logo.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>__CSS__</style>
</head>
<body>
<header class="site">
  <div class="wrap">
    <img class="mark" src="/static/logo.png" alt="dev.kartikshivhare logo">
    <div class="brand">
      <h1>dev.kartikshivhare</h1>
      <p>Tech, tools &amp; websites from the videos</p>
    </div>
    <div class="spacer"></div>
    <a class="btn" href="__IG_URL__" target="_blank" rel="noopener">__IG_ICON__ Instagram</a>
  </div>
</header>

<main class="wrap">
  <section class="hero">
    <h2>Links from the videos</h2>
    <p>Every website, tool and resource featured in a dev.kartikshivhare video —
       search for it here and open it in one tap.</p>
  </section>

  <div class="search">
    __SEARCH_ICON__
    <input id="search" type="text" placeholder="Search tools, websites, videos…" autocomplete="off" aria-label="Search links">
  </div>
  <p class="meta"><span id="count">{{ links|length }} {{ "link" if links|length == 1 else "links" }}</span> · tap a tag to filter</p>

  <section class="grid" id="grid">
    {% for link in links %}
    <article class="card" data-search="{{ link.title }} {{ link.description }} {{ link.tags|join(' ') }} {{ link.video }}">
      <h3>{{ link.title }}</h3>
      {% if link.video %}<p class="video">From video: {{ link.video }}</p>{% endif %}
      <p class="desc">{{ link.description }}</p>
      {% if link.tags %}
      <div class="tags">
        {% for t in link.tags %}<button type="button" class="tag" data-tag="{{ t }}">#{{ t }}</button>{% endfor %}
      </div>
      {% endif %}
      <div class="card-foot">
        <span class="domain">{{ link.domain }}</span>
        <a class="open" href="{{ link.url }}" target="_blank" rel="noopener">Open &nearr;</a>
      </div>
    </article>
    {% endfor %}
  </section>

  <div class="empty" id="empty" style="display: none;">
    <strong>No links found</strong>
    Try a different search — or check the spelling.
  </div>
  {% if not links %}
  <div class="empty"><strong>No links yet</strong>New links from the latest videos will appear here soon.</div>
  {% endif %}
</main>

<footer class="site">
  <div class="wrap">
    <span>dev.kartikshivhare</span>
    <span>Links from the videos</span>
    <div class="spacer"></div>
    <a href="__IG_URL__" target="_blank" rel="noopener">@dev.kartikshivhare on Instagram</a>
  </div>
</footer>

<div class="promo-overlay" id="promoOverlay" role="dialog" aria-label="ChargedClipper promotion">
  <div class="promo">
    <button class="close" id="promoClose" aria-label="Close">&times;</button>
    <img class="cc-logo" src="/static/cc-logo.png" alt="ChargedClipper">
    <h3>Turn long videos into viral clips</h3>
    <p>ChargedClipper finds the best moments in your videos and cuts them into ready-to-post Shorts and Reels — with captions.</p>
    <a class="cta" href="https://chargedclipper.me" target="_blank" rel="noopener">Try it free</a>
    <button class="dismiss" id="promoDismiss">No thanks</button>
  </div>
</div>

<script>
(function () {
  var input = document.getElementById('search');
  var cards = Array.prototype.slice.call(document.querySelectorAll('.card'));
  var empty = document.getElementById('empty');
  var count = document.getElementById('count');
  function filter() {
    var q = input.value.trim().toLowerCase();
    var visible = 0;
    cards.forEach(function (c) {
      var hay = (c.getAttribute('data-search') || '').toLowerCase();
      var show = !q || hay.indexOf(q) !== -1;
      c.style.display = show ? '' : 'none';
      if (show) visible++;
    });
    empty.style.display = visible ? 'none' : '';
    count.textContent = visible + (visible === 1 ? ' link' : ' links');
  }
  input.addEventListener('input', filter);
  document.querySelectorAll('[data-tag]').forEach(function (el) {
    el.addEventListener('click', function () {
      input.value = el.getAttribute('data-tag');
      filter();
      input.focus();
    });
  });
})();

(function () {
  var overlay = document.getElementById('promoOverlay');
  if (!overlay) return;
  function close() {
    overlay.classList.remove('show');
    try { localStorage.setItem('cc-promo-seen', '1'); } catch (e) {}
  }
  var seen = false;
  try { seen = !!localStorage.getItem('cc-promo-seen'); } catch (e) {}
  if (!seen) {
    setTimeout(function () { overlay.classList.add('show'); }, 1200);
  }
  document.getElementById('promoClose').addEventListener('click', close);
  document.getElementById('promoDismiss').addEventListener('click', close);
  overlay.addEventListener('click', function (e) { if (e.target === overlay) close(); });
  overlay.querySelector('.cta').addEventListener('click', close);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') close(); });
})();
</script>
</body>
</html>
"""

# -------------------------------------------------------------- admin pages

LOGIN_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Admin — dev.kartikshivhare</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>__CSS__</style>
</head>
<body>
<header class="site">
  <div class="wrap">
    <img class="mark" src="/static/logo.png" alt="dev.kartikshivhare logo">
    <div class="brand">
      <h1>dev.kartikshivhare</h1>
      <p>Admin</p>
    </div>
    <div class="spacer"></div>
    <a class="btn" href="/">View site</a>
  </div>
</header>
<main class="wrap narrow panel">
  <h2>Admin sign in</h2>
  <p class="sub">Only the channel owner can manage links.</p>
  {% for m in messages %}<div class="flash error">{{ m }}</div>{% endfor %}
  {% if not admin_configured %}
  <div class="card-box">
    <h3>Admin is not set up yet</h3>
    <p style="color: var(--muted); font-size: 15px;">Set the
    <code>ADMIN_PASSWORD</code> environment variable (and a random
    <code>SECRET_KEY</code>) where this app is hosted, then restart it.
    No default password is built in.</p>
  </div>
  {% else %}
  <div class="card-box">
    <form method="post" action="{{ url_for('admin_login') }}">
      <label for="password">Password</label>
      <input type="password" id="password" name="password" required autofocus autocomplete="current-password">
      <div class="row" style="margin-top: 18px;">
        <button class="btn primary" type="submit">Sign in</button>
      </div>
    </form>
  </div>
  {% endif %}
</main>
</body>
</html>
"""

ADMIN_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Admin — dev.kartikshivhare</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>__CSS__</style>
</head>
<body>
<header class="site">
  <div class="wrap">
    <img class="mark" src="/static/logo.png" alt="dev.kartikshivhare logo">
    <div class="brand">
      <h1>dev.kartikshivhare</h1>
      <p>Admin</p>
    </div>
    <div class="spacer"></div>
    <a class="btn" href="/">View site</a>
    <form method="post" action="{{ url_for('admin_logout') }}" style="display: inline;">
      <button class="btn" type="submit">Log out</button>
    </form>
  </div>
</header>
<main class="wrap narrow panel">
  <h2>Manage links</h2>
  <p class="sub">{{ links|length }} {{ "link" if links|length == 1 else "links" }} live on the site.</p>
  {% for m in messages %}<div class="flash">{{ m }}</div>{% endfor %}
  {% for m in errors %}<div class="flash error">{{ m }}</div>{% endfor %}

  <div class="card-box">
    <h3>{{ "Edit link" if editing else "Add a link" }}</h3>
    <form method="post" action="{{ url_for('admin_save') }}">
      {% if editing %}<input type="hidden" name="id" value="{{ editing.id }}">{% endif %}
      <label for="title">Title</label>
      <input type="text" id="title" name="title" required maxlength="120"
             value="{{ editing.title if editing else '' }}" placeholder="e.g. Claude Remotion Skill">
      <label for="url">URL</label>
      <input type="url" id="url" name="url" required
             value="{{ editing.url if editing else '' }}" placeholder="https://example.com">
      <label for="description">Description</label>
      <textarea id="description" name="description" maxlength="600"
                placeholder="One or two lines about what this is.">{{ editing.description if editing else '' }}</textarea>
      <label for="tags">Tags</label>
      <input type="text" id="tags" name="tags"
             value="{{ editing.tags|join(', ') if editing else '' }}" placeholder="claude, video, ai">
      <p class="hint">Comma-separated. Tags are clickable filters on the public page.</p>
      <label for="video">Video label (optional)</label>
      <input type="text" id="video" name="video" maxlength="160"
             value="{{ editing.video if editing else '' }}" placeholder="e.g. The video this link is from">
      <div class="row" style="margin-top: 18px;">
        <button class="btn primary" type="submit">{{ "Save changes" if editing else "Add link" }}</button>
        {% if editing %}<a class="btn" href="{{ url_for('admin') }}">Cancel</a>{% endif %}
      </div>
    </form>
  </div>

  <div class="card-box">
    <h3>All links</h3>
    {% if not links %}
    <p style="color: var(--muted);">No links yet — add the first one above.</p>
    {% endif %}
    {% for link in links %}
    <div class="link-row">
      <div class="info">
        <strong>{{ link.title }}</strong>
        <div class="url">{{ link.url }}</div>
        {% if link.tags %}
        <div class="tags">
          {% for t in link.tags %}<span class="tag">#{{ t }}</span>{% endfor %}
        </div>
        {% endif %}
      </div>
      <div class="actions">
        <a class="btn" href="{{ url_for('admin', edit=link.id) }}">Edit</a>
        <form method="post" action="{{ url_for('admin_delete', link_id=link.id) }}"
              onsubmit="return confirm('Delete &quot;{{ link.title }}&quot;?');">
          <button class="btn danger" type="submit">Delete</button>
        </form>
      </div>
    </div>
    {% endfor %}
  </div>
</main>
</body>
</html>
"""

# inject shared CSS / icons into the page templates (keeps one copy of the CSS)
PUBLIC_HTML = (
    PUBLIC_HTML.replace("__CSS__", BASE_CSS)
    .replace("__IG_URL__", INSTAGRAM_URL)
    .replace("__IG_ICON__", IG_ICON)
    .replace("__SEARCH_ICON__", SEARCH_ICON)
)
LOGIN_HTML = LOGIN_HTML.replace("__CSS__", BASE_CSS)
ADMIN_HTML = ADMIN_HTML.replace("__CSS__", BASE_CSS)


# ------------------------------------------------------------------- routes

@app.route("/health")
def health():
    return "ok", 200


@app.route("/")
def index():
    links = load_links()
    for link in links:
        link["domain"] = urlparse(link.get("url", "")).netloc
    return render_template_string(PUBLIC_HTML, links=links)


def admin_password():
    return os.environ.get("ADMIN_PASSWORD") or ""


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/admin")
def admin():
    if not session.get("admin"):
        return render_template_string(
            LOGIN_HTML,
            messages=get_flashed_messages(),
            admin_configured=bool(admin_password()),
        )
    links = load_links()
    editing = None
    edit_id = request.args.get("edit")
    if edit_id:
        editing = next((l for l in links if l.get("id") == edit_id), None)
    return render_template_string(
        ADMIN_HTML,
        links=links,
        editing=editing,
        messages=get_flashed_messages(category_filter=["message"]),
        errors=get_flashed_messages(category_filter=["error"]),
    )


@app.route("/admin/login", methods=["POST"])
def admin_login():
    if not admin_password():
        flash("Admin password is not configured on this server.", "error")
        return redirect(url_for("admin"))
    if hmac.compare_digest(request.form.get("password", ""), admin_password()):
        session["admin"] = True
        return redirect(url_for("admin"))
    flash("Wrong password.", "error")
    return redirect(url_for("admin"))


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("admin"))


@app.route("/admin/save", methods=["POST"])
@login_required
def admin_save():
    links = load_links()
    link_id = (request.form.get("id") or "").strip()
    title = (request.form.get("title") or "").strip()
    url = (request.form.get("url") or "").strip()
    description = (request.form.get("description") or "").strip()
    tags = parse_tags(request.form.get("tags"))
    video = (request.form.get("video") or "").strip()

    if not title:
        flash("Title is required.", "error")
        return redirect(url_for("admin"))
    if not valid_url(url):
        flash("URL must start with http:// or https://.", "error")
        return redirect(url_for("admin"))

    if link_id:
        link = next((l for l in links if l.get("id") == link_id), None)
        if not link:
            flash("That link no longer exists.", "error")
            return redirect(url_for("admin"))
        link.update(title=title, url=url, description=description,
                    tags=tags, video=video)
        flash('Saved "%s".' % title)
    else:
        links.append({
            "id": unique_id(links, title),
            "title": title,
            "url": url,
            "description": description,
            "tags": tags,
            "video": video,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        flash('Added "%s".' % title)
    save_links(links)
    return redirect(url_for("admin"))


@app.route("/admin/delete/<link_id>", methods=["POST"])
@login_required
def admin_delete(link_id):
    links = load_links()
    kept = [l for l in links if l.get("id") != link_id]
    if len(kept) == len(links):
        flash("That link no longer exists.", "error")
    else:
        removed = next(l for l in links if l.get("id") == link_id)
        save_links(kept)
        flash('Deleted "%s".' % removed.get("title", link_id))
    return redirect(url_for("admin"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
