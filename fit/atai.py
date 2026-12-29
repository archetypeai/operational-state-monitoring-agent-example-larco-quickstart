"""Archetype AI platform helpers, on the official python client
(https://github.com/archetypeai/python-client, `pip install archetypeai`).

Reads ATAI_API_KEY and ATAI_API_ENDPOINT from .env. Every platform surface
lives under one versionless /api prefix: <endpoint>/api/agents/... for the
Agents API, <endpoint>/api/files for uploads.
"""
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse

import requests
from archetypeai import ApiError, ArchetypeAI

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINAL = {"completed", "failed", "canceled", "cancelled"}   # the platform spells it "cancelled"
_CLIENT = None


def client():
    """One client per run. `agent_skills` tells the platform these calls come from the agent
    skills and their examples."""
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = ArchetypeAI(os.environ["ATAI_API_KEY"], api_endpoint=api_base(), client="agent_skills")
    return _CLIENT


def load_dotenv(path=os.path.join(ROOT, ".env")):
    if not os.path.exists(path):
        return
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]                 # KEY="value" or KEY='value'
            if not os.environ.get(key.strip()):     # unset, or exported but empty
                os.environ[key.strip()] = value


def api_base():
    """The deployment root with /api appended — every surface lives under it.

    Accepts a bare root, a /vX.Y suffix or /api itself, so one .env works
    whichever form you have.
    """
    endpoint = os.environ.get("ATAI_API_ENDPOINT", "").rstrip("/")
    if not endpoint:
        sys.exit("ATAI_API_ENDPOINT is not set (see .env.example)")
    endpoint = re.sub(r"/api$", "", endpoint)
    endpoint = re.sub(r"/v[0-9]+(\.[0-9]+)*$", "", endpoint)
    return f"{endpoint}/api"


FREE_TRIAL_HOST = "try.archetypeai.app"


def free_trial():
    """True on the free trial: batch jobs on GPU, serving on CPU, 3 jobs at once, each stopped after 2 hours.

    The free trial is its own deployment, so its endpoint's host says so; a free-trial
    key works nowhere else."""
    return urllib.parse.urlparse(api_base()).hostname == FREE_TRIAL_HOST


def deployment(endpoint):
    """What deployment an endpoint addresses, whatever hostname it arrives under.

    api.u1.archetypeai.app and platform.u1.archetypeai.app are one
    deployment under two names: an agent created through either is visible
    through the other. So the generation (api, platform) left of the first dot
    is dropped; the rest still separates u1 from u2.
    """
    host = re.sub(r"^[a-z]+://", "", endpoint.strip()).split("/")[0].split(":")[0]
    return re.sub(r"^(api|platform)\.", "", host).lower()


def same_deployment(state):
    """True if a state file's recorded endpoint addresses this deployment; a file with none is from an earlier run."""
    return bool(state.get("endpoint")) and deployment(state["endpoint"]) == deployment(api_base())


def agents():
    return f"{api_base()}/agents"


def call(method, *args, idempotent=False, **kwargs):
    """Call a client method through outages longer than the client's own 3 attempts (up to 10
    min). A create that may have been applied is never sent again, since a repeat could make a
    second object that nothing records, unless the caller marks it idempotent (cancel, stop, a
    serving query, an upload). A refusal raises RuntimeError with its status, e.g. "(404)"."""
    what = getattr(method, "__qualname__", str(method))
    delay, waited = 5, 0
    while True:
        try:
            return method(*args, **kwargs)
        except ApiError as e:
            outage = e.status_code is None or e.status_code in (502, 503, 504)
            if not outage or waited >= 600 or (e.may_have_succeeded and not idempotent):
                raise RuntimeError(f"{what} failed ({e.status_code}): {e}") from None
            print(f"  {what} unavailable ({str(e)[:200]}); retrying in {delay}s", file=sys.stderr)
        time.sleep(delay)
        waited += delay
        delay = min(delay * 2, 60)


def request(method, url, body=None, idempotent=False):
    """One call by its URL, as the platform's HTTP docs write it, through the client's own
    request helpers (its key, tag and retries)."""
    api = client().agents.sessions                # any of the client's APIs carries the helpers
    if method == "GET":
        return call(api.requests_get, url)
    if method == "DELETE":
        return call(api.requests_delete, url)
    return call(api.post_json, url, {} if body is None else body, idempotent=idempotent)


PROJECT = "OSM LARCO quickstart"
BASE_KEY = "larco-qs"            # the copy of `osm`; trials it promotes default to <BASE_KEY>-otr_<trial id>


def lifecycle_url(kind, obj_id=""):
    """`packages`, `deployments` or `sessions`, or one of them by id."""
    return f"{agents()}/{kind}" + (f"/{obj_id}" if obj_id else "")


