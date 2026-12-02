from django.contrib import admin
from django.utils.html import format_html
from .models import (
    TaskCategory, Task, TaskRequirement, TaskAssignment, TaskStatus,
)


@admin.register(TaskCategory)
class TaskCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_active', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}


class TaskRequirementInline(admin.TabularInline):
    model = TaskRequirement
    extra = 0


class TaskAssignmentInline(admin.TabularInline):
    model = TaskAssignment
    extra = 0
    readonly_fields = ('assigned_at',)
    can_delete = False


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'category', 'status_badge', 'priority',
        'reward_kes', 'county', 'assigned_to_phone', 'created_by_phone', 'created_at',
    )
    list_filter = ('status', 'priority', 'category', 'county')
    search_fields = ('title', 'description', 'county', 'ward', 'village')
    readonly_fields = (
        'id', 'published_at', 'started_at', 'submitted_at', 'reviewed_at',
        'approved_at', 'paid_at', 'completed_at', 'created_at', 'updated_at',
    )
    inlines = [TaskRequirementInline, TaskAssignmentInline]
    list_select_related = ('category', 'created_by', 'assigned_to__user')

    fieldsets = (
        (None, {'fields': ('id', 'title', 'description', 'category', 'created_by')}),
        ('Location', {'fields': (
            'latitude', 'longitude', 'county', 'ward', 'village', 'geofence_radius_m',
        )}),
        ('Reward', {'fields': ('reward_kes', 'estimated_minutes', 'priority')}),
        ('Scheduling', {'fields': ('available_from', 'due_at')}),
        ('Lifecycle', {'fields': (
            'status', 'rejection_reason', 'assigned_to', 'assigned_at',
        )}),
        ('Timestamps', {'fields': (
            'published_at', 'started_at', 'submitted_at', 'reviewed_at',
            'approved_at', 'paid_at', 'completed_at', 'created_at', 'updated_at',
        )}),
    )

    actions = ['action_publish', 'action_mark_paid', 'action_cancel']

    def status_badge(self, obj):
        colors = {
            TaskStatus.DRAFT: '#999',
            TaskStatus.AVAILABLE: '#3b82f6',
            TaskStatus.ASSIGNED: '#f59e0b',
            TaskStatus.IN_PROGRESS: '#8b5cf6',
            TaskStatus.SUBMITTED: '#06b6d4',
            TaskStatus.UNDER_REVIEW: '#eab308',
            TaskStatus.APPROVED: '#22c55e',
            TaskStatus.PAYMENT_PENDING: '#f97316',
            TaskStatus.PAID: '#16a34a',
            TaskStatus.COMPLETED: '#15803d',
            TaskStatus.REJECTED: '#dc2626',
            TaskStatus.CANCELLED: '#6b7280',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'

    def assigned_to_phone(self, obj):
        return obj.assigned_to.user.phone if obj.assigned_to else '—'
    assigned_to_phone.short_description = 'Assigned to'

    def created_by_phone(self, obj):
        return obj.created_by.phone
    created_by_phone.short_description = 'Created by'

    @admin.action(description='Publish selected DRAFT tasks')
    def action_publish(self, request, queryset):
        n = 0
        for t in queryset.filter(status=TaskStatus.DRAFT):
            t.transition_to(TaskStatus.PUBLISHED)
            t.transition_to(TaskStatus.AVAILABLE)
            n += 1
        self.message_user(request, f'{n} task(s) published.')

    @admin.action(description='Mark selected PAYMENT_PENDING tasks as PAID')
    def action_mark_paid(self, request, queryset):
        n = 0
        for t in queryset.filter(status=TaskStatus.PAYMENT_PENDING):
            t.transition_to(TaskStatus.PAID)
            t.transition_to(TaskStatus.COMPLETED)
            n += 1
        self.message_user(request, f'{n} task(s) marked paid.')

    @admin.action(description='Cancel selected tasks')
    def action_cancel(self, request, queryset):
        n = 0
        for t in queryset.exclude(status__in=[
            TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.PAID,
        ]):
            t.transition_to(TaskStatus.CANCELLED)
            n += 1
        self.message_user(request, f'{n} task(s) cancelled.')


@admin.register(TaskRequirement)
class TaskRequirementAdmin(admin.ModelAdmin):
    list_display = ('task', 'requirement_type', 'value', 'is_mandatory')
    list_filter = ('requirement_type', 'is_mandatory')
    search_fields = ('task__title', 'value')


@admin.register(TaskAssignment)
class TaskAssignmentAdmin(admin.ModelAdmin):
    list_display = ('task', 'worker', 'assigned_by', 'assigned_at', 'unassigned_at')
    list_filter = ('assigned_at',)
    search_fields = ('task__title', 'worker__user__phone')
    readonly_fields = ('assigned_at',)