from django.contrib import admin

from ohmg.georeference.models import (
    GCP,
    GCPGroup,
    GeorefSession,
    Job,
    PrepSession,
    SessionLock,
)


class GCPAdmin(admin.ModelAdmin):
    readonly_fields = ("last_modified",)
    list_display = ("id", "gcp_group")
    raw_id_fields = ("gcp_group",)


class GCPGroupAdmin(admin.ModelAdmin):
    raw_id_fields = ("region2",)


admin.site.register(GCP, GCPAdmin)
admin.site.register(GCPGroup, GCPGroupAdmin)


class SessionAdmin(admin.ModelAdmin):
    raw_id_fields = ("doc2", "reg2", "lyr2")
    readonly_fields = ("map", "date_created", "date_modified", "date_run")
    list_display = [
        "__str__",
        "user",
        "stage",
        "status",
        "note",
        "date_created",
        "date_modified",
        "date_run",
    ]
    list_filter = ("stage",)


class PrepSessionAdmin(SessionAdmin):
    exclude = ("type",)


class GeorefSessionAdmin(SessionAdmin):
    exclude = ("type",)


admin.site.register(PrepSession, PrepSessionAdmin)
admin.site.register(GeorefSession, GeorefSessionAdmin)


class SessionLockAdmin(admin.ModelAdmin):
    raw_id_fields = ["session"]


admin.site.register(SessionLock, SessionLockAdmin)


@admin.action(description="Enqueue selected jobs")
def enqueue_job(modeladmin, request, queryset):
    for obj in queryset.all():
        obj.enqueue()


class JobAdmin(admin.ModelAdmin):
    readonly_fields = (
        "stage",
        "date_created",
        "date_queued",
        "date_started",
        "date_ended",
        "run_duration",
    )
    list_display = (
        "target",
        "operation",
        "stage",
        "date_created",
        "date_queued",
        "date_started",
        "date_ended",
        "message",
        "run_duration",
    )
    list_filter = ("operation", "stage", "map")
    actions = [enqueue_job]


admin.site.register(Job, JobAdmin)
