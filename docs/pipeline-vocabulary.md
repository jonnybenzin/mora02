# Pipeline Vocabulary

> Generated from `mora02_core.pipeline.vocab` by `scripts/gen-pipeline-vocab-doc.py`. Do not edit by hand — edit the registry and regenerate.

The step *ops* a mora02 pipeline is built from, grouped by what a step does for the chain. Each op has a display label (what the front-ends show), a plain-language line (what it does) and the technical contract (what it reads/emits, its parameters). A pipeline spec lists steps by op name; the compiler validates each against this vocabulary and emits a Lobster workflow. Step outputs are named refs — by default a step's id is the text before the first dot (`image.generate` → `image`), and a step reads the previous step's output unless `in:` overrides it.

**Status:** 🟢 `wired` = runnable today · 🟡 `planned` = capability exists (lib/endpoint) but no pipeline handler yet; the compiler refuses to build a pipeline that uses it until it is wired.

## Spec constructs (not ops)

- **`gate`** 🟢 — a pure human pause: `- gate: "Approve?"`. Resumes with a yes/no decision; nothing is sent.
- **`review`** 🟢 — human-in-the-loop with delivery: `- review: "Approve?"` sends the previous step's output to a human *type-aware* (image/video/audio/text, inferred from the prior op's output) **and** pauses for approval. Compiles to a `notify` sub-step + an input gate; supersedes the manual `notify.image` + `gate` pattern.

## At a glance

### Read

