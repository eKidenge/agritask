from django.urls import path
from . import views

urlpatterns = [
    # Consent
    path('consent/me/', views.MyConsentView.as_view(), name='ds-consent-me'),
    path('consent/revoke/', views.RevokeConsentView.as_view(), name='ds-consent-revoke'),
    path('consent/matrix/', views.ConsentMatrixView.as_view(), name='ds-consent-matrix'),

    # Datasets
    path('', views.DatasetListView.as_view(), name='ds-list'),
    path('<slug:slug>/', views.DatasetDetailView.as_view(), name='ds-detail'),
    path('<slug:slug>/build/', views.BuildVersionView.as_view(), name='ds-build'),

    # Versions
    path('versions/<uuid:pk>/', views.VersionDetailView.as_view(), name='ds-version'),
    path('versions/<uuid:pk>/freeze/', views.FreezeVersionView.as_view(), name='ds-version-freeze'),

    # Exports
    path('versions/<uuid:pk>/exports/', views.RequestExportView.as_view(), name='ds-request-export'),
    path('exports/', views.MyExportsView.as_view(), name='ds-my-exports'),
    path('exports/<uuid:pk>/', views.ExportDetailView.as_view(), name='ds-export-detail'),
    path('exports/<uuid:pk>/download/', views.ExportDownloadView.as_view(), name='ds-export-download'),

    # Access log
    path('access-log/', views.AccessLogListView.as_view(), name='ds-access-log'),
]