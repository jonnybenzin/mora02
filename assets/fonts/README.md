# Fonts

The single source for every typeface mora02 uses. Design tool, operating
system, exported files and the frontend all receive their fonts from here, so
that the same text looks the same everywhere.

## Rules

1. **One source.** A font that is not in this folder is not used. Nobody
   downloads a font separately for a single consumer.
2. **One name.** The family name is the one stored inside the font file
   (see `SOURCES.md`). No custom spellings.
3. **Static TTF is the original.** Web fonts (woff2) are derived from these
   files, never fetched from somewhere else.
4. **Files stay unmodified.** Updating a family means replacing its folder
   from upstream and updating `SOURCES.md` and `SHA256SUMS` in the same
   change.

## Roles

| Role | Family |
|---|---|
| Headlines, code | `JetBrains Mono` |
| User interface | `Geist` |
| Generated reading text | `Newsreader 16pt` |
| Candidates, not assigned yet | `Geist Mono`, `Geist Pixel` |

All cuts are kept while the design is being explored. The set is reduced to
the cuts actually used when the frontend is built.

## Uploading to Penpot

Upload the TTF files of a folder in one go and keep the family name Penpot
reads from them. Two families need a hand:

| Family | What to upload | Family name to enter |
|---|---|---|
| JetBrains Mono | the woff2 files in `jetbrains-mono/penpot-upload/`, all at once | `JetBrains Mono`, as suggested; nothing to edit |
| Geist Pixel | each file on its own | `Geist Pixel Line`, `Geist Pixel Grid`, `Geist Pixel Circle`, `Geist Pixel Square`, `Geist Pixel Triangle` |

The five Geist Pixel variants share one weight and one style. Under the
common name `Geist Pixel` a consumer cannot tell them apart and picks one of
them; the names above are the second family name each file carries, so the
operating system resolves them to the right file. The reason for the
JetBrains Mono exception is in `SOURCES.md`.

## Consumers

| Consumer | Receives |
|---|---|
| Design tool (Penpot) | the TTF files, uploaded as custom fonts (see above) |
| Operating system | the TTF files, installed system-wide |
| Frontend | woff2 derived from the TTF files |
| Exported SVG | fonts embedded into the file, or text converted to paths |
