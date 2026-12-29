from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    slug_fieldset = ((None, {"fields": ("slug",)}),)
    list_display = UserAdmin.list_display + ("slug",)
    fieldsets = UserAdmin.fieldsets + slug_fieldset
    add_fieldsets = UserAdmin.add_fieldsets + slug_fieldset

    prepopulated_fields = {"slug": ("username",)}