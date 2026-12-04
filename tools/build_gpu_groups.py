#!/usr/bin/env python3
"""Generate extras/gpu-inference/groups.json from the classify pipelines.

    python3 tools/build_gpu_groups.py          # rewrite groups.json
    python3 tools/build_gpu_groups.py --check  # exit 1 if it is out of date

The GPU classifier service must use the same zero-shot labels, in the same order, as the CPU steps of
classify.yml. Re-run this (and rebuild the service image) after changing zero-shot labels. Needs PyYAML.
"""
import json, os, re, sys
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DS = os.path.join(ROOT, "packages", "ai_assistant_transcripts", "data_stream")
OUT = os.path.join(ROOT, "extras", "gpu-inference", "groups.json")
PROFILES = {"claude_code": "claude_code_transcript", "gemini_cli": "gemini_cli_transcript"}


def groups(ds):
    pipe = yaml.safe_load(open(os.path.join(DS, ds, "elasticsearch", "ingest_pipeline", "classify.yml")))
    out = {}
    for p in pipe["processors"]:
        (kind, c), = p.items()
        zs = (c.get("inference_config") or {}).get("zero_shot_classification") if kind == "inference" else None
        if not zs:
            continue
        g = {"labels": zs["labels"], "multi_label": bool(zs.get("multi_label", False))}
        m = re.search(r"trim\(\)\.length\(\) >= (\d+)", c.get("if", ""))
        g["min_chars"] = int(m.group(1)) if m else 0     # shorter prompts skip the group, as in the pipeline
        out[c["tag"].replace("classify-", "", 1)] = g
    return out


if __name__ == "__main__":
    text = json.dumps({profile: groups(ds) for profile, ds in PROFILES.items()}, indent=1) + "\n"
    cur = open(OUT).read() if os.path.exists(OUT) else None
    if "--check" in sys.argv:
        if cur is None or json.loads(cur) != json.loads(text):
            sys.exit("build_gpu_groups: extras/gpu-inference/groups.json is out of date, run tools/build_gpu_groups.py")
        print("build_gpu_groups: groups.json is up to date")
    else:
        open(OUT, "w").write(text)
        print("build_gpu_groups: wrote", os.path.relpath(OUT, ROOT))
