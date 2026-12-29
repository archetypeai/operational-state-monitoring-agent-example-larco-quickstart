#!/usr/bin/env python3
"""Stage 9 prep, once: the library's embeddings, for app-serving/'s embedding space.

    python fit/library_embeddings.py          # the embeddings blueprint, 4 batch sessions (3 at a time on the free trial), then the view
    python fit/library_embeddings.py --view   # the view again from the saved outputs, no platform calls

The Stage 5 model is a kNN over the library's windows (window 512, step 512), but it
is a registry artifact with no download route, so its reference windows can't be
read back. They can be recomputed: each library file (one per state) run through the
same encoder, on the same windows, with `output_embeddings: true`, returns each
window's 9 x 768 Omega embedding (800 windows in all, 200 a state).

A package runs a blueprint exactly as promoted and can't turn an output on, so this
first makes a blueprint that has it on, created from Stage 5's document with
`output_embeddings: true`: the same fitted kNN. The free trial can't create blueprints:
there it is a 1-trial optimization at Stage 5's trial's point (window, step, k, metric,
weights), on the same library and validation files, promoted. Its kNN is refitted, but the
embeddings depend only on the encoder and the windowing, so they are Stage 5's. Then a
package of it, one batch deployment and a session per library file. app-serving/'s
bridge serves the same blueprint, for its live embedding trail.

The view is the two directions that best separate the four states: each embedding
scaled to unit length (the model compares by cosine), PCA to 50 dimensions, then
linear discriminant analysis to 2, each axis scaled to unit spread. PCA 1-2 alone
mixed fill and wash. It is written in the layout app-serving/ reads:
app-serving/static/library-view.{json,bin} holds the points with their state, the
mean and the two projection rows, so a served window's embedding lands in the same
coordinates. It is a drawing, not the model: the kNN decides in all 6,912
dimensions, and two directions are drawn.

Outputs: fit/out/library_embeddings/ (the 4 batch outputs, ~50 MB, not committed),
fit/out/library_embeddings.json (summary), the view files. Ids go to
fit/out/library_state.json, so a rerun resumes and fit/cleanup.py deletes the sessions,
deployment and package (the embeddings blueprint and its optimization stay).
"""
import csv
import glob
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atai import (TERMINAL, agents, api_base, deploy, deployment_ready, derive, free_trial, lifecycle_url,  # noqa: E402
                  list_trials, load_dotenv, open_session, read_result, ready_package, request, results, same_deployment,
                  trial_setting, wait_optimization)
from deliver import END_SLACK_MS, OUTPUT_WAIT_S, time_range, to_ms  # noqa: E402
from optimize import OUT, ROLES, log, pinned_values, upload_all  # noqa: E402
from test import blueprint as promote  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prep"))
from states import STATES  # noqa: E402

DIR = os.path.join(OUT, "library_embeddings")
STATE = os.path.join(OUT, "library_state.json")
VIEW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app-serving", "static")


