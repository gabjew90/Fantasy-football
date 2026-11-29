"""Inject board.json / wr.json into the templates -> $BOARD_OUT/stash_board.html, wr_board.html.
With --preview also writes *_preview.html with d3 inlined (for offline screenshot checks)."""
import os, sys
import config as C

D3 = '<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js"></script>'


boards = [("board_template.html", "board.json", "stash_board.html"), ("wr_template.html", "wr.json", "wr_board.html")]
for tpl, data, out in boards:
    path = f"{C.HERE}/{tpl}"
    path = path if os.path.exists(path) else path.replace(".html", ".txt")   # source page ships templates as .txt
    h = open(path, encoding="utf-8").read().replace("__DATA__", open(f"{C.OUT}/{data}", encoding="utf-8").read())
    open(f"{C.OUT}/{out}", "w", encoding="utf-8").write(h); print("wrote", f"{C.OUT}/{out}")
    if "--preview" in sys.argv:
        d3 = open(os.environ.get("D3_JS", "node_modules/d3/dist/d3.min.js"), encoding="utf-8").read()
        open(f"{C.OUT}/{out.replace('.html', '_preview.html')}", "w", encoding="utf-8").write(
            '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head><body>'
            + h.replace(D3, "<script>" + d3 + "</script>") + "</body></html>")
