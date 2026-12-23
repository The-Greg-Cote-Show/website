"""Builds the whole site into _site/ from the podcast feed. Standard library only.

  python build.py            fetch the feed, then build
  python build.py --offline  build from the saved data/episodes.json
BASE_PATH (environment) is the folder the site is served from, e.g. /website
"""
import hashlib, html, json, os, re, shutil, sys, time, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"
DATA = ROOT / "data" / "episodes.json"
C = json.loads((ROOT / "site.json").read_text("utf-8"))
ICONS = json.loads((ROOT / "icons.json").read_text("utf-8"))
BASE = os.environ.get("BASE_PATH", "").rstrip("/")
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
e = html.escape


class Clean(HTMLParser):
    """Keeps only simple formatting and web links from show notes."""
    OK = {"p", "br", "strong", "b", "em", "i", "u", "ul", "ol", "li", "a"}

    def __init__(self):
        super().__init__()
        self.out, self.text = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.OK:
            return
        if tag == "a":
            href = dict(attrs).get("href") or ""
            ok = re.match(r"(https?://|mailto:)", href, re.I)
            self.out.append(f'<a href="{e(href)}" rel="noopener">' if ok else "<a>")
        else:
            self.out.append(f"<{tag}>")
        if tag in ("p", "br", "li"):
            self.text.append(" ")

    def handle_endtag(self, tag):
        if tag == "p" and self.text and self.text[-1].strip()[-1:].isalnum():
            self.text.append(".")  # so summaries do not run paragraphs together
        if tag in self.OK and tag != "br":
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        self.out.append(e(data))
        self.text.append(data)


def slugify(title):
    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[-\s]+", "-", re.sub(r"[^\w\s-]", "", t)).strip("-_")


def get(link):
    req = urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8")


def from_feed(playlist):
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    root = ET.fromstring(get("https://www.youtube.com/feeds/videos.xml?playlist_id=" + playlist))
    return [(v.findtext("yt:videoId", "", ns), v.findtext("a:title", "", ns)) for v in root.findall("a:entry", ns)]


def from_page(playlist):
    page_html = get("https://www.youtube.com/playlist?list=" + playlist)
    data, _ = json.JSONDecoder().raw_decode(page_html, page_html.index("{", page_html.index("ytInitialData =")))
    out = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            if "playlistVideoRenderer" in x:
                v = x["playlistVideoRenderer"]
                out.append((v["videoId"], "".join(r["text"] for r in v["title"]["runs"])))
            elif "lockupViewModel" in x:
                v = x["lockupViewModel"]
                out.append((v["contentId"], v["metadata"]["lockupMetadataViewModel"]["title"]["content"]))
            else:
                for y in x.values():
                    walk(y)
    walk(data)
    return out


def videos():
    """Episode number -> YouTube id, from the Episodes playlist.

    YouTube's feed fails often, so the playlist page is the backup. If both fail,
    saved videos stay and the next scheduled build tries again."""
    for source in (from_feed, from_page, from_feed, from_page):
        try:
            found = {}
            for vid, title in source(C["youtube_playlist"]):
                m = re.search(r"\bEpisode (\d+)", title)
                if m and int(m[1]) >= 194 and re.fullmatch(r"[\w-]{11}", vid):  # numbers restarted yearly before 194
                    found.setdefault(m[1], vid)
            if found:
                print(f"YouTube: {len(found)} episode videos via {source.__name__}, newest is {max(found, key=int)}")
                return found
            print(f"YouTube: {source.__name__} found nothing")
        except (OSError, ET.ParseError, ValueError, KeyError, TypeError) as err:
            print(f"YouTube: {source.__name__} failed: {err}")
        time.sleep(3)
    print("::warning::YouTube could not be read, so new episode videos were not added this time.")
    return {}


