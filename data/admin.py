from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.gis.admin import GISModelAdmin


from .models import User, GrantProvider, Project, Sampling, Locality, WaterbodyType, Sample, Parameter, Measurement

class MeasurementInline(admin.TabularInline):
    model = Measurement
    fields = ("parameter", "operator", "value")
    extra = 0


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


@admin.register(WaterbodyType)
class WaterbodyTypeAdmin(admin.ModelAdmin):
    list_display = ("name",)


@admin.register(Locality)
class LocalityAdmin(GISModelAdmin):
    list_display = ("name", "waterbody_type", "original_id")

    gis_widget_kwargs = {
        "attrs": {
            "default_lon": 15.5,
            "default_lat": 49.8,
            "default_zoom": 6.8,
        }
    }

@admin.register(Parameter)
class ParameterAdmin(admin.ModelAdmin):
    list_display = ("name", "unit", "description")


@admin.register(Sample)
class SampleAdmin(GISModelAdmin):
    list_display = ("original_id", "sampling", "locality", "sampling_site")
    inlines = (MeasurementInline,)
    gis_widget_kwargs = {
        "attrs": {
            "default_lon": 15.5,
            "default_lat": 49.8,
            "default_zoom": 6.8,
        }
    }




