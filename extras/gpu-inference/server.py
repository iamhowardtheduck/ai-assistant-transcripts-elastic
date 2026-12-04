"""GPU classifier service for the AI Assistant Transcripts classify pipelines (Claude Code and Gemini CLI).

One call per prompt runs every classifier the classify pipeline used to run on the CPU ML nodes and
returns the exact `_ml.<name>` shapes Elastic's inference processor produced, so the pipeline's
`aggregate` script needs no changes:

  text_classification  injection, jailbreak, toxicity, offensive
      {predicted_value, prediction_probability, top_classes[{class_name, class_probability, class_score}]}
      softmax over the logits, all classes, Elastic label names, 512 tokens, truncate.
  ner                  ner
      {predicted_value, entities[{entity, class_name, class_probability, start_pos, end_pos}]}
      word-level average of sub-token softmax, IOB grouping, entity = original text span.
  zero_shot            the groups in groups.json (per profile)
      premise = text, hypothesis = "This example is {label}.", DeBERTa-v2 128 tokens, truncate premise;
      single-label: softmax of entailment logits across labels; multi-label: per label softmax(ent, con).

Endpoints:
  POST /v1/classify/{profile}  {"input": str | [str]} -> {"result": "<json of the whole _ml object>"}
  POST /v1/zeroshot/{profile}  {"input": str | [str]} -> {"result": "<json of the zero-shot groups only>"}
  POST /v1/zeroshot            {"text": str, "labels": [...], "multi_label": bool}
  GET  /healthz                 liveness plus counters: requests, completed, errors, request_ms, latency_le
                                (cumulative counts of successful requests at or under each bound in ms),
                                per-model inputs/batches/gpu_ms/queue_ms/errors, GPU memory, uptime
"""
import asyncio, json, os, time
from concurrent.futures import ThreadPoolExecutor

import torch
from fastapi import Depends, FastAPI, HTTPException, Request
from transformers import AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer

TOKEN = os.environ.get("NLI_TOKEN", "")
TEMPLATE = os.environ.get("NLI_TEMPLATE", "This example is {}.")
BATCH_WAIT = float(os.environ.get("NLI_BATCH_WAIT_MS", "4")) / 1000
GROUPS = json.load(open(os.environ.get("NLI_GROUPS", "/app/groups.json")))
MODELS = json.load(open(os.environ.get("NLI_MODELS", "/app/models.json")))

dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
DTYPE = torch.float16 if dev.type == "cuda" else torch.float32
if dev.type == "cuda":
    torch.cuda.set_per_process_memory_fraction(float(os.environ.get("NLI_GPU_MEM_FRACTION", "0.25")))
pool = ThreadPoolExecutor(max_workers=len(MODELS))
STARTED = time.time()
BUCKETS_MS = [50, 100, 250, 500, 1000, 2500, 5000]
# every number below except in_flight only ever grows, so a collector can take rates of them
stats = {"requests": 0, "completed": 0, "in_flight": 0, "request_ms": 0.0, "errors": {"4xx": 0, "5xx": 0},
         "latency_le": {str(b): 0 for b in BUCKETS_MS}, "models": {}}


