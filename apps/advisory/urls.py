from django.urls import path
from . import views

urlpatterns = [
    # Content library
    path('templates/', views.AdvisoryTemplateListCreateView.as_view(), name='advisory-templates'),
    path('templates/<uuid:pk>/', views.AdvisoryTemplateDetailView.as_view(), name='advisory-template-detail'),
    path('templates/<uuid:pk>/translations/', views.AdvisoryTranslationListCreateView.as_view(), name='advisory-template-translations'),

    # Generation
    path('generate/', views.GenerateAdvisoryView.as_view(), name='advisory-generate'),

    # Advisories
    path('', views.AdvisoryListView.as_view(), name='advisory-list'),
    path('<uuid:pk>/', views.AdvisoryDetailView.as_view(), name='advisory-detail'),
    path('<uuid:pk>/deliver/', views.AdvisoryDeliverView.as_view(), name='advisory-deliver'),
    path('<uuid:pk>/actioned/', views.AdvisoryActionedView.as_view(), name='advisory-actioned'),
    path('<uuid:pk>/dismiss/', views.AdvisoryDismissView.as_view(), name='advisory-dismiss'),
    path('<uuid:pk>/feedback/', views.AdvisoryFeedbackView.as_view(), name='advisory-feedback'),

    # Verdict
    path('submissions/<uuid:pk>/verdict/', views.SubmissionVerdictView.as_view(), name='advisory-verdict'),

    # Risk
    path('risk/', views.RiskAssessmentListView.as_view(), name='advisory-risk'),
    path('risk/<uuid:pk>/', views.RiskAssessmentDetailView.as_view(), name='advisory-risk-detail'),

    # Weather
    path('weather/', views.WeatherForecastView.as_view(), name='advisory-weather'),
    path('weather/county/<str:county>/', views.WeatherByCountyView.as_view(), name='advisory-weather-county'),

    # Audit
    path('runs/', views.GenerationRunListView.as_view(), name='advisory-runs'),
]