# machine poetry

The public page (mora02.de) that plays poems word by word as QR codes, and everything it needs.

| Here | What |
|------|------|
| `index.php`, `impressum.html`, `.htaccess` | the page; the filled-in imprint is not in git, `impressum.example.html` is |
| `css/`, `js/` | look and player; `css/tokens.css` holds the page's own greys |
| `looks/` | links to the animations `poetry-*`, which the pixel studio edits |
| `poems/` | link to the folder the agent's tool `poem_publish` writes to (not in git) |
| `tools/poetry-site.py` | build, upload, watch, preview, reset |
| `tools/plan.js` | the plan: which poem is on air when |
| `tests/` | `test_page.py`, `test_plan.js`, `test_upload.py` |

**Whatever is saved here or in the pixel studio is public within seconds**: a service runs `tools/poetry-site.py watch`.
To look first: `python3 apps/poetry/tools/poetry-site.py preview`, which shows the page on this machine only.

Not here, because others use it too:

- `apps/pilot/ui/js/pixel-motion.js`, `pixel-qr.js`: the pixel studio's player
- the agent, its standing order and its tools `poem_brief` and `poem_publish` (`mora02_core/poetry.py`): made in the agent builder
- `output/_default/poetry-site/`: the built copy, what was uploaded, and the archive of `reset`