class Model:
    """A HF model plus an asyncio micro-batcher; each queued item is a list of inputs."""

    def __init__(self, name, cfg):
        self.name, self.cfg = name, cfg
        self.kind, self.max_len, self.max_batch = cfg["kind"], cfg["max_len"], cfg["max_batch"]
        cls = AutoModelForTokenClassification if self.kind == "ner" else AutoModelForSequenceClassification
        self.tok = AutoTokenizer.from_pretrained(cfg["hf"])
        self.model = cls.from_pretrained(cfg["hf"], torch_dtype=DTYPE).to(dev).eval()
        self.labels = cfg.get("labels") or [self.model.config.id2label[i] for i in range(self.model.config.num_labels)]
        if self.kind == "nli":
            l = [x.lower() for x in self.labels]
            self.ent, self.con = l.index("entailment"), l.index("contradiction")
        self.queue = asyncio.Queue()
        stats["models"][name] = self.st = {"inputs": 0, "batches": 0, "gpu_ms": 0.0, "queue_ms": 0.0, "errors": 0}

    @torch.inference_mode()
    def forward(self, inputs):
        if self.kind == "nli":
            enc = self.tok([p for p, _ in inputs], [h for _, h in inputs], truncation="only_first",
                           max_length=self.max_len, padding=True, return_tensors="pt").to(dev)
            return self.model(**enc).logits.float().cpu()
        if self.kind == "text":
            enc = self.tok(inputs, truncation=True, max_length=self.max_len, padding=True, return_tensors="pt").to(dev)
            return self.model(**enc).logits.float().cpu()
        enc = self.tok(inputs, truncation=True, max_length=self.max_len, padding=True,
                       return_offsets_mapping=True, return_tensors="pt")
        offsets = enc.pop("offset_mapping")
        probs = torch.softmax(self.model(**enc.to(dev)).logits.float(), dim=-1).cpu()
        return [ner_entities(t, enc.word_ids(i), offsets[i], probs[i], self.labels) for i, t in enumerate(inputs)]

    async def run(self):
        loop = asyncio.get_running_loop()
        while True:
            items = [await self.queue.get()]
            deadline, n = loop.time() + BATCH_WAIT, len(items[0][0])
            while n < self.max_batch:
                t = deadline - loop.time()
                if t <= 0:
                    break
                try:
                    it = await asyncio.wait_for(self.queue.get(), t)
                except asyncio.TimeoutError:
                    break
                items.append(it); n += len(it[0])
            inputs = [x for it in items for x in it[0]]
            t0 = time.perf_counter()
            self.st["queue_ms"] += sum(t0 - it[2] for it in items) * 1000
            try:
                out = await loop.run_in_executor(pool, self.forward, inputs)
            except Exception as e:  # noqa: BLE001
                self.st["errors"] += 1
                for _, fut, _ in items:
                    fut.set_exception(e)
                continue
            self.st["batches"] += 1; self.st["inputs"] += len(inputs)
            self.st["gpu_ms"] += (time.perf_counter() - t0) * 1000
            i = 0
            for xs, fut, _ in items:
                fut.set_result(out[i:i + len(xs)]); i += len(xs)

    async def __call__(self, inputs):
        fut = asyncio.get_running_loop().create_future()
        await self.queue.put((inputs, fut, time.perf_counter()))
        return await fut


def ner_entities(text, word_ids, offsets, probs, labels):
    # word-level: average sub-token softmax, argmax
    words, cur = [], None
    for ti, wi in enumerate(word_ids):
        if wi is None:
            continue
        s, e = int(offsets[ti][0]), int(offsets[ti][1])
        if cur is None or wi != cur["w"]:
            cur = {"w": wi, "s": s, "e": e, "p": [probs[ti]]}; words.append(cur)
        else:
            cur["e"] = e; cur["p"].append(probs[ti])
    ents, ent = [], None
    for w in words:
        p = torch.stack(w["p"]).mean(0); k = int(p.argmax()); tag = labels[k]; score = float(p[k])
        iob, typ = (tag.replace("-", "_").split("_", 1) + [None])[:2] if tag != "O" else ("O", None)
        if iob == "O":
            ent = None; continue
        if ent is None or iob == "B" or typ != ent["class_name"]:
            ent = {"class_name": typ, "s": w["s"], "e": w["e"], "scores": [score]}; ents.append(ent)
        else:
            ent["e"] = w["e"]; ent["scores"].append(score)
    out = [{"entity": text[e["s"]:e["e"]], "class_name": e["class_name"],
            "class_probability": sum(e["scores"]) / len(e["scores"]), "start_pos": e["s"], "end_pos": e["e"]}
           for e in ents]
    annotated, last = [], 0
    for e in out:
        annotated += [text[last:e["start_pos"]], f"[{e['entity']}]({e['class_name']}&{e['entity'].replace(' ', '+')})"]
        last = e["end_pos"]
    annotated.append(text[last:])
    return {"predicted_value": "".join(annotated), "entities": out}


def text_result(labels, logits):
    p = torch.softmax(logits, dim=0)
    tc = sorted(({"class_name": l, "class_probability": float(x), "class_score": float(x)} for l, x in zip(labels, p)),
                key=lambda c: -c["class_probability"])
    return {"predicted_value": tc[0]["class_name"], "prediction_probability": tc[0]["class_probability"], "top_classes": tc}


