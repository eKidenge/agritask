from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from .models import User, UserSession, Role


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """
    Custom admin for the phone-based User model.
    Django's default UserAdmin assumes username/email; we adapt it to phone.
    """
    ordering = ('-date_joined',)
    list_display = (
        'phone', 'full_name', 'role', 'is_active',
        'is_phone_verified', 'is_staff', 'date_joined',
    )
    list_filter = ('role', 'is_active', 'is_staff', 'is_superuser', 'is_phone_verified')
    search_fields = ('phone', 'full_name', 'email')
    readonly_fields = ('id', 'date_joined', 'updated_at', 'last_login', 'last_login_ip')

    fieldsets = (
        (None, {'fields': ('phone', 'password')}),
        (_('Personal info'), {'fields': ('full_name', 'email')}),
        (_('Role & permissions'), {
            'fields': (
                'role', 'is_active', 'is_staff', 'is_superuser',
                'is_phone_verified', 'groups', 'user_permissions',
            ),
        }),
        (_('Important dates'), {'fields': ('last_login', 'last_login_ip', 'date_joined', 'updated_at')}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': (
                'phone', 'full_name', 'role',
                'password1', 'password2',
                'is_active', 'is_staff', 'is_superuser',
            ),
        }),
    )


@admin.register(UserSession)
class UserSessionAdmin(admin.ModelAdmin):
    list_display = ('user', 'device_info', 'ip_address', 'is_active', 'created_at', 'revoked_at')
    list_filter = ('is_active',)
    search_fields = ('user__phone', 'refresh_token_jti', 'ip_address')
    readonly_fields = ('id', 'refresh_token_jti', 'created_at', 'revoked_at')

    actions = ['revoke_sessions']

    @admin.action(description='Revoke selected sessions')
    def revoke_sessions(self, request, queryset):
        from django.utils import timezone
        updated = queryset.update(is_active=False, revoked_at=timezone.now())
        self.message_user(request, f'{updated} session(s) revoked.')


# Optional: make Role browsable in admin (it's a TextChoices, not a model,
# so it doesn't need registration — this comment is here so you don't
# try to register it and get a "not a model" error.)