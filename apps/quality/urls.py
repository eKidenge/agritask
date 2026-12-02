from django.urls import path
from . import views

urlpatterns = [
    path('<uuid:submission_id>/', views.SubmissionQualityReportView.as_view(), name='quality-report'),
    path('<uuid:submission_id>/checks/', views.SubmissionQualityChecksView.as_view(), name='quality-checks'),
    path('<uuid:submission_id>/review/', views.QualityReviewCreateView.as_view(), name='quality-review'),
    path('rules/', views.QualityRuleListCreateView.as_view(), name='quality-rules'),
    path('rules/<uuid:pk>/', views.QualityRuleDetailView.as_view(), name='quality-rule-detail'),
    path('dashboard/', views.QualityDashboardView.as_view(), name='quality-dashboard'),
]