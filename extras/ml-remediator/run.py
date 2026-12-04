#!/usr/bin/env python3
"""Launcher used by extras/setup.sh: maps the integration's environment variables onto the kit's
and picks the components that fit the cluster.

  remediator [--dry-run|--check] [--no-rules] [--inference-only]
      Installs the ML Job Remediator agent. With Elastic's kibana-anomaly-detection Agent Builder
      bundle registered, you get the full agent (anomaly detection skills, the book skill if the
      ml-book-passages index exists, the ML Job Health dashboard and two alert rules) plus the
      inference skill. Without the bundle, or with --inference-only, only the inference skill.
  remediator-book --source-index <index> --inference-id <endpoint> [--dry-run]
      Builds the ml-book-passages index from your own copy of the book (see knowledge-base/README.md).
  remediator-uninstall [--dry-run] [--delete-data]
"""
import base64, json, os, ssl, subprocess, sys, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BOOK_TITLE = "Machine Learning with the Elastic Stack (Collier & Azarmi, Packt 2019)"


def _env(es_url, kb_url):
    env = dict(os.environ, ES_URL=es_url, KIBANA_URL=kb_url)
    if os.environ.get("ES_USER") and not os.environ.get("ES_USERNAME"):
        env["ES_USERNAME"] = os.environ["ES_USER"]
    if os.environ.get("CA_CERT") and not os.environ.get("ES_CA_CERT"):
        env["ES_CA_CERT"] = os.environ["CA_CERT"]
    return env


def _has_ad_bundle(kb_url):
    if os.environ.get("ES_API_KEY"):
        auth = "ApiKey " + os.environ["ES_API_KEY"]
    else:
        auth = "Basic " + base64.b64encode(f"{os.environ.get('ES_USER', '')}:{os.environ.get('ES_PASSWORD', '')}".encode()).decode()
    ctx = ssl._create_unverified_context() if os.environ.get("INSECURE") == "true" else \
        ssl.create_default_context(cafile=os.environ.get("CA_CERT") or None)
    req = urllib.request.Request(kb_url + "/api/agent_builder/tools/ad_get_jobs",
                                 headers={"Authorization": auth, "kbn-xsrf": "true", "x-elastic-internal-origin": "kibana"})
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=60) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):   # HTTPError is a URLError: 404 = bundle not registered
        return False


def main(cmd, args, es_url, kb_url):
    env = _env(es_url, kb_url)
    py = [sys.executable]
    if cmd == "remediator":
        if "--inference-only" in args or not _has_ad_bundle(kb_url):
            comps = "inference"
            print("ML Job Remediator: installing the inference skill only. For the anomaly detection skills and the "
                  "book skill, register Elastic's kibana-anomaly-detection bundle first (extras/ml-remediator/README.md).\n", flush=True)
        else:
            comps = "ml,inference,dashboard"
        flags = [a for a in args if a in ("--dry-run", "--check", "--no-rules")]
        return subprocess.call(py + [os.path.join(HERE, "install.py"), "--components", comps] + flags, env=env)
    if cmd == "remediator-book":
        if "--title" not in args:
            args = args + ["--title", BOOK_TITLE]
        rc = subprocess.call(py + [os.path.join(HERE, "knowledge-base", "build_passages.py")] + args, env=env)
        if rc == 0 and "--dry-run" not in args:
            print("\nBook indexed. Run `extras/setup.sh remediator` again to add the ml-job-design-guide skill to the agent.")
        return rc
    if cmd == "remediator-uninstall":
        return subprocess.call(py + [os.path.join(HERE, "uninstall.py")] + args, env=env)
    sys.exit(__doc__)
