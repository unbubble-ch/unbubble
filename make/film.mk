# The welcome film: promo/welcome-film, a HyperFrames project that renders the
# film first-time visitors are shown, once in each of the site's three
# languages. Everything a render needs is committed there, so none of these
# targets needs the local stack or a database except `film-capture`.
#
# Needs Node, uv and FFmpeg. The renderer downloads its own Chrome on first use
# and fetches the web fonts and GSAP from their CDNs, so a render needs a network.

FILM_DIR := promo/welcome-film
FILM_LANGS := de fr it
# `draft` is several times faster and good enough to judge a change.
FILM_QUALITY ?= standard
# mp4 needs an FFmpeg built with libx264; Fedora's own is built without it.
FILM_FORMAT ?= webm
# Where a running copy of the site is, for `film-capture`.
FILM_SITE ?= http://localhost:3000

FILM_HF := npx --no-install hyperframes
# The cue list is read and the site is captured in the renderer's own Chrome,
# so the film needs one browser and not two.
FILM_CHROME = $$($(FILM_HF) browser ensure >/dev/null && $(FILM_HF) browser path | tail -1)

$(FILM_DIR)/node_modules: $(FILM_DIR)/package-lock.json
	cd $(FILM_DIR) && npm ci --no-audit --no-fund
	@touch $@

# The soundtrack is made from the scenes: the times at which things land are
# collected from them, and the effects are laid on the music at those times.
# It is the same in every language.
.PHONY: film-soundtrack
film-soundtrack: $(FILM_DIR)/node_modules ## Build the soundtrack: the music with the effects on the scenes' cues
	cd $(FILM_DIR) && CHROME="$(FILM_CHROME)" node tools/cues.mjs
	cd $(FILM_DIR) && uv run --quiet tools/sfx.py

.PHONY: film
film: film-de film-fr film-it ## Render the welcome film in German, French and Italian

# One at a time even under `make -j`: the three share index.html, and each
# render already uses every core.
.NOTPARALLEL: film

.PHONY: film-de film-fr film-it
film-de film-fr film-it: film-%: film-soundtrack ## Render one language
	cd $(FILM_DIR) && FILM_LANG=$* node tools/index.mjs
	cd $(FILM_DIR) && $(FILM_HF) lint
	cd $(FILM_DIR) && $(FILM_HF) render --quality $(FILM_QUALITY) --format $(FILM_FORMAT) \
		--output renders/unbubble-welcome-$*.$(FILM_FORMAT)

.PHONY: film-check
film-check: film-soundtrack ## Lint the film in all three languages without rendering
	@set -e; for lang in $(FILM_LANGS); do \
		(cd $(FILM_DIR) && FILM_LANG=$$lang node tools/index.mjs && $(FILM_HF) lint); \
	done

.PHONY: film-preview
film-preview: film-soundtrack ## Open the film in the HyperFrames studio: make film-preview l=fr
	cd $(FILM_DIR) && FILM_LANG=$(or $(l),de) node tools/index.mjs && $(FILM_HF) preview

# The assets of unbubble's own pages are committed, so this is only for a newer
# front page or after the site's design has changed. The site at FILM_SITE must
# serve the story the film follows and must not need a login; the committed
# assets were captured from the dev server on a copy of the production database
# (`make sync-prod-db`). Needs ImageMagick.
.PHONY: film-capture
film-capture: $(FILM_DIR)/node_modules ## Capture unbubble's own pages again from a running site (FILM_SITE=...)
	@set -e; for lang in $(FILM_LANGS); do \
		(cd $(FILM_DIR) && FILM_LANG=$$lang SITE=$(FILM_SITE) CHROME="$(FILM_CHROME)" node tools/capture-own.mjs \
			&& FILM_LANG=$$lang node tools/own.mjs); \
	done

# --- on the site --------------------------------------------------------------
#
# The site plays the film from /illustrations/films/ (apps/web/shared/domain/film.ts).
# These files are smaller than a full render: 1080p H.264 at a quality that keeps
# the type sharp, with the index at the front so a browser starts playing before
# the whole file has arrived. Each language gets a poster, the first card.

# The version is the site's own, so a new cut cannot go up under a name the
# proxy has told browsers to keep for a year.
FILM_VERSION := $(shell sed -n "s/^export const FILM_VERSION = '\(.*\)'/\1/p" apps/web/shared/domain/film.ts)
FILM_WEB = $(FILM_DIR)/renders/web/welcome-$(FILM_VERSION)
# Where the local dev server serves /illustrations/ from.
FILM_DEV_DIR := apps/web/public/illustrations/films

.PHONY: film-web
film-web: ## Make the site's versions of the film from an MP4 render (make film FILM_FORMAT=mp4 first)
	@set -e; mkdir -p $(dir $(FILM_WEB)) $(FILM_DEV_DIR); for lang in $(FILM_LANGS); do \
		src=$(FILM_DIR)/renders/unbubble-welcome-$$lang.mp4; \
		test -f $$src || { echo "$$src is missing: run make film FILM_FORMAT=mp4 first"; exit 1; }; \
		ffmpeg -loglevel error -y -i $$src -c:v libx264 -preset slow -crf 26 -pix_fmt yuv420p \
			-profile:v high -level 4.0 -movflags +faststart -c:a aac -b:a 128k $(FILM_WEB)-$$lang.mp4; \
		ffmpeg -loglevel error -y -ss 3.4 -i $$src -frames:v 1 -q:v 3 $(FILM_WEB)-$$lang.jpg; \
		cp $(FILM_WEB)-$$lang.mp4 $(FILM_WEB)-$$lang.jpg $(FILM_DEV_DIR)/; \
		echo "$(FILM_WEB)-$$lang.mp4: $$(du -h $(FILM_WEB)-$$lang.mp4 | cut -f1)"; \
	done

# Needs the bucket's credentials in the environment, the pipeline's own
# UNBUBBLE_ILLUSTRATIONS_S3_* settings.
.PHONY: film-upload
film-upload: ## Upload the site's versions of the film to the illustrations bucket
	cd $(FILM_DIR) && uv run --quiet tools/upload.py $(foreach lang,$(FILM_LANGS),\
		renders/web/welcome-$(FILM_VERSION)-$(lang).mp4 renders/web/welcome-$(FILM_VERSION)-$(lang).jpg)
