"""Builds the whole site into _site/ from the podcast feed. Standard library only.

  python build.py            fetch the feed, then build
  python build.py --offline  build from the saved data/episodes.json
BASE_PATH (environment) is the folder the site is served from, e.g. /website
"""
import html, json, os, re, shutil, sys, time, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"
DATA = ROOT / "data" / "episodes.json"
C = json.loads((ROOT / "site.json").read_text("utf-8"))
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
    return f"{d:%B} {d.day}, {d.year}"


def parsedate(ep):
    from datetime import datetime
    return datetime.fromisoformat(ep["date"])


def head(ep):
    return ep["name"] or f"Episode {ep['number']}" if ep["number"] else ep["title"]


def meta(ep):
    bits = [f"Episode {ep['number']}" if ep["name"] else "", day(ep), ep["duration"]]
    return " &middot; ".join(e(b) for b in bits if b)


def links(rows, cls):
    return f'<ul class="{cls}">' + "".join(f'<li><a href="{e(u)}">{e(n)}</a></li>' for n, u in rows) + "</ul>"


NAV = [("Episodes", "episodes/"), ("Videos", "videos/"), ("Shop", "store/"), ("About", "about/"), ("Contact", "contact/")]


def page(path, title, body, desc=None, extra=""):
    full = C["title"] if not title else f"{title} | {C['title']}"
    nav = "".join(f'<a href="{url(p)}"{" aria-current=page" if p == path else ""}>{n}</a>' for n, p in NAV)
    robots = '<meta name="robots" content="noindex">' if C["preview"] else f'<link rel="canonical" href="{C["live_url"]}/{path}">'
    early = looks = ""
    if C["preview"]:  # look picker, for choosing a design. Goes away when preview is off.
        early = f'''<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:ital,wdth,wght@0,100..125,400..900;1,100..125,400..900&family=Bowlby+One&family=Karla:wght@400;600;700&family=Libre+Franklin:wght@400;600;900&display=swap">
<link rel="stylesheet" href="{url('static/looks.css')}">
<script>(()=>{{let k=new URLSearchParams(location.search).get("look");try{{k?localStorage.look=k:k=localStorage.look}}catch{{}}document.documentElement.dataset.look=k||"first"}})()</script>
'''
        looks = '<div class="looks" role="group" aria-label="Try a look"><span>Try a look</span>' + "".join(
            f'<button type="button" data-set="{k}">{n}</button>' for k, n in
            [("first", "First pass"), ("sports", "Sports section"), ("program", "Game program"), ("news", "Local news")]) + "</div>\n"
    doc = f"""<!doctype html>
<html lang="en">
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
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Barlow:wght@400;500;600&display=swap">
<link rel="stylesheet" href="{url('static/style.css')}">
<script src="{url('static/app.js')}" defer></script>
{early}{extra}</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="top"><div class="wrap">
<a class="brand" href="{url()}"><img src="{url('static/logo.webp')}" width="56" height="56" alt="">The Greg Cote Show</a>
<nav aria-label="Main">{nav}</nav>
<a class="btn small" href="{url('voicemail/')}">Leave a voicemail</a>
</div></header>
<main id="main">{body}</main>
<footer><div class="wrap">
{links(C['players'], 'inline')}{links(C['social'], 'inline')}
<p>&copy; That Kinda Thing Productions, L.L.C.</p>
</div></footer>
{looks}</body>
</html>
"""
    f = OUT / path / "index.html" if not path.endswith(".html") else OUT / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(doc, "utf-8", newline="\n")


def player(ep):
    return f'<audio controls preload="none" src="{e(ep["audio"])}" aria-label="Play {e(head(ep))}"></audio>'


def video(ep):
    if not ep.get("video"):
        return ""
    return (f'<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{e(ep["video"])}" title="Video: {e(head(ep))}" '
            'allow="fullscreen; picture-in-picture; encrypted-media" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe></div>')