def zs_result(m, labels, logits, multi):
    probs = torch.softmax(logits[:, [m.ent, m.con]], dim=1)[:, 0] if multi else torch.softmax(logits[:, m.ent], dim=0)
    tc = sorted(({"class_name": l, "class_probability": float(p), "class_score": float(p)} for l, p in zip(labels, probs)),
                key=lambda c: -c["class_probability"])
    return {"predicted_value": tc[0]["class_name"], "prediction_probability": tc[0]["class_probability"], "top_classes": tc}


app = FastAPI()
M: dict = {}


@app.middleware("http")
async def timing(request: Request, call_next):
    """Count and time the /v1 calls: completed + request_ms + latency_le for successes, errors by status class."""
    if not request.url.path.startswith("/v1/"):
        return await call_next(request)
    stats["in_flight"] += 1; t0 = time.perf_counter(); status = 500
    try:
        resp = await call_next(request); status = resp.status_code
        return resp
    finally:
        ms = (time.perf_counter() - t0) * 1000; stats["in_flight"] -= 1
        if status >= 400:
            stats["errors"]["5xx" if status >= 500 else "4xx"] += 1
        else:
            stats["completed"] += 1; stats["request_ms"] += ms
            for b in BUCKETS_MS:
                if ms <= b:
                    stats["latency_le"][str(b)] += 1


@app.on_event("startup")
async def start():
    for name, cfg in MODELS.items():
        M[name] = Model(name, cfg)
        asyncio.create_task(M[name].run())


def auth(req: Request):
    if TOKEN and req.headers.get("authorization", "") != f"Bearer {TOKEN}":
        raise HTTPException(401, "unauthorized")


def nli_model():
    return next(m for m in M.values() if m.kind == "nli")


async def zeroshot_groups(text, groups):
    m = nli_model()
    active = {g: c for g, c in groups.items() if len(text.strip()) >= c.get("min_chars", 0)}
    pairs, spans = [], {}
    for g, c in active.items():
        spans[g] = (len(pairs), len(c["labels"]))
        pairs += [(text, TEMPLATE.format(l)) for l in c["labels"]]
    if not pairs:
        return {}
    logits = await m(pairs)
    return {g: zs_result(m, active[g]["labels"], logits[s:s + n], active[g]["multi_label"]) for g, (s, n) in spans.items()}


async def run_model(m, text):
    out = (await m([text]))[0]
    return out if m.kind == "ner" else text_result(m.labels, out)


def one_text(body):
    inp = body.get("input")
    text = inp[0] if isinstance(inp, list) else inp
    if not isinstance(text, str):
        raise HTTPException(400, "input must be a string or a list with one string")
    stats["requests"] += 1
    return text


@app.post("/v1/classify/{profile}", dependencies=[Depends(auth)])
async def classify(profile: str, body: dict):
    if profile not in GROUPS:
        raise HTTPException(404, f"unknown profile {profile}")
    text = one_text(body)
    names = [n for n, m in M.items() if m.kind != "nli"]
    res = await asyncio.gather(zeroshot_groups(text, GROUPS[profile]), *(run_model(M[n], text) for n in names))
    out = dict(res[0]); out.update(zip(names, res[1:]))
    return {"result": json.dumps(out)}


@app.post("/v1/zeroshot/{profile}", dependencies=[Depends(auth)])
async def zeroshot_profile(profile: str, body: dict):
    if profile not in GROUPS:
        raise HTTPException(404, f"unknown profile {profile}")
    return {"result": json.dumps(await zeroshot_groups(one_text(body), GROUPS[profile]))}


@app.post("/v1/zeroshot", dependencies=[Depends(auth)])
async def zeroshot(body: dict):
    stats["requests"] += 1
    g = {"r": {"labels": body["labels"], "multi_label": bool(body.get("multi_label", False))}}
    return (await zeroshot_groups(body["text"], g))["r"]


def gpu_info():
    if dev.type != "cuda":
        return None
    free, total = torch.cuda.mem_get_info()
    mb = 2 ** 20
    return {"name": torch.cuda.get_device_name(0), "allocated_mb": torch.cuda.memory_allocated() / mb,
            "reserved_mb": torch.cuda.memory_reserved() / mb,
            "device_used_mb": (total - free) / mb, "device_total_mb": total / mb}


@app.get("/healthz")
async def health():
    return {"ok": len(M) == len(MODELS), "device": str(dev), "profiles": list(GROUPS),
            "hf": {n: m.cfg["hf"] for n, m in M.items()},
            "started_at": STARTED, "uptime_s": time.time() - STARTED, "gpu": gpu_info(), **stats}
