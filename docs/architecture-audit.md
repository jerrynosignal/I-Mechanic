# I, Mechanic — Repository Audit & Architecture Proposal

**Status:** Investigation only. No source file was modified.
**Audited revision:** `3c76b1a` ("Install and Run Command Update") on `main`, working tree clean.
**Auditor:** DeepSeek Harness agent, 2026-11-11.
**Related:** roadmap authored by Jerry + Lexa (three development priorities + architectural principles).

---

## 0. Executive summary

I agree with roughly 85% of the roadmap. The direction — incremental, adapter-based, ACC as reference
implementation, auto-import before multi-sim, live telemetry last — is the right one, and the
architectural principles you listed are the correct principles.

Four things I would change:

1. **Insert a short "Stage 0" (behaviour-neutral extraction) before Stage 1.** Auto-import will be
   written against today's `build_brief(path)` contract. That contract is exactly what Stage 2 has to
   replace. Extracting the seam first costs ~1 week, keeps the Stage 1 diff small, and avoids writing
   the ingest pipeline twice.
2. **The roadmap has no lap/sector model.** It is the single highest-value missing piece: your own
   real-time example ("compare the behaviour across previous laps") is impossible without it, and
   every useful race-engineering statement is comparative. Add it to Stage 2 (or make it Stage 2.5).
3. **iRacing already writes MoTeC `.ld` files** (`Documents\iRacing\telemetry\*.ld`), and ACC writes to
   `Documents\Assetto Corsa Competizione\MoTeC\*.ld`. Stage 3 for iRacing is therefore mostly a
   *channel-mapping* job, not a new ingestion backend — cheaper than the roadmap assumes, but it
   exposes a parser performance problem (below) that must be fixed first.
4. **Design live telemetry as a separate collector process now, not later.** Not because it is
   urgent, but because the decision determines the on-disk recording format, and retrofitting process
   separation after the fact is the kind of rewrite you explicitly want to avoid.

The unit question is settled, and the news is good: **ACC exports `SPEED` in m/s, so the hard-coded
`×3.6` is correct.** A real Spa / Mustang GT3 export reads 171.4 km/h average and 269.1 km/h peak —
believable for a GT3. The existing analysis is materially sound; every number in the brief checks out
except where noted below. That de-risks Stage 0 considerably.

That same file exposed four problems that matter more than the one I originally flagged (§3.3):

1. **Laps are already recoverable.** The `TIME` channel resets seven times, yielding
   155.8 / 147.1 / 149.1 / 142.5 / 141.8 / 143.0 / 141.5 s. The roadmap's missing piece is present in
   today's exports — and the channel that *looks* like the right source, `LAP_BEACON`, is all zeros.
2. **The channels disagree about how long the session was.** Every channel implies 1020.9 s except the
   50 Hz group, which implies 1202.4 s (+17.8 %). Integrating speed settles it at 1020.9 s
   (47.7 km ≈ 6.8 Spa laps). `time_axis()` trusts each channel's own `freq`, so lap boundaries taken
   from `TIME` and mapped by index will land **18 % away from where they belong**. This is the
   highest-risk item in the whole plan.
3. **`BUMPSTOP_FORCE` hides roughly 20 % of rear bumpstop contact.** The rear sits on
   `BUMPSTOPUP_RIDE` 18–20 % of the time while `FORCE > 0.5` reports just 0.9–4.1 %. A real setup
   signal is being discarded.
4. **The 20 Hz analysis grid understates suspension travel** by up to 3.7 mm at the top of the stroke and
   up to 4.7 mm of total range, measured against the native 200 Hz channel — enough to change a
   "how close am I to the bumpstop" judgement.

---

## 1. Method and baseline state

What I inspected: every Python file in the repo (`i_mechanic/`, `ldparser/`, `tests/`, `app.py`),
`pyproject.toml`, `i-mechanic.spec`, `installer/I-Mechanic.iss`, README, third-party notices, git
history, and both virtual environments.

What I ran (no source modified):

| Check | Result |
| --- | --- |
| `python -m unittest discover -s tests` on `.venv313` (Python 3.13.14) | **8/8 pass** |
| Headless Qt boot (`QT_QPA_PLATFORM=offscreen`, throwaway database) | **Boots**, creates the default `ACC setup workspace` project, no startup errors |
| Synthetic `.ld` round-trip: build a 34-channel file with `ldData.frompd(...).write(...)`, then `coach.build_brief(...)` | **Works**; fixtures are cheap to generate (see §9) |
| Unit handling in `build_brief` | `unit` is **never read**. My synthetic file declared km/h and was multiplied by 3.6 anyway; the real file declares m/s, where the same multiplication is correct. Right answer, wrong reason. |
| **Real ACC export** — `Spa`, Ford Mustang GT3, 21 MB, 55 channels, 2026-09-18 16:40 | **Parses cleanly.** All 33 required channels present. Brief values plausible (171.4 km/h avg, 410–429 °C brakes, 26.2–26.5 psi, 80–81 °C tyres, 2.18 g lateral peak) |
| Lap recoverability from that file | **7 laps recovered** from `TIME` channel resets; `LAP_BEACON` is present but identically zero |
| Time-base consistency across channels | **Fails**: 1020.9 s (20/60/100/200 Hz groups) vs 1202.4 s (50 Hz group), +17.8 % |

Environment notes:

- `.venv313` — Python 3.13.14, numpy 2.5.3, pandas 3.0.6, PySide6 6.8.3, PyInstaller 6.22.3. **This is
  the working environment.**
- `.venv` — Python **3.8.0**, below the documented `>=3.9` floor, with a PySide6 whose
  `shiboken6` DLL does not load (`ImportError: DLL load failed`). Stale and misleading; delete it.
- `dist/I Mechanic/_internal/` still contains an `AI Race Engineer — setup_coach.py` artifact from
  the pre-rename era, so the shipped bundle predates the current tree.

Note on this machine: `tempfile.mkdtemp()` directories under the workspace are not writable by the
sandbox, so the test suite needs a runner that creates temp dirs with `makedirs` and skips cleanup.
That is an environment quirk, not a repository defect — but it also means **the suite has never run in
CI**, which is where it should run.

---

## 2. Current architecture

### 2.1 Modules

```
app.py ──► i_mechanic/__main__.py ──► i_mechanic/desktop/qt_app.py  (810 lines, Qt UI + all threading)
                                             │
                                             ├──► i_mechanic/services.py   (155 lines, orchestration)
                                             │        │
                                             │        ├──► i_mechanic/storage.py (248 lines, SQLite)
                                             │        └──► i_mechanic/coach.py   (556 lines)
                                             │                 ├── ACC channel map + brief builder
                                             │                 └── LLM client (providers, HTTP, schema)
                                             └──► ldparser/ldparser.py (482 lines, vendored GPL-3.0)
```

### 2.2 `coach.py` is three modules in a trench coat

