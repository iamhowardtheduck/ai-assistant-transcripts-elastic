# ML Job Remediator agent (optional)

An **Elastic Agent Builder agent**, `ml-job-remediator`, that keeps the ML behind the Claude Code and
Gemini CLI transcript integrations healthy. It reads the integrations' inference statistics and
prompt-timing fields, explains what is slow or failing, and changes trained-model deployments only
after you approve. With Elastic's anomaly detection bundle it also looks after your anomaly detection
jobs. Its job-design advice is grounded in **Rich Collier and Bahaaldine Azarmi's book
[*Machine Learning with the Elastic Stack*](https://subscription.packtpub.com/book/data/9781788477543/1/ch01lvl1sec03/theory-of-operation)**
(Packt, 2019), which you index from your own copy.

An integration package cannot install agents, tools or workflows, so `extras/setup.sh remediator` does.
These files are a copy of the Elastic ML Remediation Kit.

## What it does

| Skill | Needs | What the agent can do |
|---|---|---|
| `ml-inference-health` | the integration's **ML inference statistics** input (or the `inference-monitoring` workflow collector) | Deployment state and allocation, request queue backlog, saturation, errors / rejections / timeouts, 24h trend, p95 latency of every prompt inference step per product (Claude Code, Gemini CLI), live per-node `_ml/trained_models` stats. Changes allocations or adaptive allocations, or starts/stops a deployment **only after you confirm**. |
| `ml-job-triage`, `ml-job-recovery`, `ml-delayed-data`, `ml-memory-and-model` | Elastic's `kibana-anomaly-detection` Agent Builder bundle | Anomaly detection job health: failed jobs, stopped datafeeds, delayed data (`query_delay`), memory limits, model snapshots. Safe fixes are automatic; the rest asks first. |
| `ml-job-design-guide` | the bundle **and** the book index (below) | Searches the book and cites chapter and page when it recommends bucket_span, detectors, split fields, influencers, `query_delay` or memory sizing. |

Every action is logged to this integration's `ml_remediation` data stream (`logs-claude_code_transcripts.ml_remediation-*`) and shown on the **[Claude Code Transcripts] ML Job Health & Remediation** dashboard; both ship in the package, so Fleet installs and upgrades them. The agent never deletes models, inference
endpoints, pipelines, jobs, datafeeds or snapshots. The anomaly detection part also installs three
workflows and two alert rules (`--no-rules` skips the rules).

It pairs with the inference alert rules from `extras/setup.sh inference-monitoring` in this repository:
when one fires, ask the agent *"why is the ML Inference queue backing up?"*.

## Enable it

**Prerequisites**
- Elastic **9.5+** with **Agent Builder** and **Workflows** enabled, and an LLM connector set as Agent Builder's default.
- The integration's **ML inference statistics** input turned on (Claude Code Transcripts policy), so the inference tools have data.
- An API key (or user) that can manage Agent Builder, Workflows, alerting rules and ML, and write to the remediation log.
- *Optional, for the anomaly detection skills:* register the tools and workflows (not the skills) of Elastic's
  `kibana-anomaly-detection` bundle from Elastic's agent skills (`elastic-kibana` plugin):
  ```bash
  cd <elastic-kibana>/skills/kibana-anomaly-detection
  KIBANA_URL=... KIBANA_API_KEY=... node scripts/kibana-agent-builder.mjs tools register
  KIBANA_URL=... KIBANA_API_KEY=... node scripts/kibana-agent-builder.mjs workflows register
  ```

**Install**
```bash
export ES_URL=https://elasticsearch:9200 KIBANA_URL=https://kibana:5601 ES_API_KEY=...   # or CLOUD_ID, ES_USER/ES_PASSWORD, CA_CERT
extras/setup.sh remediator --dry-run      # what would be created
extras/setup.sh remediator                # install or update (idempotent)
extras/setup.sh remediator --check        # drift report
```
Without the bundle, or with `--inference-only`, you get the agent with just the inference skill. Re-run
the command after registering the bundle or indexing the book to add the other skills.

Then open **Agent Builder → ML Job Remediator** and ask, for example:
- *"How healthy are the inference deployments, and which model is the latency bottleneck?"*
- *"Enable adaptive allocations on the cross-encoder deployment."* (it shows the change and asks first)

Remove everything with `extras/setup.sh remediator-uninstall [--dry-run] [--delete-data]`.

## Add the book (optional, recommended)

The book explains how Elastic ML works (bucketization, detector functions, population analysis,
influencers, categorization, model memory, `query_delay`), and the agent cites it. **No book content
ships with this repository**: use your own licensed copy.

1. Get the PDF from Packt:
   <https://subscription.packtpub.com/book/data/9781788477543/1/ch01lvl1sec03/theory-of-operation>
   (sign in with a Packt subscription, or buy the eBook, and download the PDF from your account).
   Keep it private: do not commit it or share the index.
2. In Kibana, upload the PDF with **Machine Learning → Data Visualizer → Upload file** into an index, for
   example `context-machine-learning-with-elastic`. The upload creates one document with the text in `attachment.content`.
3. Split it into cited passages with embeddings (needs a `text_embedding` inference endpoint, such as
   `.jina-embeddings-v5-text-small` or `.multilingual-e5-small-elasticsearch`):
   ```bash
   extras/setup.sh remediator-book --source-index context-machine-learning-with-elastic \
       --inference-id .jina-embeddings-v5-text-small --dry-run      # check the page split
   extras/setup.sh remediator-book --source-index context-machine-learning-with-elastic \
       --inference-id .jina-embeddings-v5-text-small
   extras/setup.sh remediator                                       # adds the ml-job-design-guide skill
   ```

Details, other books and the retrieval design: [knowledge-base/README.md](knowledge-base/README.md).

## Costs and behaviour

- A diagnosis costs roughly 50–60k LLM tokens. The agent runs only when you ask it, or when an anomaly detection escalation calls it (at most once per job per 24h).
- Deployment changes take ML processors: allocations × threads must fit your ML nodes. The agent checks this before proposing a change.
- The book was written for Elastic 6.5; the agent uses its concepts and translates old API paths and field names.

## Files

```
run.py                  launcher used by extras/setup.sh (maps ES_USER / CA_CERT / CLOUD_ID, picks components)
install.py, uninstall.py  idempotent stdlib-only installer (also usable directly; see config.example.env). It logs to the
                        package's ml_remediation data stream when that exists, otherwise to an ml-remediation-log index
ml-remediation/         agent, skills, tools, workflows, alert rules, ml-remediation-log index + pipeline
knowledge-base/         build_passages.py and the ml-book-passages index template (bring your own book)
dashboards/             ML Job Health & Remediation dashboard, used only when the Claude Code Transcripts package (0.2.7+) is not installed
```

Apache License 2.0 (see [LICENSE](LICENSE)), separate from the integration's Elastic License 2.0.
It references, but does not include, Elastic's `kibana-anomaly-detection` bundle and the book.
