# Soccer Wall Art

A color e-ink wall display that shows upcoming soccer matches as a retro, vintage-poster
style print: one big illustrated poster for the featured match, plus a "NEXT UP" list.

![El Clásico in the sunburst layout, with the Next Up list on the right](docs/images/example-sunburst.png)

Each match gets one of three poster layouts. Here are the other two, **diagonal** and **deco**:

<p>
  <img src="docs/images/example-diagonal.png" width="49%" alt="PSG vs Barcelona in the diagonal layout, split in team colors">
  <img src="docs/images/example-deco.png" width="49%" alt="LAFC vs Minnesota United in the deco layout, with a floodlit stadium">
</p>

These are exact 800×480 renders of what the panel shows, made from the built-in sample
data (`soccer-wallart gallery`).

```
ESPN public API ──► render server (Python) ──► /frame.bin (800×480, 4bpp, 192 KB)
                         │ config.yaml                    ▲
                         └─ /preview.png, /gallery        │ wake → GET → draw → deep sleep
                                                     ESP32 e-paper frame
```

All artwork is drawn procedurally (sunbursts, halftone, deco stadiums, angular players,
original club shields in team colors) using only the 6 colors an E Ink Spectra 6 panel can
show, so the result is crisp with no dithering.

## Hardware

**Waveshare ESP32-S3-PhotoPainter** (~$84 with battery): a 7.3" E Ink Spectra 6 panel
(800×480, 6 colors) in a wooden photo frame with a wall hook. It has an ESP32-S3 with
8 MB PSRAM, an AXP2101 power chip and a 1500 mAh battery. See
[docs/DESIGN.md](docs/DESIGN.md) for why we chose it over the alternatives.

You also need an always-on machine on your network to run the server (Pi, NAS, Mac, small VM).

## Server

```sh
cd server
uv venv && uv pip install -e ".[dev]"     # or: python -m venv .venv && pip install -e ".[dev]"
cp config.example.yaml config.yaml         # pick your teams/leagues
.venv/bin/soccer-wallart find-team usa.1 minnesota   # look up ESPN team ids
.venv/bin/soccer-wallart render -o board.png        # one-off render with live data
.venv/bin/soccer-wallart serve --port 8080          # run the HTTP server
```

| Endpoint | |
|---|---|
| `GET /frame.bin` | Native panel buffer (2 px/byte, left pixel in high nibble). Headers `ETag` and `X-Sleep-Seconds`; replies `304` when `If-None-Match` matches. `?battery=NN` draws the battery level in the footer. |
| `GET /preview.png?scale=2` | The same image as a PNG |
| `GET /board.json` | What's on the board, for debugging |
| `GET /gallery` | Every layout rendered from offline sample data |
| `GET /devices` | Battery and check-in page for the frames: battery level, estimated time left, drain per day, check-ins per day |
| `GET /api/devices` | The same as JSON for every frame: latest battery, check-ins today and per day (7-day average), drain rate, `days_remaining`, `empty_at` |
| `GET /api/devices/{device}?days=14` | One frame's summary plus per-day check-ins and battery range, and every battery reading |
| `GET /healthz` | Quick health check (also used by Docker) |

Every `/frame.bin` request is logged as a check-in in `devices.db` next to `config.yaml`. A frame is keyed by
`?device=<name>` if it sends one, otherwise by its IP address. The time-left estimate is a straight-line fit of the
battery readings since the last charge, so it needs about 6 hours and a 2-point drop after charging before it shows.

The server refuses to start without a config file, and says where it looked. That way a
wrong path never quietly gives you a board without your teams.

## Running it with Docker

```sh
git clone <this repo> soccer-wallart && cd soccer-wallart
mkdir -p config && cp server/config.example.yaml config/config.yaml   # then edit it
docker compose up -d --build
curl http://localhost:8080/healthz      # {"ok": true, "teams": [...], ...}
```