def fetch():
    req = urllib.request.Request(C["feed"], headers={"User-Agent": "podcast-site-builder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        items = ET.fromstring(r.read()).find("channel").findall("item")
    old = json.loads(DATA.read_text("utf-8")) if DATA.exists() else []
    # An episode keeps the address it was first published at, even if it is retitled.
    known = {x["guid"]: x["slug"] for x in old}
    saved, tube = {x["guid"]: x.get("video", "") for x in old}, videos()
    eps = []
    for i in items:
        title, enc = (i.findtext("title") or "").strip(), i.find("enclosure")
        if enc is None or not title:
            continue
        guid = i.findtext("guid")
        d = parsedate_to_datetime(i.findtext("pubDate"))
        m = re.search(r"Episode (\d+)(?:\s+-\s+(.+))?$", title)
        eps.append({
            "guid": guid, "title": title, "date": d.isoformat(),
            "number": m[1] if m else "", "name": (m[2] if m and m[2] else ""),
            "slug": known.get(guid) or C["slug_overrides"].get(title) or slugify(title),
            "audio": enc.get("url"), "duration": (i.findtext(ITUNES + "duration") or "").removeprefix("0"),
            "notes": i.findtext("description") or "",
            "video": saved.get(guid) or tube.get(m[1] if m else "", ""),
        })
    if len(eps) < max(1, len(old) - 5):
        sys.exit(f"Feed has {len(eps)} episodes but {len(old)} are saved. Stopping so the site is not gutted.")
    slugs = [x["slug"] for x in eps]
    if len(set(slugs)) != len(slugs):
        sys.exit("Two episodes have the same address: " + ", ".join({s for s in slugs if slugs.count(s) > 1}))
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(json.dumps(eps, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    return eps


def url(path=""):
    return f"{BASE}/{path}"


def day(ep):
    d = parsedate(ep)
    return f"{d:%b} {d.day}, {d.year}"


def parsedate(ep):
    from datetime import datetime
    return datetime.fromisoformat(ep["date"])


def head(ep):
    return ep["name"] or f"Episode {ep['number']}" if ep["number"] else ep["title"]


def meta(ep):
    bits = [f"Episode {ep['number']}" if ep["name"] else "", day(ep), ep["duration"]]
    return " &middot; ".join(e(b) for b in bits if b)


def links(rows, cls):
    out = "".join(f'<li><a href="{e(u)}"><svg class="i-{k}" viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[k]}"/></svg>'
                  f'<span>{e(n)}</span></a></li>' for n, u, k in rows)
    return f'<ul class="{cls}">{out}</ul>'


MIC = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a4 4 0 0 0 4-4V5a4 4 0 0 0-8 0v6a4 4 0 0 0 4 4zm7-4a1 1 0 0 0-2 0 5 5 0 0 1-10 0 '
       '1 1 0 0 0-2 0 7 7 0 0 0 6 6.9V20H8.500a1 1 0 0 0 0 2h7a1 1 0 0 0 0-2H13v-2.100A7 7 0 0 0 19 11z"/></svg>')
NAV = [("Episodes", "episodes/"), ("Videos", "videos/"), ("Shop", "store/"), ("About", "about/"), ("Contact", "contact/")]


def asset(name):
    """Address that changes when the file does, so browsers never mix old styles with new pages."""
    return f"{BASE}/static/{name}?v={hashlib.sha256((ROOT / 'static' / name).read_bytes()).hexdigest()[:8]}"


# The site's look is "look" in site.json; styles are in static/looks.css.
# "python build.py --looks" adds a bar for comparing them all on this computer.
LOOKS = [("current", "First version"), ("theater", "Theater"), ("theater-miami", "Theater Miami"), ("rundown", "Rundown"), ("miami", "Miami")]
FONTS = {"current": ["Lato", "Oxygen"], "theater": ["Archivo"], "theater-miami": ["Outfit"], "rundown": ["Figtree"], "miami": ["Outfit"]}
COMPARE = "--looks" in sys.argv
if C["look"] not in FONTS:
    sys.exit(f'"look" in site.json must be one of: {", ".join(FONTS)}')
FAMILIES = "&".join(f"family={f}:wght@400;700" for f in (sorted(set(sum(FONTS.values(), []))) if COMPARE else FONTS[C["look"]]))
LOOK_HEAD = f"""<script>{{
  const all = {json.dumps([k for k, _ in LOOKS])};
  let look = new URLSearchParams(location.search).get("look");
  try {{ if (all.includes(look)) localStorage.setItem("look", look); else look = localStorage.getItem("look"); }} catch {{}}
  if (!all.includes(look)) look = "{C['look']}";
  document.documentElement.dataset.look = look;
  addEventListener("DOMContentLoaded", () => document.querySelector(`.looks a[href="?look=${{look}}"]`).setAttribute("aria-current", "true"));
}}</script>
"""
LOOK_BAR = ('<nav class="looks" aria-label="Preview looks"><div class="wrap"><span>Preview look:</span>'
            + "".join(f'<a href="?look={k}">{n}</a>' for k, n in LOOKS) + "</div></nav>")


def page(path, title, body, desc=None, extra=""):
    full = C["title"] if not title else f"{title} | {C['title']}"
    nav = "".join(f'<a href="{url(p)}"{" aria-current=page" if path.startswith(p) else ""}>{n}</a>' for n, p in NAV)
    extras = "".join(f'<a href="{e(u)}">{e(n)}<span>{e(d)}</span></a>' for n, d, u in C["extras"])
    robots = '<meta name="robots" content="noindex">' if C["preview"] else f'<link rel="canonical" href="{C["live_url"]}/{path}">'
    fab = "" if path == "voicemail/" else f'<a class="fab" href="{url("voicemail/")}" aria-label="Leave a voicemail">{MIC}</a>'
    doc = f"""<!doctype html>
<html lang="en" data-look="{C['look']}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(full)}</title>
<meta name="description" content="{e(desc or C['description'])}">
<meta property="og:title" content="{e(title or C['title'])}">
<meta property="og:description" content="{e(desc or C['description'])}">
<meta property="og:image" content="{C['live_url'] + '/static/share.jpg' if not C['preview'] else url('static/share.jpg')}">
<meta name="theme-color" content="#000000">
{robots}
<link rel="icon" href="{url('static/icon.png')}">
<link rel="alternate" type="application/rss+xml" title="{e(C['title'])}" href="{e(C['feed'])}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?{FAMILIES}&display=swap">
<link rel="stylesheet" href="{asset('style.css')}">
<link rel="stylesheet" href="{asset('looks.css')}">
<script src="{asset('app.js')}" defer></script>
{LOOK_HEAD if COMPARE else ''}{extra}</head>
<body>
<a class="skip" href="#main">Skip to content</a>
{LOOK_BAR if COMPARE else ''}
<header class="top"><div class="wrap">
<a class="brand" href="{url()}"><img src="{url('static/logo-small.webp')}" width="44" height="44" alt=""><span>The Greg Cote Show <span class="with">with Greg Cote</span></span></a>
<nav aria-label="Main">{nav}<details class="more"><summary>More</summary><div>{extras}</div></details></nav>
{links(C['social'], 'icons')}
</div></header>
<main id="main"{' class="home"' if not path else ""}>{body}</main>
<footer><div class="wrap">
<div><strong>{e(C['title'])}</strong><p>&copy; That Kinda Thing Productions, L.L.C.</p></div>
<nav aria-label="Footer">{nav}<a href="{url('reviews/')}">Reviews</a><a href="{url('voicemail/')}">Voicemail</a></nav>
{links(C['social'], 'icons')}
</div></footer>
{fab}
</body>
</html>
"""
    f = OUT / path / "index.html" if not path.endswith(".html") else OUT / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(doc, "utf-8", newline="\n")


def thumb(ep, cls="thumb"):
    if ep.get("video"):
        return f'<span class="{cls}"><img src="https://i.ytimg.com/vi/{e(ep["video"])}/mqdefault.jpg" width="320" height="180" alt="" loading="lazy"></span>'
    return f'<span class="{cls} plain"><span>{e(ep["number"]) or "GCS"}</span></span>'


def player(ep):
    return (f'<div class="player" data-length="{e(ep["duration"])}">{thumb(ep, "cover")}<div class="deck">'
            f'<p class="track"><span>Listen</span><strong>{e(head(ep))}</strong></p>'
            f'<audio controls preload="none" src="{e(ep["audio"])}" aria-label="Play {e(head(ep))}"></audio></div></div>')


def video(ep):
    if not ep.get("video"):
        return ""
    return (f'<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{e(ep["video"])}" title="Video: {e(head(ep))}" '
            'allow="fullscreen; picture-in-picture; encrypted-media" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe></div>')


def full(ep):
    return f"Episode {ep['number']}: {ep['name']}" if ep["name"] else head(ep)


def screen(eps):
    """The Videos page player: newest episode first, stepping back one at a time. app.js does the switching;
    without JavaScript the Next link opens that episode's page, which has the video on it."""
    eps = [x for x in eps if x.get("video")]
    if not eps:
        return ""
    shows = json.dumps([[x["video"], full(x), day(x), url(x["slug"] + "/")] for x in eps], ensure_ascii=False).replace("<", "\\u003c")
    now, then = eps[0], eps[1] if len(eps) > 1 else None
    arrow = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>'
    following = (f'<a class="next" href="{url(then["slug"] + "/")}"><span class="words"><span class="meta">Next:</span> <strong>{e(full(then))}</strong></span>'
                 f'<span class="arrow">{arrow}</span></a>') if then else ""
    return (f'<div class="screen"><div class="reel"><div class="current"><button class="arrow back" type="button" hidden>{arrow}</button>'
            f'<div aria-live="polite"><p class="meta"><span class="which">Latest episode</span> &middot; <span class="when">{day(now)}</span></p>'
            f'<h2><a href="{url(now["slug"] + "/")}">{e(full(now))}</a></h2></div></div>'
            f'{following}</div>'
            f'{video(now)}<script type="application/json" class="shows">{shows}</script></div>')


def row(ep):
    year = parsedate(ep).year
    return (f'<li data-year="{year}" data-find="{e((ep["title"] + " " + ep["text"]).lower())}">'
            f'<a href="{url(ep["slug"] + "/")}">{thumb(ep)}<span class="info"><span class="meta">{meta(ep)}</span>'
            f'<strong>{e(head(ep))}</strong><span class="desc">{e(ep["short"])}</span></span></a></li>')


def tabs(rows, path, label, cls):
    return (f'<nav class="{cls}" aria-label="{label}">'
            + "".join(f'<a href="{url(p)}"{" aria-current=page" if on else ""}>{e(n)}</a>' for n, p, on in rows) + "</nav>")


def shop_top(path):
    books = path == "store/books/"
    return ('<div class="wrap"><h1>Shop</h1>'
            + tabs([("Merch", "store/", not books), ("Books", "store/books/", books)], path, "Shop sections", "tabs"))


def designs():
    """Our own front for the show's store: one logo per collection. Each opens that Spreadshop topic."""
    art = "https://image.spreadshirtmedia.com/image-server/v1/compositions/"
    cards = "".join(f'<li><a href="#!{e(link)}"><img src="{art}{e(pic)},width=500,height=500,noPt=true,mediaType=webp" width="500" height="500" alt="" loading="lazy">'
                    f'<strong>{e(name)}</strong></a></li>' for name, link, pic in C["designs"])
    return (f'<ul class="designs">{cards}</ul><p class="shopbar"><a class="back" href="#">All designs</a>'
            '<a class="browse" href="#!/all">Browse every product</a><a class="cart" href="#!/basket">Cart</a></p>')


# The store loads when a design is picked. An address ending in #!/something is inside the store; anything else shows our designs.
SHOP_JS = """const store = () => {
  const open = /^#!\\/./.test(location.hash), page = document.querySelector(".shopfront");
  page.classList.toggle("open", open);
  page.classList.toggle("topic", /[?&]collection=/.test(location.hash));
  if (open && !window.storeLoading) {
    window.storeLoading = true;
    document.head.append(Object.assign(document.createElement("script"), { src: "%s" }));
  }
};
addEventListener("hashchange", store);
addEventListener("popstate", store);
store();"""


def merch(name, path, shop):
    """The real Spreadshop, running inside our page. Spreadshop allows one store per page, so each gets its own.

    Browsing and the cart stay here; Spreadshop's own page takes the address and payment."""
    home = f"https://{shop}.myspreadshop.com"
    config = json.dumps({"shopName": shop, "prefix": home, "baseId": "merch", "updateMetadata": False})
    client, front = f"{home}/js/shopclient.nocache.js", path == "store/"
    start = f"<script>{SHOP_JS % client}</script>" if front else f'<script src="{client}" async></script>'
    return (shop_top(path) + tabs([(n, p, p == path) for n, p, _ in C["merch"]], path, "Merch stores", "stores")
            + (f'<div class="shopfront">{designs()}' if front else "<div>")
            + f'<div class="merch"><div id="merch"><p>Loading the store. If it does not appear, <a href="{home}">open it on Spreadshop</a>.</p></div></div></div>'
            f'<script>var spread_shop_config = {config};</script>{start}'
            + (f'<noscript><p class="notice">Shopping here needs JavaScript. You can <a href="{home}">shop on Spreadshop</a> instead.</p></noscript>' if front else "")
            + "</div>")


def book(b):
    cover = (f'<img src="{url("static/" + b["cover"])}" alt="" loading="lazy">' if b["cover"]
             else f'<span class="nocover" aria-hidden="true">{e(b["title"])}</span>')
    buy = "".join(f'<a class="btn{"" if n else " light"}" href="{e(u)}">{e(t)}</a>' for n, (t, u) in enumerate(b["buy"]))
    return (f'<li>{cover}<div><h2>{e(b["title"])}</h2><p class="meta">By {e(b["by"])}</p><p>{e(b["about"])}</p>'
            f'<p class="buy">{buy}</p></div></li>')


def build(eps):
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "static", OUT / "static")
    for ep in eps:
        c = Clean()
        c.feed(ep["notes"])
        c.close()
        ep["html"], ep["text"] = "".join(c.out), re.sub(r"\s+", " ", "".join(c.text)).strip()
        ep["short"] = ep["text"] if len(ep["text"]) < 230 else ep["text"][:230].rsplit(" ", 1)[0] + "..."
    new = eps[0]

    art = f' style="--art:url(https://i.ytimg.com/vi/{e(new["video"])}/mqdefault.jpg)"' if new.get("video") else ""
    page("", "", f"""
<section class="now{'' if new.get('video') else ' novideo'}"{art}><div class="wrap">
<div class="watch">{video(new)}
<p class="reach">Talk to us: <a href="{url('voicemail/')}">Leave a voicemail</a>, <a href="{url('contact/')}">send an email</a> or <a href="{url('reviews/')}">rate and review the show</a>.</p>
<div class="listen">{player(new)}</div></div>
<div class="about"><p class="meta">Latest episode &middot; {day(new)}</p>
<h1><a href="{url(new['slug'] + '/')}">{e(head(new))}</a></h1>
<p>{e(new['short'])}</p><p><a class="btn light" href="{url(new['slug'] + '/')}">Show notes</a></p>
{links(C['players'], 'apps')}</div>
</div></section>
<section class="talk"><div class="wrap"><div><h2>Get on the show</h2>
<p>Got a take, a gripe or a question for Greg? Leave a voicemail and you might hear it on an episode.</p>
<p class="acts"><a class="btn light" href="{url('voicemail/')}">{MIC} Leave a voicemail</a> <a class="btn" href="{url('contact/')}">Send an email</a></p></div>
</div></section>
<section class="wrap recent"><div class="bar"><h2>Recent episodes</h2><a href="{url('episodes/')}">View all {len(eps)}</a></div>
<ul class="list">{''.join(row(x) for x in eps[1:9])}</ul></section>
""")

    years = sorted({parsedate(x).year for x in eps}, reverse=True)
    page("episodes/", "Episodes", f"""<div class="wrap"><h1>Episodes</h1>
<form class="filter" role="search"><label>Search <input type="search" id="q" placeholder="Guest, topic or title" autocomplete="off"></label>
<label>Year <select id="year"><option value="">All years</option>{''.join(f'<option>{y}</option>' for y in years)}</select></label></form>
<p id="count" role="status">{len(eps)} episodes</p>
<ul class="list" id="episodes">{''.join(row(x) for x in eps)}</ul></div>""", f"All {len(eps)} episodes of {C['title']}.")

    for n, ep in enumerate(eps):
        near = [("Newer", eps[n - 1])] if n else []
        near += [("Older", eps[n + 1])] if n + 1 < len(eps) else []
        ld = json.dumps({"@context": "https://schema.org", "@type": "PodcastEpisode", "name": ep["title"],
                         "datePublished": ep["date"], "description": ep["short"],
                         "associatedMedia": {"@type": "MediaObject", "contentUrl": ep["audio"]},
                         "partOfSeries": {"@type": "PodcastSeries", "name": C["title"], "url": C["live_url"]}}).replace("<", "\\u003c")
        page(ep["slug"] + "/", ep["title"], f"""<article class="wrap narrow">
<p class="meta">{meta(ep)}</p><h1>{e(head(ep))}</h1>{video(ep)}{player(ep)}
{links(C['players'], 'apps')}
<h2>Show notes</h2><div class="notes">{ep['html']}</div>
<nav class="near" aria-label="More episodes">{''.join(f'<a href="{url(x["slug"] + "/")}"><span>{w}</span>{e(head(x))}</a>' for w, x in near)}</nav>
</article>""", ep["short"], f'<script type="application/ld+json">{ld}</script>\n')

    page("videos/", "Videos", f'<div class="wrap"><h1>Videos</h1>{screen(eps)}'
         f'<p><a href="https://www.youtube.com/playlist?list={C["youtube_playlist"]}">See the full playlist on YouTube</a></p></div>')
    for name, path, shop in C["merch"]:
        page(path, "Shop" if path == "store/" else f"{name} merch", merch(name, path, shop), "Shirts, hats, mugs and more from The Greg Cote Show.")
    page("store/books/", "Books", shop_top("store/books/") + '<ul class="books">' + "".join(book(b) for b in C["books"]) + "</ul></div>",
         "Books by Greg Cote.")
    page("about/", "About", f"""<div class="wrap narrow"><h1>About</h1><p>{e(C['description'])}</p>
<p>New episodes come out every Monday.</p><h2>Listen</h2>{links(C['players'], 'apps')}
<h2>Follow</h2>{links(C['social'], 'apps')}</div>""")
    page("follow/", "Follow", f'<div class="wrap narrow"><h1>Follow the show</h1>{links(C["players"], "apps")}{links(C["social"], "apps")}</div>')
    page("reviews/", "Reviews", f"""<div class="wrap narrow"><h1>Reviews</h1><p>Like the show? A rating helps new listeners find it.</p>
{links([("Rate on Apple Podcasts", C["players"][0][1], "applepodcasts"), ("Rate on Spotify", C["players"][1][1], "spotify")], "apps")}</div>""")

    off = '<p class="notice">Preview: this form is not connected yet, so nothing can be sent from here.</p>'
    page("contact/", "Contact", f"""<div class="wrap narrow"><h1>Send an email</h1>
<p>Would you rather talk? <a href="{url('voicemail/')}">Leave a voicemail</a>.</p>{'' if C['message_endpoint'] else off}
<form id="contact" class="stack" data-endpoint="{e(C['message_endpoint'])}">
<label>Your name <input name="name" autocomplete="name" required maxlength="100"></label>
<label>Email address <input name="email" type="email" autocomplete="email" required maxlength="200"></label>
<label>Message <textarea name="message" rows="7" required maxlength="5000"></textarea></label>
<label class="trap" aria-hidden="true">Leave blank <input name="website" tabindex="-1" autocomplete="off"></label>
<button class="btn light"{'' if C['message_endpoint'] else ' disabled'}>Send message</button><p class="status" role="status"></p></form></div>""")
    page("voicemail/", "Leave a voicemail", f"""<div class="wrap narrow"><h1>Leave a voicemail</h1>
<p>Record up to {C['voicemail_seconds'] // 60} minutes right here in your browser. You can listen back before you send it.</p>{'' if C['voicemail_endpoint'] else off}
<div id="vm" data-endpoint="{e(C['voicemail_endpoint'])}" data-max="{C['voicemail_seconds']}">
<p class="clock" aria-live="off">0:00</p>
<button class="btn red" id="rec" type="button">Start recording</button>
<div id="review" hidden><audio controls id="playback"></audio>
<form class="stack"><label>Your name <input name="name" autocomplete="name" required maxlength="100"></label>
<label>Email address <input name="email" type="email" autocomplete="email" required maxlength="200"></label>
<button class="btn light"{'' if C['voicemail_endpoint'] else ' disabled'}>Send voicemail</button></form></div>
<p class="status" role="status"></p></div>
<p class="fine">By recording, you consent to being recorded and to your message being stored, edited and publicly used by this podcast.</p>
<noscript><p class="notice">Recording needs JavaScript. You can still <a href="{url('contact/')}">send an email</a>.</p></noscript></div>""")
    page("404.html", "Page not found", f"""<div class="wrap narrow"><h1>That page isn't here</h1>
<p>Try the <a href="{url('episodes/')}">full episode list</a>.</p></div>""")

    if C["preview"]:
        (OUT / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    else:
        paths = ["", "voicemail/", "store/books/"] + [p for _, p, _ in C["merch"] if p != "store/"] + [p for _, p in NAV] + [x["slug"] + "/" for x in eps]
        (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {C['live_url']}/sitemap.xml\n")
        (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                         + "".join(f"<url><loc>{C['live_url']}/{p}</loc></url>" for p in paths) + "</urlset>\n")
    print(f"Built {len(eps)} episodes. Latest: {new['title']}")


if __name__ == "__main__":
    build(json.loads(DATA.read_text("utf-8")) if "--offline" in sys.argv else fetch())
