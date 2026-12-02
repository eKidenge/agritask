import uuid
from django.test import TestCase
from django.contrib.auth import get_user_model

from apps.submissions.models import Submission
from apps.tasks.models import Task, TaskCategory

from ..models import MLModel, ModelVersion, ModelTaskType, InferenceStatus
from ..services import ensure_model, create_version, run_inference_now


class InferenceFlowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.farmer = User.objects.create_user(phone='+254700000001', password='x', role='FARMER')
        self.worker = User.objects.create_user(phone='+254700000002', password='x', role='WORKER')
        from apps.workers.models import WorkerProfile
        self.worker_profile = WorkerProfile.objects.create(user=self.worker)
        self.cat = TaskCategory.objects.create(name='Scout', slug='scout')
        self.task = Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='10.00', assigned_to=self.worker_profile, status='ASSIGNED',
        )
        self.sub = Submission.objects.create(
            client_uuid=uuid.uuid4(), task=self.task, worker=self.worker_profile,
        )
        m = ensure_model('disease_stub', ModelTaskType.DISEASE_DETECTION, crop='maize')
        self.mv = create_version(m, '0.0.1', labels=['healthy', 'blight', 'rust'])
        self.mv.activate()

    def test_run_inference_now_succeeds(self):
        out = run_inference_now(self.sub, task_type=ModelTaskType.DISEASE_DETECTION, crop='maize')
        self.assertNotIn('error', out)
        self.assertEqual(out['status'], InferenceStatus.SUCCEEDED)
        self.assertTrue(out['predictions'])