#!/usr/bin/env python3
"""
verify.py - check every headline claim in this repository against a live source.

Nothing here trusts the README. Each check either reads an evidence file that ships in
this repo, runs a script in pipeline/, or fetches the published artifact over HTTP and
compares it to a number written down below. Standard library only, so it runs on a bare
Python 3.9+ with no install step.

    python verify.py              # all checks, local and network
    python verify.py --offline    # local checks only
    python verify.py --quiet      # one line per check, no detail

Exit code is 0 when every check passes and 1 otherwise.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

# --------------------------------------------------------------------------------------
# The claims. Every number below appears in README.md. If you change one there, change it
# here, and this file will tell you whether the published artifact still agrees.
# --------------------------------------------------------------------------------------

DATASET_ID = "manifesta/verified-agronomy-17k"
MODEL_ID = "manifesta/adaption_agronomy_calc_problems"
BASE_MODEL_ID = "google/gemma-3-4b-it"
EXPORTED_BASE_MODEL_ID = "togethercomputer/gemma-3-4b-it"   # what the export wrote, 401

ROWS = 17199
COLUMNS = 15
LICENSE = "cc0-1.0"

CALCULATOR_ASSERTIONS = 26
ARITHMETIC_EXPRESSIONS = 25324
REFUSAL_ROWS = 1796
REFUSAL_SHARE = 10.4
EXACTLY_GRADABLE = 15403

FAMILIES = {
    "fertilizer": 3772,
    "degree_days": 1980,
    "grain": 1845,
    "refusal": 1796,
    "seeding": 1603,
    "irrigation": 1577,
    "spraying": 1428,
    "economics": 1240,
    "livestock": 1238,
    "units": 720,
}

# Every family other than refusal must name a published source on every one of its rows.
CITED_FAMILIES = sorted(f for f in FAMILIES if f != "refusal")
REFUSAL_CITATION = "n/a"

NEARDUP_IN = 18900
NEARDUP_REMOVED = 1701
NEARDUP_THRESHOLD = 0.85

ADAPTER_BYTES = 119273568
ADAPTER_TENSORS = 476
TRAINABLE_PARAMS = 29802496
LORA_R = 16
LORA_ALPHA = 32
LORA_TARGETS = ["down_proj", "gate_proj", "k_proj", "o_proj", "q_proj", "up_proj", "v_proj"]

TRAIN_STEPS = 66
TRAIN_EPOCHS = 3
TRAIN_PEAK_LR = 1e-4
TRAIN_MAX_GRAD_NORM = 2.0          # the recipe's clipping threshold
TRAIN_PEAK_GRAD_NORM = 2.6548      # highest value in trainer_state.json
TRAIN_MIN_GRAD_NORM = 0.0795
TRAIN_CLIPPED_STEPS = 5            # steps whose grad norm exceeded the threshold

AUTOSCIENTIST_ADAPTED = 46
AUTOSCIENTIST_BASE = 54

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST_FILE = os.path.join(HERE, "evidence", "build_manifest.json")
NEARDUP_FILE = os.path.join(HERE, "evidence", "neardup_removed_ids.json")
TRAINER_STATE_FILE = os.path.join(HERE, "evidence", "trainer_state.json")

HF_RESOLVE_DATASET = f"https://huggingface.co/datasets/{DATASET_ID}/resolve/main/"
HF_RESOLVE_MODEL = f"https://huggingface.co/{MODEL_ID}/resolve/main/"
SIZE_ENDPOINT = f"https://datasets-server.huggingface.co/size?dataset={DATASET_ID}"
DATASET_API = f"https://huggingface.co/api/datasets/{DATASET_ID}"
BASE_MODEL_API = f"https://huggingface.co/api/models/{BASE_MODEL_ID}"
EXPORTED_BASE_MODEL_API = f"https://huggingface.co/api/models/{EXPORTED_BASE_MODEL_ID}"
KAGGLE_DATASET_URL = "https://www.kaggle.com/datasets/aivarasnavardauskas/verified-agronomy-17k"
KAGGLE_MODEL_URL = ("https://www.kaggle.com/models/aivarasnavardauskas/"
                    "adaption_agro-b3684c92-06ce-42dc-863d-c2666a3f89d4")
INTERFACE_URL = "https://manifestaagriculture.adaptionlabs.app/"

UA = {"User-Agent": "verified-agronomy-17k-verify/1.0 (+https://github.com/A1VARA5)"}

# --------------------------------------------------------------------------------------
# Plumbing
# --------------------------------------------------------------------------------------

RESULTS = []
QUIET = False
TIMEOUT = 120
_ROWS_CACHE = None
_ROWS_PATH = None


def note(text):
    if not QUIET:
        print(f"        {text}")


def check(name, fn):
    """Run one check. fn returns a detail string on success or raises on failure."""
    try:
        detail = fn()
        print(f"PASS  {name}")
        if detail:
            note(detail)
        RESULTS.append((name, True))
    except Exception as exc:  # noqa: BLE001 - a failed check is a failed check
        print(f"FAIL  {name}")
        note(f"{type(exc).__name__}: {exc}")
        RESULTS.append((name, False))


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


# 429 and 5xx are the host telling us to come back later, not an answer about the artifact.
# A shared CI runner IP hits Hugging Face's anonymous rate limit often enough that treating
# a 429 as a failed check would make the badge lie about the dataset.
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


def fetch(url, headers=None, retries=6, method="GET"):
    """GET a URL, returning (status, headers, body). Retries transient failures."""
    last = None
    hdrs = dict(UA)
    if headers:
        hdrs.update(headers)
    for attempt in range(retries):
        backoff = min(60, 3 * (2 ** attempt))
        try:
            req = urllib.request.Request(url, headers=hdrs, method=method)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in RETRY_STATUS and attempt < retries - 1:
                after = (exc.headers or {}).get("Retry-After")
                try:
                    backoff = max(backoff, min(120, int(after)))
                except (TypeError, ValueError):
                    pass
                note(f"HTTP {exc.code} from {url}, waiting {backoff}s and retrying")
                time.sleep(backoff)
                last = exc
                continue
            return exc.code, dict(exc.headers or {}), b""
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(backoff)
    raise RuntimeError(f"could not reach {url}: {last}")


def fetch_json(url, **kw):
    status, _, body = fetch(url, **kw)
    expect(status == 200, f"{url} returned HTTP {status}")
    return json.loads(body.decode("utf-8"))


def load_json(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    return raw, json.loads(raw.decode("utf-8"))


def published_rows():
    """Download the published rows once and reuse them. JSONL so no dependency is needed."""
    global _ROWS_CACHE, _ROWS_PATH
    if _ROWS_CACHE is not None:
        return _ROWS_CACHE
    status, _, body = fetch(HF_RESOLVE_DATASET + "extras/agri_trainset.jsonl")
    expect(status == 200, f"published agri_trainset.jsonl returned HTTP {status}")
    fd, path = tempfile.mkstemp(suffix=".jsonl", prefix="agri_published_")
    with os.fdopen(fd, "wb") as fh:
        fh.write(body)
    _ROWS_PATH = path
    _ROWS_CACHE = [json.loads(line) for line in body.decode("utf-8").splitlines() if line.strip()]
    return _ROWS_CACHE


def run_pipeline_script(script, *args):
    """Run one of the shipped scripts and hand back its output."""
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "pipeline", script), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


# --------------------------------------------------------------------------------------
# Local checks. These read evidence/ and run pipeline/ against no network at all.
# --------------------------------------------------------------------------------------

def c_manifest_present():
    raw, manifest = load_json(MANIFEST_FILE)
    expect(len(raw) == 1596, f"build manifest is {len(raw)} bytes, expected 1596")
    for key in ("total", "by_family", "verification_methods", "citations", "provenance"):
        expect(key in manifest, f"build manifest has no '{key}' block")
    expect(manifest["total"] == ROWS, f"manifest total {manifest['total']} != {ROWS}")
    return (f"evidence/build_manifest.json, {len(raw)} bytes, "
            f"sha256 {hashlib.sha256(raw).hexdigest()[:16]}...")


def c_family_table():
    _, manifest = load_json(MANIFEST_FILE)
    got = manifest["by_family"]
    expect(got == FAMILIES, f"family counts {got} != {FAMILIES}")
    expect(sum(got.values()) == ROWS, f"families sum to {sum(got.values())}, not {ROWS}")
    expect(got["refusal"] == REFUSAL_ROWS,
           f"refusal family is {got['refusal']}, README says {REFUSAL_ROWS}")
    share = round(100.0 * REFUSAL_ROWS / ROWS, 1)
    expect(abs(share - REFUSAL_SHARE) < 0.06,
           f"refusal share computes to {share}%, README says {REFUSAL_SHARE}%")
    expect(manifest["exactly_gradable"] == EXACTLY_GRADABLE,
           f"exactly_gradable {manifest['exactly_gradable']} != {EXACTLY_GRADABLE}")
    return (f"10 families sum to {ROWS:,}; refusal {REFUSAL_ROWS:,} is {share}%; "
            f"{EXACTLY_GRADABLE:,} exactly gradable")


def c_verification_methods():
    _, manifest = load_json(MANIFEST_FILE)
    methods = manifest["verification_methods"]
    total = sum(methods.values())
    expect(total == ROWS, f"verification methods cover {total} rows, not {ROWS}")
    expect(methods.get("by-construction") == REFUSAL_ROWS,
           f"by-construction covers {methods.get('by-construction')} rows, "
           f"not the {REFUSAL_ROWS} refusal rows")
    return (f"{len(methods)} named methods covering all {total:,} rows, "
            f"largest {max(methods, key=methods.get)} {max(methods.values()):,}")


def c_neardup_record():
    _, rec = load_json(NEARDUP_FILE)
    expect(rec["rows_in"] == NEARDUP_IN, f"rows_in {rec['rows_in']} != {NEARDUP_IN}")
    expect(rec["rows_removed"] == NEARDUP_REMOVED,
           f"rows_removed {rec['rows_removed']} != {NEARDUP_REMOVED}")
    expect(rec["rows_out"] == ROWS, f"rows_out {rec['rows_out']} != {ROWS}")
    expect(rec["jaccard_threshold"] == NEARDUP_THRESHOLD,
           f"threshold {rec['jaccard_threshold']} != {NEARDUP_THRESHOLD}")
    ids = rec["removed_ids"]
    expect(len(ids) == NEARDUP_REMOVED, f"{len(ids)} removed ids listed, expected {NEARDUP_REMOVED}")
    expect(len(set(ids)) == len(ids), "the removed-id list contains duplicates")
    expect(sum(rec["removed_by_family"].values()) == NEARDUP_REMOVED,
           "per-family removal counts do not sum to the total")
    expect(rec["rows_in"] - rec["rows_removed"] == rec["rows_out"], "in - removed != out")
    return (f"{NEARDUP_IN:,} candidates, {NEARDUP_REMOVED:,} removed at MinHash Jaccard "
            f"{NEARDUP_THRESHOLD}, {ROWS:,} published, every removed id listed")


def c_calculators():
    code, out = run_pipeline_script("test_agri_calc.py")
    passes = len(re.findall(r"\[PASS\]", out))
    fails = len(re.findall(r"\[FAIL\]", out))
    expect(code == 0, f"test_agri_calc.py exited {code}")
    expect(fails == 0, f"{fails} calculators disagree with their published source")
    expect(passes == CALCULATOR_ASSERTIONS,
           f"{passes} assertions ran, README says {CALCULATOR_ASSERTIONS}")
    expect("RESULT: 0 failed" in out, "test_agri_calc.py did not report a clean result")
    return (f"{passes} assertions, 0 failures, each against a worked example published by "
            f"the source that formula cites")


def c_p2o5_constant():
    """The constant the source check caught. 0.437, not 0.436."""
    sys.path.insert(0, os.path.join(HERE, "pipeline"))
    try:
        import agri_calc  # noqa: PLC0415
    finally:
        sys.path.pop(0)
    got = agri_calc.p2o5_to_p(100.0)
    expect(abs(got - 43.7) < 1e-9, f"P from 100 lb P2O5 is {got}, Cornell CSS412 publishes 43.7")
    expect(abs(got - 43.6) > 1e-6, "the code still carries the 0.436 factor I originally had")
    return "P = 0.437 x P2O5, matching Cornell CSS412, not the 0.436 I started with"


def c_local_citation_coverage():
    _, manifest = load_json(MANIFEST_FILE)
    citations = manifest["citations"]
    expect(sum(citations.values()) == ROWS,
           f"citation counts sum to {sum(citations.values())}, not {ROWS}")
    named = {k: v for k, v in citations.items() if not k.startswith("n/a")}
    expect(sum(named.values()) == ROWS - REFUSAL_ROWS,
           f"named sources cover {sum(named.values())} rows, expected {ROWS - REFUSAL_ROWS}")
    return (f"{len(named)} named sources cover all {ROWS - REFUSAL_ROWS:,} calculation rows; "
            f"the remaining {REFUSAL_ROWS:,} are refusals with no formula")


def c_trainer_state_local():
    _, state = load_json(TRAINER_STATE_FILE)
    expect(state["global_step"] == TRAIN_STEPS,
           f"global_step {state['global_step']} != {TRAIN_STEPS}")
    expect(state["num_train_epochs"] == TRAIN_EPOCHS,
           f"epochs {state['num_train_epochs']} != {TRAIN_EPOCHS}")
    grads = [e["grad_norm"] for e in state["log_history"] if e.get("grad_norm") is not None]
    expect(len(grads) == TRAIN_STEPS, f"{len(grads)} logged gradient norms, expected {TRAIN_STEPS}")
    clipped = [g for g in grads if g > TRAIN_MAX_GRAD_NORM]
    expect(len(clipped) == TRAIN_CLIPPED_STEPS,
           f"{len(clipped)} steps exceeded max_grad_norm {TRAIN_MAX_GRAD_NORM}, "
           f"README says {TRAIN_CLIPPED_STEPS}")
    expect(abs(round(max(grads), 4) - TRAIN_PEAK_GRAD_NORM) < 5e-5,
           f"peak gradient norm {max(grads):.4f}, README says {TRAIN_PEAK_GRAD_NORM}")
    expect(abs(round(min(grads), 4) - TRAIN_MIN_GRAD_NORM) < 5e-5,
           f"lowest gradient norm {min(grads):.4f}, README says {TRAIN_MIN_GRAD_NORM}")
    lrs = [e["learning_rate"] for e in state["log_history"] if e.get("learning_rate") is not None]
    expect(abs(max(lrs) - TRAIN_PEAK_LR) < 1e-12,
           f"peak learning rate {max(lrs)}, README says {TRAIN_PEAK_LR}")
    return (f"{TRAIN_STEPS} steps over {TRAIN_EPOCHS} epochs, peak learning rate "
            f"{max(lrs):.1e}, gradient norm {min(grads):.4f} to {max(grads):.4f}, "
            f"{len(clipped)} steps clipped at {TRAIN_MAX_GRAD_NORM}")


# --------------------------------------------------------------------------------------
# Network checks. These fetch the published artifacts.
# --------------------------------------------------------------------------------------

def c_published_row_count():
    data = fetch_json(SIZE_ENDPOINT)
    ds = data["size"]["dataset"]
    expect(ds["num_rows"] == ROWS, f"published num_rows {ds['num_rows']} != {ROWS}")
    cfg = data["size"]["configs"][0]
    expect(cfg["num_columns"] == COLUMNS,
           f"published num_columns {cfg['num_columns']} != {COLUMNS}")
    return (f"datasets-server reports num_rows={ds['num_rows']:,}, "
            f"num_columns={cfg['num_columns']}, "
            f"{ds['num_bytes_original_files']:,} bytes of parquet")


def c_license_populated():
    meta = fetch_json(DATASET_API)
    card = meta.get("cardData") or {}
    lic = card.get("license")
    expect(lic is not None, "the dataset card has no license field at all")
    expect(lic != [] and lic != "", "the dataset card publishes an empty license field")
    if isinstance(lic, list):
        expect(len(lic) == 1, f"license field holds {len(lic)} entries: {lic}")
        lic = lic[0]
    expect(lic == LICENSE, f"license is {lic!r}, expected {LICENSE!r}")
    tags = meta.get("tags") or []
    expect(f"license:{LICENSE}" in tags,
           f"the Hub did not index license:{LICENSE}; tags = {tags}")
    return f"cardData.license = {lic!r}, populated, and the Hub indexes license:{LICENSE}"


def c_manifest_matches_published():
    raw, _ = load_json(MANIFEST_FILE)
    status, _, body = fetch(HF_RESOLVE_DATASET + "extras/build_manifest.json")
    expect(status == 200, f"published build_manifest.json returned HTTP {status}")
    local = hashlib.sha256(raw).hexdigest()
    remote = hashlib.sha256(body).hexdigest()
    expect(local == remote, f"repo copy sha256 {local} != published sha256 {remote}")
    return (f"repo copy and the copy on Hugging Face are byte identical, "
            f"{len(body):,} bytes, sha256 {remote}")


def c_pipeline_matches_published():
    """The four scripts here are the four scripts published with the dataset."""
    digests = []
    for name in ("agri_calc.py", "gen_agri.py", "test_agri_calc.py", "check_agri.py"):
        with open(os.path.join(HERE, "pipeline", name), "rb") as fh:
            local_raw = fh.read()
        status, _, body = fetch(HF_RESOLVE_DATASET + "build/" + name)
        expect(status == 200, f"published build/{name} returned HTTP {status}")
        local = hashlib.sha256(local_raw).hexdigest()
        remote = hashlib.sha256(body).hexdigest()
        expect(local == remote, f"{name}: repo sha256 {local} != published sha256 {remote}")
        digests.append(f"{name} {local[:12]}")
    return "4 build scripts byte identical to the published copies: " + ", ".join(digests)


def c_arithmetic_recomputed():
    rows = published_rows()
    expect(len(rows) == ROWS, f"published jsonl holds {len(rows)} rows, expected {ROWS}")
    code, out = run_pipeline_script("check_agri.py", _ROWS_PATH)
    expect(code == 0, f"check_agri.py exited {code}")
    hit = re.search(r"\(([\d,]+) expressions checked\)\s+—\s+(\d+) inconsistent", out)
    if hit is None:
        hit = re.search(r"\(([\d,]+) expressions checked\).*?(\d+) inconsistent", out, re.S)
    expect(hit is not None, f"could not read the expression count out of check_agri.py:\n{out[-800:]}")
    checked = int(hit.group(1).replace(",", ""))
    inconsistent = int(hit.group(2))
    expect(inconsistent == 0, f"{inconsistent} arithmetic expressions do not compute")
    expect(checked == ARITHMETIC_EXPRESSIONS,
           f"{checked} expressions checked, README says {ARITHMETIC_EXPRESSIONS}")
    expect("RESULT: 0 failed" in out, f"check_agri.py did not report a clean result:\n{out[-800:]}")
    return (f"{checked:,} chained arithmetic expressions pulled out of the published worked "
            f"solutions, re-evaluated independently, {inconsistent} inconsistent")


def c_refusal_slice():
    rows = published_rows()
    ref = [r for r in rows if r["family"] == "refusal"]
    expect(len(ref) == REFUSAL_ROWS, f"{len(ref)} refusal rows, expected {REFUSAL_ROWS}")
    pattern = re.compile(r"cannot be determined", re.I)
    not_refusing = [r["id"] for r in ref if not pattern.search(str(r["answer"]))]
    expect(not not_refusing,
           f"{len(not_refusing)} rows in the refusal family do not refuse: {not_refusing[:5]}")
    unnamed = [r["id"] for r in ref if "missing input is" not in r["worked_solution"]]
    expect(not unnamed,
           f"{len(unnamed)} refusals do not name the missing input: {unnamed[:5]}")
    gradable = [r["id"] for r in ref if r["exactly_gradable"]]
    expect(not gradable, f"{len(gradable)} refusals are marked exactly gradable")
    leak = [r["id"] for r in rows
            if r["family"] != "refusal" and pattern.search(str(r["answer"]))]
    expect(not leak, f"{len(leak)} answerable rows refuse anyway: {leak[:5]}")
    share = round(100.0 * len(ref) / len(rows), 1)
    return (f"{len(ref):,} rows ({share}%), every one says 'cannot be determined' and names "
            f"the missing input, none marked gradable, and no answerable row refuses")


def c_citation_per_row():
    rows = published_rows()
    missing = [r["id"] for r in rows if not str(r.get("citation") or "").strip()]
    expect(not missing, f"{len(missing)} rows carry no citation at all: {missing[:5]}")
    by_family = {}
    for r in rows:
        by_family.setdefault(r["family"], set()).add(r["citation"])
    expect(sorted(by_family) == sorted(FAMILIES), f"families on file: {sorted(by_family)}")
    for fam in CITED_FAMILIES:
        for cite in by_family[fam]:
            expect(not cite.lower().startswith(REFUSAL_CITATION),
                   f"family '{fam}' has a row with no named source: {cite!r}")
    for cite in by_family["refusal"]:
        expect(cite.lower().startswith(REFUSAL_CITATION),
               f"a refusal row claims a formula source it cannot have: {cite!r}")
    named = sorted({c for f in CITED_FAMILIES for c in by_family[f]})
    return (f"all {len(rows):,} rows carry a citation; each of the {len(CITED_FAMILIES)} "
            f"calculation families names a published source across {len(named)} distinct "
            f"citations; refusal rows correctly declare no formula")


def c_weights_download():
    status, headers, _ = fetch(HF_RESOLVE_MODEL + "adapter_model.safetensors", method="HEAD")
    expect(status == 200, f"adapter_model.safetensors returned HTTP {status}")
    size = int(headers.get("content-length") or headers.get("Content-Length") or 0)
    expect(size == ADAPTER_BYTES, f"adapter is {size} bytes, expected {ADAPTER_BYTES}")
    return f"HTTP 200, adapter_model.safetensors is {size:,} bytes"


def c_base_model_resolves():
    status, _, body = fetch(BASE_MODEL_API)
    expect(status == 200, f"{BASE_MODEL_ID} returned HTTP {status}")
    meta = json.loads(body.decode("utf-8"))
    expect(meta.get("id") == BASE_MODEL_ID, f"unexpected repo id {meta.get('id')}")
    old, _, _ = fetch(EXPORTED_BASE_MODEL_API)
    expect(old != 200,
           f"{EXPORTED_BASE_MODEL_ID} now returns HTTP {old}; the card says it does not resolve")
    return (f"{BASE_MODEL_ID} resolves, HTTP 200, pipeline_tag={meta.get('pipeline_tag')}; "
            f"the exported string {EXPORTED_BASE_MODEL_ID} returns HTTP {old}")


def c_adapter_config():
    cfg = fetch_json(HF_RESOLVE_MODEL + "adapter_config.json")
    expect(cfg.get("base_model_name_or_path") == BASE_MODEL_ID,
           f"adapter points at {cfg.get('base_model_name_or_path')}, not {BASE_MODEL_ID}")
    expect(cfg.get("original_base_model_name_or_path") == EXPORTED_BASE_MODEL_ID,
           "the original exported base string is not preserved in the config")
    expect(cfg.get("r") == LORA_R, f"r is {cfg.get('r')}, expected {LORA_R}")
    expect(cfg.get("lora_alpha") == LORA_ALPHA,
           f"lora_alpha is {cfg.get('lora_alpha')}, expected {LORA_ALPHA}")
    expect(sorted(cfg.get("target_modules") or []) == LORA_TARGETS,
           f"target modules {sorted(cfg.get('target_modules') or [])} != {LORA_TARGETS}")
    return (f"base {cfg['base_model_name_or_path']}, original export "
            f"{cfg['original_base_model_name_or_path']} preserved, r={cfg['r']}, "
            f"alpha={cfg['lora_alpha']}, {len(cfg['target_modules'])} target modules")


def c_training_run():
    state = fetch_json(HF_RESOLVE_MODEL + "trainer_state.json")
    raw_local, _ = load_json(TRAINER_STATE_FILE)
    status, _, body = fetch(HF_RESOLVE_MODEL + "trainer_state.json")
    expect(status == 200, f"published trainer_state.json returned HTTP {status}")
    expect(hashlib.sha256(raw_local).hexdigest() == hashlib.sha256(body).hexdigest(),
           "evidence/trainer_state.json is not byte identical to the published copy")
    expect(state["global_step"] == TRAIN_STEPS,
           f"global_step {state['global_step']} != {TRAIN_STEPS}")
    grads = [e["grad_norm"] for e in state["log_history"] if e.get("grad_norm") is not None]
    clipped = [(e["step"], e["grad_norm"]) for e in state["log_history"]
               if e.get("grad_norm") is not None and e["grad_norm"] > TRAIN_MAX_GRAD_NORM]
    expect(len(clipped) == TRAIN_CLIPPED_STEPS,
           f"{len(clipped)} steps over the clip threshold, README says {TRAIN_CLIPPED_STEPS}")
    expect([s for s, _ in clipped] == [1, 2, 3, 4, 5],
           f"the clipped steps are {[s for s, _ in clipped]}, README says the first five")
    return (f"published trainer_state.json is byte identical to the copy in evidence/; "
            f"{state['global_step']} steps, peak gradient norm {max(grads):.4f}, "
            f"{len(clipped)} clipped and all of them in the first five steps")


def c_kaggle_dataset_mirror():
    status, _, body = fetch(KAGGLE_DATASET_URL)
    expect(status == 200, f"Kaggle dataset returned HTTP {status} to a logged out fetch")
    expect(b"verified-agronomy-17k" in body, "the Kaggle page does not name the dataset")
    expect(b"CC0" in body or b"Public Domain" in body,
           "the Kaggle page does not show a CC0 licence")
    return f"HTTP 200 logged out, {len(body):,} bytes, CC0 shown on the page"


def c_kaggle_model_mirror():
    status, _, body = fetch(KAGGLE_MODEL_URL)
    expect(status == 200, f"Kaggle model returned HTTP {status} to a logged out fetch")
    return f"HTTP 200 logged out, {len(body):,} bytes"


def c_interface():
    status, _, _ = fetch(INTERFACE_URL)
    expect(status == 200, f"interface returned HTTP {status}")
    return f"{INTERFACE_URL} returns HTTP 200"


LOCAL_CHECKS = [
    ("build manifest ships and parses", c_manifest_present),
    ("the family table sums to 17,199 and refusal is 1,796", c_family_table),
    ("every row has a named verification method", c_verification_methods),
    ("the near-duplicate pass is on the record, id by id", c_neardup_record),
    ("26 calculators match a worked example published by their source", c_calculators),
    ("the constant the source check caught: P2O5 to P is 0.437", c_p2o5_constant),
    ("every calculation family names a source in the manifest", c_local_citation_coverage),
    ("training state: 66 steps, 5 clipped, peak learning rate 1e-4", c_trainer_state_local),
]

NETWORK_CHECKS = [
    ("published dataset really holds 17,199 rows", c_published_row_count),
    ("licence is CC0 and the field is populated, not empty", c_license_populated),
    ("shipped manifest matches the published manifest byte for byte", c_manifest_matches_published),
    ("shipped build scripts match the published copies byte for byte", c_pipeline_matches_published),
    ("25,324 arithmetic expressions re-evaluated on the published rows", c_arithmetic_recomputed),
    ("1,796 published rows refuse, and they genuinely refuse", c_refusal_slice),
    ("every published row cites a source for its formula", c_citation_per_row),
    ("weights download and report their size", c_weights_download),
    ("base model resolves, and the exported string did not", c_base_model_resolves),
    ("adapter config declares the corrected base and keeps the original", c_adapter_config),
    ("training run matches the published trainer state", c_training_run),
    ("Kaggle dataset mirror is public and CC0", c_kaggle_dataset_mirror),
    ("Kaggle model mirror is public", c_kaggle_model_mirror),
    ("live interface answers", c_interface),
]


def main():
    global QUIET, TIMEOUT
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true",
                    help="skip every check that needs the network")
    ap.add_argument("--quiet", action="store_true", help="one line per check")
    ap.add_argument("--timeout", type=int, default=120, help="per-request timeout in seconds")
    args = ap.parse_args()
    QUIET = args.quiet
    TIMEOUT = args.timeout

    print("verified-agronomy-17k :: verification")
    print(f"dataset  {DATASET_ID}")
    print(f"weights  {MODEL_ID}")
    print(f"base     {BASE_MODEL_ID}")
    print("-" * 78)
    print("local checks")
    for name, fn in LOCAL_CHECKS:
        check(name, fn)

    if args.offline:
        print("-" * 78)
        print("network checks skipped (--offline)")
    else:
        print("-" * 78)
        print("network checks")
        for name, fn in NETWORK_CHECKS:
            check(name, fn)

    if _ROWS_PATH and os.path.exists(_ROWS_PATH):
        try:
            os.remove(_ROWS_PATH)
        except OSError:
            pass

    passed = sum(1 for _, ok in RESULTS if ok)
    total = len(RESULTS)
    print("-" * 78)
    print(f"{passed}/{total} checks passed")
    if passed != total:
        for name, ok in RESULTS:
            if not ok:
                print(f"  failed: {name}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