- `./config` is mounted at `/config` and holds `config.yaml` plus the ESPN cache (`.cache/`). Rebuilding or recreating the container keeps both.
- The container restarts automatically (`restart: unless-stopped`) and has a health check.
- To use a different port (if 8080 is taken), create a `.env` file next to `docker-compose.yml` containing e.g. `SOCCER_WALLART_PORT=8090`, then run `docker compose up -d`. Use the same port in the frame's `FRAME_URL`.
- To update: `git pull && docker compose up -d --build`.
- To see logs: `docker compose logs -f`.
- If the image shows upside down on the frame, set `display: rotate: 180` in `config.yaml` and restart (`docker compose restart`). Only the frame's image turns; `/preview.png` stays upright.

### On Proxmox

Use either a VM or an LXC container. For an **LXC** (e.g. Debian 12):

1. Turn on **Options → Features → Nesting**. For an unprivileged container, also turn on **keyctl**. Docker won't start inside an LXC without these. From the Proxmox host shell: `pct set <id> --features nesting=1,keyctl=1`, then restart the container.
2. In the container, install Docker (`curl -fsSL https://get.docker.com | sh`), then follow the steps above.
3. Give the container a fixed address (a static IP or a DHCP reservation on your router). The frame's `FRAME_URL` points at it, e.g. `http://192.168.1.20:8080/frame.bin`.
4. Open `http://<container-ip>:8080/preview.png` in a browser to check the board.

### How it decides what to show
- **Featured match**: the first entry in `featured_priority` that has a match in the next `lookahead_days`. `teams` means any of your teams; you can also use a league slug or a team id. A live match always takes the poster, whatever its priority; between several live matches, `featured_priority` decides, then the earliest kickoff.
- **Results**: a finished match stays on the poster with its score until the next match day starts. That is the `daily_at` refresh on the day of the next match on the board, or `hold_before_kickoff_hours` (0.5) before that match's kickoff if that's earlier (an early kickoff). The hold lasts at least `after_match_minutes` (150 after kickoff) and at most `result_hold_max_hours` (48). The cap ends at the last `daily_at` refresh inside it, so it needs no extra wake. Example: Minnesota plays Saturday 7:30 PM and the next match on the board kicks off Sunday at 8:00 AM, so the result stays up until Sunday 6:00 AM. Set `result_hold: fixed` for the old behaviour (the result drops off `after_match_minutes` after kickoff).
- **The right-hand column** follows the match day, which runs from one `daily_at` refresh to the next (06:00 to 06:00), so a 12:30 AM kickoff belongs to the evening before. The match on the poster is never repeated in it.
  1. **TODAY**: while games are still to come today (from your teams and your leagues), it lists them all, soonest first, up to `list_size`. Leftover rows show today's results, newest first. It doesn't pad with tomorrow's fixtures.
  2. **TODAY'S RESULTS**: once nothing is left to come today, it shows today's results, newest first, up to `list_size`, until the next `daily_at` refresh.
  3. **NEXT UP**: on a day with no games, it lists upcoming fixtures as before. Below them, each of your teams' latest result from the past `recent_days` (14) gets a LAST RESULT row. One result takes the last NEXT UP row; two or three take two rows. `recent_days: 0` turns these rows off.

  A result row has a W/D/L box from your team's side, or a neutral **FT** for league games without one of your teams, and the score on each line (a shootout says who won on pens). Results come from the scoreboards and your teams' ESPN schedules. Switching modes needs no extra wakes: the last game's full-time wake moves to mode 2, and the `daily_at` wake moves to mode 3 or the next day's mode 1.
