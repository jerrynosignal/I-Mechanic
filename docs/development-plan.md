# I, Mechanic —Proposed Development Plan

**Status:** APPROVED by Jerry on 2026-11-12. All decisions recorded in §0.1; implementation started with P0.
**Supersedes:** the staged plan in [`architecture-audit.md`](architecture-audit.md) §9, and the phase ordering
in the original roadmap.
**Basis:** audit of commit `3c76b1a` plus one verified ACC export (Spa / Ford Mustang GT3, 21 MB, 55 channels).

**Implementation checkpoint (2026-11-30):** The ACC adapter, canonical-unit model, timeline/coverage warnings, simulation-independent brief, AI module extraction, coach compatibility CLI, synthetic and real-log telemetry tests, Windows CI workflow, changelog, and PyInstaller module declarations are implemented. Local validation: 20 tests pass with the three real Mustang/McLaren/Porsche logs enabled, scoped Ruff passes, the synthetic parser no longer emits the file-handle ResourceWarning, and the frozen app remains open during a 12-second startup smoke. P0 is **nearly closed**: manual `.ld` analysis in the frozen app and a GitHub Actions run remain to verify; the real-log parity test is opt-in and raw logs remain local.

---

## 0. The plan in one table

| Phase | Delivers | User-visible? | Effort | Risk | Unblocks |
| --- | --- | --- | --- | --- | --- |
| **P0 — Seam & Truth** | Adapter boundary, validated timeline, golden parity test, CI | No (except 3 documented fixes) | 4–6 d | Low | Everything |
| **P1 — Laps** | Lap times, per-lap aggregates, lap comparison in the brief and the advice | **Yes** | 3–5 d | Low–med | Live coaching's reference data |
| **P2 — Auto-import** | Watched folders, dedupe, notifications, schema v2 | **Yes** | 6–9 d | Medium | Recording pipeline for P4 |
| **P4 — Live acquisition** | Shared-memory sampler, ring buffer, recording | **Yes** | 8–12 d | Medium | P5 |
| **P5 — Live coach** | Event detection + throttled AI + text coaching | **Yes** | 12–18 d | High | The product vision |
| **P3 — Multi-sim** | iRacing, then LMU, via adapters | **Yes** | 5–9 d per sim | Medium–high | Reach |

Three changes against your roadmap:

1. **P0 exists at all.** Nothing ships, but the boundary that P1–P5 all depend on gets created while the
   code is still small enough to prove equivalent.
2. **Laps move up, ahead of auto-import.** They are already in the file, they are 3–5 days of work, and
   they improve the quality of the advice far more than a watched folder does.
3. **Live moves ahead of multi-sim.** Live acquisition (P4) and the live coach (P5) now ship before
   multi-sim (P3): the product vision lands ~4 weeks sooner, and a second sim is deferred until the live
   loop works.

Everything else —adapter architecture, ACC as reference —stays as you and Lexa designed it.

---

## 0.1 Decisions —recorded 2026-11-12

| Decision | Jerry's answer |
| --- | --- |
| D1 —laps before auto-import | **Yes** |
| D2 —P0 before features | **Yes** |
| D3 —fix the three defects in P0 | **Yes**, with a changelog entry |
| D4 —live collector | **Design for separate, ship in-process** |
| D4b —phase order | **Live acquisition (P4) before multi-sim (P3)** |
| D5 —iRacing before LMU | **Deferred** (revisit after P2) |
| Charts | **Deferred** to after P2 |
| Fixture (commit Spa `.ld`) | **No** —real files stay local/git-ignored; commit synthetic golden fixtures for CI |
| D6 —more `.ld` exports | **Closed** —Porsche (Paul Ricard race with pit stop) and McLaren (Nürburgring) provided |

**D6 findings** (verified 2026-11-12 against the two new files):

- The channel set is stable across all three cars/tracks: **55 channels, identical names and
  frequencies**. Names/units are car-independent —the ACC channel map is not a Mustang accident.
- The Porsche race confirms that naive `TIME`-reset lap detection breaks around pit stops (four phantom
  short laps plus a 291.9 s opening lap and a 191.8 s closing lap). It is now the P1 acceptance fixture.
- The 50 Hz group (`TIME` + `EN_*`) spans a *different, longer* window than the 20/60/100/200 Hz groups:
  Mustang +18 %, McLaren +1.3 %, Porsche **2.1×**. The validated-timeline work (P0 item 6) is mandatory
  and now has a worst-case file to test against.
