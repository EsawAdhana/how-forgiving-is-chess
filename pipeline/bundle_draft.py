"""Bundle the draft page (draft/index.html + style.css + the scripts + data) into one standalone HTML
file, draft/dist/index.html, that opens straight from disk (double-click it) or from any static host.

The CSS, the scripts index.html loads from draft/js/ (in the same order), draft.json,
lede.json, and examples.json are inlined, so no local server is needed. Only D3 and the two fonts
come from the web. js/main.js reads window.EMBED before it tries fetch(). Of draft.json, only the
parts the scripts read are inlined (it also holds numbers from older drafts of the page).

Usage (from Final/): python3 -I pipeline/bundle_draft.py
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent / "draft"
OUT = ROOT / "dist" / "index.html"


def safe(text):
    # nothing inside an inline <script> or <style> may close the tag early
    return text.replace("</", "<\\/")


def main():
    css = (ROOT / "style.css").read_text()
    html = (ROOT / "index.html").read_text()
    scripts = re.findall(r'<script src="(js/[^"]+)"></script>', html)  # D3 doesn't match
    assert scripts, "no js/ scripts found in index.html"
    js = "\n".join((ROOT / name).read_text() for name in scripts)
    embed = {name: json.loads((ROOT / "data" / f"{name}.json").read_text()) for name in ["draft", "lede", "examples"]}
    # keep the draft.json keys the scripts read, like data.after or draftData.meta
    used = set(re.findall(r"\b(?:data|draftData)\.([A-Za-z_0-9]+)", js))
    dropped = sorted(set(embed["draft"]) - used)
    embed["draft"] = {key: value for key, value in embed["draft"].items() if key in used}
    assert {"meta", "after", "leads"} <= set(embed["draft"]), "lost a key the page needs"
    print("left out of draft.json:", ", ".join(dropped))
    body = html[html.index("<main"):html.index("</main>") + len("</main>")]  # the article text lives in index.html
    title = re.search(r"<title>(.*?)</title>", html).group(1)  # the page title, also from index.html
    description = re.search(r'<meta name="description" content="(.*?)">', html).group(1)
    assert "</style" not in css.lower()
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{description}">
<link rel="icon" href="data:,">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@400;500;700&family=Source+Serif+4:opsz,wght@8..60,400;8..60,700&display=swap">
<style>
{css}
</style>
</head>
<body>
{body}
<div id="tip" class="tip"></div>
<script src="https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"></script>
<script>window.EMBED = {safe(json.dumps(embed, separators=(",", ":")))};</script>
<script>
{safe(js)}
</script>
</body>
</html>
"""
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(page)
    print(f"wrote {OUT} ({len(page) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
