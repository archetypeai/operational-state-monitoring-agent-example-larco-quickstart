# Operational State Monitoring on washing machines (LARCO): quickstart

> **New to Newton?** [Request a free 14-day trial](https://www.archetypeai.io/try-newton?utm_source=github&utm_campaign=free-trial&utm_content=operational-state-monitoring-agent-example-larco-quickstart&utm_medium=readme) to get an API key. No credit card needed.

> This is the quickstart version of the
> [full LARCO example](https://github.com/archetypeai/operational-state-monitoring-agent-example-larco) (all 199 cycles, a
> baseline, a 16-trial search), referred to below as "the full example".

## TL;DR

- **What:** an agent that labels each 2.56 s window of a washing machine's vibration
  (9 accelerometer channels, 200 Hz) as **`fill`**, **`wash`**, **`spin`** or
  **`drain`**, using frozen Omega 1.5 embeddings and the platform's kNN.
- **Data:** [LARCO](#data-attribution) (CC BY 4.0).
  - **Training and scoring:** 14 short cycles of a healthy Becken BWM5381IX,
    split into library (training), validation and test.
  - **Delivery:** 5 cycles of a second, faulty unit of the same model, with
    their labels held back.
- **The lifecycle:**

| stage | what happens | time |
|---|---|---|
| 0 | pick the cycles and download them (142 MB) | ~2 min |
| 1a–1c | check the raw data, resample it to an exact 200 Hz grid, check again | ~10 s |
| 2–3 | build the files the platform receives, and check them against its rules | ~15 s |
| 4 | **Optimize:** train on the library, score 2 settings on validation | 4 min |
| 5 | **promote** the best setting to a blueprint, **test** it once with the Evals API | 3 min |
| 6 | **deliver:** package that blueprint, deploy it in batch, run a session over the faulty unit's cycles | 3 min |
| 7 | **score** the delivery against the held-back labels | seconds |
| 8 | **serve** it: a serving deployment, a session answering a window per query, checked against Stage 6 | 25 min |
| 9 | **watch** it in a browser (`app-serving/`): a cycle replayed live through a serving session | as long as you like |

  About **15 minutes** end to end, 10 of them on the platform; serving (Stage 8,
  optional) adds 25. Platform times vary
  with load: the full example's much larger jobs took ~12 minutes per trial and
  ~40 per eval.

- **The platform lifecycle** (Agent Lifecycle 2.0): everything lives in one
  **project**. The quickstart copies the canonical `osm` blueprint into it,
  optimizes the copy, promotes the best trial, tests it, then **packages** it
  (models resolved once), **deploys** the package as `batch` or `serving`, and
  runs **sessions** on the deployment: a batch session runs over input files, a
  serving session answers `/query`. No step makes an admin-only call. Moving from
  bundles and instances: [MIGRATION.md](MIGRATION.md).

```mermaid
flowchart LR
  p["project"] --> c["copy of <code>osm</code>"] --> o["optimization<br/>Stage 4"] --> b["promoted blueprint<br/>Stage 5, + eval"]
  b --> k["package"]
  k --> db["deployment: batch"] --> sb["session(s) over the files<br/>Stage 6"]
  k --> ds["deployment: serving"] --> ss["a session, <code>/query</code><br/>Stage 8"]
  b -. "Stage 9: the same kNN,<br/>embeddings on" .-> e["embeddings blueprint"] --> ek["package → batch sessions (library view)<br/>package → serving session (the app)"]
```

- **Skip Stages 0–3:** the role files are in the repo, packed in Git LFS
  (~96 MB). See [Shortcut](#shortcut-skip-stages-03).
- **On the free trial** (`try.archetypeai.app`) the same commands work, with no
  extra flags; Stages 4–8 take about **30 minutes** there, most of it Stage 8's serving. See
  [On the free trial](#on-the-free-trial).

> **The scores here aren't the full example's.** The quickstart uses only short
> `warm_*` programs. It has no cotton or eco cycles, and its state mix is
> different (wash is ~60% of the time, not 83%). It shows how the lifecycle works;
> for what the method scores on the whole dataset, see the [full example](https://github.com/archetypeai/operational-state-monitoring-agent-example-larco).

## The scenario

- **A customer shares labelled cycles from one washing machine,** the healthy
  **Becken BWM5381IX** (`becken`). Here that's 14 short cycles.
- **We report how the agent does on settings of that machine it has never
  seen** (the test).
- **We then run it over a second unit of the same model** (`becken-flt`, 5
  cycles), with its labels hidden, and score the predictions afterwards (the
  delivery).

Two things about the second unit:
- **The dataset marks becken-flt as faulty,** without saying what the fault is.
  It plays no part in any choice here, so its delivery score is a clean
  "machine the model has never seen" number.
- **The test number is the easier one:** new settings of the same machine, not a
  new machine. Stage 7 prints both side by side.

**The model sees only the 9 vibration channels** (3 triaxial accelerometers: back,
side, top). The dataset also records power, water flow and temperatures at 1 Hz,
but the labels are derived from exactly those readings, so as inputs they would
give the answer away. A clip-on accelerometer is all you'd need; no access to the
machine's controller.

### The states

| state | what the machine is doing | what the accelerometer sees |
|---|---|---|
| `fill` | water entering, motor off | water rushing through the valve and pipes: louder than wash |
| `wash` | drum tumbling back and forth, with pauses | a slow reversing pattern, quiet in the pauses |
| `spin` | steady high-speed rotation | a strong, steady tone: the loudest state |
| `drain` | the pump emptying the drum | louder than wash, in short bursts |

### The cycles, and what each role's files are

The 19 cycles are the shortest `warm_*` programs of each role in the full example's
split. That split assigns whole setting groups (program × temperature × load) to
roles at random, so near-identical cycles never end up on both sides.

| role | cycles | files | windows at 512 / 512 | labels | used in |
|---|---|---|---|---|---|
| library (training) | 8 becken: `warm_15-min_40_2`, `sport_40_2`, `delicate_30_0`, `sport_40_6`, `20-deg_20_0`, `mix_40_2`, `delicate_30_6`, `wool_40_0` | **4, one per state** | 800 (200 per state) | the state, by filename | 4: every trial |
| validation | 3 becken: `warm_15-min_40_0`, `fast-45_40_2`, `sport_40_0` | 3 | 2,448 | `label` column | 4: scores each trial |
| test | 3 becken: `warm_20-deg_20_2`, `delicate_30_2`, `fast-45_40_0` | 3 | 3,520 | `label` column | 5: scored once |
| delivery | 5 becken-flt: `warm_fast-15_0`, `fast-15_2`, `fast-15_6`, `fast-45_40_2`, `sport_40_2` | 5 | 3,178 | none (held back in `delivery_labels/`) | 6: run; 7: scored against the held-back labels |

- **The library:** each state's file holds its windows as continuous pieces from
  all 8 cycles, in time order with real timestamps. Jumps fall only between
  pieces, and in training any window across a jump is skipped.
- **Validation, test and delivery** stay **one continuous file per cycle.** A
  single scored window across a time jump would fail the whole trial or eval.

## Setup

```sh
git clone https://github.com/archetypeai/operational-state-monitoring-agent-example-larco-quickstart.git   # needs Git LFS
cd operational-state-monitoring-agent-example-larco-quickstart
python3 -m venv .venv
source .venv/bin/activate          # every later command assumes this
pip install -r requirements.txt    # numpy, pandas, pyarrow, scipy, the official python client
cp .env.example .env               # then set ATAI_API_KEY (needed from Stage 4 on)
```

### Shortcut: skip Stages 0–3

```sh
git lfs pull                               # data/archives/ (skip if the clone already fetched it)
python prep/archive_roles.py --unpack      # checks SHA256SUMS, rebuilds data/roles/ (0.47 GB)
python prep/preflight_roles.py             # Stage 3, to confirm: RESULT: PASS
```

Stage 3 then warns on two checks, `one state` and `scaling`: they compare the role
files with `data/prepared/`, which only Stage 1 makes. The other checks run as
usual, and the result is still `PASS`.

Then go to [Stage 4](#stage-4-optimize).

### On the free trial

The free trial (`ATAI_API_ENDPOINT=https://try.archetypeai.app/api`, in
`.env.example`) runs optimizations on GPU (always), evals and agent runs on GPU
since 2026-11-06 (CPU before), and agent serving on CPU, at most 3 jobs per org at
once, and stops every job after 2 hours (`DeadlineExceeded`, with no output). This
quickstart's jobs fit as they are: Stage 5's eval (3,520 windows of 9 channels) and
Stage 6's run (3,178) take about 3 minutes each, and took about 35 and 30 on CPU.

**How the scripts know:** `fit/atai.py`'s `free_trial()` is true when the
endpoint's host is `try.archetypeai.app` (a free-trial key works nowhere else).
Then one default changes, and the script says so when it starts:

| stage | production default | free-trial default | why |
|---|---|---|---|
| 9 `fit/library_embeddings.py` | 4 sessions at once | 3 at a time | 3 jobs at once |

**What it gives** (ours, 2026-11-06, through bundles and agent runs; evals and agent runs on
GPU; on CPU, 2026-10-31, the same numbers took about 1.5 hours). This version ran there on
2026-12-28 through packages and sessions, Stages 4–9 with the app left out and Stage 8 on the
first 40 windows of each cycle, with the same test and delivery scores: 6 min for
Stage 4, 4 for Stage 5, 5 for Stage 6, 10 for Stage 9's library view (4 of them the refit),
and a 308 ms median a query:

| stage | free trial | production |
|---|---|---|
| 4 | 5 min; the same 2 trials and scores | 4 min |
| 5 | 3 min; macro-F1 0.8617 and the confusion matrix **identical** | 3 min |
| 6 | 3.5 min, one run of the 5 files | 3 min |
| 7 | macro-F1 0.7707, every cycle's scores **identical** | the same |
| 8 | 3,178 windows in 20 min, every state and probability matching Stage 6, median 372 ms a query (serving is on CPU) | 25 min, 448 ms |
| 9 | `fit/library_embeddings.py` 2.7 min, the view the repo's to within 2e-5; the app's agent running in ~15 s | – |

- **A queued job may already be on the clock** (it reports `running`). Keep other jobs
  (another example, a serving session, `app-serving/`) off the account while Stages 5
  and 6 run.
- **With your own data,** a job is far from the 2 hours on GPU: the AD TEP
  quickstart's runs of about 660,000 windows × channels took ~3.5 min. On CPU,
  100,000 took about 1 h 45 min. If a delivery run does reach the limit,
  `fit/deliver.py --files-per-run N` splits it into runs; `fit/test.py` runs one
  eval of the whole test role.

## The stages

**Switching deployment** (set `ATAI_API_KEY` and `ATAI_API_ENDPOINT` in `.env`) needs
nothing else. The `osm` blueprint is resolved by its key on each deployment, the
upload cache is kept per deployment, and every result and state file in `fit/out/` records its
endpoint: `test.py` only picks this deployment's trials, and `test.py` and `deliver.py` refuse to
resume another deployment's run.

**To run again from scratch,** move the previous outputs aside first:
`data/raw`, `data/prepared`, `data/roles` and `fit/out`. `fit/out/` matters most:
it holds `test_state.json` and `delivery/runs.json`, and with them `test.py` and
`deliver.py` resume the earlier run instead of starting a new one.

Everything runs from the repo root. Each stage is safe to rerun. The four long ones
(0, 4, 5, 6) take `--background`, which relaunches the command under `nohup` and,
on macOS, `caffeinate`, and logs to a file (`tail -f` it).

### Stage 0: pick the cycles, then download them

```sh
python prep/split.py                          # the 19 cycles → data/split.json
python prep/download.py --vibration           # 40 files, 142 MB, from Zenodo
```

- **The split:** `split.py` draws the full example's split (by setting group,
  seed 20260928), then keeps the 19 cycles in its `QUICKSTART` list, each in the
  role the full split gave it. These are the shortest `warm_*` programs of each
  role. They still have all four states, with as much fill, spin and drain as a
  3-hour cotton cycle.
- **What you should see:** `library 8 groups, 8 cycles`, `validation 3`, `test 3`,
  `delivery 5 cycles of becken-flt_BWM5381IX`; then `40 files, 142 MB`.
- **Why a split by setting group:** so near-identical twin cycles never end up
  on both sides. Two runs of the same program, temperature and load are nearly
  the same recording, so splitting by cycle would score the model on cycles it
  has, in effect, already seen ([details](https://github.com/archetypeai/operational-state-monitoring-agent-example-larco#how-beckens-cycles-are-split)).

### Stage 1: check, prepare, check again

```sh
python prep/preflight_raw.py         # 1a: the raw cycles, read-only
python prep/prepare.py               # 1b: an exact 200 Hz grid, one state per row
python prep/preflight_prepared.py    # 1c: the prepared files, read-only
```

- **1a** checks each cycle: files, schema, label values, timelines, sample
  rate, glitches, channels, states, coverage and alignment.
  - **Expect:** `RESULT: PASS`, with 3 warnings. One is a clipping warning on
    delivery `warm_fast-15_6`; two are known spin-end offsets in the library.
- **1b** resamples each cycle's vibration onto an exact 5 ms grid (cubic spline)
  and gives every row a state:
  - `spin` if the machine's spin label is on;
  - else `fill` or `drain` from its water-flow label;
  - else `wash`.

  The heater isn't a state, because vibration can't tell it from wash: in the
  full example, a classifier on held-out cycles separated them at 0.62 balanced
  accuracy, where 0.5 is chance ([why](https://github.com/archetypeai/operational-state-monitoring-agent-example-larco#the-states)).
  **Expect:** `19 cycles, 9,826,559 rows, 0.13 GB`.
- **1c** re-checks the grid, the values and every row's state against the raw
  labels, and runs a resampling tone test. **Expect:** `RESULT: PASS`. The
  hours per state are printed per role, e.g. library fill 0.9, wash 4.5, spin
  1.0, drain 0.7.

Each preflight prints PASS / WARN / FAIL per check. The next stage won't run
while one fails.

### Stage 2: build the role files

```sh
python prep/build_roles.py           # → data/roles/ (0.47 GB)
```

- **Normalisation:** every channel is z-scored with the mean and standard
  deviation of the library cycles only.
- **Library:** 4 files, one per state, each holding **100 windows** of 1,024
  rows from the 8 library cycles, as continuous pieces with real timestamps.
- **Validation, test and delivery:** one continuous file per cycle.
  Validation and test have a `label` column. Delivery doesn't: its labels go
  to `delivery_labels/`.

**Expect:**

```
library: 4 files (one per state, 396 pieces), windows per state {'fill': 100, 'wash': 100, 'spin': 100, 'drain': 100}
validation: 3 files from 3 cycles, 1,224 windows
test: 3 files from 3 cycles, 1,760 windows
delivery: 5 files from 5 cycles, 1,587 windows
```

(Windows here are 1,024 rows; the platform uses 512, so about twice as many.)
Why one file per state and not one per piece: the platform stores each
optimization's config in a 1 MiB object, which too many training files overflow
([details](https://github.com/archetypeai/operational-state-monitoring-agent-example-larco#platform-behaviour-worth-knowing)).

### Stage 3: check the role files against the platform's rules

```sh
python prep/preflight_roles.py
```

It checks:
- timestamps, an exact 5 ms timeline and finite values;
- one state in every library piece, with time jumps only between pieces;
- unlabelled delivery files, with a matching held-back label file each;
- scaling with the library statistics, and no cycle in two roles;
- 100 windows per state;
- all four states in validation, test and delivery.

**Expect:** every check `PASS`, then `RESULT: PASS, no blocking failures. Stage 4 may run.`

### Stage 4: Optimize

```sh
python fit/optimize.py --dry-run                 # the plan; no uploads, no jobs
python fit/optimize.py --background              # log fit/out/optimize.log
```

1. **Project:** it creates the project `OSM LARCO quickstart` (or reuses yours of that
   name) and copies the canonical `osm` blueprint into it as `larco-qs`
   (`POST /api/projects`, `POST /api/agents/blueprints/osm/copy`). An optimization
   lands in its blueprint's project, and so does everything made from it; a
   deployment needs one. **Writes:** `fit/out/project_state.json`.
2. **Upload:** it uploads the 4 library files and 3 validation files once.
   The ids are cached in `fit/out/uploads.json`.
3. **Optimize:** it creates an optimization on that copy, with `data_columns` (the 9
   channels) and `timestamp_column` pinned: a package can't add values later, and
   Stage 8's serving source reads them from the blueprint. Each
   library file is a training example labelled by its state; each validation
   file is scored on its `label` column, each window by its last row.
4. **Search space:** two settings, window 512, step 512, cosine, uniform, with
   **k = 5** and **k = 31**. The platform embeds every window with Omega 1.5,
   fits a kNN on the library and reports macro-F1 on validation for each.

The platform runs trials one after another. Ours took 4 minutes for both; on busier days or bigger jobs it can take much longer (the full example's trials took ~12 minutes each). The
full example searched 16 settings and found 512 / 512, k 31, cosine, uniform best.
Try others with `--k`, `--windows`, `--steps`, `--metrics`, `--weights`.

**Expect:** `window 512, step 512: library 4 files / 800 windows kept; validation 3
files / 2,448 windows`, `2 trial(s) of a 2-point space`, then one line per
finished trial and a ranking by macro-F1. Ours:

```
  #1   w=512  step=512  k=5   cosine uniform  completed macro-F1 0.8305  fill 0.99  wash 0.90  spin 0.65  drain 0.78  windows 2,448
  #2   w=512  step=512  k=31  cosine uniform  completed macro-F1 0.7980  fill 0.99  wash 0.89  spin 0.59  drain 0.72  windows 2,448
```

On 2026-12-28 k 5 scored 0.8297, on production and on the free trial alike: one `spin`
window of the 2,448 now reads as `drain`.

Here k = 5 wins, unlike the full example (k 31). This library has 200 windows per
state at 512 / 512, not 800, so a smaller neighbourhood fits it better.
**Writes:** `fit/out/optimize_<optimization id>.json`.

### Stage 5: promote, then test once

```sh
python fit/test.py --background                  # log fit/out/test.log
```

1. **Promote** the best trial from Stage 4 to a blueprint in the project, under the
   platform's key, `larco-qs-otr_<trial>` (the trial's id makes it unique per run): its
   setting and fitted kNN become a reusable model. `--trial otr_…` picks another trial;
   `--blueprint-key` chooses the key, which can take the admin role.
2. **Upload** the 3 test cycles.
3. **Evaluate** them **once** with the Evals API, which scores the blueprint
   on files it has never seen. Ours took 3 minutes (the full example's evals
   took ~40; this one 3 on the [free trial](#on-the-free-trial), 34 when evals there ran on CPU).

**Expect** (ours):

```
  all 3 test cycles  macro-F1 0.8617  fill 0.99  wash 0.93  spin 0.75  drain 0.78  windows 3,520
```

This is the one-shot test. Once you've seen its number, the setting is
frozen: going back to tune it would make the test number optimistic.
**Writes:** `fit/out/test.json` and `fit/out/test_state.json` (the ids, so a
rerun resumes instead of testing again).

### Stage 6: deliver to the second machine

```sh
python fit/deliver.py --background               # log fit/out/deliver.log
```

1. **Upload** becken-flt's 5 cycles, which have no labels.
2. **Package** Stage 5's blueprint, unchanged (`POST /api/agents/packages`, target
   `platform`): the encoder and the fitted kNN are resolved once, so every run of
   it is the same. A package carries no values.
3. **Deploy** it as `batch` (`POST /api/agents/deployments`), ready at once.
4. **Run** a session over the files (`POST /api/agents/sessions`, the files as
   source connectors). One worker takes the files in turn and writes one output per
   file: each window's `predicted_state`, its `finish_timestamp`, an `invalid` flag
   and a probability per state.
5. **Download** the outputs (`/api/agents/sessions/{id}/results`) and match them to
   files by timestamp.

**Expect:** the upload (5 files, 134 MB), `package pkg_… of larco-qs-otr_…,
batch deployment dpl_…`, one session, then `5 of 5 files have predictions: 3,178
windows (0 invalid); 0 rows matched no file; failed sessions: none`.

**Writes:** `fit/out/delivery/<file>.csv` and `fit/out/delivery/runs.json`
(`--resume` collects the sessions without starting new ones).

**On the free trial** the run took about 3.5 minutes (31 on CPU), with the same outputs.

### Stage 7: score the delivery

```sh
python fit/score_delivery.py
```

- **Pairing:** each prediction is paired with the held-back label at its
  window's last row.
- **Left out and counted:** windows the platform marked invalid.
- **Reported:** macro-F1 and F1 per state, pooled and per cycle, next to
  Stage 5's test number. The test is new settings of the same machine; the
  delivery is a second, faulty unit. Comparing the two shows how well the
  agent carries over to another machine.

**Expect** (ours):

```
Stage 7: 5 becken-flt cycles, 5 files, 3,178 windows scored; left out {'invalid': 0, 'no label at finish time': 0}
  all 5 cycles                             macro-F1 0.7707  fill 0.84  wash 0.86  spin 0.67  drain 0.71  windows 3,178
  ...
next to Stage 5's test (becken, new settings): macro-F1 0.8617  fill 0.99  wash 0.93  spin 0.75  drain 0.78
```

The second machine scores 0.09 lower than the test, with every state lower. Its
weakest cycles are the 15-minute programs (0.65–0.75). The full example saw the
same drop from test to delivery, mainly on spin and fill.

**Writes:** `fit/out/delivery/scores.json`.

### Stage 8: serve it, one window per query

```sh
python fit/serve.py                          # the 5 becken-flt cycles, every window (~25 min)
python fit/serve.py --files warm_fast-15_0   # one cycle (406 windows, ~4 min)
python fit/serve.py --windows-per-query 8    # up to 16 consecutive windows a query
```

Stage 6 delivers in batch: upload the files, run a session, download the outputs
when it's done. **Agent serving** keeps an agent loaded and answers a window in one
round trip, with no upload, queue or polling: what the machine's controller would
call every 2.56 s with the latest 512 readings.

1. **Package:** Stage 5's blueprint as it is. Its serving source reads
   `data_columns` (the 9 channels) and `timestamp_column` from the blueprint's
   values, pinned at Stage 4: batch reads them from the CSV header, and a served
   query has none. No copy of the blueprint is made: the platform supplies the
   `atai-records` serving connectors itself.
2. **A serving deployment and a session on it:** `POST /api/agents/deployments` with
   `kind: "serving"` places the agent on a worker and loads it (seconds);
   `POST /api/agents/sessions` opens a session on it, which answers over
   `POST /api/agents/sessions/{id}/query` once it is `running`. The deployment holds
   the agent; a session is a client's handle on it.
3. **Each delivery file replayed a window at a time.** Every query carries one
   window, 512 rows of the 9 channels, one list per channel, and gets one record
   back:

   ```json
   {"finish_timestamp": 511, "invalid": "false", "p_drain": 0, "p_fill": 0.4, "p_spin": 0,
    "p_wash": 0.6, "predicted_state": "wash", "start_timestamp": 0}
   ```

   A served agent keeps nothing between queries, so a query must hold the whole
   window. The timestamps are row indices within the query, not times.
4. **Every answer against Stage 6:** `predicted_state` and the four probabilities
   (to within 10⁻⁴), and the macro-F1 against the held-back labels, served and
   batch.
5. **Cleanup:** the session is cancelled, the deployment stopped, and the session,
   deployment and package deleted, however the replay ends (Ctrl-C, SIGTERM and SIGHUP included); the ids stay in
   `fit/out/serve_state.json` until then.

**Expect** (ours, production, 2026-11-12):

```
served 3,178 windows of 5 file(s) in 3,178 queries, 1289 s
  against the delivery (batch): predicted_state identical in 3,178/3,178, probabilities within 1e-4 in 3,176/3,178 (max difference 2.0e-01); invalid 0
  latency per query: median 389 ms, p95 515 ms, max 924 ms
  served  macro-F1 0.7707  fill 0.84  wash 0.86  spin 0.67  drain 0.71
  batch   macro-F1 0.7707  fill 0.84  wash 0.86  spin 0.67  drain 0.71
  -> fit/out/serving/serve_5files_wpq1.csv / .json
```

- **Served is batch:** every state of all 3,178 windows, and so the same macro-F1
  as Stage 7, 0.7707, state by state. The kNN's probabilities are its neighbours'
  votes (fifths, at k 5). 2 windows of `warm_fast-45_40_2` are one vote off (0.2:
  wash 0.8 / spin 0.2, spin 0.8 / drain 0.2) with the state unchanged: a float
  difference between served and batch embeddings swaps one neighbour. Some runs
  match every probability; when they don't, it is these 2 windows. A near tie can
  also flip a state, so `fit/serve.py` exits 1 only if more than 0.1% of the states
  differ.
- **Under half a second a window** (448 ms median), so the 5 cycles take about
  25 minutes: over 5 times faster than the data, which arrives a window every
  2.56 s. The latency depends on your plan: on free trials agents are served on
  CPU. A slow query doesn't stop the replay; it carries on.
  `--windows-per-query 4` sends 4 windows a query, faster per window, but waits
  for 4 windows before it asks.

**Writes:** `fit/out/serving/serve_5files_wpq1.csv` (a row per window) and `.json`
(the summary).

### Stage 9: watch it in a browser

```sh
python fit/library_embeddings.py     # after each Stage 5: the embeddings blueprint, and the library's embeddings for the app (3 sessions at a time on the free trial)
cd app-serving && npm install && npm run dev     # http://localhost:5182
```

Stage 8 in a browser: [`app-serving/`](app-serving/README.md) replays one of the 5
becken-flt cycles at 200 Hz, a 512-row window every 2.56 s, through a serving session
on the Stage 5 model, and shows the state it calls (the machine drawn filling,
washing, spinning or draining), the four probabilities, a timeline of the cycle, the
embedding space and a log of state changes.

- **An embeddings blueprint.** The app and the library view need each window's
  embeddings, which an agent returns only when its blueprint has
  `output_embeddings: true`, and Stage 5's has it off (a delivery with it on is
  far larger). A bundle could switch it on for one run; a package has no values,
  so `fit/library_embeddings.py` first makes a blueprint with it on, created
  from Stage 5's document: the same kNN, in seconds. The free trial can't create
  blueprints, so there it is a 1-trial optimization at Stage 5's trial's point,
  promoted: its kNN is refitted, but embeddings depend only on the encoder and the
  windowing.
- **`fit/library_embeddings.py`:** the model is a registry artifact, so the library
  it compares windows with can't be read back. This runs the 4 library files
  through the embeddings blueprint in batch (a package, one batch deployment, a
  session per file) and writes their 800 windows, on the 2 directions that best
  separate the four states, to `app-serving/static/library-view.{json,bin}`.
  Ids go to `fit/out/library_state.json`. The repo ships the view (from this
  README's model); the app needs the embeddings blueprint for its live trail, so
  run it once after each Stage 5.
- **The app** serves the embeddings blueprint (or Stage 5's, without the live
  trail, if there is none for the current Stage 5 blueprint) from a serving
  deployment while it runs. It deletes its session, deployment and package when it
  stops (Ctrl-C or `npm run stop`); the ids sit in `fit/out/app_serving_state.json`
  until then.

Needs Node 20+ and mosquitto (`brew install mosquitto`). The app's README has the
architecture, the settings and the ports.

### Cleanup

```sh
python fit/cleanup.py            # what would be deleted, and what stays
python fit/cleanup.py --yes      # delete it
```

It deletes the sessions, deployments and packages left on the platform, starting from
the packages the stages recorded in `fit/out/`: Stage 6's delivery (its outputs are
already in `fit/out/delivery/`), Stage 8's if `fit/serve.py` was killed before it could
(`kill -9`, a closed laptop), and Stage 9's: the app's if its bridge was killed the same
way, and the library embeddings'. For each package it lists the deployments and their
sessions, so ones a stage never recorded are found too. A serving deployment holds a
serving worker until it is stopped. Sessions go first, then deployments, then packages:
each holds the next. One object that won't delete doesn't stop the rest: they're listed
at the end. **What stays:** the project, its copy of `osm`, the promoted blueprints
(Stage 5's and the embeddings one), and the optimizations and eval. After a cleanup,
`fit/deliver.py --resume` can't collect again.

To see whether any serving deployment of yours is still up, holding a worker:

```sh
set -a; source .env; set +a
curl -s "${ATAI_API_ENDPOINT%/api}/api/agents/deployments?status=ready&limit=100" -H "Authorization: Bearer $ATAI_API_KEY" \
  | jq -c '.data[] | select(.kind=="serving") | {id, package_id, project_id, created_at}'
```

## Results, and they reproduce

We ran the quickstart twice from Stage 0: the second time with a fresh download
from Zenodo and `fit/out/` moved aside. Every number came out the same. So did a run on
production through the earlier bundles (2026-10-29), and a run of Stages 4–9 on
production through projects, packages, deployments and sessions (2026-11-12, a member
key in a new project, [MIGRATION.md](MIGRATION.md)):

| stage | measure | first run | fresh run | production, bundles | production, packages and sessions |
|---|---|---|---|---|---|
| 1–3 | prepared rows; validation / test / delivery windows (1,024 rows) | 9,826,559; 1,224 / 1,760 / 1,587 | same | (reused) | (reused) |
| 4 | validation macro-F1, k 5 / k 31 | 0.8305 / 0.7980 | same | same | same |
| 5 | test macro-F1 | 0.8617 | same, with the same confusion matrix | same, with the same confusion matrix | same, with the same confusion matrix |
| 7 | delivery macro-F1 | 0.7707 | same, per cycle too | same, per cycle too | same, per cycle too |
| 8 | served macro-F1; states matching batch | – | – | 0.7707; 3,178/3,178 (2 probabilities a vote off) | the same, the same 2 windows; 389 ms median |
| 9 | the library view | – | – | 800 windows, 86% nearest their own state | the same to within 3.1×10⁻⁵; the app ran on it |

Macro-F1 is the mean of the four states' F1 scores, so each state counts equally.

Earlier runs through packages and sessions, with an org-admin key and with a member key,
each in its own project, gave the same numbers at every stage.

On 2026-12-28 Stages 4–9 ran again through the official python client, on production and on
the free trial. The test, every delivered state and the delivery score were the same;
validation at k 5 came out at 0.8297, one window of 2,448 away, and 2 delivery windows a
neighbour's vote away, with the state unchanged. The scripts from before the client gave
exactly the same that day, so the change since November is the platform's. Production and
the free trial agreed exactly too, embeddings included. Production served all 3,178 windows as batch did, every
probability included, at a 312 ms median.

So the pipeline and the platform are deterministic here. If your run gives
different numbers, something differs in your data or setup, and the expected
outputs above show at which stage.

## What's left out, compared with the full example

| full example | here | why |
|---|---|---|
| 199 cycles (all programs) | 19 short `warm_*` cycles | time: 142 MB instead of 4.7 GB |
| 400 library windows per state | 100 | 8 library cycles instead of 54 |
| a bar (simple baselines) | none | the quickstart shows the lifecycle, not a benchmark |
| a 16-trial search | 2 trials | each trial costs ~12 min of platform time |
| a confirmation on all validation cycles (4c) | none | here all validation cycles are already in the search |
| 5 delivery runs of 25 files | 1 run | 5 files |

## Repo layout

| path | what it is |
|---|---|
| `prep/split.py`, `prep/download.py`, `prep/larco.py` | Stage 0: the 19 cycles, and reading them from Zenodo |
| `prep/preflight_raw.py`, `prep/prepare.py`, `prep/preflight_prepared.py` | Stage 1 |
| `prep/states.py` | the four states and the per-second rule, shared by every stage |
| `prep/build_roles.py`, `prep/preflight_roles.py` | Stages 2 and 3 |
| `prep/preflight_common.py`, `prep/acknowledged.py`, `prep/background.py` | the shared preflight report, kept FAILs (none here), `--background` |
| `prep/archive_roles.py` | pack or unpack `data/roles/` (Git LFS) |
| `fit/atai.py` | platform helpers, on the official python client: the project, packages, deployments and sessions, requests, uploads, polling |
| `fit/optimize.py` | Stage 4 |
| `fit/test.py` | Stage 5 |
| `fit/deliver.py` | Stage 6 |
| `fit/score_delivery.py` | Stage 7 |
| `fit/serve.py` | Stage 8 |
| `fit/library_embeddings.py` | Stage 9, after each Stage 5: the embeddings blueprint, and the library's embeddings for the app → `app-serving/static/library-view.{json,bin}` |
| `app-serving/` | Stage 9: the browser app ([its README](app-serving/README.md)) |
| `fit/cleanup.py` | delete the sessions, deployments and packages of Stages 6, 8 and 9 |
| `MIGRATION.md` | moving from bundles and instances to projects, packages, deployments and sessions |
| `data/` | the split, the Zenodo listing, the licence, metadata and preflight reports; `data/archives/` holds the packed role files |

## Licence

The code is under the [Apache License 2.0](LICENSE). The LARCO data, and the files
derived from it in `data/`, stay under the dataset's own licence: see
[Data attribution](#data-attribution).

## Data attribution

All washing-machine data used here comes from the **LARCO** dataset, "Household
**La**undry Appliance **R**esource **C**onsumption and **O**peration Dataset":

- **Authors:** Žygimantas Jasiūnas, João Alexandre Braz Ferreira, Tiago Julião,
  José Cecílio, Guilherme Carrilho da Graça, Pedro M. Ferreira.
- **Dataset:** Zenodo, 2026, [doi:10.5281/zenodo.19666168](https://doi.org/10.5281/zenodo.19666168).
- **Paper:** *Scientific Data*, 2026, [doi:10.1038/s41597-026-07361-6](https://doi.org/10.1038/s41597-026-07361-6).
- **Licence:** `general.zip` and `vibrations.zip` are under
  [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
  The dataset's `LICENCE.txt` is in `data/`.
- **No endorsement:** the authors are not involved in this example and do not
  endorse it.

**What was changed** (as CC BY 4.0 requires):
- a subset of 19 cycles was selected;
- the vibration was resampled to an exact 200 Hz grid, with samples beyond
  ±2.2 g removed;
- labels were derived per second: fill / wash / spin / drain, with heating
  folded into its drum or water state;
- every channel was z-scored with the library cycles' statistics.

The packed role files in `data/archives/` are these derived files. Code in this
repository is Archetype AI's and carries no LARCO licence obligation; the
attribution above applies to the data.
