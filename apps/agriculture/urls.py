from django.urls import path
from . import views

urlpatterns = [
    path('crops/', views.CropListView.as_view(), name='agri-crops'),
    path('crops/<slug:slug>/', views.CropDetailView.as_view(), name='agri-crop-detail'),
    path('locations/', views.LocationListView.as_view(), name='agri-locations'),
    path('seasons/', views.SeasonListView.as_view(), name='agri-seasons'),
    path('observations/', views.ObservationListView.as_view(), name='agri-observations'),
    path('bootstrap/', views.BootstrapView.as_view(), name='agri-bootstrap'),
]