def base_blueprint(out, source="osm", log=print):
    """The quickstart's project and its copy of `source`, which the optimizations search.

    Everything after it lands in the project: an optimization in its blueprint's project, and
    so do the blueprints it promotes and their packages, deployments and sessions. A deployment
    needs one, and the canonical `osm` is outside any, while POST /optimizations takes no
    project_id. Copying needs only the right to modify the project, not the admin role. An
    existing project of that name, and an existing copy under BASE_KEY in it, are reused.

    Writes <out>/project_state.json; returns {project, id, key}."""
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "project_state.json")
    state = json.load(open(path)) if os.path.exists(path) else {}
    if state and not same_deployment(state):
        sys.exit(f"{path} is from {state.get('endpoint')}, a different deployment from {api_base()}: move it aside")
    state["endpoint"] = api_base()
    if "project" not in state:
        found = [p for p in list_all(client().projects.list) if p["name"] == PROJECT]
        state["project"] = found[0]["id"] if found else request(
            "POST", f"{api_base()}/projects", body={"name": PROJECT, "description": "Operational State Monitoring agent on LARCO washing-machine states"})["id"]
        json.dump(state, open(path, "w"), indent=1)
        log(f"project {state['project']} ({PROJECT})")
    if "base" not in state:
        found = [bp for bp in list_all(client().agents.blueprints.list, project_id=state["project"], key=BASE_KEY)
                 if bp["blueprint_key"] == BASE_KEY]   # never a blueprint promoted from it
        if found:
            bp = found[0]
            log(f"reusing {BASE_KEY} in {state['project']} ({bp['id']})")
        else:
            bp = request("POST", f"{agents()}/blueprints/{source}/copy", body={"project_id": state["project"], "blueprint_key": BASE_KEY})
            log(f"copied {source} into {state['project']} as {BASE_KEY} ({bp['id']})")
        state["base"] = {"id": bp["id"], "key": bp["blueprint_key"]}
        json.dump(state, open(path, "w"), indent=1)
    return {"project": state["project"], **state["base"]}


def _wait_for(kind, obj_id, want, waiting, timeout_s=600, every_s=3, exit=True):
    t0 = time.time()
    while True:
        obj = call(getattr(client().agents, kind).get, obj_id)
        if obj["status"] == want:
            return obj
        if obj["status"] != waiting or time.time() - t0 > timeout_s:
            if exit:
                sys.exit(f"{obj_id} is {obj['status']}, not {want}: {obj.get('error')}")
            return obj
        time.sleep(every_s)


def create_package(blueprint_id, name):
    """Package one blueprint for the platform; it starts `building`. A package pins the
    blueprint and the models it resolves to (the Omega encoder, the fitted kNN) and carries no
    values: it runs the blueprint exactly as promoted. Record its id before `package_ready`, so
    a build that fails or is interrupted can still be deleted."""
    return call(client().agents.packages.create, blueprint_id, name=name)


def package_ready(package_id):
    return _wait_for("packages", package_id, "ready", "building", every_s=5)


def ready_package(state, blueprint_id, name, save, log=print):
    """state["package"] once ready, created (and saved) first if there is none. A failed
    package never becomes ready, so it is deleted and built again, once: a rerun after a failed
    build doesn't stop on the same package."""
    for attempt in range(2):
        if not state.get("package"):
            state["package"] = create_package(blueprint_id, name)["id"]
            save()
            log(f"package {state['package']} ({name})")
        pkg = _wait_for("packages", state["package"], "ready", "building", every_s=5, exit=False)
        if pkg["status"] == "ready":
            return pkg
        if pkg["status"] != "failed" or attempt:
            sys.exit(f"{state['package']} is {pkg['status']}, not ready: {pkg.get('error')}")
        log(f"{state['package']} failed ({pkg.get('error')}): deleting it and building a new one")
        end("packages", state["package"])
        state.pop("package")
        save()


def deploy(package_id, kind):
    """Deploy a ready package as `batch` (ready at once) or `serving` (the agent placed on a worker
    and loaded, usually within seconds; it holds the worker until stopped). It starts
    `deploying`: record its id before `deployment_ready`."""
    return call(client().agents.deployments.create, package_id, kind=kind)


def deployment_ready(deployment_id):
    return _wait_for("deployments", deployment_id, "ready", "deploying")


def open_session(deployment_id, file_ids=None):
    """A batch session over `file_ids` (one output per input), or a serving session, queried at
    /sessions/{id}/query once `running`, when none are given."""
    source = [{"type": "file", "id": f, "format": "csv"} for f in file_ids] if file_ids else None
    return call(client().agents.sessions.create, deployment_id, source=source)


def wait_running(session_id):
    return _wait_for("sessions", session_id, "running", "pending")


