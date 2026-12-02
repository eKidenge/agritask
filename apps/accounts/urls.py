from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from . import views

urlpatterns = [
    path('register/', views.RegisterView.as_view(), name='register'),
    path('login/', views.LoginView.as_view(), name='login'),
    path('logout/', views.LogoutView.as_view(), name='logout'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token-refresh'),
    path('profile/', views.ProfileView.as_view(), name='profile'),
    path('sessions/', views.SessionListView.as_view(), name='sessions'),
    path('sessions/<uuid:session_id>/revoke/', views.RevokeSessionView.as_view(), name='revoke-session'),
    # admin
    path('admin/users/', views.AdminUserListView.as_view(), name='admin-users'),
    path('admin/users/<uuid:user_id>/toggle/', views.AdminUserToggleView.as_view(), name='admin-toggle-user'),
]