| Lines | Responsibility | Verdict |
| --- | --- | --- |
| 31–87 | ACC channel vocabulary, required-channel contract, data-quality report | ACC-bound |
| 90–242 | `build_brief`: resample to 20 Hz, compute ~60 aggregate scalars | ACC-bound, and mislabelled as "coach" |
| 247–556 | Provider table, HTTP client, JSON schema, fallback parsing, CLI | Sim-agnostic |
| 518–556 | `argparse` CLI (`i-mechanic-coach`) | Sim-agnostic |

### 2.3 Data flow (manual import, today)

```
user picks .ld ─► _analyze() ─► repository.create_session(path, feedback)   [status: created]
                      │
                      └─► TaskThread (one-shot) ─► RaceEngineerService.analyze_session()
                                                      │  status: parsing
                                                      ├─► coach.build_brief(path)
                                                      │      ├─ ldparser: whole file → dict[name → array]
                                                      │      ├─ 20 Hz common grid, speed>2.0 window
                                                      │      └─ ~60 scalar aggregates
                                                      ├─► repository.update_session(brief_json)
                                                      │  status: analyzed   (if AI disabled)
                                                      │  status: asking_ai
                                                      ├─► build_project_context() → coach.run_engineer()
                                                      │  status: complete / ai_failed
                                                      └─► return session row
                      ◄──── success/failure signal ──► _load_project_history() → re-render
```

Session status values in use: `created`, `parsing`, `analyzed`, `asking_ai`, `complete`, `incomplete`,
`ai_failed`. These are string literals scattered across `services.py` and rendered by string
manipulation in the UI (`qt_app.py:555`). There is no enum.

### 2.4 What the "analysis" actually is

`build_brief` returns a **flat dict of scalars** — one number per concept across the entire driving
window (`speed_kmh_avg`, `tyres.LF.temp_c_mean`, `inputs.brake_peak_pct`, …). It contains:

- **no time series** — the arrays exist only inside the function and are discarded;
- **no laps and no sectors** — `driving_segments` (line 154) merely counts 0→1 transitions of the
  moving mask, i.e. how many times the car went from stopped to moving. It is not lap analysis;
- **no coverage model** — a channel is either present or the whole analysis aborts.

This matters more than anything else in this document: the artifact that Stage 2 wants to make
"universal" is a *summary*, not *telemetry*. A summary cannot be re-analysed, cannot be compared lap to
lap, and cannot be streamed. The universal object has to be the data, with the summary derived from it.

---

## 3. ACC coupling inventory

### 3.1 Specifically ACC-dependent

| Location | What is ACC-specific | Notes |
| --- | --- | --- |
| `coach.py:34-52` | Channel names `TYRE_TAIR_*`, `TYRE_PRESS_*`, `BRAKE_TEMP_*`, `SUS_TRAVEL_*`, `WHEEL_SPEED_*`, `BUMPSTOP_FORCE_*`, `SPEED`, `THROTTLE`, `BRAKE`, `STEERANGLE`, `RPMS`, `GEAR`, `G_LAT`, `ROTY`, `TC`, `ABS` | These are ACC's MoTeC export names. iRacing's `.ld` names differ (`Speed`, `Throttle`, `Brake`, `RPM`, `Gear`, `Lap`, …). |
| `coach.py:46-52`, `68-87` | All-or-nothing required-channel gate | 33 channels required (9 scalars + 6 groups × 4 corners); any absence aborts with `"Telemetry file is missing required channels."` |
| `coach.py:124-133` | `SPEED` as master clock, "60 Hz", `speed > 2.0` meaning m/s, fixed 20 Hz grid | Three assumptions in six lines. |
| `coach.py:149-157` | `head.venue`, `head.event`, `head.datetime`, `file` → brief metadata | `.ld` header conventions. |
| `coach.py:155-156`, `168-170` | `×3.6` (assumed m/s→km/h), psi, °C | **Unit-blind.** `ldChan.unit` exists and is ignored. |
| `coach.py:200-204` | `TC`/`ABS` treated as 0…1 activity flags with `> 0.05` | ACC `.ld` semantics. Other sources are not equivalent: iRacing's SDK exposes `dcTractionControl`/`dcABS` as *settings*, not as "intervention happening now", so this field must be declared per adapter and may legitimately be absent. |
| `coach.py:206-216` | Rear-vs-front wheel speed as slip, during `throttle > 80 %` | ACC channel layout; a sim exposing true `wheelSlip` should use it. |
| `coach.py:227` | `BUMPSTOP_FORCE > 0.5` as "bumpstop hit" | ACC-specific channel and threshold. |
| `coach.py:231-241` | Understeer proxy `steer_angle / yaw_rate` | ACC `ROTY` is rad/s; the proxy is coarse and unnamed. |
| `coach.py:289-300` | Prompt: *"expert GT3 race engineer for Assetto Corsa Competizione"* | Prompt must become sim-aware (§6.7). |
| `qt_app.py:138` | `ProjectDialog` defaults Game to `"Assetto Corsa Competizione"` | |
| `qt_app.py:523` | First-run project named `"ACC setup workspace"` | |
| `qt_app.py:366`, `683` | `"Select .ld"`, filter `MoTeC telemetry (*.ld)` | |
| `qt_app.py:711` | `Path(path).exists()` and `.ld`-specific wording | |
| `pyproject.toml:8`, `README.md:11` | Descriptions say ACC | |

### 3.2 Already sim-independent

| Component | Why it is reusable |
| --- | --- |
| `ldparser/ldparser.py` | Pure MoTeC binary reader. Knows nothing about sims. Parses `name`, `short_name`, `unit`, `freq`, `scale/shift/mul/dec` per channel. |
| `coach.py:304-516` | Provider table, model discovery, HTTP POST, schema fallback, fence-stripping. All sim-agnostic. |
| `services.py` | Orchestration is generic — it only calls `coach.build_brief(path)` and `coach.run_engineer(...)`. Swap those two and it serves any sim. |
| `storage.py` | Entirely generic. `projects.game` is free text. |
| Qt shell, theming, dialogs | Layout and styling are sim-neutral. |

### 3.3 Verified against a real ACC export

`14fb6aaf…-Spa-ford_mustang_gt3-6-2026.09.18-16.40.33.ld` — Spa, Ford Mustang GT3, 21 MB, 55
channels, 2026-09-18 16:40. This is now the reference fixture for Stage 0.

**Header:** `venue = "Spa"`, `event = "Spa"`, vehicle `id = "Mustang GT3"`, weight 1390, `driver = ""`,
`short_comment = ""`, `datetime = 2026-09-18 16:40:33`. So track and car are recoverable from the file
but **driver and car number are empty** — filename parsing will be needed for those, if at all.

**Channel inventory (55 channels):**

