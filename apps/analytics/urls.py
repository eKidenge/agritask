from django.urls import path
from . import views

urlpatterns = [
    # Reads
    path('trend/', views.TrendView.as_view(), name='ana-trend'),
    path('totals/', views.TotalsView.as_view(), name='ana-totals'),
    path('categories/top/', views.TopCategoriesView.as_view(), name='ana-top-cats'),

    # Dashboards
    path('dashboards/admin/', views.AdminOverviewView.as_view(), name='ana-admin-dash'),
    path('dashboards/worker/<uuid:worker_id>/',
         views.WorkerSummaryView.as_view(), name='ana-worker-dash'),
    path('dashboards/farmer/<uuid:farmer_id>/',
         views.FarmerSummaryView.as_view(), name='ana-farmer-dash'),

    # Snapshots
    path('snapshots/', views.EntitySnapshotListView.as_view(), name='ana-snapshots'),
    path('snapshots/refresh/', views.RefreshSnapshotView.as_view(), name='ana-snap-refresh'),

    # Admin
    path('admin/backfill/', views.BackfillView.as_view(), name='ana-backfill'),
    path('reports/', views.ReportDefinitionListCreateView.as_view(), name='ana-reports'),
    path('reports/run/', views.RunReportView.as_view(), name='ana-reports-run'),
    path('reports/runs/', views.ReportRunListView.as_view(), name='ana-report-runs'),
    path('events/', views.EventListView.as_view(), name='ana-events'),
]