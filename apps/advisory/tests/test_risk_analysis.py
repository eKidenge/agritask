import uuid
from django.test import TestCase
from django.contrib.auth import get_user_model

from apps.tasks.models import Task, TaskCategory
from apps.workers.models import WorkerProfile
from apps.submissions.models import Submission
from ..models import SeverityLevel
from ..risk_analysis import assess_submission


class RiskTests(TestCase):
    def setUp(self):
        User = get_user_model()
        farmer = User.objects.create_user(phone='+254722000001', password='x', role='FARMER')
        worker = User.objects.create_user(phone='+254722000002', password='x', role='WORKER')
        wp = WorkerProfile.objects.create(user=worker)
        cat = TaskCategory.objects.create(name='Scout', slug='scout')
        task = Task.objects.create(
            title='t', category=cat, created_by=farmer,
            reward_kes='10.00', assigned_to=wp, status='SUBMITTED',
            county='Nairobi',
        )
        self.sub = Submission.objects.create(
            client_uuid=uuid.uuid4(), task=task, worker=wp,
            worker_lat=-1.28, worker_lng=36.82,
        )

    def test_risk_low_when_no_advisories(self):
        r = assess_submission(self.sub, crop='maize')
        self.assertLess(r.score, 35)
        self.assertEqual(r.severity, SeverityLevel.LOW)