def embeddings_blueprint(test, state, save):
    """{id, key} of Stage 5's blueprint with output_embeddings on, created from its document; where
    that is refused (the free trial), a 1-trial optimization at its trial's point, then promoted.
    Resumable through `state`."""
    if state.get("embeddings_blueprint"):
        return state["embeddings_blueprint"]
    if not state.get("embeddings_optimization"):
        src = test["blueprint"]
        emb = derive(src, {"output_embeddings": True}, f"{src['key']}-emb", f"OSM LARCO quickstart, embeddings on ({src['key']})",
                     f"{src['key']}'s kNN and values with output_embeddings: true, for app-serving.", log)
        if emb:
            state.update({"endpoint": api_base(), "blueprint": src["key"], "embeddings_blueprint": emb})
            save()
            return emb
        opt, tid = test["model"]["optimization"], test["model"]["trial"]
        w, st, k, metric, weights = trial_setting(next(t for t in list_trials(opt) if t["id"] == tid))
        base = json.load(open(os.path.join(OUT, "project_state.json")))["base"]
        bp = request("GET", f"{agents()}/blueprints/{base['id']}")
        library = sorted(glob.glob(os.path.join(ROLES, "library", "*.csv")))
        validation = [os.path.join(ROLES, f["file"]) for f in json.load(open(os.path.join(ROLES, "manifest.json")))["validation"]["files"]]
        ids = upload_all(library + validation, 3)
        ex = lambda p, gt: {"name": os.path.basename(p)[:-4], "inputs": [{"type": "file", "id": ids[p], "format": "csv"}],  # noqa: E731
                            "ground_truth": {"state": gt}}
        one = lambda v: {"type": "categorical", "values": [v]}  # noqa: E731
        o = request("POST", f"{agents()}/optimizations", body={
            "name": f"LARCO quickstart embeddings {time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}",
            "blueprint_id": bp["id"], "objective": "macro_f1", "budget": {"max_trials": 1},
            "search_space": {"parameters": {
                "window_size": {"kind": "value", "spec": one(w)}, "step_size": {"kind": "value", "spec": one(st)},
                "k_neighbors": {"kind": "fitting", "spec": one(k)}, "metric": {"kind": "fitting", "spec": one(metric)},
                "weights": {"kind": "fitting", "spec": one(weights)}}},
            "training_examples": [ex(p, {"from": {"constant": os.path.basename(p).split("__")[0]}}) for p in library],
            "validation_examples": [ex(p, {"from": {"column": "label"}, "downsampling": "last_record"}) for p in validation],
            "overrides": pinned_values(bp, {"output_embeddings": True})})
        state.update({"endpoint": api_base(), "blueprint": test["blueprint"]["key"], "embeddings_optimization": o["id"]})
        save()
        log(f"optimization {o['id']}: 1 trial at {tid}'s point (w {w}, step {st}, k {k}, {metric}, {weights}), embeddings on")
    opt, trials = wait_optimization(state["embeddings_optimization"], label="embeddings", log=log)
    trial = next((t for t in trials if t["status"] == "completed"), None)
    if opt["status"] != "completed" or not trial:
        sys.exit(f"{opt['id']} is {opt['status']} with no completed trial: move fit/out/library_state.json aside to try again")
    w, st, k, metric, weights = trial_setting(trial)
    bp = promote(opt["id"], trial, name=f"OSM LARCO quickstart, embeddings on (w{w}, s{st}, {metric}, k{k}, {weights})")
    state["embeddings_blueprint"] = {"id": bp["id"], "key": bp["blueprint_key"]}
    save()
    return state["embeddings_blueprint"]


def outputs(session):
    """The session's output rows, header first, from every result file it wrote."""
    rows, header = [], None
    for item in results(session):
        body = list(csv.reader(read_result(item["data"]["ref"]).splitlines()))
        if body:
            header = header or body[0]
            rows += body[1:]
    return header, rows


def run_all(files, state, save, ensure_deployment, parallel):
    """One batch session per library file, at most `parallel` at once; each output saved
    once it reaches its file's end."""
    paths = [os.path.join(ROLES, f["file"]) for f in files]
    done = lambda f: os.path.exists(os.path.join(DIR, f"{f['state']}.csv"))  # noqa: E731
    if all(done(f) for f in files):
        return
    ensure_deployment()
    ids = upload_all(paths, 3)
    os.makedirs(DIR, exist_ok=True)
    pending = {f["state"]: p for f, p in zip(files, paths) if not done(f)}
    deadline = {}
    while pending:
        for s, p in pending.items():
            if s not in state["runs"] and len(set(pending) & set(state["runs"])) < parallel:
                ses = open_session(state["deployment"], [ids[p]])
                state["runs"][s] = ses["id"]
                save()
                log(f"  {s}: session {ses['id']}")
        for s, p in list(pending.items()):
            if s not in state["runs"]:
                continue
            aid = state["runs"][s]
            if s not in deadline:
                status = request("GET", lifecycle_url("sessions", aid))["status"]
                if status not in TERMINAL:
                    continue
                if status != "completed":
                    state["runs"].pop(s)
                    save()
                    sys.exit(f"{s}: session {aid} {status}; rerun to start it again")
                deadline[s] = time.time() + OUTPUT_WAIT_S
            header, rows = outputs(aid)
            last = max((to_ms(r[header.index("finish_timestamp")]) for r in rows), default=0) if header else 0
            # A run can say completed before its output is fully written (README, Platform behaviour)
            if time_range(p)[1] - last <= END_SLACK_MS:
                with open(os.path.join(DIR, f"{s}.csv"), "w", newline="") as fh:
                    csv.writer(fh).writerows([header] + rows)
                log(f"  {s}: {len(rows):,} windows")
                pending.pop(s)
            elif time.time() > deadline[s]:
                state["runs"].pop(s)
                save()
                sys.exit(f"{s}: session {aid} completed {OUTPUT_WAIT_S // 60} min ago but its output stops early; "
                         f"rerun to start it again")
        if pending:
            time.sleep(15 if set(pending) <= set(deadline) else 30)