- **Off-season**: if nothing at all is scheduled this week, it features your team's next fixture, even if that's months away.
- **Where to watch**: the poster and each NEXT UP row show one network. When a match is on several, it picks the first of your `watch: services` that carries it, in the order you list them. Next come free over-the-air networks (ABC, CBS, NBC, FOX, Telemundo, Univision, UniMás; turn off with `include_free: false`), then whatever ESPN lists first. Names match ESPN's ignoring case, spaces and punctuation, so `paramount plus` matches `Paramount+`. ESPN lists no US broadcasters for some competitions, the Premier League among them. For those matches the server looks the game up on livesoccertv.com and reads the channels for `watch: country` (default `USA`), putting bundles like fuboTV and radio last. Turn it off with `livesoccertv: false`.
- **Refresh timing**: the device wakes at `daily_at`, and twice for each listed match: `halftime_minutes` (55) after kickoff for the halftime score and `fulltime_minutes` (115) after kickoff for the result. It also wakes when a held result gives way to the next match, if that's not already the `daily_at` refresh (an early kickoff, or a second match the same day). If a match is still going at the full-time wake, it checks again every `live_minutes`. Scoreboards for today and the days either side are re-fetched from ESPN after 2 minutes rather than `cache_ttl_minutes`, so each wake sees the current score.
- **ETag**: hashes the board's content (including the column mode and its result rows), not its pixels, so the frame only flashes when something actually changes.

### Art
- `art/layouts.py` holds three poster layouts: **sunburst**, **diagonal** (team-color split) and **deco** (floodlit stadium). Each match gets one, chosen by a stable hash of the match. Force one with `?layout=`.
- `art/christmas.py` holds the Christmas theme, used through December instead (`art/themes.py` picks by date): **snowfall** (snowy night, trees, moon-ball), **candycane** (striped, wreath around the ball) and **ornaments** (fairy lights, club-colored baubles). In December the no-match poster is the snowy scene with SEASON'S GREETINGS.
- Team colors come from ESPN, mapped to the panel colors by hue. `CLUB_OVERRIDES` in `art/palette.py` and per-team `colors:` in the config fix clubs whose ESPN colors don't match the kit (for example, Barcelona as blue and red).
- Named derbies (El Clásico, the North London Derby, …) get a ribbon. Add more in `competitions.py`.
- Favorite clubs get a hand-drawn look-alike emblem: Minnesota United, Real Madrid, Barcelona, Liverpool, Crystal Palace, PSG and the US men's and women's national teams so far (the women's version has four stars above the shield). To add a club, write a drawing function in `art/emblems.py` and register its ESPN team id in `EMBLEMS`. Every other club gets a generated shield.
- Fonts are bundled under the SIL Open Font License: Arvo, Alfa Slab One, Bebas Neue, Jost.

Data comes from ESPN's public, unofficial site API, with no key needed. Responses are cached
on disk (`cache_ttl_minutes`), and if ESPN is unreachable the server falls back to stale
cached data.

## Firmware

```sh
cd firmware
cp include/secrets.example.h include/secrets.h   # Wi-Fi + FRAME_URL
pio run -t upload && pio device monitor
```

On each wake the device:
1. Sets up the AXP2101 power chip and connects to Wi-Fi.
2. Sends `GET /frame.bin` with the last ETag and its battery % (read from the power chip).
3. On a `304`, goes straight back to deep sleep without redrawing.
4. On a `200`, downloads the 192 KB frame into PSRAM, sends it as-is to the panel, refreshes (~25 s) and puts the panel to sleep.
5. Deep-sleeps for `X-Sleep-Seconds`, clamped to 15 minutes – 12 hours.

Press **KEY** to wake it and force a redraw. The panel driver (`src/epd_spectra6.cpp`) uses
Waveshare's init sequence, and the server's frame format matches the panel's native layout
byte for byte, so there's no image library on the device.

## Tests

```sh
cd server && .venv/bin/pytest
```

## License

MIT; see [LICENSE](LICENSE). The bundled fonts are under the SIL Open Font License
(their license files sit next to them in `server/soccer_wallart/art/fonts/`). Fixture data
comes from ESPN's public site API at runtime and isn't part of this repo; the test data in
`server/tests/fixtures/` is a minimal subset of fields, kept only for parser tests.
