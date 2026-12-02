from django.urls import path
from . import views

urlpatterns = [
    path('me/', views.MyProfileView.as_view(), name='farmer-me'),
    path('farms/', views.FarmListCreateView.as_view(), name='farmer-farms'),
    path('farms/<uuid:pk>/', views.FarmDetailView.as_view(), name='farmer-farm-detail'),
    path('profiles/<uuid:pk>/verify/', views.VerifyFarmerView.as_view(),
         name='farmer-verify'),
]