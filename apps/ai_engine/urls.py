from django.urls import path
from . import views

urlpatterns = [
    # Model registry
    path('models/', views.MLModelListCreateView.as_view(), name='ai-models'),
    path('models/<uuid:pk>/', views.MLModelDetailView.as_view(), name='ai-model-detail'),
    path('models/<uuid:model_id>/versions/', views.ModelVersionListCreateView.as_view(), name='ai-model-versions'),
    path('versions/<uuid:pk>/activate/', views.ModelVersionActivateView.as_view(), name='ai-version-activate'),

    # Inference
    path('jobs/', views.InferenceJobListCreateView.as_view(), name='ai-jobs'),
    path('jobs/<uuid:pk>/', views.InferenceJobDetailView.as_view(), name='ai-job-detail'),
    path('jobs/<uuid:pk>/run/', views.InferenceRunNowView.as_view(), name='ai-job-run'),

    # Thresholds
    path('thresholds/', views.ConfidenceThresholdListCreateView.as_view(), name='ai-thresholds'),
    path('thresholds/<uuid:pk>/', views.ConfidenceThresholdDetailView.as_view(), name='ai-threshold-detail'),

    # Active learning
    path('active-learning/', views.ActiveLearningListView.as_view(), name='ai-al-list'),
    path('active-learning/stats/', views.ActiveLearningStatsView.as_view(), name='ai-al-stats'),
    path('active-learning/<uuid:pk>/label/', views.ActiveLearningLabelView.as_view(), name='ai-al-label'),
]