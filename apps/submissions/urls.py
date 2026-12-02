from django.urls import path
from . import views

urlpatterns = [
    path('', views.SubmissionListCreateView.as_view(), name='submissions'),
    path('sync/', views.SubmissionOfflineSyncView.as_view(), name='submissions-sync'),
    path('<uuid:pk>/', views.SubmissionDetailView.as_view(), name='submission-detail'),
    path('<uuid:pk>/files/', views.SubmissionFileUploadView.as_view(), name='submission-files'),
    path('<uuid:pk>/files/<uuid:file_id>/', views.SubmissionFileDeleteView.as_view(), name='submission-file-delete'),
    path('<uuid:pk>/review/', views.SubmissionReviewView.as_view(), name='submission-review'),
]