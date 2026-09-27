# Font sources

Every file in this folder comes unmodified from the upstream listed here.
Checksums live in `SHA256SUMS` (verify with `sha256sum -c SHA256SUMS`).

| Folder | Family name | Files | Font version | Upstream | Pinned to |
|---|---|---|---|---|---|
| `geist/` | `Geist` | 18 | 1.800 | https://github.com/vercel/geist-font | release `v1.7.2`, `geist-font-v1.7.2.zip`, path `Geist/ttf/` |
| `geist-mono/` | `Geist Mono` | 18 | 1.700 | https://github.com/vercel/geist-font | release `v1.7.2`, path `GeistMono/ttf/` |
| `geist-pixel/` | `Geist Pixel` | 5 | 1.000 | https://github.com/vercel/geist-font | release `v1.7.2`, path `GeistPixel/ttf/` |
| `jetbrains-mono/` | `JetBrains Mono` | 16 | 2.304 | https://github.com/JetBrains/JetBrainsMono | release `v2.304`, `JetBrainsMono-2.304.zip`, path `fonts/ttf/` |
| `newsreader/` | `Newsreader 16pt` | 14 | 1.003 | https://github.com/productiontype/Newsreader | commit `f48bae94d168f13cd672f987ea0a39049815f14e`, path `fonts/static/ttf/` |
| `jetbrains-mono/penpot-upload/` | `JetBrains Mono` | 16 woff2 | 2.304 | https://github.com/JetBrains/JetBrainsMono | release `v2.304`, same archive, path `fonts/webfonts/` |

All five families are licensed under the SIL Open Font License 1.1; each
folder carries the upstream `OFL.txt`.

## Notes

- **Geist release tags are not font versions.** The release `1.8.0` and the
  later release `v1.7.2` ship fonts with identical internal version numbers
  but different bytes. The release tag and the checksum identify a file, the
  version number inside the font does not.
- **JetBrains Mono NL** (the variant without ligatures) is part of the
  upstream archive and deliberately left out.
- **`jetbrains-mono/penpot-upload/` exists for one consumer only.** The
  JetBrains Mono TTF files carry four name records on the Macintosh platform
  that hold stylistic set names and nothing else. The font parser in Penpot
  (opentype.js 2.0.0) prefers that platform over the Windows one, finds no
  family name there and the upload is refused. Penpot does not run that
  parser on woff2 and reads weight and style from the file name instead. The
  woff2 files are the upstream ones from the same release; glyph outlines,
  advance widths and vertical metrics were compared against the TTF files
  and are identical in all 16 cuts. The folder can go once Penpot reads the
  TTF files.
- **The files in `penpot-upload/` are renamed, their content is not
  touched.** Penpot derives the family name of a woff2 from the file name
  and only recognises a weight or style word that stands on its own.
  Upstream's `JetBrainsMono-BoldItalic.woff2` becomes the family
  `JetBrainsMono BoldItalic`, one family per italic cut. The names used
  here, `JetBrains Mono-Bold--Italic.woff2`, resolve to the family
  `JetBrains Mono` with the right weight and style for all 16 files; the
  double hyphen is what lets both words be recognised.
- **Newsreader** has no upstream releases and ships the optical sizes 6pt,
  16pt and 72pt as static families. Only 16pt is used here. The sizes offered
  by other distributors (14pt, 36pt, ...) are instances generated elsewhere
  and are not used.
