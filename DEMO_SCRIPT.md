# Demo script (about 5 minutes)

Before you start, run `make dev` (or `docker compose up`) and open http://localhost:3000.

## 1. The season at a glance (`/`), about 60 s

- "This is this year's Indian monsoon, June to September, from IMD's own gridded rainfall." Point at the **Provisional** badge: the 2026 data is IMD's real-time feed, and the app never hides that.
- Left column:
  - Headline total and % of normal.
  - Daily bars against the 1991–2020 daily normal.
  - The 1901-onward series with its trend.
  - States by IMD rainfall category. The category bands are cited from IMD.
- Globe:
  - The overlay is the departure from normal, one cell per 0.25°.
  - **Rain clouds** shows real GPCP precipitation, not a cloud photo.
  - Drag to rotate, then click a state marker. The ring around each marker is the multi-source **agreement score**.
- Bottom right: switch the map thumbnails to agreement, trend and the 100-year one-day rainfall. Switch the layer source between IMD, CHIRPS v3 and MERRA-2. MERRA-2 for 2026 says **Source unavailable**, because it ends in 2025 and nothing is filled in.

## 2. Every number is a claim, about 60 s

- Click any small source chip, or **Export**. The **claim ledger** drawer shows:
  - the statement, method, parameters, p-value or CI
  - dataset versions with URLs and access dates
  - the extent, the agreement and its caveats
- Click **Show data slice** to see the exact rows behind the number.
- Click **Reproduce (.zip)**. Inside are `claim.json`, the input slice, the region mask, raw-file pointers with SHA-256 and a standalone `reproduce.py` that recomputes the value. Optionally, run it live:

```bash
cd /tmp && unzip -o ~/Downloads/claim-<id>.zip -d claim && python claim/reproduce.py
```

## 3. The story (`/story/india`), about 75 s

- Scroll. The globe follows each chapter:
  - this year's status and how far the sources agree
  - the trend since 1901
  - ENSO composites
  - drought (SPI)
  - rainy-day and heavy-rain trends
  - the IOD
  - a check against GHCN rain gauges
- "None of this text was written by hand." The story engine fills templates from claims, and a validator checks that every number in the text matches a claim value before the story is saved.
- Click a chip in any chapter to show it is the same claim ledger.

## 4. Compare sources (`/explore`), about 45 s

- Put IMD and CHIRPS v3 side by side and press **Play**, or drag the month scrubber. It is keyboard accessible.
- Click a state to outline it on both maps, then **Show table** for the region numbers and the gap between the sources.

## 5. Your place in the record (`/location`), about 45 s

- Use a preset or "Use my location".
  - Inside India the answer is immediate: the IMD cell's season status, its rank in the record since 1901, extremes trends, return levels with a bootstrap CI, and cross-source agreement.
  - Outside India, try Nairobi. It runs as a background job on MERRA-2 (via NASA POWER) and GPCP, and every result is again a reproducible claim.

## 6. Can you trust it? (`/methods`, `/sources`), about 30 s

- `/methods` ends with **Validation against IMD's published figures**. `make validate` downloads IMD's own reports, parses the All-India rows and compares them with ours. Rows outside tolerance are shown, not hidden; one provisional 2026 month is the honest example.
- `/sources` lists every dataset with its version, licence, citation and the files actually fetched, counted from the download manifests.

## If something fails during the demo

- The API is down: every card says **Source unavailable**. That is the designed behaviour, so say so and restart the API with `make api`.
- The globe is blank: WebGL is disabled. Switch the bottom control to **Map**; it draws the same data on a 2D canvas.
