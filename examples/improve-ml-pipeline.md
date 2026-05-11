# Improve ML Pipeline Loop

This generalizes Polymer's `/improve-extraction-pipeline` command from document extraction to ML and AI pipelines broadly.

## Scope

Use this for:

- document extraction
- OCR and layout pipelines
- RAG pipelines
- classifiers
- geospatial extraction
- ranking and matching systems
- any pipeline with inputs, expected outputs, and verifiers

## Loop

1. Run the suite.
   Start with all tests or the specified pipeline. Identify the worst pass rate or the target failure.

2. Inspect the failure artifact.
   Read the result JSON, logs, trace, output artifact, and verifier diff.

3. Inspect the ground truth.
   Ground truth must be independently created. Do not trust model-generated expected outputs.

4. Inspect the original input.
   Read the PDF, image, table, source record, or document page. Most fixes come from seeing what the model actually saw.

5. Classify the failure.

| Failure Class | Examples | Common Fix |
|---|---|---|
| input selection | wrong pages/chunks/images sent | classifier or retrieval fix |
| prompt | model sees data but misses it | prompt/rubric examples |
| schema | output shape cannot express truth | schema change |
| chunking | facts split across boundaries | chunk strategy |
| OCR/layout | text or tables unavailable | preprocessing/model choice |
| parser/postprocess | model output good, parser breaks | code fix |
| verifier | test expectation wrong | verifier or ground truth audit |
| data gap | input lacks required signal | mark impossible or collect data |

6. Fix the highest-leverage layer.
   Prefer general fixes over case-specific hacks. For LLM extraction, prompt/schema/chunking often generalize better than brittle parsers.

7. Re-run targeted tests.
   Confirm the failing case improves.

8. Re-run broader tests.
   Check for regressions.

9. Record before/after.
   Save pass rates, artifacts, changed files, and any new ground truth.

## Eval Environment Requirements

- versioned fixtures
- immutable ground truth
- generated outputs saved per run
- diffable reports
- cost and latency capture
- optional synthetic degradation for scanned/noisy inputs

## Anti-Patterns

- Tuning only from aggregate pass rate.
- Changing ground truth without rereading the source.
- Adding case-specific code before understanding the failure class.
- Treating native-document success as proof scanned/noisy documents work.
- Optimizing speed before accuracy when correctness is still poor.
