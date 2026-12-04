# Optional knowledge base: *Machine Learning with the Elastic Stack*

The ML Job Remediator's job-design advice relies on the context of **Rich Collier and Bahaaldine Azarmi's
book [*Machine Learning with the Elastic Stack*](https://subscription.packtpub.com/book/data/9781788477543/1/ch01lvl1sec03/theory-of-operation)**
(Packt, 2019, ISBN 9781788477543). The book explains how
Elastic ML works (bucketization, detector functions, population analysis, influencers, categorization,
model memory, `query_delay`). The `ml-job-design-guide` skill gives the agent a search tool
(`ml_book_search`) over the book, so its recommendations on bucket_span, detectors, split fields,
`query_delay` and memory sizing cite chapter and page.

**No book content ships with this kit.** Use your own licensed copy. Without it the agent still works;
it just answers design questions without citations.

## Get the PDF

1. Open the book on Packt: <https://subscription.packtpub.com/book/data/9781788477543/1/ch01lvl1sec03/theory-of-operation>
   (chapter 1, *Theory of operation*, is the core of what the agent cites).
2. Sign in with a Packt subscription, or buy the eBook, and download the **PDF** from your Packt account.
3. Keep the PDF private: index it into your own cluster only, and do not commit it or publish the index.

The book was written for Elastic 6.5. The agent is told to use its concepts and translate any API paths
(`_xpack/ml/...` → `_ml/...`), Watcher examples (→ Kibana alerting and workflows) and field names
(`beat.hostname` → `host.name`) to current syntax.

## Build it

1. In Kibana, open **Machine Learning → Data Visualizer → Upload file** (or *Integrations → Upload a file*), drop the PDF and import it into an index such as `context-machine-learning-with-elastic`. The upload creates one document with the text in `attachment.content`. Alternatively, export the PDF to plain text and pass it with `--text-file` (check the page split with `--dry-run`).
2. Have a `text_embedding` inference endpoint ready, for example `.jina-embeddings-v5-text-small` or `.multilingual-e5-small-elasticsearch`.
3. Check the split, then index:
   ```bash
   python3 knowledge-base/build_passages.py --source-index <uploaded-index> \
       --inference-id <endpoint> --title "<Book title>" --dry-run
   python3 knowledge-base/build_passages.py --source-index <uploaded-index> \
       --inference-id <endpoint> --title "<Book title>"
   python3 install.py --components ml --book yes   # adds ml_book_search + the ml-job-design-guide skill to the agent
   ```
   The defaults match Packt-style footers (`<Chapter title> Chapter <n>` then `[ <page> ]`). For other layouts, use `--page-regex`, `--chapter-regex` and `--stop-regex`.

## How retrieval works

- Each page becomes one passage (about 220 words), carrying 40 words of the previous page. Footers and repeated lines are removed, and oversized pages are split at paragraph breaks.
- `content_semantic` is a `semantic_text` field on your endpoint; `content` is the same text for keyword matching.
- `ml_book_search` runs `FORK` (semantic, keyword) `| FUSE` and returns 5 pages with chapter and page numbers, about 1–2k tokens.

If you use a different book, edit the tool description in `ml-remediation/tools/ml_book_search.json` and the skill text in `ml-remediation/skills/ml-job-design-guide.json`.
