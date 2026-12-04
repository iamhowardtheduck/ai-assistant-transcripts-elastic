#!/usr/bin/env python3
"""Generate the Gemini CLI copies of the files both transcript data streams share.

    python3 tools/gen_gemini.py          # rewrite the generated files
    python3 tools/gen_gemini.py --check  # exit 1 if a generated file is out of date

The Claude Code data stream is the source. Re-run this after changing its secret redaction, its
inference or classify pipeline, or the shared ai_assistant.* fields. Generated, in
packages/ai_assistant_transcripts/data_stream/gemini_cli_transcript/:
  elasticsearch/ingest_pipeline/default.yml   only the secret-scanner functions and their params
                                              inside the redact-secrets processor
  elasticsearch/ingest_pipeline/inference.yml
  elasticsearch/ingest_pipeline/classify.yml
  fields/ai-assistant.yml

Both data streams write the same ai_assistant.* fields and react to the same switch tags, so the
only differences are listed in WORDING below.
"""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DS = os.path.join(ROOT, "packages", "ai_assistant_transcripts", "data_stream")
SRC = os.path.join(DS, "claude_code_transcript")
DST = os.path.join(DS, "gemini_cli_transcript")
PIPE = ("elasticsearch", "ingest_pipeline")
OUT = {}  # path -> content

# (file, old, new, expected occurrences)
WORDING = [
    ("inference.yml", "Claude Code transcripts", "Gemini CLI transcripts", 1),
    ("classify.yml", "Claude Code transcripts", "Gemini CLI transcripts", 1),
    ("classify.yml", "ai-assistant-classify-claude-code", "ai-assistant-classify-gemini-cli", 1),
    ("classify.yml", "a question about Claude itself", "a question about Gemini itself", 2),
    ("classify.yml", "      ner_ignore:\n      - Claude\n      - Anthropic\n      - Claude Code\n",
     "      ner_ignore:\n      - Gemini\n      - Gemini CLI\n      - Google\n", 1),
]


def must_replace(text, old, new, count, what):
    n = text.count(old)
    if n != count:
        sys.exit(f"gen_gemini: expected {count} occurrence(s) of {old[:70]!r} in {what}, found {n}")
    return text.replace(old, new)


def _scanner_regions(text, start_marker, cond_line):
    """(helpers, params) line ranges of the redact-secrets processor that starts after start_marker."""
    L = text.split("\n")
    i = next(n for n, l in enumerate(L) if l.strip() == start_marker)
    s = next(n for n in range(i, len(L)) if L[n].strip() == "source: |") + 1
    e = next(n for n in range(s, len(L)) if L[n].strip().startswith("// ---- main"))
    p = next(n for n in range(e, len(L)) if L[n] == "    params:")
    q = next(n for n in range(p, len(L)) if L[n] == cond_line)
    return L, (s, e), (p, q)


def scanner():
    src = open(os.path.join(SRC, *PIPE, "default.yml")).read()
    L, (s, e), (p, q) = _scanner_regions(
        src, "description: Detect and redact secrets in message, message.content and wireToolInputs (type + length only)",
        "    if: ctx.claude_code != null")
    helpers, params = L[s:e], L[p:q]
    dst_path = os.path.join(DST, *PIPE, "default.yml")
    D, (s2, e2), (p2, q2) = _scanner_regions(
        open(dst_path).read(), "description: Detect and redact secrets in message, content, toolCalls and thoughts (type + length only)",
        "    if: ctx.gemini_cli != null")
    OUT[dst_path] = "\n".join(D[:s2] + helpers + D[e2:p2] + params + D[q2:])


def pipelines():
    for name in ("inference.yml", "classify.yml"):
        t = open(os.path.join(SRC, *PIPE, name)).read()
        for f, old, new, count in WORDING:
            if f == name:
                t = must_replace(t, old, new, count, name)
        left = [l.strip()[:90] for l in t.splitlines() if re.search(r"(?i)claude|anthropic", l)]
        if left:
            sys.exit(f"gen_gemini: {name} still mentions Claude: {left[:3]}")
        OUT[os.path.join(DST, *PIPE, name)] = t


def shared_fields():
    OUT[os.path.join(DST, "fields", "ai-assistant.yml")] = open(os.path.join(SRC, "fields", "ai-assistant.yml")).read()


if __name__ == "__main__":
    scanner(); pipelines(); shared_fields()
    stale = []
    for path, content in OUT.items():
        cur = open(path).read() if os.path.exists(path) else None
        if cur != content:
            stale.append(os.path.relpath(path, ROOT))
            if "--check" not in sys.argv:
                open(path, "w").write(content)
    if "--check" in sys.argv:
        if stale:
            sys.exit("gen_gemini: out of date, run tools/gen_gemini.py:\n  " + "\n  ".join(stale))
        print(f"gen_gemini: {len(OUT)} generated files are up to date")
    else:
        print(f"gen_gemini: wrote {len(stale)} of {len(OUT)} files" + ("" if not stale else ":\n  " + "\n  ".join(stale)))