def read_embeddings(path, channels):
    """[windows, 9 x 768] in the channels' order, invalid windows left out."""
    csv.field_size_limit(1 << 30)
    vecs = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if str(r.get("invalid")).lower() == "true":
                continue
            missing = [c for c in channels if f"embedding_{c}" not in r]
            if missing:
                sys.exit(f"{path}: no embedding_{missing[0]} column (columns: {', '.join(r)[:300]})")
            vecs.append(np.concatenate([np.asarray(json.loads(r[f"embedding_{c}"]), dtype=np.float32) for c in channels]))
    return np.stack(vecs)


def project(X, codes, k=50, shrink=1e-3):
    """The 2 discriminant axes of the unit-length embeddings, through PCA to k
    dimensions: mean [dim], rows [2, dim] (each axis at unit spread), ref [n, 2]."""
    codes = np.asarray(codes)
    Xn = X / np.linalg.norm(X, axis=1, keepdims=True)
    mean = Xn.mean(axis=0)
    Xc = Xn - mean
    # PCA through the n x n Gram matrix: n (the windows) is smaller than dim (6,912)
    eigval, eigvec = np.linalg.eigh(Xc @ Xc.T)
    top = np.argsort(eigval)[::-1][:k]
    P = (Xc.T @ eigvec[:, top]) / np.sqrt(eigval[top])           # unit principal axes, [dim, k]
    Z = Xc @ P
    m = np.array([Z[codes == i].mean(axis=0) for i in range(len(STATES))])
    Sw = sum((Z[codes == i] - m[i]).T @ (Z[codes == i] - m[i]) for i in range(len(STATES)))
    Sw += shrink * np.trace(Sw) / k * np.eye(k)
    Sb = sum((codes == i).sum() * np.outer(m[i] - Z.mean(0), m[i] - Z.mean(0)) for i in range(len(STATES)))
    w, V = np.linalg.eig(np.linalg.solve(Sw, Sb))
    A = P @ V[:, np.argsort(-w.real)[:2]].real                    # [dim, 2]
    ref = Xc @ A
    A /= ref.std(axis=0)
    ref = Xc @ A
    centroids = np.array([ref[codes == i].mean(axis=0) for i in range(len(STATES))])
    nearest = ((ref[:, None] - centroids[None]) ** 2).sum(-1).argmin(1)
    return mean, A.T, ref, float((nearest == codes).mean())


def main():
    view_only = "--view" in sys.argv[1:]
    if view_only:
        return write_view(json.load(open(os.path.join(OUT, "library_embeddings.json"))), time.time())
    load_dotenv()
    test = json.load(open(os.path.join(OUT, "test_state.json"))) if os.path.exists(os.path.join(OUT, "test_state.json")) else {}
    if not test.get("blueprint"):
        sys.exit("no fit/out/test_state.json: run fit/test.py (Stage 5) first")
    if test.get("endpoint") and not same_deployment(test):
        sys.exit(f"fit/out/test_state.json is from {test['endpoint']}, a different deployment from {api_base()}")
    key = test["blueprint"]["key"]
    # by id: a key registered in a project resolves only with ?project_id=
    values = request("GET", f"{agents()}/blueprints/{test['blueprint']['id']}")["document"]["values"]
    window, step = values["window_size"], values["step_size"]
    files = json.load(open(os.path.join(ROLES, "manifest.json")))["library"]["files"]
    channels = json.load(open(os.path.join(ROLES, "zscore_stats.json")))["channels"]

    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if state and not same_deployment(state):
        sys.exit(f"{STATE} is from {state.get('endpoint', 'an earlier run')}, a different deployment from {api_base()}: "
                 f"move it aside, or set .env to that deployment")
    save = lambda: json.dump(state, open(STATE, "w"), indent=1)  # noqa: E731

    if state.get("bundle"):
        sys.exit(f"{STATE} is from a bundle run: move it and fit/out/library_embeddings/ aside")

    def ensure_deployment():
        if not state.get("deployment"):
            emb = embeddings_blueprint(test, state, save)
            if not state.get("package"):
                state.update({"endpoint": api_base(), "blueprint": key, "runs": {}})
            ready_package(state, emb["id"], "LARCO library embeddings", save, log)
            state["deployment"] = deploy(state["package"], "batch")["id"]
            save()
            deployment_ready(state["deployment"])
            log(f"package {state['package']} of {emb['key']} (window {window}, step {step}, embeddings on), "
                f"batch deployment {state['deployment']}")
    t0 = time.time()
    parallel = len(files)
    if free_trial():
        parallel = 3
        log("free trial (try.archetypeai.app): at most 3 jobs at once, so 3 sessions at a time")
    run_all(files, state, save, ensure_deployment, parallel)
    return write_view({"blueprint": key, "window_size": window, "step_size": step}, t0)


