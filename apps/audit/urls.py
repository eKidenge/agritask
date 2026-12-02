from django.urls import path
from . import views

urlpatterns = [
    # Audit log reads
    path('', views.AuditLogListView.as_view(), name='audit-list'),
    path('<uuid:pk>/', views.AuditLogDetailView.as_view(), name='audit-detail'),
    path('trace/', views.AuditTraceView.as_view(), name='audit-trace'),
    path('by-request/<uuid:request_id>/',
         views.AuditByRequestView.as_view(), name='audit-by-request'),

    # Sensitive reads
    path('sensitive-reads/', views.SensitiveReadListView.as_view(), name='audit-sensitive-reads'),

    # Registry
    path('models/', views.AuditedModelListView.as_view(), name='audit-models'),
    path('models/<uuid:pk>/', views.AuditedModelDetailView.as_view(), name='audit-model-detail'),

    # Integrity
    path('verify-chain/', views.VerifyChainView.as_view(), name='audit-verify-chain'),

    # Dashboard
    path('summary/', views.AuditSummaryView.as_view(), name='audit-summary'),
]