| Group | Channels | Rate | Declared unit | Verified meaning |
| --- | --- | --- | --- | --- |
| Motion | `SPEED`, `THROTTLE`, `BRAKE`, `CLUTCH`, `STEERANGLE`, `RPMS` | 60 Hz | `m/s`, `%`, `%`, `%`, `deg`, `1/min` | **`SPEED` really is m/s** (max 76.1 → 274 km/h) |
| Motion (slow) | `G_LAT`, `G_LON`, `ROTY`, `GEAR`, `TC`, `ABS` | 20 Hz | `m/s2`, `m/s2`, `rad/s`, `no`, `..`, `..` | **`G_LAT`/`G_LON` are in g, not m/s²** — max 3.84 would be 0.39 g otherwise, impossible |
| Tyres | `TYRE_TAIR_{LF,RF,LR,RR}`, `TYRE_PRESS_*` | 20 Hz | `C`, `..` | Air temp 68–84 °C; pressure 25.1–27.2 **psi** (26 bar is absurd; 26 kPa is absurd) |
| Brakes | `BRAKE_TEMP_*` | 20 Hz | `C` | 20.9–630 °C, plausible |
| Suspension | `SUS_TRAVEL_*`, `WHEEL_SPEED_*`, `BUMPSTOP_FORCE_*`, `BUMPSTOPUP_RIDE_*`, `BUMPSTOPDN_RIDE_*` | **200 Hz** | `mm`, `m/s`, `..`, `..`, `..` | Travel 8–77 mm; `BUMPSTOP_*_RIDE` are clean 0/1 flags; `BUMPSTOP_FORCE` is signed (−2638…+1414) |
| Lap | `LAP_BEACON` | 100 Hz | `..` | **identically 0.0** — present but dead |
| Clock | `TIME` | 50 Hz | `..` | **per-lap clock, resets each lap** — see below |
| Engine | `EN_ET`, `EN_TL`, `EN_TD`, `EN_TB`, `EN_TW`, `EN_W`, `EN_Dy`, `EN_AP`, `EN_GR` | 50 Hz | `..` | Torque-curve internals; unused today |

**Absent from this export:** GPS, track position, completed-lap count, fuel level, fuel use, brake bias,
tyre wear, tyre core/surface temperature (only `TYRE_TAIR` = air temp), pit state, sector times. Several
metrics a race engineer would want are simply not in the file, so coverage must be able to say "not
recorded" rather than silently omitting the field.

**Laps — recoverable, but not the way it looks:**

```
TIME resets (7):  155.8  147.1  149.1  142.5  141.8  143.0  141.5 s
                  out-lap                       improving, then traffic?
```

This is a per-lap clock (`TIME` climbs from 0 and resets at the line), so the value immediately before
each reset *is the lap time*, exactly. `LAP_BEACON`, the channel you would naturally reach for, is
identically zero across all 102 086 samples.

**The time base is inconsistent.** Sample counts divide by declared rates to 1020.9 s for the
20/60/100/200 Hz groups and 1202.4 s for the 50 Hz group (`TIME` + all `EN_*`). Integrating `SPEED` at
60 Hz gives 47.68 km ≈ 6.8 Spa laps, which corroborates **1020.9 s**; the 0.849-scaled alternative would
give 8.0 laps against seven recorded lap times. So the `TIME` channel carries ~181 s of trailing samples
past the end of the driving data. Consequence: `time_axis()` (`coach.py:104`) is safe today only because
nothing consumes `TIME`; a lap implementation that maps `TIME` indices onto `SPEED` will be 18 % wrong.

**Bumpstops — the current metric is misleading.** Over the driving window:

| Corner | `FORCE > 0.5` (current) | `FORCE > 100` | `UP_RIDE` | `DN_RIDE` |
| --- | --- | --- | --- | --- |
| LF | 14.3 % | 10.4 % | 1.9 % | 15.3 % |
| RF | 18.3 % | 13.4 % | 2.3 % | 19.4 % |
| LR | 0.9 % | 0.3 % | 18.5 % | 1.2 % |
| RR | 4.1 % | 1.2 % | 20.2 % | 5.0 % |

At the front, `FORCE` tracks `DN_RIDE`; at the rear it tracks almost nothing, while `UP_RIDE` shows the
rear on a bumpstop ~19 % of the time. The current brief reports `bumpstop_hits_pct: 1.0` for LR — a
number that would tell a race engineer the opposite of what the car is doing.

**Suspension resolution loss.** Native 200 Hz vs the 20 Hz grid the brief uses, over the same window:

| Corner | native min / max (mm) | 20 Hz min / max (mm) | min understated | max understated | range understated |
| --- | --- | --- | --- | --- | --- |
| LF | 8.08 / 68.15 | 8.19 / 65.80 | 0.1 mm | 2.4 mm | 2.5 mm |
| RF | 8.52 / 70.03 | 8.78 / 68.47 | 0.3 mm | 1.6 mm | 1.8 mm |
| LR | 8.02 / 76.51 | 9.05 / 72.86 | 1.0 mm | 3.7 mm | **4.7 mm** |
| RR | 7.76 / 74.82 | 8.30 / 74.29 | 0.5 mm | 0.5 mm | 1.1 mm |

The extremes are the number that matters for "am I about to hit the bumpstop", and 20 Hz misses up to
3.7 mm of them. Compute suspension extremes at native rate; resample only for the aggregate statistics
that do not depend on peaks.

---

## 4. Current architectural limitations

Ordered by how much they will hurt, with evidence.

### L1 — No telemetry data model (blocking)

There is no object that represents "a session's channels". The interface between parsing and analysis is
a file path (`services.py:31`), and the interface between analysis and everything else is a flat dict of
scalars. Consequently:

- nothing downstream can re-analyse, compare, or stream;
- the boundary where an adapter could plug in does not exist;
- `brief` mixes *facts* (`venue`) and *judgements* (`balance_proxy`, `confidence`) in one dict, so you
  cannot recompute one without the other.

### L2 — Missing channels are fatal, not explicit (contradicts §3 of the roadmap)

`data_quality()` (`coach.py:68-87`) reports `missing_required_channels`, and `build_brief` immediately
returns an error dict (`coach.py:119-123`). A file with 32 of 33 channels produces **no analysis at
all**, even though the 32 present channels support most conclusions. The roadmap requires *"missing measurements
must be explicitly represented rather than incorrectly interpreted as zero"* — today they are
represented as "no result". Target semantics in §6.4.

### L3 — No unit handling, and the file's own labels cannot be trusted

`ldChan` parses a `unit` string (`ldparser.py:319`) and `channel_inventory` records only
`freq`/`samples` (`coach.py:60-64`); every unit in the brief is hard-coded. In *this* ACC export the
hard-coding happens to be right (`SPEED` m/s, pressure psi, temperature °C), but:

- it is right by luck — nothing checks it, so a different exporter (iRacing logs speed in km/h) or a
  different logger silently produces numbers 3.6× or 14.5× wrong;
