from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, GrantProvider, Project, Sampling


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    slug_fieldset = ((None, {"fields": ("slug",)}),)
    list_display = UserAdmin.list_display + ("slug",)
    fieldsets = UserAdmin.fieldsets + slug_fieldset
    add_fieldsets = UserAdmin.add_fieldsets + slug_fieldset

    prepopulated_fields = {"slug": ("username",)}


@admin.register(GrantProvider)
class GrantProviderAdmin(admin.ModelAdmin):
    list_display= ("abbreviation", "name")

@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = (
        "abbreviation",
        "name",
        "grant_provider",
        "code",
        "start_date",
        "end_date",
    )


@admin.register(Sampling)
class SamplingAdmin(admin.ModelAdmin):
    list_display = ("reference_code", "sampling_date", "project")
    search_fields = ("reference_code",)
    list_filter = ("project",)