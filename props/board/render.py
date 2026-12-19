"""legs.json + prop_template.html -> prop_board.html (and a preview with d3 inlined)."""
import json, sys, markdown
HERE = sys.argv[1] if len(sys.argv) > 1 else "."
d = json.load(open(f"{HERE}/legs.json"))
for L in d["legs"]:
    L["card_html"] = markdown.markdown(L.get("md") or "", extensions=["tables"])
tpl = f"{HERE}/prop_template.html"
import os
if not os.path.exists(tpl):          # the source page ships the template as .txt
    tpl = f"{HERE}/prop_template.txt"
h = open(tpl).read().replace("__DATA__", json.dumps(d).replace("</", "<\\/"))
open(f"{HERE}/prop_board.html", "w").write(h)
if len(sys.argv) > 2:
    d3 = open(sys.argv[2]).read()
    open(f"{HERE}/prop_preview.html", "w").write('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head><body>'
        + h.replace('<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js"></script>', "<script>" + d3 + "</script>") + "</body></html>")
print("ok", len(d["legs"]))