- the file's own labels are not reliable either: `G_LAT`/`G_LON` are labelled `m/s2` but the values are
  in **g** (peak 3.84; as m/s² that is 0.39 g, impossible for a GT3), while `TYRE_PRESS_*` is labelled
  `..` and is really psi.

So the correct rule is **three-layer**: take the unit from the adapter's declared map for the known
exporter, cross-check it against `ldChan.unit` when that string is meaningful, and *validate the result
numerically* against physical plausibility. A unit is trustworthy only when all three agree.

### L4 — No lap/sector model

See §2.4. There is no notion of a lap anywhere in the schema, the brief, or the UI.

### L5 — Schema v1 has no migration path, and no dedupe key

- `SCHEMA_VERSION = 1` and a mismatch **raises** (`storage.py:114-117`). The moment you add a column for
  auto-import, every existing user's database fails to open — with the message
  `"Unsupported database schema 1; expected 2."` This is a hard prerequisite for Stage 1, not a detail.
- `sessions` has no unique constraint on `telemetry_path` and no file identity columns
  (`size`, `mtime`, `hash`), so `create_session` (`storage.py:175`) will happily insert the same file
  twice — and `_analyze` does exactly that on a second click (`qt_app.py:718`).
- No `sim`, `car`, `track` on `sessions` (only `projects`), so a project holding two cars cannot record
  which one a session belongs to. Auto-association needs it.
- Single connection, no WAL (`storage.py:51-53`); fine today, marginal once a watcher thread writes
  concurrently.

### L6 — One-shot threads, no queue, no cancellation

`TaskThread` (`qt_app.py:111-125`) is created per action and guarded by
`if self.worker and self.worker.isRunning()` (`qt_app.py:735`). There is no work queue, no priority, no
cancellation, and no way to run more than one analysis. A watcher that fires three files at once has
nowhere to go. `closeEvent` also refuses to close while a model request is in flight
(`qt_app.py:254-263`).

### L7 — Parser is memory- and IO-heavy

`ldChan.data` reads a channel with `np.fromfile` and keeps the array forever; `load()` materialises every
channel of every file (`coach.py:99-101`). Each channel is opened twice — once for metadata, once for
data (`ldparser.py:345`, `393`). A 300 MB iRacing `.ld` with 60 channels means hundreds of megabytes of
numpy arrays and 120 file opens per analysis, on the UI's worker thread, re-done on every analyse click.
Also `read_ldfile` hands `open(f_,'rb')` straight to `fromfile` (`ldparser.py:449`) and relies on
refcount collection; harmless in CPython, fragile elsewhere.

### L8 — Chat is forced through the setup-change schema

`services.chat()` passes `{"project_chat": True, "project": project}` as if it were a telemetry brief and
then flattens the structured response back to `session_summary` (`services.py:74-83`). Every question
asked in the chat panel is therefore answered in the shape of "2–4 conservative setup changes". It works
by luck; it will not survive a live-coaching prompt, which needs a different output contract.

### L9 — Error taxonomy is lossy

`analyze_session` catches **everything** and records `status="ai_failed"` (`services.py:54-56`) — a parse
error, a missing file and an HTTP 429 are indistinguishable in the database and in the UI.

### L10 — Silent data fabrication at channel edges

`resample` uses `np.interp(..., left=d[0], right=d[-1])` (`coach.py:113`), so any channel shorter than the
speed window is padded with a constant invented value. Combined with `robust()` this quietly biases
averages. It should be an explicit coverage gap, not a clamp.

### L11 — Zero test coverage of the parts that matter

`tests/test_race_engineer.py` covers `Repository`, `build_project_context`, and provider defaults, all
with `FakeCoach`. There is **no test of `ldparser`, none of `build_brief`, none of the Qt window**, and no
CI. Every recommendation below is a refactor of untested numerical code — that is the real risk in this
project, not the architecture.

### L12 — Packaging will silently drop new adapter modules

`pyproject.toml:21-24` includes `i_mechanic*` and `ldparser*`, so new subpackages are packaged in a
source install. But the PyInstaller spec lists explicit `hiddenimports` (`i-mechanic.spec:30-35`). A
registry that imports adapters dynamically will be **absent from the frozen build** and fail only in the
installer, not in dev. Either import adapters explicitly or extend `hiddenimports`.

### L13 — The time base is per-channel and not verifiable

`time_axis()` (`coach.py:104`) returns `arange(n) / freq` for one channel. Nothing checks that different
channels agree on the session duration, and in the reference file they do not: 1020.9 s vs 1202.4 s
(+17.8 %). Today this is harmless because only `SPEED` is used as a clock and the other channels are
interpolated onto its grid. It becomes a correctness bug the moment laps are implemented, because lap
boundaries come from `TIME` (the 50 Hz group) and must be applied to 60/200 Hz channels.

The fix is not "trust `TIME` instead" — it is: derive a single session timeline once, validate each
channel's implied duration against it, and record any channel whose implied duration deviates beyond a
tolerance as `partial` with a warning. Never silently stretch.

### L14 — "Present" is not the same as "usable"

`LAP_BEACON` exists at 100 Hz with 102 086 samples and is identically zero. `data_quality` reports it as
present, and any lap implementation keyed on channel *existence* would appear to work and produce
nothing. Coverage must distinguish `missing` / `present` / `present-but-degenerate` (constant, all-NaN,
or outside plausible range), and the brief must surface the last case loudly.

---

## 5. Target architecture

### 5.1 Layout

```
i_mechanic/
  telemetry/
    model.py          # TelemetrySession, Channel, ChannelRef, Lap, SessionMeta, Coverage
    units.py          # unit parsing ("km/h", "m/s", "psi", "°C") + conversion + plausibility
    canonical.py      # the canonical channel vocabulary (one place, no sim names)
    adapters/
      base.py         # SimAdapter protocol: probe(path) -> Confidence, load(path) -> TelemetrySession
      decorators.py   # helpers: rename map, scale map, required/optional declaration
      acc.py          # ACC MoTeC .ld  (reference implementation)
      iracing_ld.py   # iRacing MoTeC .ld (Stage 3; same reader, different map)
      # lmu.py, rf2.py, ams2.py, ac.py later
    registry.py       # ordered adapter list + probe resolution
    ingest.py         # watched-folder pipeline: stability → dedupe → import → analyse
  analysis/
    brief.py          # build_brief(session) -> dict     (sim-agnostic, replaces coach.build_brief)
    laps.py           # lap/sector segmentation + lap summaries
    metrics.py        # robust stats, slip, balance proxies, event detection primitives
  ai/
    providers.py      # PROVIDERS + list_models + HTTP  (moved verbatim from coach.py)
    schemas.py        # per-task JSON schemas (setup / chat / live)
    prompts.py        # per-task instructions, sim-aware, coverage-aware
    engineer.py       # run_engineer, run_chat, run_live_summary
  live/
    source.py         # LiveSource protocol, ring buffer
    sources/
      acc_sharedmemory.py     # Stage 4
      irsdk.py                # Stage 4/5
    events.py         # event detector + gate
    recorder.py       # live window → on-disk session
  services.py         # orchestration (import, analyse, chat) — unchanged in spirit
  storage.py          # repository + migrations (v2)
  desktop/qt_app.py   # UI; consumes services
  coach.py            # thin compatibility shim (re-exports) so nothing breaks mid-refactor
```