- `LAP_BEACON` is all-zeros in every file; `vehicleid` is empty in every header, so the car name must
  come from the filename. The Porsche `.ldx` sidecar carries four lap-beacon markers (a third lap signal).
- The additional Porsche Paul Ricard export is a 10-minute race preceded by 5-minute qualifying; it
   includes a mandatory pit stop and a late drive-through. Its 18:01 export contains the long 291.9 s
   and 191.8 s clock intervals and is the P1 pit/penalty acceptance case. The McLaren Nürburgring
   export is a 15-minute sprint race and provides a shorter-session contrast.
- Bumpstop direction is not a universal per-axle rule: in the Porsche export rear `UP_RIDE` is zero
   while rear `DN_RIDE` is 13–57 %. P0 records both signals and computes total contact as their union.

---

## 1. What I am explicitly *not* changing

So this is a plan, not a rewrite:

- The ACC manual workflow keeps working at every phase. No phase removes a capability.
- SQLite stays. No ORM, no Postgres, no server.
- The Qt app stays. No web UI, no Electron.
- The provider layer (LM Studio, Ollama, OpenAI, OpenRouter, Groq, Together) stays as is.
- The vendored `ldparser` stays vendored. It is GPL-3.0; the app is GPL-3.0-compatible; that holds.
- No new runtime dependency unless a phase cannot be done without one. Notably: `QFileSystemWatcher`
  instead of `watchdog`, `QSystemTrayIcon` instead of a notification library.

---

## 2. Decisions I need from you

Each with my recommendation, the reasoning, and what it costs to go the other way. This is the part I
want to argue about.

### D1 —Do laps come before auto-import?

**Recommend: yes.**

The reference file already contains seven lap times that the app ignores:

```
155.8 (out) · 147.09 · 149.14 · 142.47 · 141.75 · 143.02 · 141.52   →best 2:21.52
```

Laps change what the product *is*. Today the brief says "your average brake temperature over 17 minutes
was 415 °C". With laps it can say "your brake temps on the lap you lost 1.6 s were 30 °C higher at Turn
18". The first is a fact; the second is race engineering. It also gives the AI the comparison it needs to
stop hedging, and it is the data structure the live coach will reuse in P5.

Against that: auto-import removes a click. Genuinely nice —I want it —but it changes convenience, not
advice quality.

**Cost of the other order:** about one week of ordering, no rework, *provided P0 is done first*. If we
skip P0, laps and auto-import both get rewritten, so D2 matters more than D1.

### D2 —Does P0 happen before any feature work?

**Recommend: yes, and this is the one I feel strongest about.**

P1 and P2 both need the same seam: `adapter.load(path) →TelemetrySession` and
`analysis.build(session) →brief`. Today the only interface is `build_brief(path)` —a file path in, a
flat dict out. Whoever writes P1 first will invent the session object; if it is me writing laps, I will
invent it under time pressure and it will be shaped by laps. That is fine, but then P2 and P3 reshape it.
P0 costs 4–6 days and makes P1, P2 and P3 additive instead of iterative.

P0 is also the only phase with a *proof*: the golden-file test asserts the new pipeline produces the same
numbers as the old one. Without it, every later phase is "I think this is equivalent".

**Cost of the other order:** roughly 3–5 days saved now, 5–7 days spent later, plus a period where the
numeric core is untested and moving.

### D3 —Fix the three verified defects in P0, or log them and fix later?

**Recommend: fix in P0, as three separate commits with an explicit changelog.**

The three, from the audit §3.3:

| Defect | Today | Correct |
| --- | --- | --- |
| Rear bumpstop contact | LR 1.0 %, RR 4.1 % (`FORCE > 0.5`) | Report `UP_RIDE` and `DN_RIDE` separately plus their union; signal direction varies by corner/car |
| Units | hard-coded, right by luck | per-adapter declared map + cross-check + plausibility validation |
| Suspension extremes | computed on 20 Hz grid, up to 3.7 mm short | native 200 Hz |

My argument for now: **a wrong number is worse than a missing number.** The AI currently receives
"rear bumpstop hits: 1 %" and will confidently conclude the rear is nowhere near the stops. The Mustang
Spa export shows rear `UP_RIDE` contact at 18.5 % / 20.2 %, while the Porsche Paul Ricard race shows
rear `DN_RIDE` contact at 13.1 % / 17.4 % and `UP_RIDE` at 0 %. The implementation therefore reports
both directions and their union; it does not assume one direction is universal.

**Cost of the other order:** users comparing old and new reports see different numbers with no
explanation, and until the fix ships the AI is reasoning on bad data. Counter-argument I accept: changing
numbers users have screenshots of is disruptive, so it needs a visible changelog entry in the app.