def write_view(meta, t0):
    """The view from the saved outputs in fit/out/library_embeddings/."""
    key, window, step = meta["blueprint"], meta["window_size"], meta["step_size"]
    files = json.load(open(os.path.join(ROLES, "manifest.json")))["library"]["files"]
    channels = json.load(open(os.path.join(ROLES, "zscore_stats.json")))["channels"]
    vecs, codes = [], []
    for f in files:
        v = read_embeddings(os.path.join(DIR, f"{f['state']}.csv"), channels)
        vecs.append(v)
        codes += [STATES.index(f["state"])] * len(v)
    X = np.concatenate(vecs).astype(np.float64)
    n, dim = X.shape
    log(f"{n:,} windows x {dim:,} values")

    mean, rows, ref, separated = project(X, codes)

    os.makedirs(VIEW, exist_ok=True)
    pieces = {"ref": ref, "state": np.array(codes, dtype=np.float32), "mean": mean.astype(np.float32),
              "pc0": rows[0], "pc1": rows[1]}
    layout, offset = {}, 0
    with open(os.path.join(VIEW, "library-view.bin"), "wb") as fh:
        for k, a in pieces.items():
            a = np.ascontiguousarray(a, dtype="<f4")
            fh.write(a.tobytes())
            layout[k] = {"offset": offset, "shape": list(a.shape)}
            offset += a.nbytes
    per_state = {s: codes.count(i) for i, s in enumerate(STATES)}
    with open(os.path.join(VIEW, "library-view.json"), "w") as fh:
        json.dump({
            "note": ("The Stage 5 model's library, recomputed (the 4 library files through the promoted blueprint "
                     "in batch with output_embeddings on, fit/library_embeddings.py), on the 2 directions that best "
                     "separate the states: unit-length embeddings, PCA to 50, LDA to 2. For drawing only."),
            "blueprint": key, "channels": channels, "states": STATES, "embeddingDim": dim // len(channels),
            "totalDim": dim, "nReference": n, "perState": per_state, "windowSize": window, "stepSize": step,
            "normalize": True, "projection": "lda", "axes": ["LD 1", "LD 2"],
            "separated": round(separated, 3),
            "layout": layout, "dtype": "float32-le"}, fh, indent=1)
    summary = {"blueprint": key, "window_size": window, "step_size": step, "windows": n, "per_state": per_state,
               "dim": dim, "projection": "lda", "separated_2d": round(separated, 3),
               "view_bytes": offset, "seconds": round(time.time() - t0)}
    json.dump(summary, open(os.path.join(OUT, "library_embeddings.json"), "w"), indent=1)
    print(f"\nlibrary: {n:,} windows ({', '.join(f'{s} {c}' for s, c in per_state.items())}), window {window}, step {step}")
    print(f"  2 discriminant axes: {separated:.0%} of the windows nearest their own state's centre")
    print(f"  -> app-serving/static/library-view.bin ({offset / 1e3:.0f} KB), library-view.json")
    print("  python fit/cleanup.py --yes deletes the 4 sessions, their deployment and package")
    return 0


if __name__ == "__main__":
    sys.exit(main())