The one rule that makes this work: **`analysis` never opens a file and never knows a sim name;
`telemetry.adapters` never computes statistics.** Everything crosses the boundary as a
`TelemetrySession`.

### 5.2 The core object

```python
# telemetry/model.py  (illustrative, ~120 lines)
@dataclass(frozen=True)
class Channel:
    data: np.ndarray          # 1-D, float64, canonical units, time-ordered
    freq: float               # Hz, as recorded
    unit: str                 # canonical SI-ish unit name ("m/s", "degC", "Pa", "rad")
    source_name: str          # the name in the file, kept for provenance/debug
    quality: str = "ok"       # "ok" | "resampled" | "interpolated" | "suspect"

@dataclass
class Coverage:
    present: dict[str, str]        # canonical -> source channel name
    missing: dict[str, str]        # canonical -> machine-readable reason
    partial: dict[str, str]        # canonical -> why it is degraded
    def has(self, name) -> bool
    def require(self, *names) -> list[str]   # returns names that are absent
    def score(self) -> float                 # 0..1, for the brief's confidence

@dataclass
class Lap:
    number: int
    t_start: float            # s, session time
    t_end: float
    duration: float | None    # None when the boundary is inferred, not recorded
    sectors: list[float] | None
    complete: bool

@dataclass
class TelemetrySession:
    sim: str                  # "acc" | "iracing" | ...
    source: str               # absolute path or "live:acc"
    meta: SessionMeta         # track, car, driver, started_at, duration_s, sample rates
    channels: dict[str, Channel]
    coverage: Coverage
    laps: list[Lap]
    warnings: list[str]
```

Properties worth insisting on:

- **Nothing is ever zero-filled.** `sessions.channels.get("tyre_pressure.FL")` is `None` when absent, and
  `coverage.missing[...]` says why. Statistics functions take `Channel` or `None` and skip.
- **`unit` is carried and normalised once, at the adapter boundary.** The brief formats for display;
  it never multiplies by 3.6 on faith.
- **Provenance is kept** (`source_name`) — you will need it every time a sim update renames a channel.
- **`laps` exists even if empty**, so `analysis.laps` can degrade instead of the caller branching on sim.

### 5.3 Adapter protocol

```python
# telemetry/adapters/base.py
class SimAdapter(Protocol):
    sim: str
    formats: tuple[str, ...]                      # (".ld",)

    def probe(self, path: Path) -> float: ...
    #    0.0 = definitely not mine; 1.0 = certainly mine.
    #    ACC raises its hand for "ACC_" prefixed .ld headers; iRacing for its channel set.
    def load(self, path: Path) -> TelemetrySession: ...
```

`registry.resolve(path)` probes in order and takes the first score above a threshold; a tie or a low
score produces an actionable error rather than a wrong parse. ACC keeps score 1.0 on its own files, so
behaviour for existing users is unchanged.

### 5.4 Coverage semantics (replaces the hard gate)

`data_quality()` becomes `Coverage`, and `requirements` become a *declaration*, not a veto:

| Brief field | Requires (canonical) | If absent |
| --- | --- | --- |
| `tyres` | `tyre_temp.*`, `tyre_pressure.*` | field is `null`, listed in `data_quality.missing` |
| `brake_temps_c` | `brake_temp.*` | `null` |
| `inputs` | `throttle`, `brake`, `steer_angle`, `rpm` | subset computed; keys absent |
| `electronics` | `tc_active` / `abs_active` (or derivable) | `null` + note "sim does not expose intervention state" |
| `wheel_slip` | `wheel_speed.*` or `wheel_slip.*` | `null` |
| `balance_proxy` | `steer_angle`, `yaw_rate`, `accel_lat` | `null` |
| `laps` | `lap_clock` or `lap_number` or `track_position` or GPS | empty list, `warnings: ["laps unavailable"]` |

The AI prompt receives the coverage map explicitly, so it can hedge rather than hallucinate. This is
also what makes a partial iRacing export genuinely useful on day one.

### 5.5 Canonical vocabulary (initial)

```
speed                  throttle  brake  clutch  steer_angle  gear  rpm
tyre_temp.{FL,FR,RL,RR}      tyre_pressure.{FL,FR,RL,RR}   tyre_wear.*
brake_temp.*                 brake_bias
susp_travel.*                ride_height.{front,rear}
wheel_speed.*                wheel_slip.*
accel.{lat,long,vert}        yaw_rate  velocity.*
tc_active  abs_active  engine_map
lap_number  lap_time  lap_clock  sector_time  track_position  distance  gps.{lat,long}
fuel  fuel_use
```

Keep this list in `canonical.py` with a docstring per channel naming the unit and the sign convention.
Every derived metric documents which canonical channels it needs. This file becomes the contract that
lets a new sim be added without touching analysis.

### 5.6 Laps

`analysis/laps.py` with a four-tier strategy, best available first:

1. **Recorded lap times** — a lap-number or lap-time channel exists → trust it, `duration` exact.
2. **Lap clock** — a per-lap clock that resets at the line (ACC's `TIME`). The value immediately before
   each reset *is* the lap time, so this is exact for `duration` and needs no distance estimation. This is
   what the reference file offers, and it is why laps can ship before any GPS work.
3. **Track position** — `track_position` wraps through 1→0 → boundaries exact, `duration` exact.
4. **Inferred** — GPS distance resets, or (last resort) minima of smoothed speed with hysteresis; mark
   `complete=False` and `duration=None` when the boundary is a guess. Never present an inferred lap time
   as if it were recorded.

A lap clock is *not* a timestamp channel: `TIME` is 17.8 % longer than the rest of the file (§3.3), so the
lap clock supplies **durations and a per-lap ordering**, and the mapping to other channels' sample indices
must go through the validated session timeline (L13). Do not index into `SPEED` with `TIME`-derived
positions.

Each lap then gets the same aggregate set as the session, so the brief can say "lap 5 vs your best lap"
and the live engine can compare against the last three laps. This is the piece the roadmap needs and
currently lacks.

### 5.7 Prompts become sim- and coverage-aware

`INSTRUCTION` gains two interpolated blocks: a sim descriptor (`acc`: GT3 vocabulary — bumpstop range,
wheel rate, ARB, preload, TC/ABS steps; `iracing`: spring perch offset, bump/rebound, cross weight…) and
the coverage map. Keep the output schema unchanged for setup analysis; add separate schemas for chat
(free-form + optional structured hints) and for live events (§7.3).

---

## 6. Dependency map

`●` = substantial change, `○` = small change, `–` = none.

| Component | Stage 1 auto-import | Stage 2 universal model | Stage 3 multi-sim | Stage 4 live acquisition | Stage 5 live coach |
| --- | --- | --- | --- | --- | --- |
| `ldparser/` (vendored) | – | ○ add `read_headers_only`, mmap-friendly access, `scale==0` guard | ○ verify iRacing `.ld` parses (40-byte channel tail, `ldparser.py:321`) | – | – |
| `telemetry/model.py` | ○ `TelemetrySession` created by the importer | ● **created** | ○ new fields (`sim`) | ● reused as the ring-buffer window type | ● |
| `telemetry/adapters/base.py`, `registry.py` | ○ importer calls `resolve()` | ● **created** | ● new adapters | – | – |
| `telemetry/adapters/acc.py` | ○ wraps current logic | ● **created** (channel map + units extracted from `coach.py`) | ○ becomes reference | – | – |
| `analysis/brief.py` | ○ called with a session instead of a path | ● **created** from `coach.build_brief` | ○ coverage-aware branches | – | ○ reused on windows |
| `analysis/laps.py` | – | ● **created** | ○ per-sim lap sources | ● reused for live lap timing | ● |
| `analysis/metrics.py` | – | ● **created** (statistics out of `coach.py`) | – | ● **event primitives** | ● |
| `ai/providers.py`, `schemas.py`, `prompts.py`, `engineer.py` | – | ○ split from `coach.py` | ● sim-aware prompt + vocab | – | ● new schemas + throttling |
| `telemetry/ingest.py` | ● **created** (watcher, stability, dedupe, queue) | ○ emits sessions | ○ per-format filters | – | – |
| `live/source.py`, `events.py`, `recorder.py` | – | – | – | ● **created** | ● |
| `services.py` | ● `import_path()`, `enqueue()`, richer statuses | ○ use sessions | ○ sim pass-through | ● live lifecycle | ● |
| `storage.py` | ● **schema v2**: migrations, `sessions.sim/car/track`, file identity, unique index, WAL | ○ coverage JSON | ○ per-adapter fields | ● recording path + live rows | ● |
| `desktop/qt_app.py` | ● watch settings, import queue panel, notifications, status enum | ○ show coverage/missing | ● sim selector in project dialog | ● live tab | ● coach panel |
| `tests/` | ● watcher/dedupe/stability | ● **adapter fixtures + golden briefs** | ● per-sim fixtures | ● event detector fixtures | ● |
| `i-mechanic.spec` | – | ○ `hiddenimports` for adapter modules | ○ | ○ | ○ |

---

## 7. Stage 1 detail: automatic telemetry detection

### 7.1 Where the files actually appear

| Sim | Directory | Format |
| --- | --- | --- |
| ACC | `Documents\Assetto Corsa Competizione\MoTeC\*.ld` | MoTeC `.ld` |
| iRacing | `Documents\iRacing\telemetry\*.ld` | MoTeC `.ld` (native export) |
| AC | requires a third-party MoTeC plugin | `.ld` |

([Brake Point format guide](https://www.brakepoint.io/en/guides/motec-ld/)) — so Stage 1's default
configuration can pre-fill the ACC path and Stage 3 largely inherits it.

### 7.2 Pipeline

```
QFileSystemWatcher(directory)
   └─ directoryChanged → debounce QTimer (default 2 s)
        └─ list *.ld; for each unknown file: schedule stability check
             └─ stability: (size, mtime) unchanged between two samples ≥ threshold (default 3 s)
                  ├─ size == 0                       → ignore, retry once
                  ├─ not a probe match              → ignore silently
                  ├─ identity already in DB         → mark seen, skip (dupe)
                  └─ probe → adapter.load → import queue
                       └─ persistent worker thread
                            ├─ create/update session  [status: imported]
                            ├─ analysis.brief          [status: analyzed]
                            ├─ optional AI             [status: complete]
                            └─ notify (status bar + tray balloon)
```

**Dedupe identity** — three levels, cheapest first:

1. `(absolute_path, size, last_write_time_ns)` — catches the common case and survives restarts via a
   unique index on the tuple's hash.
2. Content fingerprint — sha256 of first and last 64 KiB, for files that get re-exported under a new
   name.
3. Explicit user "import again" action always bypasses dedupe (manual import must stay authoritative).

Never delete, move or rename the source file. If the file is gone at re-analysis time, set a dedicated
`missing_file` status instead of failing inside the parser (`services.py:31` currently trusts the stored
path blindly).

**Incomplete-file policy** — parse failure on a file whose size changed within the last N seconds is
treated as "probably still being written": retry with backoff (2 s, 4 s, 8 s, 16 s, cap 60 s, max 5
attempts), then park it in a `failed` list surfaced in the UI with a manual retry button. Never lose a
session silently.

### 7.3 Configuration (QSettings, new `ingest/*` keys)

| Key | Default | Meaning |
| --- | --- | --- |
| `ingest/enabled` | `false` | master switch (privacy: off until the user opts in) |
| `ingest/directories` | `[]` | list of watched folders; UI pre-fills the ACC path when it exists |
| `ingest/auto_analyze` | `true` | parse + brief without asking |
| `ingest/auto_ai` | `false` | also run the LLM automatically |
| `ingest/stability_seconds` | `3` | size/mtime quiet period |
| `ingest/debounce_seconds` | `2` | watcher coalescing window |
| `ingest/project_id` | `null` | target project; `null` = infer from header, else "Inbox" |
| `ingest/notify` | `true` | tray notification on completion |

**Project association** — in order: (1) explicit `ingest/project_id`; (2) match `head.venue` against
existing project tracks (normalized: case, punctuation, accents); (3) match car; (4) fall back to a
dedicated `Inbox` project. Never auto-create projects on a guess — creating one silently is the kind of
surprise that makes users distrust "automatic".

`QFileSystemWatcher` is used rather than `watchdog`: no new dependency, event-loop native, and it works
in the frozen bundle. Caveat: it reports *directory* changes without naming the file, so the handler must
list the directory (cheap), and on Windows a watch silently stops if the directory is renamed/deleted —
re-establish watches on change and expose the watch state in the UI.

### 7.4 Notification

`QSystemTrayIcon.showMessage(...)` (already in PySide6) plus the existing status bar. The window already
gates on a busy worker (`qt_app.py:735`); the import queue must be independent of it so that a chat
request in flight does not block an import, and vice versa.

---

## 8. Stage 4/5 detail: the decisions to make now

### 8.1 Live sources are a different protocol

| Sim | Mechanism |
| --- | --- |
| ACC | shared memory pages (`acpmf_physics` / `graphics` / `static`) via `mmap` + `struct` |
| iRacing | IRSDK: memory-mapped telemetry + broadcast API for pit commands |
| LMU / rF2 | shared-memory plugin (`rF2SharedMemoryMapPlugin`) — a third-party DLL the user installs |

So: file adapters and live sources share the *model*, not the mechanism.

```python
class LiveSource(Protocol):
    sim: str
    sample_hz: float
    def available(self) -> bool: ...
    def start(self) -> None: ...
    def read(self) -> Sample | None: ...   # non-blocking, latest state
    def stop(self) -> None: ...
```

The acquisition loop writes into a **ring buffer** (e.g. 60 s at 50 Hz ≈ 3 000 samples × ~30 channels ≈
under 1 MB) that is viewable as a `TelemetrySession` window — which is exactly why §5.2 made the session
object independent of files.

### 8.2 Process isolation (recommended now)

The live collector must keep sampling while the UI is minimised, and must not die with it. Two options:

- **A. Same process, dedicated thread, GIL-bound.** Simplest; Python at 100 Hz × 30 channels is fine
  (< 1 ms per tick). But a Qt hang or a model call stalls sampling.
- **B. Separate collector process + local socket/pipe.** Sampling is immune to UI stalls; the UI becomes
  a client; recording continues with the window closed; a future overlay can subscribe too.

Recommendation: **design for B, ship A.** Define the collector behind the `LiveSource` interface and a
thin in-process transport, so splitting it later is a transport change, not a rewrite. The on-disk
recording format must be decided either way — see 8.4.

### 8.3 Event detection → AI gate

```
tick (50 Hz) ─► window features ─► detectors ─► Event(kind, t, severity, evidence)
                                     │
                                     └─► gate: dedupe by signature, min interval, severity floor,
                                               token budget ─► summariser ─► LLM ─► coach channel
```

Detectors worth having first (all cheap, all local): brake-lock onset, rear-slip onset under throttle,
bumpstop hit, TC intervention burst, understeer onset at turn-in, bottoming, big steering correction
post-apex, off-track, spin. Each returns evidence as *numbers over a window*, which is what the model
needs — never raw samples. This is exactly the "intermediate analytical layer" the roadmap asks for, and
it is the same `analysis/metrics.py` code used by the post-session brief.

Hard rules: AI calls never happen on the sampling thread; the gate must be able to drop messages when
budget is exhausted; the driver must never be told something the numbers do not support.

### 8.4 Recording

Record live windows to disk as `npz`/`parquet` per session under `%LOCALAPPDATA%\I Mechanic\sessions\`,
with the DB row holding the path. Live sessions then become analysable post-session by the *same* code
path as imported files, for free, and the SQLite file stays small. Do not put sample arrays in SQLite.

### 8.5 Voice — last, and behind an interface

`CoachChannel.send(text, urgency)` with a text implementation now and a TTS implementation later. Nothing
else in the system should know how the driver hears it.

---

## 9. Staged implementation plan

> **Superseded.** The proposed sequencing lives in [`development-plan.md`](development-plan.md), which
> moves laps ahead of auto-import and adds a behaviour-neutral Phase 0. This section is kept as the
> first-pass sketch that led there.

Each stage is independently shippable and testable. Sizes assume one developer plus an agent.

### Stage 0 — Behaviour-neutral extraction (3–5 days) ← *new, recommended*

- Move the provider/HTTP/schema code from `coach.py` into `ai/` (verbatim move; no logic change).
- Introduce `telemetry/model.py`, `units.py`, `canonical.py`.
- Write `adapters/acc.py` that reproduces today's mapping, and `analysis/brief.py` that reproduces
  today's maths **exactly**, reading units properly but converting to the units the old code assumed.
- Keep `coach.build_brief(path)` as a shim: `adapters.acc.load(path)` → `analysis.brief.build(session)`.
- **Golden-file test**: for the reference Spa/Mustang export (§3.3), assert the new brief equals the old
  brief field by field. This is the safety net for everything that follows.
- Add CI (GitHub Actions, `windows-latest`, Python 3.13): `unittest` + `ruff`.

*Exit criteria:* identical output on the golden file; 8 existing tests plus new parity tests green; CI
green; no user-visible change.

*Alternative:* skip Stage 0 and build Stage 1 on `build_brief(path)` directly (2–3 days sooner to a
demo), accepting ~3–5 days of rework in Stage 2. I recommend Stage 0.

### Stage 1 — Automatic import (1–1.5 weeks)

- Storage v2: migration framework, `sessions.sim/car/track`, file identity columns, unique index,
  `PRAGMA journal_mode=WAL`. **Migration, not the raising check** at `storage.py:114-117`.
- `telemetry/ingest.py`: watcher, debounce, stability, dedupe, retry/backoff, persistent worker queue.
- `services.import_path()` used by both the watcher and the manual button.
- Settings tab: enable, directories (add/remove/browse), auto-analyse, auto-AI, project routing,
  notifications; plus a "Watched folders / Recent imports / Failed" panel with per-item status.
- Status enum + richer error taxonomy (§L9): `imported, parsing, parsed, analyzing, complete, incomplete,
  parse_failed, ai_failed, missing_file, duplicate`.

*Exit criteria:* drop a file in the folder → session appears, parses, brief lands, notification fires;
restarting the app does not re-import it; a truncated file is retried and then parked with a retry
button; manual import unchanged.

### Stage 2 — Universal model + laps (1.5–2 weeks)

- Finish `analysis/brief.py` as coverage-driven (no hard gate), `analysis/laps.py`, `analysis/metrics.py`.
- `coverage` in the brief + in the prompt; `data_quality` keeps its existing keys for UI compatibility.
- Adapter self-description: `available_channels()`, so the UI can show "this export lacks brake temps".
- Unit-expectation checks: reject implausible values (`speed > 400 km/h`, `pressure ∉ 15…40 psi`,
  `tyre temp ∉ -10…150 °C`) as `suspect` rather than reporting nonsense.
- Fixtures: synthetic `.ld` generators per scenario (complete, missing brake temps, missing gear, 1-lap,
  standing start, truncated) — `ldData.frompd(...).write(...)` makes this trivial, verified.

*Exit criteria:* a 30-of-33-channel file analyses successfully with explicit gaps; the seven Spa laps
appear with the exact times recovered from `TIME` and are labelled `recorded`; suspension extremes are
computed at native rate; ACC output for the reference file is identical to Stage 0 except where a fix is
deliberate (bumpstop, units, suspension extremes).

### Stage 3 — Second and third simulator (1–2 weeks each)

- `iracing_ld.py` first — same reader, channel map only. Expect parser work: bigger files (see L7) and a
  channel-name convention to map. If `ldparser`'s fixed 40-byte channel tail (`ldparser.py:321`) trips on
  iRacing's output, that is a contained fix in the adapter layer, not a fork of the parser.
- LMU second: requires the rF2 shared-memory plugin and is more exposed to game updates. Also needs a
  decision on distributing/requiring a third-party DLL (see risks).
- Per-sim setup vocabulary in the prompt (§5.7).

*Exit criteria:* the same brief schema, the same UI, two sims; a session row records which sim produced it;
analysis code untouched by the new adapters.

### Stage 4 — Live acquisition (2–3 weeks)

- `live/source.py` + ACC shared-memory source; ring buffer; `recorder.py`; UI "Live" tab (CPU-light:
  draw at 10 Hz, not at sample rate).
- Reuse `analysis.laps` for live lap timing.

*Exit criteria:* 20-minute session recorded without dropped samples or memory growth; recorded session
re-analysable through the file path.

### Stage 5 — Live coach (3–4 weeks)

- `analysis/metrics.py` detectors, event gate, per-event summariser, throttled LLM, coach channel (text).
- Postpone voice until the text coach is trusted.

*Exit criteria:* a 20-minute run produces ≤ N messages, each traceable to numbers; zero messages when
nothing happens; no sampling stalls during model calls.

---

## 10. Risks and mitigations

| # | Risk | Impact | Mitigation |
| --- | --- | --- | --- |
| R1 | **Unit assumptions** — verified correct for this ACC export (`m/s`, psi, °C), but nothing enforces it and the file's own labels are wrong (`G_LAT` says `m/s2`, values are g) | Medium | Per-adapter declared unit map + `ldChan.unit` cross-check + numerical plausibility validation (§L3) |
| R2 | **Licensing**: `ldparser` is GPL-3.0, so the combined work must stay GPL-compatible. Adding iRacing/LMU SDK code with incompatible terms would contaminate distribution | High (legal) | Keep vendored parser isolated behind the adapter boundary; check each new SDK's licence before bundling; keep third-party notices current. Not legal advice — confirm before shipping. |
| R3 | **Schema change bricks existing databases** (`storage.py:114-117` raises) | High | Migration framework in the same commit as any schema change; test an upgrade from a v1 file |
| R4 | **Untested numerical core** — refactoring `build_brief` silently changes output | High | Golden-file parity test first (Stage 0); fixtures for degenerate cases |
| R5 | **Partial/duplicate/overlapping imports.** An ACC export is a *lap-count-limited window*, not a whole session: two saves of the same seven laps produced byte-identical `SPEED` arrays with different size, timestamp and mtime. Re-exporting with a different lap count yields partially overlapping files. File-level dedupe cannot handle either case | Medium | Stability window + **content signature** (venue, car, `SPEED` length + strided hash, lap-time tuple) + backoff + `failed` list with manual retry |
| R6 | **iRacing `.ld` scale** — 100 MB+ files, hundreds of channels, whole-file materialisation (L7) | Medium | Header-only read, mmap, selective channel loading, downsample on read |
| R7 | **Sim update renames channels** (ACC patches, LMU build churn) | Medium | Channel maps in one declarative module per adapter; `missing` names in `warnings` so a breakage is visible, not silent |
| R8 | **LMU/rF2 plugin dependency** — third-party DLL, unofficial, breaks on game updates | Medium | Ship LMU as optional; detect absence and say exactly what to install; never hard-depend |
| R9 | **Frozen build drops new modules** (`hiddenimports`) | Medium | Explicit imports or spec update; add a smoke test that runs the frozen exe in CI |
| R10 | **Qt threading bugs** as imports become concurrent | Medium | One persistent worker + signal marshalling; never touch widgets off the UI thread; the existing `Signal` pattern is already right |
| R11 | **Token cost / latency** when context grows with laps and coverage | Medium | Bounded context (already exists, `services.py:87-122`); send windows and summaries, never samples |
| R12 | **Scope creep** — live coaching is a different product | High (schedule) | Treat Stage 5 as a separate release with its own acceptance criteria |
| R13 | **Stale environments** (`.venv` on 3.8, old `dist/`) mislead contributors | Low | Delete `.venv`, rebuild `dist/`, document `python -m venv .venv313` |
| R14 | **Misaligning lap boundaries across channels** — the 17.8 % time-base spread (L13) would put every lap in the wrong place, silently | **High** | Single validated session timeline; assert each channel's implied duration within tolerance; unit-test the mapping on the reference file |
| R15 | **Trusting a channel because it exists** — `LAP_BEACON` is all zeros (L14) | Medium | `present-but-degenerate` coverage state; assert variance/range when a channel is first used |

---

## 11. What I need from you before implementation

The reference file (§3.3) answered the questions that were blocking Stage 0: units are as the code
assumes, all 33 required channels are present, and lap times are recoverable. What remains is decision,
not data.

1. **Can I keep the Spa/Mustang file as the permanent golden fixture?** It would live in
   `tests/fixtures/` and be committed so CI can run the parity test. It contains `datetime` in the
   filename and a `Mustang GT3` vehicle id; driver and comments are empty, so it is already close to
   anonymous. Say the word and I will add it (or a `.gitignore` rule if you would rather keep it local).
2. **Confirm the roadmap ordering** — Stage 0 first (my recommendation), or straight to Stage 1.
3. **Live telemetry: same process or separate collector?** My recommendation is "design for separate,
   ship in-process", but it is your call because it shapes Stage 4.
4. **iRacing before LMU?** iRacing has an official SDK and native `.ld`; LMU needs an unofficial
   shared-memory plugin. iRacing first lowers risk and delivers a second sim much sooner.
5. **How much do you want the bumpstop/suspension corrections to change existing behaviour?** Fixing
   them (L3, §3.3) means the same file yields different `bumpstop_hits_pct` and `travel_*_mm` than it
   does today. That is a *deliberate* change to the numbers, so it needs your sign-off rather than
   hiding inside a refactor.

---

## 12. Closing assessment of the roadmap

The roadmap is unusually disciplined for a hobby project: it says "improve, don't rewrite", it names the
reference implementation, it separates acquisition from interpretation, and it explicitly refuses to
send raw samples to a language model. Those are the four decisions that most often go wrong in this kind
of project, and you got all four right.

The gaps are not in the principles but in three concrete places:

1. **The invisible seam.** The document assumes an adapter boundary can be added around the existing
   analysis. In reality the existing "analysis" *is* the boundary — a path in, a dict of scalars out — so
   the boundary must be created before it can host adapters. That is Stage 0, and it is the cheapest
   thing on this list.
2. **Laps are missing.** Everything a race engineer says is comparative, and comparison needs laps.
   Adding them early also gives the live coach its reference data for free.
3. **Correctness before capability.** The unit question resolved in your favour, but the reference file
   replaced it with a sharper one: the file's channels do not agree on how long the session ran, and
   `LAP_BEACON` is a channel that exists and does nothing. Building auto-import, a universal model and
   two more sims on top of an 18 % time-base error would multiply the cost of finding out later.

Get those three right and the rest of the roadmap can proceed as written.
