# The Greg Cote Show website

A static site built from the podcast feed. Publish an episode on Captivate and it appears here by itself.

- `site.json`: links, shop items, text and settings
- `static/style.css`: the look (colors are at the top)
- `build.py`: turns the feed into pages, standard Python only
- `check.py`: catches broken links and missing episodes before anything goes out
- `.github/workflows/site.yml`: rebuilds on every change, around the Monday release, and every 6 hours

Preview on a PC: `python build.py`, then `python -m http.server 8000 -d _site`, then open http://localhost:8000

`"preview": true` in `site.json` keeps search engines away. Leave it on until the real domain moves.
Voicemail and contact need `voicemail_endpoint` and `message_endpoint`, a service that receives them. GitHub Pages cannot.