def end(kind, obj_id):
    """Cancel a session still going, or stop a deployment still up, then delete it; a package is
    deleted as it is. An id already gone counts as done."""
    api = getattr(client().agents, kind)
    try:
        obj = call(api.get, obj_id)
        if kind == "sessions" and obj["status"] not in TERMINAL:
            call(api.cancel, obj_id, idempotent=True)
        if kind == "deployments" and obj["status"] not in ("stopped", "failed"):
            call(api.stop, obj_id, idempotent=True)
        call(api.delete, obj_id)
    except RuntimeError as e:
        if "(404)" not in str(e):
            raise


def list_all(list_fn, *args, **filters):
    """Every item of a paged list. The cursor is opaque: pass it back as is."""
    items, after = [], None
    while True:
        page = call(list_fn, *args, limit=1000, after=after, **filters)
        items += page.get("data") or []
        if not page.get("has_more"):
            return items
        after = page["next_cursor"]


def results(session_id):
    """A batch session's outputs, one per input file."""
    return list_all(client().agents.sessions.get_results, session_id)


def read_result(ref):
    """A result file's text. Its `ref` is a root path, `/api/files/<fil_…>/content`, resolved
    against the deployment root, not against .../api, or a presigned URL, which takes no key."""
    if ref.startswith("http"):
        resp = requests.get(ref, timeout=600)
        resp.raise_for_status()
    else:
        resp = call(client().files.local.requests_download, api_base().removesuffix("/api") + ref)
    return resp.content.decode("utf-8", errors="replace")


def upload_file(path, rename=None):
    """Upload a file as `rename` (default its own name). The client uploads under the path's own
    name, so another name goes through a link; the same name again replaces the file."""
    def send(p):
        return call(client().files.local.upload, p, idempotent=True)
    if rename in (None, os.path.basename(path)):
        return send(path)
    with tempfile.TemporaryDirectory() as d:
        link = os.path.join(d, rename)
        os.symlink(os.path.abspath(path), link)
        return send(link)


def derive(source, values, key, name, description, log=print):
    """{id, key} of a blueprint that is `source`'s promoted document with `values` changed, created
    in its project: the same fitted kNN, nothing refitted. Only for values the fit doesn't read
    (output_embeddings). It takes a developer or admin key. None where creating is refused (403,
    as on the free trial), so the caller refits instead. One already under `key` is reused."""
    src = request("GET", f"{agents()}/blueprints/{source['id']}")
    doc = {k: v for k, v in src["document"].items() if k != "blueprint_id"}
    doc.update(values={**doc["values"], **values}, name=name, description=description)
    found = [bp for bp in list_all(client().agents.blueprints.list, project_id=src["project_id"], key=key)
             if bp["blueprint_key"] == key]
    if found:
        bp = request("GET", f"{agents()}/blueprints/{found[0]['id']}")      # a list carries no documents
        if any(bp["document"][k] != doc[k] for k in ("models", "values")):
            sys.exit(f"{key} ({bp['id']}) has other values or runs another kNN than {source['key']}: delete it first")
        log(f"reusing {key} ({bp['id']})")
    else:
        try:
            bp = call(client().agents.blueprints.create, key, document=doc, project_id=src["project_id"])
        except RuntimeError as e:
            if "(403)" not in str(e):
                raise
            log(f"creating a blueprint is refused here, refitting instead: {str(e)[:200]}")
            return None
        log(f"created {key} ({bp['id']}): {source['key']}'s kNN, " + ", ".join(f"{k} {v}" for k, v in values.items()))
    return {"id": bp["id"], "key": key}


def list_trials(opt_id):
    return list_all(client().agents.optimizations.list_trials, opt_id)


def wait_optimization(opt_id, label="", every_s=30, log=print):
    """Poll until the optimization is terminal; returns (optimization, trials)."""
    last = None
    while True:
        opt = request("GET", f"{agents()}/optimizations/{opt_id}")
        p = opt.get("progress", {})
        state = (opt["status"], p.get("completed"), p.get("failed"))
        if state != last:
            log(f"{label} {opt_id}: {opt['status']} {p}")
            last = state
        if opt["status"] in TERMINAL:
            return opt, list_trials(opt_id)
        time.sleep(every_s)


def trial_f1(trial):
    """({class: F1}, windows scored) from a trial's confusion matrix (rows = true, columns = predicted)."""
    s = (trial.get("metrics_report") or {}).get("targets", {}).get("state", {})
    names, cm = s.get("class_names"), s.get("confusion_matrix")
    if not names or not cm:
        return {}, 0
    f1 = {}
    for i, n in enumerate(names):
        tp = cm[i][i]
        fn = sum(cm[i]) - tp
        fp = sum(row[i] for row in cm) - tp
        f1[n] = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0
    return f1, sum(map(sum, cm))


def trial_setting(trial):
    """(window, step, k, metric, weights) of a trial."""
    tv = trial["trial_values"]
    v = {**tv.get("fitting", {}), **tv["values"]}    # newer blueprints report every setting under values
    return v["window_size"], v["step_size"], v["k_neighbors"], v["metric"], v["weights"]
