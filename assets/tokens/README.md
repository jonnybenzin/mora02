# Design tokens (Penpot round trip)

The JSON files here are the token set of the Pilot frontend, in the DTCG
multifile layout Penpot 2.17 exports (Tokens tab → Tools → Export → ZIP).
One file per set plus `$metadata.json` (set order, active sets) and `$themes.json`.

Sets:

- `palette.json`  colors: 13 grays, 6 hues × roles 40/60/90 (role, not lightness;
  green = local, pink = costs money)
- `typography.json`  primitives (`font.family/size/weight`, `text.case`) and the
  composite roles `typo.*` (h1, h2, h3, body, small, label, btn, mi, meta, code,
  input, badge, prose.*)
- `spacing.json`  `space.*` on a 4px grid and `radius.*` (sm/md/lg/full)
- `semantic.json`  theme-independent roles: `text.<role>.color` (one ink per typo
  role, the same everywhere) and `flow.prose.*` (rhythm in flow context only;
  inside layouts the container owns the spacing, text carries none)
- `theme/dark.json`, `theme/light.json`  the same names with different targets:
  `ink.primary/secondary/muted/inverse/accent`, `surface.page/panel`. Themes
  `mode/dark` and `mode/light` (in `$themes.json`) switch between them.
- `motion.json`  `motion.*` durations in ms (number tokens); `motion.<type>.<aspect>`
  names what a primitive animates (aspect `scale` = the transform below)
- `scale.json`  `scale.hover` / `scale.active` are the global factors (number tokens,
  1.1 = 110 %) for everything button-like. A type joins by an alias `scale.<type>.<state>`
  = `{scale.<state>}` (trigger does; toggle and select-pulldown deliberately not). The
  compiler reads only the per-type name: the state is drawn at its normal size, the factor
  becomes `transform: scale()`, so the neighbours keep their place; `motion.<type>.scale`
  is the duration. Penpot has no scale token; like motion it is read by name.
- `alpha.json`  `alpha.disabled` is the global disabled opacity; a type joins by an
  alias `alpha.<type>.disabled` = `{alpha.disabled}` that the designer applies to the
  state frame (or a part) on the `prim/*` board. The frame then fades the whole
  primitive in that state, so "disabled = the same, fainter" is drawn and decided in
  Penpot; the compiler only translates. Graphic objects only: text keeps its fixed
  greys, and `ink.muted` stays for text that is quiet but alive (hints, meta).

Layers: palette (values) → ink/surface (mode-dependent roles) → text/flow roles
(mode-independent, point at ink) → components (later). Nothing above the palette
holds a literal value.

Rules:

- **Penpot leads, this folder follows.** Values are tuned in Penpot; after tuning,
  pull them straight from the running instance (same layout as the export ZIP):
  `python3 scripts/penpot-inspect.py tokens mora02_UI --out assets/tokens`.
  The CSS tokens in `apps/pilot/ui/css/design-tokens.css` will be derived from
  these files. The specimen boards on page `00 tokens` are generated from the
  same library: `python3 scripts/penpot-scaffold.py token-boards mora02_UI`.
- A Penpot import **replaces every set**, so always import the complete set
  (zip this folder), never a single file.
- Letter spacing is stored in px (Penpot has no em); the CSS will use em.
- Small text is always Geist; JetBrains Mono only for h1/h2 and code.
- The design system is English throughout: pages, boards, token names, descriptions.
  Pages: `00 tokens`, `01 primitives`, `02 components`, `03 screens`, `99 scratch`.
  Boards: `tok/*` (generated), `prim/<type>[/<state>]`, `comp/*`, `screen/*`.
- Font names must match the fonts uploaded to Penpot exactly: `JetBrains Mono`,
  `Geist`, `Newsreader 16pt` (see `../fonts/README.md`).