def row(ep):
    year = parsedate(ep).year
    return (f'<li data-year="{year}" data-find="{e((ep["title"] + " " + ep["text"]).lower())}">'
            f'<a href="{url(ep["slug"] + "/")}"><strong>{e(head(ep))}</strong><span>{meta(ep)}</span></a></li>')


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
    embed = (f'<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/videoseries?list={C["youtube_playlist"]}" '
             'title="Videos from The Greg Cote Show" loading="lazy" allowfullscreen '
             'referrerpolicy="strict-origin-when-cross-origin"></iframe></div>')

    page("", "", f"""
<section class="now{'' if new.get('video') else ' novideo'}"><div class="wrap">
<div class="now-head"><p class="label">This week's episode</p>
<h1><a href="{url(new['slug'] + '/')}">{e(head(new))}</a></h1><p class="meta">{meta(new)}</p></div>
{video(new)}
<div class="now-audio"><h2>Just listen</h2>{player(new)}{links(C['players'], 'players')}</div>
<p class="now-short">{e(new['short'])} <a href="{url(new['slug'] + '/')}">Show notes</a></p>
</div></section>
<div class="below wrap">
<section class="talk"><h2>Get on the show</h2>
<p>Got a take, a gripe or a question for Greg? Leave a voicemail and you might hear it on an episode.</p>
<p class="acts"><a class="btn" href="{url('voicemail/')}">Leave a voicemail</a> <a class="btn ghost" href="{url('contact/')}">Send an email</a></p></section>
<section class="recent"><h2>Recent episodes</h2>
<ul class="list">{''.join(row(x) for x in eps[1:9])}</ul>
<p><a class="more" href="{url('episodes/')}">All {len(eps)} episodes</a></p></section>
</div>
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
{links(C['players'], 'players')}
<h2>Show notes</h2><div class="notes">{ep['html']}</div>
<nav class="near" aria-label="More episodes">{''.join(f'<a href="{url(x["slug"] + "/")}"><span>{w}</span>{e(head(x))}</a>' for w, x in near)}</nav>
</article>""", ep["short"], f'<script type="application/ld+json">{ld}</script>\n')

    page("videos/", "Videos", f'<div class="wrap"><h1>Videos</h1>{embed}</div>')
    page("store/", "Shop", '<div class="wrap"><h1>Shop</h1><ul class="shop">' + "".join(
        f'<li><a href="{e(u)}"><strong>{e(n)}</strong><span>{e(d)}</span></a></li>' for n, d, u in C["shop"]) + "</ul></div>")
    page("about/", "About", f"""<div class="wrap narrow"><h1>About</h1><p>{e(C['description'])}</p>
<p>New episodes come out every Monday.</p><h2>Listen</h2>{links(C['players'], 'players')}
<h2>Follow</h2>{links(C['social'], 'players')}</div>""")
    page("follow/", "Follow", f'<div class="wrap narrow"><h1>Follow the show</h1>{links(C["players"], "players")}{links(C["social"], "players")}</div>')
    page("reviews/", "Reviews", f"""<div class="wrap narrow"><h1>Reviews</h1><p>Like the show? A rating helps new listeners find it.</p>
{links([("Rate on Apple Podcasts", C["players"][0][1]), ("Rate on Spotify", C["players"][1][1])], "players")}</div>""")

    off = '<p class="notice">Preview: this form is not connected yet, so nothing can be sent from here.</p>'
    page("contact/", "Contact", f"""<div class="wrap narrow"><h1>Send an email</h1>
<p>Would you rather talk? <a href="{url('voicemail/')}">Leave a voicemail</a>.</p>{'' if C['message_endpoint'] else off}
<form id="contact" class="stack" data-endpoint="{e(C['message_endpoint'])}">
<label>Your name <input name="name" autocomplete="name" required maxlength="100"></label>
<label>Email address <input name="email" type="email" autocomplete="email" required maxlength="200"></label>
<label>Message <textarea name="message" rows="7" required maxlength="5000"></textarea></label>
<label class="trap" aria-hidden="true">Leave blank <input name="website" tabindex="-1" autocomplete="off"></label>
<button class="btn"{'' if C['message_endpoint'] else ' disabled'}>Send message</button><p class="status" role="status"></p></form></div>""")
    page("voicemail/", "Leave a voicemail", f"""<div class="wrap narrow"><h1>Leave a voicemail</h1>
<p>Record up to {C['voicemail_seconds'] // 60} minutes right here in your browser. You can listen back before you send it.</p>{'' if C['voicemail_endpoint'] else off}
<div id="vm" data-endpoint="{e(C['voicemail_endpoint'])}" data-max="{C['voicemail_seconds']}">
<p class="clock" aria-live="off">0:00</p>
<button class="btn" id="rec" type="button">Start recording</button>
<div id="review" hidden><audio controls id="playback"></audio>
<form class="stack"><label>Your name <input name="name" autocomplete="name" required maxlength="100"></label>
<label>Email address <input name="email" type="email" autocomplete="email" required maxlength="200"></label>
<button class="btn"{'' if C['voicemail_endpoint'] else ' disabled'}>Send voicemail</button></form></div>
<p class="status" role="status"></p></div>
<p class="fine">By recording, you consent to being recorded and to your message being stored, edited and publicly used by this podcast.</p>
<noscript><p class="notice">Recording needs JavaScript. You can still <a href="{url('contact/')}">send an email</a>.</p></noscript></div>""")
    page("404.html", "Page not found", f"""<div class="wrap narrow"><h1>That page isn't here</h1>
<p>Try the <a href="{url('episodes/')}">full episode list</a>.</p></div>""")

    if C["preview"]:
        (OUT / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    else:
        paths = ["", "voicemail/"] + [p for _, p in NAV] + [x["slug"] + "/" for x in eps]
        (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {C['live_url']}/sitemap.xml\n")
        (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                         + "".join(f"<url><loc>{C['live_url']}/{p}</loc></url>" for p in paths) + "</urlset>\n")
    print(f"Built {len(eps)} episodes. Latest: {new['title']}")


if __name__ == "__main__":
    build(json.loads(DATA.read_text("utf-8")) if "--offline" in sys.argv else fetch())
