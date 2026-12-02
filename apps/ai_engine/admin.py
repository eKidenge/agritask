from django.contrib import admin
from django.utils.html import format_html
from .models import (
    MLModel, ModelVersion, InferenceJob, InferenceResult,
    ConfidenceThreshold, ActiveLearningSample,
    ModelStatus, InferenceStatus, ALStatus,
)


class ModelVersionInline(admin.TabularInline):
    model = ModelVersion
    extra = 0
    fields = ('version', 'status', 'weights_path', 'input_shape', 'deployed_at')
    readonly_fields = ('deployed_at',)


class ConfidenceThresholdInline(admin.TabularInline):
    model = ConfidenceThreshold
    extra = 0
    fields = ('label', 'min_confidence', 'min_top2_gap')


@admin.register(MLModel)
class MLModelAdmin(admin.ModelAdmin):
    list_display = ('name', 'task_type', 'crop', 'is_active', 'active_version_badge', 'created_at')
    list_filter = ('task_type', 'is_active', 'crop')
    search_fields = ('name', 'description')
    readonly_fields = ('id', 'created_at', 'updated_at')
    inlines = [ModelVersionInline, ConfidenceThresholdInline]

    def active_version_badge(self, obj):
        v = obj.active_version()
        if not v:
            return format_html('<span style="color:#999;">—</span>')
        return format_html(
            '<span style="background:#16a34a;color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>', v.version
        )
    active_version_badge.short_description = 'Active version'


@admin.register(ModelVersion)
class ModelVersionAdmin(admin.ModelAdmin):
    list_display = ('model', 'version', 'status_badge', 'deployed_at', 'created_at')
    list_filter = ('status', 'model__task_type', 'model')
    search_fields = ('model__name', 'version', 'weights_sha256')
    readonly_fields = ('id', 'deployed_at', 'created_at', 'updated_at')
    actions = ['activate_versions', 'archive_versions']

    def status_badge(self, obj):
        colors = {
            ModelStatus.STAGING: '#f59e0b',
            ModelStatus.ACTIVE: '#16a34a',
            ModelStatus.ARCHIVED: '#6b7280',
            ModelStatus.FAILED: '#dc2626',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'

    @admin.action(description='Activate selected versions')
    def activate_versions(self, request, queryset):
        for mv in queryset:
            mv.activate()
        self.message_user(request, f'{queryset.count()} version(s) activated.')

    @admin.action(description='Archive selected versions')
    def archive_versions(self, request, queryset):
        n = queryset.update(status=ModelStatus.ARCHIVED)
        self.message_user(request, f'{n} version(s) archived.')


class InferenceResultInline(admin.StackedInline):
    model = InferenceResult
    extra = 0
    can_delete = False
    readonly_fields = ('top_label', 'top_confidence', 'predictions', 'raw_output', 'latency_ms', 'created_at')


@admin.register(InferenceJob)
class InferenceJobAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'submission_id', 'model_name', 'model_version_label',
        'status_badge', 'queued_at', 'finished_at',
    )
    list_filter = ('status', 'model_version__model__task_type')
    search_fields = ('id', 'submission__id', 'model_version__model__name', 'model_version__version')
    readonly_fields = (
        'id', 'queued_at', 'started_at', 'finished_at', 'error_message', 'celery_task_id',
    )
    inlines = [InferenceResultInline]
    list_select_related = ('submission', 'model_version__model')

    def status_badge(self, obj):
        colors = {
            InferenceStatus.QUEUED: '#999',
            InferenceStatus.RUNNING: '#3b82f6',
            InferenceStatus.SUCCEEDED: '#16a34a',
            InferenceStatus.FAILED: '#dc2626',
            InferenceStatus.SKIPPED: '#6b7280',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'

    def model_name(self, obj):
        return obj.model_version.model.name
    model_name.short_description = 'Model'

    def model_version_label(self, obj):
        return obj.model_version.version
    model_version_label.short_description = 'Version'


@admin.register(InferenceResult)
class InferenceResultAdmin(admin.ModelAdmin):
    list_display = ('id', 'job', 'top_label', 'top_confidence', 'latency_ms', 'created_at')
    list_filter = ('top_label',)
    search_fields = ('job__id', 'top_label')
    readonly_fields = ('id', 'job', 'top_label', 'top_confidence', 'predictions', 'raw_output', 'latency_ms', 'created_at')


@admin.register(ConfidenceThreshold)
class ConfidenceThresholdAdmin(admin.ModelAdmin):
    list_display = ('model', 'label', 'min_confidence', 'min_top2_gap', 'updated_at')
    list_filter = ('model__task_type', 'model')
    search_fields = ('model__name', 'label')


@admin.register(ActiveLearningSample)
class ActiveLearningSampleAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'submission_id', 'model_name', 'model_version_label',
        'reason', 'status_badge', 'suggested_label', 'suggested_confidence',
        'true_label', 'created_at',
    )
    list_filter = ('status', 'reason', 'model_version__model__task_type')
    search_fields = ('id', 'submission__id', 'suggested_label', 'true_label')
    readonly_fields = ('id', 'created_at', 'labeled_at', 'labeled_by')
    actions = ['mark_rejected']

    def model_name(self, obj):
        return obj.model_version.model.name
    model_name.short_description = 'Model'

    def model_version_label(self, obj):
        return obj.model_version.version
    model_version_label.short_description = 'Version'

    def status_badge(self, obj):
        colors = {
            ALStatus.PENDING: '#f59e0b',
            ALStatus.LABELED: '#16a34a',
            ALStatus.REJECTED: '#dc2626',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'

    @admin.action(description='Mark selected as REJECTED')
    def mark_rejected(self, request, queryset):
        n = queryset.update(status=ALStatus.REJECTED)
        self.message_user(request, f'{n} sample(s) rejected.')