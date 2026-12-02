from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model

from ..models import (
    NotificationTemplate, Notification, Channel, EventType, NotificationStatus,
)
from ..services import dispatch


@override_settings(NOTIFICATIONS_SKIP_SMS=True, NOTIFICATIONS_SKIP_PUSH=True)
class DispatchTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u = User.objects.create_user(
            phone='+254755000001', password='x', role='WORKER',
            email='worker@agritask.local',
        )
        NotificationTemplate.objects.create(
            event_type=EventType.TASK_ASSIGNED, channel=Channel.IN_APP,
            language='en', title='Task assigned', body='Task {{title}} assigned to you.',
        )
        NotificationTemplate.objects.create(
            event_type=EventType.TASK_ASSIGNED, channel=Channel.SMS,
            language='en', body='AgriTask: task {{title}} assigned. Open app.',
        )

    def test_dispatch_creates_notifications_per_channel(self):
        created = dispatch(
            event_type=EventType.TASK_ASSIGNED,
            context={'title': 'Maize scout', 'context_type': 'task', 'context_id': 'abc'},
            recipients=[self.u],
        )
        self.assertGreaterEqual(len(created), 2)  # IN_APP + SMS (per default channels)
        self.assertTrue(
            Notification.objects.filter(user=self.u, event_type=EventType.TASK_ASSIGNED,
                                        channel=Channel.IN_APP).exists()
        )
        # In-app delivered immediately
        in_app = Notification.objects.get(user=self.u, channel=Channel.IN_APP)
        self.assertEqual(in_app.status, NotificationStatus.DELIVERED)

    def test_dispatch_is_idempotent(self):
        for _ in range(3):
            dispatch(
                event_type=EventType.TASK_ASSIGNED,
                context={'title': 'Maize scout'},
                recipients=[self.u],
                dedup_suffix='task-123',
            )
        # Only one row per channel despite 3 calls
        self.assertEqual(
            Notification.objects.filter(user=self.u, event_type=EventType.TASK_ASSIGNED,
                                        channel=Channel.IN_APP).count(),
            1,
        )