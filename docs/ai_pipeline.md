
---

## 6. `docs/ai_pipeline.md`

```markdown
# AI Pipeline

The `ai_engine` app turns raw submissions (crop images, audio, GPS) into
predictions with confidence scores that feed `advisory`. It is fully wired
end-to-end but runs **stubbed** by default — no model files required.

---

## Pipeline stages
Submission (image / audio / metadata)
│
▼

Preprocessing ── resize, normalize, denoise, extract frames from audio
│
▼

Model inference ── image classification (disease, pest), audio classification
│
▼

Postprocessing ── label mapping, top-k, confidence thresholds
│
▼

InferenceResult ── stored in DB with confidence
│
├── confidence ≥ threshold → advisory generator
└── confidence < threshold → ActiveLearningSample


---

## Models

| Model key | Purpose | Input | Output |
|---|---|---|---|
| `disease_detection` | Detect crop diseases | RGB image | class + confidence |
| `pest_detection` | Identify pests | RGB image | class + confidence |
| `audio_classification` | Classify field audio (birds, insects, machinery) | WAV/MP3 | class + confidence |

Each logical model is an `MLModel` with one or more `ModelVersion` rows. Only
one version is `ACTIVE` at a time; swapping is a DB update, not a redeploy.

### Registering a model

```python
from apps.ai_engine.models import MLModel, ModelVersion

m, _ = MLModel.objects.get_or_create(
    key='disease_detection',
    defaults={'name': 'Crop Disease Detection', 'kind': 'IMAGE_CLASSIFICATION'},
)
ModelVersion.objects.create(
    model=m,
    version='2026.01',
    status='ACTIVE',
    artefact_path='ml_models/disease_detection/model_2026_01.pt',
    labels=['healthy', 'leaf_rust', 'blight', 'mosaic_virus'],
    meta={'framework': 'pytorch', 'input_size': 384},
)
Inference flow
1. Submission is created (apps.submissions)
2. A quality review runs first (apps.quality)
3. If quality passes, apps.ai_engine.services.queue_inference(submission)
   → InferenceJob(status=QUEUED)
4. Worker processes job:
   → preprocessing.run(submission)
   → model_registry.load(job.model_version)
   → inference.run(model, tensors) → logits
   → postprocessing.decode(logits, labels) → [{label, confidence}]
   → InferenceResult(job, top_label, top_confidence, results=[...])
5. If top_confidence ≥ ConfidenceThreshold:
   → advisory.generate_from_inference(submission, result)
   Else:
   → ActiveLearningSample(submission, model_version, confidence)
All steps are synchronous today. Wrap in Celery later by renaming
queue_inference → @shared_task def queue_inference.

Stub mode
Without model files, model_registry.load() returns a StubModel that
returns deterministic pseudo-predictions based on a hash of the input. This
lets the whole pipeline (submission → inference → advisory) be exercised in
tests and demos with zero external dependencies.

To disable stubs: drop real .pt / .onnx files under ml_models/<model>/
and set the corresponding ModelVersion.status = 'ACTIVE' with a valid
artefact_path.

Preprocessing
apps.ai_engine.preprocessing:

Images: RGB, resize to model.meta['input_size'], center-crop, normalize
with ImageNet stats, return a torch.Tensor (or numpy.ndarray when
torch is not installed).

Audio: resample to 16 kHz mono, pad/trim to N seconds, compute log-mel
spectrogram (64 mels, 25 ms window, 10 ms hop).

Metadata: normalized GPS, timestamp, device hash — appended as a
side-feature vector when the model expects it.

All inputs are copied to a job-scoped tmp dir, processed, and cleaned up
after inference.

Confidence handling
apps.ai_engine.confidence:

python
from apps.ai_engine.confidence import accept

accept(job, top_label, top_confidence, model_version)
# returns True if confidence ≥ threshold for that (model, label)
Thresholds live in ConfidenceThreshold (per model, per label), so you can
tighten leaf_rust detection without changing anything else. Defaults come
from settings (AI_DEFAULT_CONFIDENCE, 0.65).

Active learning
When confidence is below threshold, the sample is written to
ActiveLearningSample with:

status (PENDING / LABELED / TRAINED)

submission, model_version, top_label, top_confidence

A human labels it, then it enters the training set. Retraining is out of
scope for the backend — the API just surfaces the queue.

Model registry
apps.ai_engine.model_registry:

python
from apps.ai_engine import model_registry

model = model_registry.load(model_version)
# → returns a callable: model(tensor) -> logits
Loading is cached per-process, keyed by (model_key, version). Under
multiple workers, each process loads its own copy — acceptable for small
models, swap for a shared inference server at scale.

Postprocessing
apps.ai_engine.postprocessing:

maps label indices to canonical labels

applies temperature scaling (optional)

returns [{label, confidence}] sorted descending

computes top_label, top_confidence for quick queries

Advisory integration
When inference succeeds with sufficient confidence:

python
from apps.advisory import services as advisory
advisory.generate_from_inference(submission, inference_result)
advisory looks up:

the crop + variety on the task

the weather snapshot for the farm's location

the crop health playbook for the detected issue

and produces an Advisory with actionable recommendations and a
valid_until (default 14 days).

Testing
python manage.py test apps.ai_engine
Covers:

test_inference.py — full pipeline with stub model

test_preprocessing.py — image/audio normalization determinism

test_confidence.py — threshold logic and active learning routing

test_disease_detection.py — end-to-end for a sample image

All tests run without torch or opencv — those imports are lazy.

Datasets tie-in
Every model version can be tied to a apps.datasets.DatasetVersion:

python
ModelVersion.objects.filter(pk=…).update(training_dataset=dataset_version)
This gives you a complete chain:

Dataset (with consent + provenance)
  → DatasetVersion (frozen manifest + DAG hash)
  → ModelVersion (trained on that snapshot)
  → InferenceResult (recorded per submission)
  → Advisory (actionable output)
Audit-safe, reproducible, consent-respecting.

Roadmap
☑ Stub inference, confidence, active learning
☑ Model registry with versioning
☑ Dataset provenance tie-in
□ GPU inference worker
□ Batch inference API
□ Real F1/confusion tracking per version
□ Automatic model rollback on regression


---

That's all six files. Save each under `docs/` with the exact filename. Then commit:

```powershell
git add docs/
git commit -m "docs: add architecture, API, schema, deployment, M-Pesa, AI pipeline"
git push