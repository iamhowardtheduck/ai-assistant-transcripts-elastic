# Inference and redaction deck (Claude Code and Gemini CLI)


A 13-slide [fslides](https://github.com/fslides/fslides) deck, in the elastic-web kit, on everything the Claude Code Transcripts and Gemini CLI Transcripts ingest pipelines do to a prompt before it is stored. One design serves both assistants: the same secret redaction (19 detector types), the same EIS embedding and semantic threat flags, the same five single-pass classifiers and five zero-shot passes. A dedicated slide lists the few Gemini CLI differences (field prefix, redacted fields including `thoughts`, the zero-shot interaction label and the NER ignore list). It also covers the classified document and where the inference time goes.

- Slides: https://iamhowardtheduck.github.io/ai-assistant-transcripts-elastic/inference/
- PDF: [`docs/ai-assistant-transcripts-inference.pdf`](../docs/ai-assistant-transcripts-inference.pdf)

## Edit it

```bash
cd deck-inference
npm install
npx fslides serve    # http://localhost:30002
npx fslides pdf
```

