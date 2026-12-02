from django.urls import path
from . import views

urlpatterns = [
    # Categories
    path('categories/', views.TaskCategoryListCreateView.as_view(), name='task-categories'),

    # CRUD
    path('', views.TaskListCreateView.as_view(), name='tasks'),
    path('me/assigned/', views.MyAssignedTasksView.as_view(), name='tasks-me-assigned'),
    path('<uuid:pk>/', views.TaskDetailView.as_view(), name='task-detail'),

    # Lifecycle
    path('<uuid:pk>/publish/', views.TaskPublishView.as_view(), name='task-publish'),
    path('<uuid:pk>/claim/', views.TaskClaimView.as_view(), name='task-claim'),
    path('<uuid:pk>/start/', views.TaskStartView.as_view(), name='task-start'),
    path('<uuid:pk>/submit/', views.TaskSubmitView.as_view(), name='task-submit'),
    path('<uuid:pk>/approve/', views.TaskApproveView.as_view(), name='task-approve'),
    path('<uuid:pk>/reject/', views.TaskRejectView.as_view(), name='task-reject'),
    path('<uuid:pk>/mark-paid/', views.TaskMarkPaidView.as_view(), name='task-mark-paid'),
    path('<uuid:pk>/cancel/', views.TaskCancelView.as_view(), name='task-cancel'),

    # Requirements + history
    path('<uuid:pk>/requirements/', views.TaskRequirementView.as_view(), name='task-requirements'),
    path('<uuid:pk>/requirements/<uuid:req_id>/', views.TaskRequirementView.as_view(), name='task-requirement-delete'),
    path('<uuid:pk>/history/', views.TaskAssignmentHistoryView.as_view(), name='task-history'),
]