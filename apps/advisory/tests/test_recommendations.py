import uuid
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.tasks.models import Task, TaskCategory
from apps.workers.models import WorkerProfile
from apps.submissions.models import Submission
from apps.ai_engine.models import InferenceJob, InferenceResult, ModelVersion, ModelStatus, ModelTaskType, MLModel

from ..models import AdvisoryTemplate, AdvisoryCategory, AdvisoryPriority, SeverityLevel
from ..recommendations import generate_for_inference


class RecommendationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.farmer = User.objects.create_user(phone='+254711000001', password='x', role='FARMER')
        self.worker = User.objects.create_user(phone='+254711000002', password='x', role='WORKER')
        self.wp = WorkerProfile.objects.create(user=self.worker)
        self.cat = TaskCategory.objects.create(name='Scout', slug='scout')
        self.task = Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='10.00', assigned_to=self.wp, status='UNDER_REVIEW',
            county='Kiambu', ward='Ruiru',
        )
        self.sub = Submission.objects.create(
            client_uuid=uuid.uuid4(), task=self.task, worker=self.wp,
            worker_lat=-1.17, worker_lng=36.83,
        )
        self.model = MLModel.objects.create(
            name='disease_stub', task_type=ModelTaskType.DISEASE_DETECTION, crop='maize'
        )
        self.mv = ModelVersion.objects.create(
            model=self.model, version='0.0.1', labels=['healthy', 'blight', 'rust'],
            status=ModelStatus.ACTIVE,
        )
        self.job = InferenceJob.objects.create(
            submission=self.sub, model_version=self.mv, status='SUCCEEDED'
        )
        self.result = InferenceResult.objects.create(
            job=self.job,
            top_label='blight', top_confidence=0.86,
            predictions=[
                {'label': 'blight', 'confidence': 0.86},
                {'label': 'rust', 'confidence': 0.09},
            ],
        )
        AdvisoryTemplate.objects.create(
            slug='blight_maize_v1', category=AdvisoryCategory.DISEASE,
            trigger_label='blight', crop='maize',
            title='Maize blight detected',
            body='Apply fungicide within 3 days. Crop={{crop}} conf={{confidence}}.',
            priority=AdvisoryPriority.HIGH, severity=SeverityLevel.SEVERE,
            min_confidence=0.6, validity_days=14,
        )

    def test_generate_creates_advisory(self):
        advs, run = generate_for_inference(self.result, self.sub, crop='maize')
        self.assertEqual(len(advs), 1)
        self.assertEqual(advs[0].detected_label, 'blight')
        self.assertIn('maize', advs[0].body)
        self.assertIn('86%', advs[0].body)
        self.assertGreaterEqual(run.triggered_count, 1)

    def test_idempotent_no_duplicate(self):
        generate_for_inference(self.result, self.sub, crop='maize')
        advs, run = generate_for_inference(self.result, self.sub, crop='maize')
        self.assertEqual(len(advs), 0)
        self.assertGreaterEqual(run.skipped_count, 1)