### D4 —Live telemetry: separate collector process, or same process?

**Recommend: design for separate, ship in-process.**

Concretely: define `LiveSource` (which knows how to read a sim) and a `SessionRecorder` (which knows how
to write a `TelemetrySession` to disk), and make the UI consume both through signals. In P4 the collector
is a thread inside the app. If it later needs to survive the window closing, it becomes a child process
that speaks the same interface, and nothing above it changes.

Why decide now rather than later: because it determines the recording format. If the collector is
in-process and writes straight into SQLite, that decision is expensive to undo. If it writes an
`npz`/`parquet` window plus a DB row —the format that suits both worlds —it costs nothing either way.

**Cost of deciding "same process, don't think about it":** you save maybe two days in P4 and pay for them
in P5 if the coach needs to keep running while Jerry alt-tabs to look at a replay.

### D5 —iRacing before LMU?

**Recommend: yes.**

- iRacing has an official SDK, and it already writes MoTeC `.ld` to `Documents\iRacing\telemetry\`. That
  means the *same reader* handles it; P3 for iRacing is a channel map plus parser performance work, not a
  new ingestion backend.
- LMU/rF2 needs `rF2SharedMemoryMapPlugin`, a third-party DLL the user must install, and it breaks when
  the game updates. It is the higher-risk sim and the worse one to learn the adapter pattern on.

**Cost of the other order:** you learn the adapter pattern against the hardest target, and you need to
solve third-party plugin distribution before you have shipped a second sim.

### D6 —What was missing before I hard-code the ACC adapter —CLOSED (2026-11-12)

*Revised after inspecting `Documents\Assetto Corsa Competizione\MoTeC\`, which already holds three
exports.*

**Retraction:** I assumed the channel set varies with a user-selectable MoTeC workspace. The three
existing files say otherwise —all 55 channels, identical names, identical units, identical frequencies,
in every session. ACC's export evidently uses a fixed, game-supplied workspace. So "give me a different
workspace" was a bad ask, and I withdraw it.

Already covered by the files on disk:

| Question | Answer | Status |
| --- | --- | --- |
| Is the channel set stable across sessions? | 55 channels, byte-identical set, in all three | 鉁?covered |
| Does an aborted session break the pipeline? | 45 KB file, 45 of 55 channels empty, `build_brief` returns a clean `"No driving data"` error | 鉁?covered |
| How do truncated files behave? | I can synthesise truncation by cutting bytes | 鉁?no input needed |
| Is the lap clock repeatable? | 7 identical lap times from two independent saves | 鉁?covered |

What is genuinely still missing —**two files, and neither needs anything unusual in the game**:

1. **One session in a different car** (any track, 2— laps). Confirms names and units are car-independent
   rather than a happy accident of the Mustang.
2. **One race or qualifying session including a pit stop.** Laps during a pit stop are the case that
   breaks naive lap detection: the clock may keep running, the car crosses the line twice, and an
   in-lap/out-lap pair can look like one very long lap. I would rather design for it from a real file.

Optional, if it exists on a backup: an **older MoTeC export from a previous ACC version**. ACC has
changed export rates before ([200 Hz suspension and wheel-speed logging was added by a patch](https://store.steampowered.com/news/posts/?feed=steam_community_announcements&appids=805550&enddate=1586956000)),
so format drift is a real risk and an old file is the cheapest way to measure it.

Until the two files arrive, the ACC adapter is verified against **one car, one session type, one game
version**. That is enough to build P0 and P1; it is not enough to declare the adapter done for P3.

---

## 3. The phases in detail

> **Order note (2026-11-12):** delivery order is now P0 →P1 →P2 →**P4 →P5 →P3** (live ahead of
> multi-sim, per §0.1). The sections below keep their original numbering.

### P0 — Seam & Truth (4–6 days, no feature)

**Goal:** create the boundary and prove the numbers survive the move.

**Work**

1. `telemetry/model.py` —`Channel`, `Coverage`, `Lap`, `SessionMeta`, `TelemetrySession`.
2. `telemetry/units.py` —unit parsing, conversion to canonical units, plausibility validation.
3. `telemetry/canonical.py` —the canonical channel vocabulary.
4. `telemetry/adapters/acc.py` —ACC channel map reproducing today's names, with the verified unit table
   from audit §3.3.
5. `analysis/brief.py` + `analysis/metrics.py` —move the maths out of `coach.py` verbatim; only the
   three D3 fixes change behaviour.
6. **Session timeline (L13).** One validated duration for the whole file; each channel's implied duration
   checked against it; outliers flagged `partial` with a warning. This is what makes P1 safe.
7. `ai/providers.py`, `ai/schemas.py`, `ai/prompts.py`, `ai/engineer.py` —verbatim move.
8. `coach.py` becomes a shim re-exporting the old names, so nothing breaks mid-phase.
9. **Golden parity test** + GitHub Actions CI (`windows-latest`, Python 3.13, `unittest` + `ruff`).
10. Changelog entry for the three fixes.

**Done when**

- Parity test green: every field in the reference brief equals the pre-P0 value, except the three
  documented fixes.
- CI green; 8 existing tests plus new ones.
- `git diff` over `i_mechanic/` is a move, not a rewrite —a reviewer can check it line by line.

**Behaviour change:** three numbers, documented.

### P1 — Laps (3–5 days)

**Goal:** a session becomes a sequence of laps, not one 17-minute average.

**Work**

1. `analysis/laps.py` —tier 2 of the ladder (per-lap clock): find resets, take the value before each,
   validate against the session timeline, cross-check lap count × mean lap time against session duration.
   Tiers 1/3/4 (recorded, track position, inferred) get stubs with tests so a future sim slots in.
2. Per-lap aggregates: reuse `analysis/brief.py` on each lap window.
3. `TelemetrySession.laps` populated; brief gains `laps[]`, `best_lap`, `delta_to_best_s`.
4. UI: lap list in the session view; click a lap to see its brief; "compare to best" is a diff view.
5. Prompt gains lap context; schema unchanged, so the AI can cite laps without new fields.
6. Degradation: no clock channel →empty list + `warnings: ["laps unavailable"]`, never a guess
   presented as a fact.
7. **Terminology guard.** A file is a *lap window*, not a session —ACC exports the last N laps, where N
   is a game setting. `SessionMeta` therefore describes the window (`lap_count`, `window_start_s`), the
   UI says "7 laps logged", and nothing claims to cover the whole race. Two imports of the same stint
   with different N are legitimate, overlapping records rather than errors.
8. Tests: the reference file must recover all seven times *exactly*; synthetic fixtures for no-clock,
   single-lap and truncated files; a pit-stop fixture once a real race export exists.

**Done when**

- `155.8 / 147.09 / 149.14 / 142.47 / 141.75 / 143.02 / 141.52` come out of the pipeline to 2 dp.
- The engineer report can say "laps 5–7" and mean it.
- A file with no lap clock produces no lap data and says why.

**Risk:** n = 1. The `TIME`-reset pattern is verified on one file; D6 exists to confirm it generalises.
Fallback if it does not: tier 3/4 (track position / inferred) does the job less precisely.

### P2 — Auto-import (6–9 days)

**Goal:** drop a file, walk away, come back to an analysed session.

**Work**

1. **Storage v2 with real migrations.** Schema version becomes a migration chain; upgrading from v1 must
   work on a real database, tested. Add `sessions.sim/car/track`, file identity columns, unique index,
   `PRAGMA journal_mode=WAL`. (Today a version mismatch raises —`storage.py:114-117`.)
2. `telemetry/ingest.py` —`QFileSystemWatcher`, debounce timer, size/mtime stability check, fingerprint
   dedupe, retry with backoff, persistent worker queue (not the one-shot `TaskThread`).
   **Dedupe needs a content-level identity, not a file-level one.** An ACC export is a *lap-count-limited
   window*, not a whole session: two saves of the same seven laps gave byte-identical `SPEED` arrays
   (61 252 samples, difference 0.0) while differing in filename, size (21.1 vs 20.8 MB), header timestamp
   and mtime. Path+size+mtime and first/last-64 KiB fingerprints both fail on that. Use a cheap content
   signature instead: hash of `venue`, car, `SPEED` sample count and a sample stride, plus the lap-time
   tuple when available. Re-exporting with a *different* lap count produces partially overlapping files,
   so also decide and document whether an overlapping import merges, links or stays separate.
3. `services.import_path(path)` —one entry point for both the watcher and the manual button.
4. Settings tab: enable, folders, auto-analyse, auto-AI, target project, notifications.
5. Import panel: recent / failed / duplicate, with manual retry.
6. Status enum and honest error taxonomy —`parse_failed` must not be recorded as `ai_failed`
   (`services.py:54-56` today).
7. Notifications via `QSystemTrayIcon`.

**Done when**

- A file dropped in `Documents\Assetto Corsa Competizione\MoTeC\` is imported, analysed and announced,
  with no interaction.
- Restarting the app does not re-import it.
- A truncated file is retried, then parked with a retry button —never silently lost.
- An existing v1 database upgrades cleanly.

### P3 — Multi-sim (5–7 days per sim)

**Order: iRacing, then LMU.**

**iRacing:** `telemetry/adapters/iracing_ld.py` —same reader, different channel map, from real files only
(I will not write it blind). Expect two parser problems to surface: file size (hundreds of MB, full
materialisation today —L7) and channel-name/unit conventions. Fix L7 here: header-only read, mmap,
selective channels.

**LMU:** needs the rF2 shared-memory DLL for live work, but its *post-session* path may still be MoTeC
`.ld`; confirm before committing. Ship as optional with a clear "install this to enable" message.

**Done when**

- Same brief schema, same UI, two sims; `sessions.sim` records which.
- `analysis/` has zero sim-specific code.
- Adding the third sim is a new file in `adapters/`, nothing else.

### P4 — Live acquisition (8–12 days)

`live/source.py` (protocol + ring buffer), `live/sources/acc_sharedmemory.py`, `live/recorder.py` (window
→`npz` + DB row), Live tab drawn at 10 Hz, lap timing reused from P1, recording until stopped.

**Done when:** a 20-minute session records with no dropped samples and no memory growth; the recording
re-opens through the *file* pipeline and analyses identically.

### P5 — Live coach (12–18 days)

`analysis/metrics.py` event detectors, gate (dedupe, minimum interval, severity floor, token budget),
per-event summariser, throttled AI, `CoachChannel` with a text implementation. Voice later, behind the
same interface.

**Done when:** a 20-minute run produces a handful of messages, each traceable to numbers; nothing at all
when nothing happens; sampling never stalls during a model call.

---

## 4. Scope I am deliberately cutting

- **No telemetry charts.** Expected and wanted, but it is a UI project, not a data project, and every
  phase above gets harder while it is in flight. Add it after P2.
- **No setup *editor*.** The advisor recommends; it does not write setups into the game. That is a
  different product with save-file risk.
- **No cloud sync, no accounts, no telemetry uploading.** Local-first is a feature.
- **No voice until P5's text coach is trusted.**
- **No AC / rF2 / AMS2 until two sims work well.** Adapter count is not the goal; adapter *pattern* is.
- **No rewriting `ldparser`,** even though it has rough edges. It is vendored, GPL, and works.

---

## 5. Quality gates

Applies from P0 onward, no exceptions:

- CI on `windows-latest` / Python 3.13: `unittest` + `ruff`.
- Every numeric change provably intended: either a golden test or a changelog line.
- Every phase leaves the app runnable. No phase ends mid-refactor.
- Frozen-build smoke test once P0 lands —packaging has already silently dropped a module once
  (`hiddenimports`, `i-mechanic.spec:30-35`).
- A real `.ld` in `tests/fixtures/` is the regression anchor. Synthetic fixtures cover the degenerate
  cases; the real one catches what synthetic files never will.

---

## 6. Timeline (cumulative, assuming AI-assisted development)

| After | Milestone |
| --- | --- |
| ~1 week | P0 done, CI green, parity proven, three fixes shipped |
| ~2 weeks | **Laps shipped** —best lap, per-lap advice |
| ~3.5 weeks | Auto-import shipped |
| ~5–7 weeks | **Live acquisition shipped** |
| ~8— weeks | **Live coach shipped** |
| ~10—1 weeks | iRacing shipped |
| ~12–13 weeks | LMU shipped |

These are estimates from someone who has read the code but not yet written it, for one developer plus an
agent. Treat them as 卤40 % and re-plan at each phase boundary.

---

## 7. What could change this plan

| Unknown | Effect if it goes badly |
| --- | --- |
| `TIME`-reset lap clock is specific to one workspace | P1 falls back to inferred laps; +2–3 days and less precision |
| Users' ACC exports vary wildly in channels | Coverage model becomes load-bearing immediately; P0 grows |
| iRacing `.ld` doesn't parse with the vendored reader | P3 for iRacing becomes a new parser: +5–8 days |
| LMU has no usable post-session export | LMU slips to live-only or gets dropped |
| Shared memory access differs on the user's Windows version | P4 +2–4 days |
| A model/provider drops structured output support | `ai/` fallback path already handles it; low impact |

---

## 8. Decisions —all answered 2026-11-12

Every question above was answered on 2026-11-12; the outcomes are recorded in §0.1.
