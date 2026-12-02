from django.urls import path
from . import views

urlpatterns = [
    # Templates (admin)
    path('templates/', views.NotificationTemplateListCreateView.as_view(), name='notif-templates'),
    path('templates/<uuid:pk>/', views.NotificationTemplateDetailView.as_view(), name='notif-template-detail'),

    # My inbox
    path('', views.MyNotificationsListView.as_view(), name='notif-list'),
    path('unread/', views.MyUnreadInAppView.as_view(), name='notif-unread'),
    path('<uuid:pk>/', views.NotificationDetailView.as_view(), name='notif-detail'),
    path('<uuid:pk>/mark/', views.NotificationMarkView.as_view(), name='notif-mark'),

    # Preferences
    path('preferences/', views.MyPreferencesView.as_view(), name='notif-prefs'),
    path('quiet-hours/', views.MyQuietHoursView.as_view(), name='notif-quiet-hours'),
    path('digest/preference/', views.MyDigestPreferenceView.as_view(), name='notif-digest-pref'),

    # Devices
    path('devices/register/', views.RegisterDeviceTokenView.as_view(), name='notif-device-register'),
    path('devices/', views.MyDeviceTokensView.as_view(), name='notif-devices'),
    path('devices/<uuid:pk>/deactivate/', views.DeactivateDeviceTokenView.as_view(), name='notif-device-deactivate'),

    # Admin
    path('admin/dispatch/', views.AdminDispatchView.as_view(), name='notif-admin-dispatch'),
    path('admin/queue/flush/', views.AdminFlushQueueView.as_view(), name='notif-admin-flush'),
    path('admin/retry/', views.AdminRetryFailedView.as_view(), name='notif-admin-retry'),
    path('admin/digest/run/', views.AdminRunDigestView.as_view(), name='notif-admin-digest'),
    path('admin/all/', views.AdminNotificationListView.as_view(), name='notif-admin-all'),
    path('admin/default-channels/<str:event_type>/', views.AdminTemplateFromEventView.as_view(), name='notif-admin-channels'),
]