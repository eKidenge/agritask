from django.contrib import admin
from .models import WorkerProfile, WorkerSkill, WorkerRating, WorkerAvailability


class WorkerSkillInline(admin.TabularInline):
    model = WorkerSkill
    extra = 1
    autocomplete_fields = []


class WorkerAvailabilityInline(admin.TabularInline):
    model = WorkerAvailability
    extra = 1


@admin.register(WorkerProfile)
class WorkerProfileAdmin(admin.ModelAdmin):
    list_display = (
        'phone', 'county', 'ward', 'verification_status',
        'rating_avg', 'tasks_completed', 'is_available',
    )
    list_filter = ('verification_status', 'is_available', 'county')
    search_fields = ('user__phone', 'user__full_name', 'village', 'ward', 'county')
    readonly_fields = (
        'rating_avg', 'rating_count', 'tasks_completed',
        'tasks_rejected', 'total_earned_kes', 'created_at', 'updated_at',
    )
    inlines = [WorkerSkillInline, WorkerAvailabilityInline]

    def phone(self, obj):
        return obj.user.phone
    phone.short_description = 'Phone'


@admin.register(WorkerSkill)
class WorkerSkillAdmin(admin.ModelAdmin):
    list_display = ('worker', 'category', 'proficiency', 'is_verified', 'years_experience')
    list_filter = ('category', 'proficiency', 'is_verified')
    search_fields = ('worker__user__phone',)


@admin.register(WorkerRating)
class WorkerRatingAdmin(admin.ModelAdmin):
    list_display = ('worker', 'rater', 'score', 'task_id', 'created_at')
    list_filter = ('score',)
    search_fields = ('worker__user__phone', 'rater__phone')


@admin.register(WorkerAvailability)
class WorkerAvailabilityAdmin(admin.ModelAdmin):
    list_display = ('worker', 'day_of_week', 'start_time', 'end_time', 'is_active')
    list_filter = ('day_of_week', 'is_active')
    search_fields = ('worker__user__phone',)