| Label | Op | What it does | Status |
|-------|----|--------------|--------|
| Get Latest File | [`source.file`](#sourcefile) | Grabs a file that already exists (e.g. the latest image ComfyUI made) and hands it to the next step. | 🟢 |
| Find Rows | [`db.query`](#dbquery) | Looks up rows in a table that match a filter. | 🟢 |
| Get Row | [`db.get`](#dbget) | Fetches one specific row from a table by its id. | 🟢 |
| List Table Fields | [`db.list_fields`](#dblist_fields) | Lists the columns (fields) a table has. | 🟢 |
| Search Web | [`web.search`](#websearch) | Searches the web (via your local SearXNG) and returns the hits. | 🟢 |
| Fetch Web Page | [`web.fetch`](#webfetch) | Downloads a web page and strips it down to plain readable text. | 🟢 |
| Search Stock Photos | [`stock.search`](#stocksearch) | Searches stock-photo sites (Pexels/Pixabay) and brings the matching pictures into your library. | 🟢 |
| Download Stock Photo | [`stock.download`](#stockdownload) | Downloads one stock photo whose address you have into your library so later steps can use it. | 🟢 |
| Find File | [`source.find`](#sourcefind) | Fetches exactly the file you asked for - the product photo for SKU 4711 - instead of whatever happened to be made last. | 🟢 |

### Generate

| Label | Op | What it does | Status |
|-------|----|--------------|--------|
| Generate Image | [`image.generate`](#imagegenerate) | Makes a brand-new picture from a text description. | 🟢 |
| Generate Video | [`video.generate`](#videogenerate) | Turns a prompt (or a still image) into a short moving video clip. | 🟢 |
| Make Text Card | [`text.overlay`](#textoverlay) | Writes text onto a colored background as a simple image card. | 🟢 |
| Speak Text | [`tts.speak`](#ttsspeak) | Reads text out loud and saves it as an audio file (text-to-speech). | 🟢 |
| Generate Image Prompt | [`llm.image_prompt`](#llmimage_prompt) | Takes a short idea and expands it into a rich, detailed prompt for image generation. | 🟢 |
| Generate Text (local) | [`llm.complete`](#llmcomplete) | Asks the local AI to write or answer something freely. | 🟢 |
| Generate Text (cloud) | [`cloud.complete`](#cloudcomplete) | Asks a cloud AI (Claude) to write or answer something, for the few tasks the local model can't handle. | 🟢 |
| Generate Music | [`music.generate`](#musicgenerate) | Composes an original piece of music from a description (mood, tempo, optional lyrics). | 🟢 |
| Render Pixel Text | [`pixeltext.render`](#pixeltextrender) | Renders your word(s) as chunky 3D pixel-cube typography, as a short animated video. | 🟢 |

### Transform

| Label | Op | What it does | Status |
|-------|----|--------------|--------|
| Upscale Image | [`image.upscale`](#imageupscale) | Enlarges a picture and sharpens it, without making it blurry. | 🟢 |
| Expand Image | [`image.expand`](#imageexpand) | Extends a picture beyond its edges, inventing more scenery around it (outpainting). | 🟢 |
| Grab Last Frame | [`video.last_frame`](#videolast_frame) | Grabs the final still frame of a video, handy to keep a scene going into the next clip. | 🟢 |
| Summarize Text | [`llm.summarize`](#llmsummarize) | Shortens a long text down to its key points. | 🟢 |
| Translate Text | [`llm.translate`](#llmtranslate) | Translates text into another language. | 🟢 |
| Prompt Edit | [`image.edit`](#imageedit) | Changes a picture you already have — e.g. put a blue hat on the rabbit — instead of drawing a new one. | 🟢 |
| Remove Background | [`image.cutout`](#imagecutout) | Frees the main subject from its background and hands on a picture with a see-through background. | 🟢 |
| Erase Subject | [`image.erase`](#imageerase) | Takes the main subject out of a picture and paints the background back in where it stood. | 🟢 |
| Fix Faces | [`image.facefix`](#imagefacefix) | Sharpens the faces in a picture — useful when people stand far enough away that their features came out mushy. | 🟢 |
| Render Sketch | [`image.render`](#imagerender) | Takes a drawing as the skeleton and paints a finished picture over it. What it looks like comes from your prompt, the composition from your lines. | 🟢 |

### Analyze

| Label | Op | What it does | Status |
|-------|----|--------------|--------|
| Classify Text | [`llm.classify`](#llmclassify) | Sorts a text into one of a set of labels you provide. | 🟢 |
| Extract Facts | [`llm.extract`](#llmextract) | Pulls specific facts (e.g. name, date, price) out of a text. | 🟢 |
| Describe Image (cloud) | [`cloud.vision`](#cloudvision) | Shows a cloud AI (Claude) an image and asks it to describe or analyze it. | 🟢 |
| Pick Value | [`data.pick`](#datapick) | Picks a single value out of an earlier step's result — the address of the first search hit, say. | 🟢 |
| Describe Image (local) | [`llm.vision`](#llmvision) | Shows the local AI an image and asks it to describe or analyze it. Nothing leaves the machine. | 🟢 |

### Combine

| Label | Op | What it does | Status |
|-------|----|--------------|--------|
| Assemble Clip | [`clip.generate`](#clipgenerate) | Stitches several videos together into one clip, optionally laying a music track over it. | 🟢 |
| Make GIF | [`gif.create`](#gifcreate) | Turns several images into one looping animated GIF. | 🟢 |

### Write

| Label | Op | What it does | Status |
|-------|----|--------------|--------|
| Send Image to Phone | [`notify.image`](#notifyimage) | Sends an image to your phone chat so you can look at it, then passes it along unchanged. | 🟢 |
| Add Row | [`db.insert`](#dbinsert) | Adds a new row to a table. | 🟢 |
| Update Row | [`db.update`](#dbupdate) | Changes fields on an existing row. | 🟢 |
| Delete Row | [`db.delete`](#dbdelete) | Removes a row from a table. | 🟢 |
| Send Result | [`notify`](#notify) | Sends the previous step's result (image/video/text) to a chat or by mail without pausing, just a heads-up. | 🟢 |
| Post to LinkedIn | [`publish.linkedin`](#publishlinkedin) | Posts text (and optionally an image) to LinkedIn and returns the post link. | 🟢 |

### Switch

| Label | Op | What it does | Status |
|-------|----|--------------|--------|
| Switch Local Model | [`llm.switch`](#llmswitch) | Swaps which local AI model is running (a bigger or smaller brain), then continues the chain. | 🟢 |

## Reference

### Read

#### `source.file` 🟢

**Get Latest File**

Grabs a file that already exists (e.g. the latest image ComfyUI made) and hands it to the next step.

*Technical:* Bring an existing file from a store into the pipeline as a ref.

- **Default step id:** `source`  
- **Service family (bucket):** source  
- **Consumes (stdin):** none (any)  
- **Emits (stdout):** image
- **Runs on:** local-cpu — the asset stores  
- **Money:** free

**Worth knowing:**
- pick=latest looks at image files only.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `store` | string | no | `comfyui` | logical store to read from |
| `name` | string | no |  | exact filename; omit to auto-pick from the store |
| `pick` | enum | no | `latest` | which file to pick when 'name' is omitted (by mtime) (one of: latest, oldest) |

#### `db.query` 🟢

**Find Rows**

Looks up rows in a table that match a filter.

*Technical:* Query rows from a table with filter/order/pagination.

- **Default step id:** `db`  
- **Service family (bucket):** db  
- **Consumes (stdin):** none (any)  
- **Emits (stdout):** text
- **Runs on:** local-service — Baserow  
- **Money:** free  
- **Needs:** Baserow running; BASEROW_TOKEN

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `table` | string | yes |  | table name or numeric id |
| `filter_field` | string | no |  | only rows where this field meets the condition; empty = every row |
| `filter_op` | enum | no | `equal` | how the field is compared with the value (one of: equal, not_equal, contains, contains_not, higher_than, lower_than, date_after, date_before, empty, not_empty) |
| `filter_value` | string | no |  | what the field is compared with; a date as 2026-05-01, a yes/no field as true or false |
| `order_by` | string | no |  | the field to sort by; a minus in front sorts downwards |
| `size` | int | no | `50` | rows per page (max 200) |
| `all_pages` | bool | no |  | fetch every matching row, page after page, instead of the first `size` |

#### `db.get` 🟢

**Get Row**

Fetches one specific row from a table by its id.

*Technical:* Fetch a single row by id.

- **Default step id:** `db`  
- **Service family (bucket):** db  
- **Consumes (stdin):** none (any)  
- **Emits (stdout):** text
- **Runs on:** local-service — Baserow  
- **Money:** free  
- **Needs:** Baserow running; BASEROW_TOKEN

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `table` | string | yes |  | the table of the database |
| `row_id` | int | yes |  | the number of the row |

#### `db.list_fields` 🟢

**List Table Fields**

Lists the columns (fields) a table has.

*Technical:* Get the field schema for a table.

- **Default step id:** `db`  
- **Service family (bucket):** db  
- **Consumes (stdin):** none (any)  
- **Emits (stdout):** text
- **Runs on:** local-service — Baserow  
- **Money:** free  
- **Needs:** Baserow running; BASEROW_TOKEN

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `table` | string | yes |  | the table of the database |

#### `web.search` 🟢

**Search Web**

Searches the web (via your local SearXNG) and returns the hits.

*Technical:* Search the web via local SearXNG.

- **Default step id:** `web`  
- **Service family (bucket):** web  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** text
- **Runs on:** local-service — SearXNG  
- **Money:** free  
- **Needs:** SearXNG running

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `query` | string | no |  | search query; falls back to stdin |
| `categories` | enum | no | `general` | where to search (one of: general, news, images, videos, science, it, map, music, files, social media) |
| `limit` | int | no | `8` | how many hits to return |

#### `web.fetch` 🟢

**Fetch Web Page**

Downloads a web page and strips it down to plain readable text.

*Technical:* Fetch a web page and return its text (cut at max_chars, and the cut is reported in the run log).

- **Default step id:** `web`  
- **Service family (bucket):** web  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** text
- **Runs on:** cloud — the open web  
- **Money:** free

**Worth knowing:**
- Cuts at max_chars (20000 by default) and reports the true length.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `url` | string | no |  | page URL; falls back to stdin |
| `max_chars` | int | no | `20000` | length ceiling; a cut page reports its true length |

#### `stock.search` 🟢

**Search Stock Photos**

Searches stock-photo sites (Pexels/Pixabay) and brings the matching pictures into your library.

*Technical:* Search stock photos (Pexels / Pixabay) and download the hits into the stock store: one image ref per line.

- **Default step id:** `stock`  
- **Service family (bucket):** web  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** image
- **Runs on:** cloud — Pexels / Pixabay  
- **Money:** free  
- **Needs:** PEXELS_API_KEY / PIXABAY_API_KEY

**Worth knowing:**
- A step that combines pictures (GIF, clip) takes all of them, a step that works on one picture takes the first.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `query` | string | no |  | search term; falls back to stdin |
| `source` | enum | no | `pexels` | which stock site (one of: pexels, pixabay) |
| `count` | int | no | `5` | how many photos |
| `orientation` | enum | no | `landscape` | upright, wide or square pictures (one of: landscape, portrait, square) |

#### `stock.download` 🟢

**Download Stock Photo**

Downloads one stock photo whose address you have into your library so later steps can use it.

*Technical:* Download a stock photo into a store as an image ref. Takes no stdin: image_url is the address of one photo. To search and download in one go there is stock.search.

- **Default step id:** `stock`  
- **Service family (bucket):** web  
- **Consumes (stdin):** none (any)  
- **Emits (stdout):** image
- **Runs on:** cloud — Pexels / Pixabay  
- **Money:** free  
- **Needs:** PEXELS_API_KEY / PIXABAY_API_KEY

**Worth knowing:**
- Takes no stdin: the address stands in image_url, or comes from a data.pick step.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `source` | enum | yes |  | which stock site (one of: pexels, pixabay) |
| `image_url` | string | yes |  | full image URL |
| `image_id` | string | no |  | stock API image id |

#### `source.find` 🟢

**Find File**

Fetches exactly the file you asked for - the product photo for SKU 4711 - instead of whatever happened to be made last.

*Technical:* Pick a named file out of a store by path or pattern, never by date.

- **Default step id:** `source`  
- **Service family (bucket):** source  
- **Consumes (stdin):** none (any)  
- **Emits (stdout):** any
- **Runs on:** local-cpu — the asset stores  
- **Money:** free

**Worth knowing:**
- pick=one is the default and refuses an ambiguous match: it lists the candidates instead of choosing one for you.
- Sorting for first/last is alphabetical by path, not by modification date - that is the whole difference to source.file.
- Without ?project= a store has no customer border: asset://library/kunde-b/... is a valid ref for anyone who can reach the store. With ?project=kunde-a the library is narrowed to that folder - foreign hits vanish from a pattern rather than being refused by name, and an explicitly named foreign path is refused.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `store` | string | no | `library` | logical store to look in |
| `path` | string | no |  | exact path inside the store, e.g. kunde-a/produktfotos/4711.png |
| `match` | string | no |  | glob instead of an exact path, e.g. kunde-a/produktfotos/*.png |
| `pick` | enum | no | `one` | what to do when the pattern matches more than one file (one of: one, first, last, all) |

### Generate

#### `image.generate` 🟢

**Generate Image**

Makes a brand-new picture from a text description.

*Technical:* Generate an image from a prompt via ComfyUI (9 selectable flows).

- **Default step id:** `image`  
- **Service family (bucket):** image  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** image
- **Runs on:** local-gpu — ComfyUI  
- **Money:** **depends on the flow** — sd15/photo/concept/epic/flux/qwen run locally and cost nothing. Paid, per image: nanban (Nano Banana 2, Google) ~0,063 € at 1K and ~0,094 € at 2K; nanban-pro (Nano Banana Pro, Google) ~0,125 € at 1K and 2K, ~0,224 € at 4K; flux-ultra (FLUX 1.1 Pro Ultra via fal.ai) ~0,056 €. List prices of 2026-12-25.  
- **Needs:** ComfyUI running; GOOGLE_API_KEY / FAL_KEY for the paid flows

**Worth knowing:**
- Which flow you pick decides both the look and whether it costs money.
- qwen (Qwen-Image 2.1) is under a research licence: for tests only, nothing commercial, no client work.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | no |  | prompt text; falls back to the stdin value if omitted |
| `model` | enum | no | `qwen` | which model makes the picture (local diffusion or external API) (one of: sd15, photo, concept, epic, flux, qwen, nanban, flux-ultra, nanban-pro) |
| `ratio` | enum | no |  | the proportions of the picture; empty = square (one of: square, portrait, landscape) |
| `size_preset` | enum | no |  | how large, for the models that make more than one size: 1k, 2k, 4k (the price rises with it); empty = the model's largest (one of: 1k, 2k, 4k) |
| `size` | string | no |  | exact pixels, WIDTHxHEIGHT (256-2048 each), e.g. 1024x768; overrides the ratio |
| `batch_size` | int | no | `1` | number of images to generate |
| `testrun` | bool | no |  | set '1' for a fast low-quality test run |
| `seed` | int | no |  | same seed + same settings = the same picture again; empty = random |
| `steps` | int | no |  | sampler steps; empty = the flow's own |
| `cfg` | string | no |  | how strictly the picture follows the prompt; empty = the flow's own |
| `negative` | string | no |  | what must NOT be in the picture; added behind the flow's own negative text |
| `style` | string | no |  | a style pack name (volumes/styles/<name>): up to four reference images set the look |
| `style_weight` | string | no | `0.7` | how strongly the reference images pull, 0-1 |
| `style_type` | enum | no | `style transfer` | what the reference images hand over: the look only, or the look and the layout (one of: style transfer, strong style transfer, style and composition, composition) |
| `upscale` | bool | no |  | enlarge the finished picture by half in the same run |
| `facedetail` | bool | no |  | rework the faces in the same run |

#### `video.generate` 🟢

**Generate Video**

Turns a prompt (or a still image) into a short moving video clip.

*Technical:* Generate video via WAN 2.2 — text-to-video, image-to-video, or start+end frames.

- **Default step id:** `video`  
- **Service family (bucket):** video  
- **Consumes (stdin):** one (optional) (any)  
- **Emits (stdout):** video
- **Runs on:** local-gpu — ComfyUI (WAN 2.2)  
- **Money:** free  
- **Needs:** ComfyUI running

**Worth knowing:**
- Minutes per clip — with pixeltext.render the heaviest op in the vocabulary.
- Three modes: t2v, i2v and start+end frame.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | no |  | prompt; falls back to stdin |
| `mode` | enum | no | `t2v` | t2v=text only, i2v=from start image, i2i2v=start+end frames (one of: t2v, i2v, i2i2v) |
| `start_image` | string | no |  | start frame ref (i2v / i2i2v) |
| `end_image` | string | no |  | end frame ref (i2i2v) |
| `motion` | enum | no | `fast` | fast = 4-step distillation, the prompt barely steers the movement; faithful = camera and motion follow the prompt, 2-3x the time (i2v only) (one of: fast, faithful) |
| `ratio` | enum | no |  | the proportions of the video; empty = the flow's own (square, start+end: landscape) (one of: landscape, square, portrait) |
| `size_preset` | enum | no | `480p` | how large: the short side in pixels. 720p takes several times as long as 480p (one of: 480p, 720p) |
| `size` | string | no |  | exact pixels, WIDTHxHEIGHT, e.g. 832x480; overrides ratio and size preset. 1280x720 runs and takes long, 1080x1080 was too much for this machine |
| `length` | int | no |  | FRAMES, not seconds: 17-201, snapped to 4n+1; at 30 fps 121 frames = 4 s (default 101) |
| `fps` | int | no |  | frames per second 8–60 |
| `seed` | int | no |  | same seed + same settings = the same result again; empty = random |
| `steps` | int | no |  | sampler steps, split over the two passes; empty = the flow's own |
| `negative` | string | no |  | what must NOT be in the video; added behind the flow's own negative text |

#### `text.overlay` 🟢

**Make Text Card**

Writes text onto a colored background as a simple image card.

*Technical:* Render multi-line text onto a flat-color background as a PNG.

- **Default step id:** `text`  
- **Service family (bucket):** media  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** image
- **Runs on:** local-cpu — Pillow  
- **Money:** free

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `text` | string | no |  | the text; falls back to stdin |
| `size` | string | no | `1080x1080` | the card, WIDTHxHEIGHT in px |
| `template` | enum | no | `dark` | background theme (one of: dark, darker, light, black) |
| `font` | enum | no | `bold` | the typeface (one of: bold, bold-italic, thin, thin-italic) |
| `fontsize` | int | no |  | font size in px; empty = a twelfth of the card's height |
| `layout` | enum | no | `left` | where the text stands on the card (one of: left, centered, right) |
| `name` | string | no |  | file name of the result; empty = a generated one |

#### `tts.speak` 🟢

**Speak Text**

Reads text out loud and saves it as an audio file (text-to-speech).

*Technical:* Synthesize speech audio from text (piper/kokoro/chatterbox).

- **Default step id:** `tts`  
- **Service family (bucket):** audio  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** audio
- **Runs on:** local-cpu — piper / kokoro / chatterbox  
- **Money:** free

**Worth knowing:**
- The voice list depends on the engine; an empty voice picks one by language.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `text` | string | no |  | text to speak; falls back to stdin |
| `language` | enum | no | `en` | the language of the text; the voices follow it (one of: en, de) |
| `voice` | enum | no | `` | named voice (en=kokoro af_*/am_*, de=piper thorsten/kerstin); empty = auto by language (one of: , af_bella, af_nova, am_adam, am_michael, thorsten, thorsten_emotional, kerstin) |
| `format` | enum | no | `wav` | the file format of the result (one of: wav, mp3) |
| `engine` | enum | no | `auto` | which speech engine reads; auto picks by language (one of: auto, piper, kokoro, chatterbox) |
| `speed` | string | no |  | rate multiplier (default 1.0) |

#### `llm.image_prompt` 🟢

**Generate Image Prompt**

Takes a short idea and expands it into a rich, detailed prompt for image generation.

*Technical:* Expand a short subject into one rich text-to-image prompt (local qwen).

- **Default step id:** `llm`  
- **Service family (bucket):** llm  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** text
- **Runs on:** local-gpu — llama.cpp (local qwen)  
- **Money:** free  
- **Needs:** llama-server running — llm.switch names the active profile

**Worth knowing:**
- Writes the prompt, it does not draw — chain image.generate after it.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `subject` | string | no |  | the subject; falls back to the stdin value if omitted |

#### `llm.complete` 🟢

**Generate Text (local)**

Asks the local AI to write or answer something freely.

*Technical:* Free-form text completion (local qwen).

- **Default step id:** `llm`  
- **Service family (bucket):** llm  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** text
- **Runs on:** local-gpu — llama.cpp (local qwen)  
- **Money:** free  
- **Needs:** llama-server running — llm.switch names the active profile

**Worth knowing:**
- No length limit by default; a cut answer is flagged as truncated in the run log.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | no |  | the instruction; with input from a prior step both go to the model, instruction first |
| `system` | string | no |  | system prompt |
| `temperature` | string | no |  | how freely the model words its answer (default 0.7) |
| `max_tokens` | int | no |  | optional ceiling; empty = the model stops when the answer ends |
| `think` | bool | no |  | let the model reason before it answers: slower, better on hard questions |

#### `cloud.complete` 🟢

**Generate Text (cloud)**

Asks a cloud AI (Claude) to write or answer something, for the few tasks the local model can't handle.

*Technical:* Text completion via Claude (cloud; peripheral content tasks only).

- **Default step id:** `cloud`  
- **Service family (bucket):** cloud  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** text
- **Runs on:** cloud — Anthropic API (Claude)  
- **Money:** **costs money** — Per token, and the rate differs by model — the price list is shown with the op.  
- **Needs:** ANTHROPIC_API_KEY

**Worth knowing:**
- No temperature — the current models removed the sampling parameters.
- Answers are capped at 16000 tokens; a cut answer is flagged.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | no |  | user prompt; falls back to stdin |
| `system` | string | no |  | system prompt |
| `model` | enum | no | `sonnet` | which model answers (one of: haiku, sonnet, opus) |
| `max_tokens` | int | no |  | the most the answer may be long, in tokens (a word is about 1.3) |

#### `music.generate` 🟢

**Generate Music**

Composes an original piece of music from a description (mood, tempo, optional lyrics).

*Technical:* Generate music/song audio from style tags + optional lyrics via ComfyUI ACE-Step 1.5 (local).

- **Default step id:** `music`  
- **Service family (bucket):** audio  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** audio
- **Runs on:** local-gpu — ComfyUI (music flow)  
- **Money:** free  
- **Needs:** ComfyUI running

**Worth knowing:**
- Style tags carry further than full sentences; lyrics are optional.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | no |  | music style/genre tags; falls back to the stdin value |
| `lyrics` | string | no |  | lyrics text; empty = instrumental |
| `duration` | int | no | `60` | length in seconds |
| `bpm` | int | no | `120` | tempo in beats per minute |
| `key` | enum | no | `C major` | musical key and scale (one of: C major, G major, D major, A major, E major, F major, Bb major, Eb major, A minor, E minor, D minor, B minor, C minor, G minor, F# minor, F# major, Eb minor) |
| `time_signature` | enum | no | `4/4` | time signature: 4/4 is the usual one, 3/4 a waltz, 6/8 swaying (one of: 2/4, 3/4, 4/4, 6/8) |
| `language` | enum | no | `en` | lyrics language (one of: en, de, fr, es, it, sv, zh, ko) |
| `steps` | int | no | `8` | sampler steps (turbo default 8) |
| `seed` | int | no |  | same seed + same settings = the same result again; empty = random |
| `cfg_scale` | string | no | `2` | how strictly the piece follows prompt and lyrics (flow: 2.0) |
| `temperature` | string | no | `0.85` | how much chance the model allows (flow: 0.85) |
| `top_p` | string | no | `0.9` | only the likeliest continuations, up to this share |
| `top_k` | int | no | `0` | only the k likeliest continuations (0 = off) |
| `min_p` | string | no | `0` | drops what is far less likely than the best candidate (0 = off) |
| `ref_audio` | string | no |  | optional reference-audio ref for timbre transfer |

#### `pixeltext.render` 🟢

**Render Pixel Text**

Renders your word(s) as chunky 3D pixel-cube typography, as a short animated video.

*Technical:* Render a 3D pixel-cube text/word animation via the Blender PixelText worker (GPU). Text on stdin or ?text=. Returns an MP4 (or PNG) asset ref.

- **Default step id:** `pixeltext`  
- **Service family (bucket):** blender  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** video
- **Runs on:** local-gpu — Blender PixelText worker  
- **Money:** free  
- **Needs:** the Blender worker container

**Worth knowing:**
- Minutes per render — one of the two slowest ops.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `text` | string | no |  | the word(s) to render; falls back to stdin. In multi mode, split on '/' into a word sequence |
| `mode` | enum | no | `single` | single word, or a multi-word transition sequence (split text on '/'). multi animates on its own; single is static unless an effect_* below is on (one of: single, multi) |
| `template` | enum | no | `` | Blender .blend template (empty = worker procedural default); a template brings its own colours, material, camera and render quality (one of: , default.blend, test3.blend, test4.blend, test5.blend) |
| `transition` | enum | no | `shuffle` | how one word gives way to the next: random in/out, random stagger, or a wave (one of: shuffle, fade, wave) |
| `hold_time` | string | no | `2` | how long each word stays, in seconds |
| `transition_time` | string | no | `1` | how long the change from word to word takes, in seconds |
| `duration` | int | no | `5` | length of the clip in seconds (single mode) |
| `cube_color` | color | no | `#FFFFFF` | pixel cube color (hex) |
| `bg_color` | color | no | `#000000` | background color (hex) |
| `size` | string | no | `1080x1080` | the picture, WIDTHxHEIGHT in px (320-3840 wide, 240-2160 high) |
| `fps` | enum | no | `30` | frames per second (one of: 24, 30, 60) |
| `render_format` | enum | no | `MP4` | animated MP4 or single-frame PNG (one of: MP4, PNG) |
| `quality` | enum | no | `mid` | render samples: low is quick and grainy, high takes longest (one of: low, mid, high) |
| `camera` | enum | no | `PERSP` | perspective or flat (orthographic) view (one of: PERSP, ORTHO) |
| `loop` | bool | no | `False` | the last word gives way to the first again, so the clip can run in a loop |
| `camera_distance` | string | no | `0` | how far the camera stands back; 0 = fitted to the text |
| `emission` | string | no | `0` | how strongly the cubes glow by themselves (0 = lit by the lamps only) |
| `gap` | string | no | `0` | space between the cubes; 1 = one full cube apart |
| `spread` | string | no | `1` | how far the cubes fly apart in a shuffle (1 = as built) |
| `motion_blur` | bool | no | `False` | blur moving cubes as a camera would |
| `effect_pulse` | bool | no | `False` | pulse the cube size while a word stands - adds motion |
| `effect_float` | bool | no | `False` | bob/float the cubes while a word stands - adds motion |
| `motion_blur_shutter` | string | no | `0.5` | how long the shutter stays open: more = longer streaks |
| `pulse_min` | string | no | `0.7` | smallest cube size of a pulse (1 = full size) |
| `pulse_max` | string | no | `1.3` | largest cube size of a pulse (1 = full size) |
| `float_amplitude` | string | no | `0.3` | how far the cubes bob |
| `effect_shuffle` | bool | no | `False` | single mode: random blink in/out loop — adds motion |

### Transform

#### `image.upscale` 🟢

**Upscale Image**

Enlarges a picture and sharpens it, without making it blurry.

*Technical:* Upscale an image (hybrid SDXL-Tile + UltraSharp).

- **Default step id:** `image`  
- **Service family (bucket):** image  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** image
- **Runs on:** local-gpu — ComfyUI  
- **Money:** free  
- **Needs:** ComfyUI running

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `factor` | string | no | `2` | scale factor 1.5–4.0 |
| `prompt` | string | no |  | optional guidance prompt |
| `denoise` | string | no |  | refinement denoise 0.05–0.5 (default 0.2) |
| `seed` | int | no |  | same seed + same settings = the same result again; empty = random |
| `steps` | int | no |  | sampler steps; empty = the flow's own |
| `cfg` | string | no |  | how strictly the tiles follow the prompt; empty = the flow's own |

#### `image.expand` 🟢

**Expand Image**

Extends a picture beyond its edges, inventing more scenery around it (outpainting).

*Technical:* Outpaint / expand an image to a larger canvas (FLUX).

- **Default step id:** `image`  
- **Service family (bucket):** image  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** image
- **Runs on:** local-gpu — ComfyUI  
- **Money:** free  
- **Needs:** ComfyUI running

**Worth knowing:**
- The slowest of the image ops by a wide margin — check the measured time before putting it in a loop.
- The canvas is always square (target_size x target_size); the source is centred on it, whatever its size or shape.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | no |  | what to paint into the new area |
| `target_size` | int | no | `1920` | target long edge in px |
| `feathering` | int | no |  | edge blend amount in px |
| `seed` | int | no |  | same seed + same settings = the same result again; empty = random |
| `steps` | int | no |  | sampler steps; empty = the flow's own |

#### `video.last_frame` 🟢

**Grab Last Frame**

Grabs the final still frame of a video, handy to keep a scene going into the next clip.

*Technical:* Extract the last frame of a video as an image ref — chains i2v videos (each new video starts from the previous one's final frame).

- **Default step id:** `video`  
- **Service family (bucket):** video  
- **Consumes (stdin):** one (video)  
- **Emits (stdout):** image
- **Runs on:** local-cpu — ffmpeg  
- **Money:** free

**Worth knowing:**
- The way to chain i2v videos into one another.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `position` | enum | no | `last` | which frame to grab (one of: last, first) |

#### `llm.summarize` 🟢

**Summarize Text**

Shortens a long text down to its key points.

*Technical:* Summarize the input text (local qwen, thin wrapper over llm.complete).

- **Default step id:** `llm`  
- **Service family (bucket):** llm  
- **Consumes (stdin):** one (text)  
- **Emits (stdout):** text
- **Runs on:** local-gpu — llama.cpp (local qwen)  
- **Money:** free  
- **Needs:** llama-server running — llm.switch names the active profile

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `length` | int | no |  | how long the summary may be at most, counted in `unit`; empty = as short as the text allows |
| `unit` | enum | no | `words` | what `length` counts (one of: words, characters) |
| `max_tokens` | int | no |  | hard ceiling of the answer in tokens; the summary is cut off there |

#### `llm.translate` 🟢

**Translate Text**

Translates text into another language.

*Technical:* Translate the input text to a target language (local qwen).

- **Default step id:** `llm`  
- **Service family (bucket):** llm  
- **Consumes (stdin):** one (text)  
- **Emits (stdout):** text
- **Runs on:** local-gpu — llama.cpp (local qwen)  
- **Money:** free  
- **Needs:** llama-server running — llm.switch names the active profile

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `to` | enum | yes |  | target language (one of: German, English, French, Spanish, Italian, Portuguese, Dutch, Polish, Swedish, Danish, Turkish, Russian, Ukrainian, Chinese, Japanese, Korean, Arabic) |

#### `image.edit` 🟢

**Prompt Edit**

Changes a picture you already have — e.g. put a blue hat on the rabbit — instead of drawing a new one.

*Technical:* Edit an existing image from a prompt (Gemini image models).

- **Default step id:** `image`  
- **Service family (bucket):** image  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** image
- **Runs on:** cloud — ComfyUI → Gemini image models  
- **Money:** **costs money** — Per image, by the flow it uses. The default nanban (Nano Banana 2) is ~0,063 € at 1K and ~0,094 € at 2K; nanban-pro ~0,125 € at 1K and 2K, ~0,224 € at 4K. List prices of 2026-12-25.  
- **Needs:** ComfyUI running; GOOGLE_API_KEY

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | yes |  | what to change about the incoming image, e.g. 'add a blue hat' |
| `model` | enum | no | `nanban` | editing model (external API) (one of: nanban, nanban-pro) |
| `ratio` | enum | no |  | the proportions of the result; empty = keep the source's (one of: square, portrait, landscape) |
| `temperature` | string | no |  | how freely the model reinterprets, 0.0-2.0 |

#### `image.cutout` 🟢

**Remove Background**

Frees the main subject from its background and hands on a picture with a see-through background.

*Technical:* Cut the subject out of an image and return a PNG with an alpha channel.

- **Default step id:** `image`  
- **Service family (bucket):** image  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** image
- **Runs on:** local-gpu — ComfyUI  
- **Money:** free  
- **Needs:** ComfyUI running

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `model` | enum | no | `isnet` | matting model; 'human' for people, 'inspyrenet' is finer on hair and fur but slower (one of: isnet, u2net, human, anime, silueta, inspyrenet) |
| `device` | enum | no | `CUDA` | where the matting model runs; ignored by inspyrenet (one of: CUDA, CPU) |

#### `image.erase` 🟢

**Erase Subject**

Takes the main subject out of a picture and paints the background back in where it stood.

*Technical:* Remove the subject from an image and fill the gap with the surrounding scene (Flux Fill).

- **Default step id:** `image`  
- **Service family (bucket):** image  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** image
- **Runs on:** local-gpu — ComfyUI  
- **Money:** free  
- **Needs:** ComfyUI running

**Worth knowing:**
- Needs a recognisable subject; on an empty scene it has nothing to remove.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | no |  | what the emptied area should show; omit for a plain continuation of the scene |
| `model` | enum | no | `isnet` | which model decides where the subject is (one of: isnet, u2net, human, anime, silueta) |
| `grow` | int | no | `90` | how many pixels the hole is widened. Not cosmetic: at a small value the subject's silhouette stays readable, and a fill model reads a subject-shaped hole as an invitation to paint one |
| `seed` | int | no |  | fix the noise to repeat the same fill |
| `steps` | int | no |  | sampling steps; more is slower and slightly cleaner |

#### `image.facefix` 🟢

**Fix Faces**

Sharpens the faces in a picture — useful when people stand far enough away that their features came out mushy.

*Technical:* Re-render the faces in an image at higher detail, leaving the rest untouched.

- **Default step id:** `image`  
- **Service family (bucket):** image  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** image
- **Runs on:** local-gpu — ComfyUI  
- **Money:** free  
- **Needs:** ComfyUI running

**Worth knowing:**
- Touches faces only; the rest of the picture is left alone.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | no |  | what the refined face should look like; omit for a plain detail pass |
| `denoise` | string | no | `0.4` | how far the face may change, 0.1-0.6; past roughly 0.6 it stops being the same person |
| `seed` | int | no |  | fix the noise to repeat the same pass |
| `steps` | int | no |  | sampling steps for the face crop |

#### `image.render` 🟢

**Render Sketch**

Takes a drawing as the skeleton and paints a finished picture over it. What it looks like comes from your prompt, the composition from your lines.

*Technical:* Work a sketch up into a finished image with ControlNet (local SDXL): the lines stay, the prompt decides the look.

- **Default step id:** `image`  
- **Service family (bucket):** image  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** image
- **Runs on:** local-gpu — ComfyUI (SDXL + ControlNet Union)  
- **Money:** free  
- **Needs:** ComfyUI running; controlnet-union-sdxl-1.0-promax.safetensors in models/controlnet

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `prompt` | string | yes |  | the look: style, colours, mood, materials - the composition comes from the sketch |
| `model` | enum | no | `concept` | the SDXL checkpoint = the look family: photo, epic realism, concept art (one of: photo, epic, concept) |
| `strength` | string | no | `0.7` | how firmly the model keeps to the lines, 0-1 |
| `control` | enum | no | `scribble` | which head of the Union model reads the drawing: scribble for loose strokes, lineart for clean lines (one of: scribble, lineart, canny, auto) |
| `prepare` | bool | no | `true` | turn the sketch into white lines on black first (what the control heads expect); off for a map you made yourself |
| `end_percent` | string | no | `0.7` | after this share of the denoising the lines may be let go, 0-1 |
| `style` | string | no |  | a style pack name (volumes/styles/<name>): up to four reference images feed the IPAdapter |
| `style_weight` | string | no | `0.7` | how strongly the reference images pull, 0-1 |
| `ratio` | enum | no |  | the proportions of the canvas; empty = the sketch's own (one of: square, portrait, landscape) |
| `seed` | int | no |  | fixed seed for a repeatable result |
| `steps` | int | no |  | sampler steps; empty = the flow's own |
| `cfg` | string | no |  | how strictly the picture follows the prompt; empty = the flow's own |

### Analyze

#### `llm.classify` 🟢

**Classify Text**

Sorts a text into one of a set of labels you provide.

*Technical:* Classify the input text into one of the given labels (local qwen).

- **Default step id:** `llm`  
- **Service family (bucket):** llm  
- **Consumes (stdin):** one (text)  
- **Emits (stdout):** text
- **Runs on:** local-gpu — llama.cpp (local qwen)  
- **Money:** free  
- **Needs:** llama-server running — llm.switch names the active profile

**Worth knowing:**
- Refuses an answer that is none of the labels — llm.complete is the op for free-form text.
- Handed its predecessor's own label as text, the model tends to echo that instead of choosing.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `labels` | string | yes |  | comma-separated candidate labels |

#### `llm.extract` 🟢

**Extract Facts**

Pulls specific facts (e.g. name, date, price) out of a text.

*Technical:* Extract structured fields from the input text as JSON (local qwen).

- **Default step id:** `llm`  
- **Service family (bucket):** llm  
- **Consumes (stdin):** one (text)  
- **Emits (stdout):** text
- **Runs on:** local-gpu — llama.cpp (local qwen)  
- **Money:** free  
- **Needs:** llama-server running — llm.switch names the active profile

**Worth knowing:**
- Returns JSON — chain data.pick to get a single field out of it.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `fields` | string | yes |  | comma-separated fields to extract |

#### `cloud.vision` 🟢

**Describe Image (cloud)**

Shows a cloud AI (Claude) an image and asks it to describe or analyze it.

*Technical:* Describe / analyze an image with an optional question (Claude vision).

- **Default step id:** `cloud`  
- **Service family (bucket):** cloud  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** text
- **Runs on:** cloud — Anthropic API (Claude)  
- **Money:** **costs money** — Per token, and the rate differs by model — the price list is shown with the op.  
- **Needs:** ANTHROPIC_API_KEY

**Worth knowing:**
- The answer is capped at 1024 tokens.
- Its parameter is called query, while cloud.complete calls it prompt.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `query` | string | no |  | what to ask about the image |
| `model` | enum | no | `haiku` | which model answers (one of: haiku, sonnet, opus) |
| `max_tokens` | int | no |  | optional ceiling; empty = 1024 (cloud answers cost money) |

#### `data.pick` 🟢

**Pick Value**

Picks a single value out of an earlier step's result — the address of the first search hit, say.

*Technical:* Take one value out of an earlier step's JSON (dotted path, list indices as numbers). The joint between ops that emit a structure and ops that want single values.

- **Default step id:** `data`  
- **Service family (bucket):** data  
- **Consumes (stdin):** one (text)  
- **Emits (stdout):** text
- **Runs on:** local-cpu — in-process  
- **Money:** free

**Worth knowing:**
- A missing path is an error unless `default` is set — an empty value would travel on unnoticed.
- A scalar travels on as itself, a branch as JSON.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `path` | string | yes |  | dotted path, e.g. results.0.url; -1 is the last entry |
| `default` | string | no |  | value to emit when the path is missing; without it a missing path is an error |

#### `llm.vision` 🟢

**Describe Image (local)**

Shows the local AI an image and asks it to describe or analyze it. Nothing leaves the machine.

*Technical:* Describe / analyze an image with an optional question (local qwen, vision projector).

- **Default step id:** `llm`  
- **Service family (bucket):** llm  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** text
- **Runs on:** local-gpu — llama.cpp (local qwen + mmproj)  
- **Money:** free  
- **Needs:** llama-server started with LLAMA_ARG_MMPROJ - /props must report vision: true

**Worth knowing:**
- Its parameter is called query, like cloud.vision - the two are drop-in replacements for each other.
- Thinking is off for this op: a long think would eat the token budget before the answer.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `query` | string | no |  | what to ask about the image; empty = describe it in detail |
| `max_tokens` | int | no |  | optional ceiling; empty = the model stops where the answer ends |
| `temperature` | string | no |  | how freely the model words its answer; empty = 0.7 |

### Combine

#### `clip.generate` 🟢

**Assemble Clip**

Stitches several videos together into one clip, optionally laying a music track over it.

*Technical:* Assemble one or more image/video refs into a single MP4 (Ken-Burns).

- **Default step id:** `clip`  
- **Service family (bucket):** media  
- **Consumes (stdin):** many (any)  
- **Emits (stdout):** video
- **Runs on:** local-cpu — ffmpeg  
- **Money:** free

**Worth knowing:**
- Takes images and videos in the same list; the order follows the list, not the ids.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `name` | string | no |  | output filename; auto-generated if omitted |
| `ratio` | enum | no | `landscape` | the proportions of the clip: 16:9, 1:1 or 9:16 (one of: landscape, square, portrait) |
| `size_preset` | enum | no | `1080p` | how large: the short side in pixels (4k = 2160) (one of: 720p, 1080p, 4k) |
| `size` | string | no |  | exact pixels, WIDTHxHEIGHT, e.g. 1280x720; overrides ratio and size preset |
| `durations` | string | no | `4` | per-input seconds (single or comma list) |
| `animation` | enum | no | `none` | motion style (one of: pan, zoom_in, zoom_out, none) |
| `soundtrack` | string | no |  | optional audio ref to lay over the clip as its music track (handler support planned) |

#### `gif.create` 🟢

**Make GIF**

Turns several images into one looping animated GIF.

*Technical:* Animate multiple images into an animated GIF.

- **Default step id:** `gif`  
- **Service family (bucket):** media  
- **Consumes (stdin):** many (image)  
- **Emits (stdout):** video
- **Runs on:** local-cpu — ffmpeg / Pillow  
- **Money:** free

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `durations` | string | no | `1` | per-frame seconds (single or comma list) |
| `quality` | enum | no | `medium` | smaller file or better picture (one of: low, medium, high, ultra) |
| `size` | string | no |  | WIDTHxHEIGHT in px; empty = the size of the images |
| `name` | string | no |  | file name of the result; empty = a generated one |

### Write

#### `notify.image` 🟢

**Send Image to Phone**

Sends an image to your phone chat so you can look at it, then passes it along unchanged.

*Technical:* (superseded by 'notify') Send an image ref to a chat for review, pass it through.

- **Default step id:** `notify`  
- **Service family (bucket):** delivery  
- **Consumes (stdin):** one (image)  
- **Emits (stdout):** image
- **Runs on:** gateway — OpenClaw gateway → Signal  
- **Money:** free  
- **Side effect:** **leaves the house** — visible outside this machine  
- **Needs:** the OpenClaw gateway container; MORA02_SIGNAL_TARGET, unless ?target= is given

**Worth knowing:**
- Superseded by notify, which handles any media type.
- Same two-message behaviour for the caption.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `target` | string | no |  | E.164 recipient; falls back to env MORA02_SIGNAL_TARGET |
| `channel` | enum | no | `signal` | notify channel: signal (gateway) or email (SMTP, the image as attachment) (one of: signal, email) |
| `message` | string | no |  | optional caption sent with the image |

#### `db.insert` 🟢

**Add Row**

Adds a new row to a table.

*Technical:* Create a new row (field values from stdin JSON or 'data').

- **Default step id:** `db`  
- **Service family (bucket):** db  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** text
- **Runs on:** local-service — Baserow  
- **Money:** free  
- **Side effect:** writes to a store  
- **Needs:** Baserow running; BASEROW_TOKEN

**Worth knowing:**
- Field values arrive as JSON — chain data.pick when they have to be built from an earlier step.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `table` | string | yes |  | the table of the database |
| `data` | string | no |  | JSON field values; falls back to stdin |

#### `db.update` 🟢

**Update Row**

Changes fields on an existing row.

*Technical:* Patch an existing row by id (partial update).

- **Default step id:** `db`  
- **Service family (bucket):** db  
- **Consumes (stdin):** one (optional) (text)  
- **Emits (stdout):** text
- **Runs on:** local-service — Baserow  
- **Money:** free  
- **Side effect:** writes to a store  
- **Needs:** Baserow running; BASEROW_TOKEN

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `table` | string | yes |  | the table of the database |
| `row_id` | int | yes |  | the number of the row |
| `data` | string | no |  | JSON field values; falls back to stdin |

#### `db.delete` 🟢

**Delete Row**

Removes a row from a table.

*Technical:* Delete a row by id.

- **Default step id:** `db`  
- **Service family (bucket):** db  
- **Consumes (stdin):** none (any)  
- **Emits (stdout):** text
- **Runs on:** local-service — Baserow  
- **Money:** free  
- **Side effect:** writes to a store  
- **Needs:** Baserow running; BASEROW_TOKEN

**Worth knowing:**
- Deletes without asking; the pipeline has no undo.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `table` | string | yes |  | the table of the database |
| `row_id` | int | yes |  | the number of the row |

#### `notify` 🟢

**Send Result**

Sends the previous step's result (image/video/text) to a chat or by mail without pausing, just a heads-up.

*Technical:* Send the previous step's output (type-aware) to a channel, no pause; pass it through.

- **Default step id:** `notify`  
- **Service family (bucket):** delivery  
- **Consumes (stdin):** one (optional) (any)  
- **Emits (stdout):** any
- **Runs on:** gateway — OpenClaw gateway → Signal; SMTP → e-mail  
- **Money:** free  
- **Side effect:** **leaves the house** — visible outside this machine  
- **Needs:** the OpenClaw gateway container (chat channels); MORA02_SIGNAL_TARGET, unless ?target= is given; for channel=email: MORA02_SMTP_HOST/USER/PASSWORD and MORA02_EMAIL_TARGET

**Worth knowing:**
- An image with a caption goes as TWO messages: the picture, then the words. The gateway cuts a caption sent with media down to its first character.
- Passes its input through unchanged, so the chain continues.
- channel=email sends over SMTP, not the gateway: a picture or clip travels as an attachment, in one mail.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `channel` | enum | no | `signal` | notify channel: signal (gateway) or email (SMTP) (one of: signal, email) |
| `target` | string | no |  | recipient (number or mail address); falls back to env MORA02_<CHANNEL>_TARGET |
| `message` | string | no |  | optional caption / text body |
| `title` | string | no |  | optional title prepended to message |
| `link` | string | no |  | optional link appended to message |

#### `publish.linkedin` 🟢

**Post to LinkedIn**

Posts text (and optionally an image) to LinkedIn and returns the post link.

*Technical:* Publish an image or text post to LinkedIn (UGC API). Stdin takes either an image ref or the post text (optional — omit both and pass ?text=). Returns the post URL.

- **Default step id:** `publish`  
- **Service family (bucket):** publish  
- **Consumes (stdin):** one (optional) (any)  
- **Emits (stdout):** text
- **Runs on:** cloud — LinkedIn UGC API  
- **Money:** free  
- **Side effect:** **leaves the house** — visible outside this machine  
- **Needs:** MORA02_LINKEDIN_TOKEN (expires after about 60 days); MORA02_LINKEDIN_AUTHOR

**Worth knowing:**
- Publishes publicly, and nothing here can take it back.
- An asset ref on stdin becomes an image post; any other value becomes the text.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `text` | string | no |  | post caption/body text (often a {"from": <llm step>} ref) |
| `media` | string | no |  | asset ref of the picture to post when none arrives on stdin (a scheduled run hands it in as {"arg": "media"}) |
| `author` | string | no |  | author URN urn:li:person:…; falls back to env MORA02_LINKEDIN_AUTHOR |
| `visibility` | enum | no | `PUBLIC` | post visibility (one of: PUBLIC, CONNECTIONS) |

### Switch

#### `llm.switch` 🟢

**Switch Local Model**

Swaps which local AI model is running (a bigger or smaller brain), then continues the chain.

*Technical:* Switch the active local LLM (llama.cpp profile), like the Pilot model switcher. Takes ~10-20s; the swap is global and persistent across the whole box. Passes stdin through unchanged.

- **Default step id:** `llm`  
- **Service family (bucket):** llm  
- **Consumes (stdin):** one (optional) (any)  
- **Emits (stdout):** any
- **Runs on:** local-service — llama.cpp profile switcher  
- **Money:** free  
- **Side effect:** writes to a store  
- **Needs:** the profile watcher on the host (/opt/mora02/llm-switch)

**Worth knowing:**
- Takes the local model down for about a minute; no llm.* op can answer meanwhile.
- Passes its input through unchanged, so the chain continues.

| Param | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `profile` | enum | yes |  | target llama.cpp profile to load (one of: qwen3-14b, qwen3-8b, qwen36-27b, glimmer-30b) |

