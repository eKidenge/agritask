from django.urls import path
from . import views

urlpatterns = [
    # My profile
    path('me/', views.WorkerProfileView.as_view(), name='workers-me'),

    # My skills
    path('me/skills/', views.WorkerSkillListCreateView.as_view(),
         name='workers-my-skills'),
    path('me/skills/<uuid:pk>/', views.WorkerSkillDetailView.as_view(),
         name='workers-my-skill-detail'),

    # My availability
    path('me/availability/', views.WorkerAvailabilityListCreateView.as_view(),
         name='workers-my-availability'),
    path('me/availability/<uuid:pk>/', views.WorkerAvailabilityDetailView.as_view(),
         name='workers-my-availability-detail'),

    # Public directory (workers)
    path('', views.WorkerDirectoryView.as_view(), name='workers-directory'),

    # Ratings
    path('<uuid:worker_id>/ratings/', views.WorkerRatingListView.as_view(),
         name='workers-ratings'),
    path('<uuid:worker_id>/ratings/submit/', views.WorkerRatingCreateView.as_view(),
         name='workers-rating-submit'),

    # Verification (verify | reject)
    path('<uuid:worker_id>/<str:action>/',
         views.WorkerVerificationActionView.as_view(),
         name='workers-verification-action'),
]