# The Greg Cote Show website

A static site built from the podcast feed. Publish an episode on Captivate and it appears here by itself.

- `site.json`: links, shop items, text and settings
- `"merch"` in `site.json`: the Spreadshop stores shown on the Shop page. Products and prices come from Spreadshop by themselves
- `"designs"` in `site.json`: the logos on the Shop page. Each has a name, the topic's address on Spreadshop, and the artwork to show
- `"books"` in `site.json`: the Books page, with a cover image in `static/` and buy links for each
- `static/style.css`: the base styles
- `static/looks.css`: the looks built on it. `"look"` in `site.json` picks one; `theater-miami` is Theater in teal, gold and orange
- `"extras"` in `site.json`: the sites in the More menu
- `build.py`: turns the feed into pages, standard Python only
- `check.py`: catches broken links and missing episodes before anything goes out
- `.github/workflows/site.yml`: rebuilds on every change, around the Monday release, and every 6 hours

Preview on a PC: `python build.py`, then `python -m http.server 8000 -d _site`, then open http://localhost:8000

`"preview": true` in `site.json` keeps search engines away. Leave it on until the real domain moves.
Voicemail and contact need `voicemail_endpoint` and `message_endpoint`, a service that receives them. GitHub Pages cannot.
