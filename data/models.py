import uuid
from django.contrib.gis.db import models
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinLengthValidator


class BaseModel(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    class Meta:
        abstract = True


class User(AbstractUser, BaseModel):
    slug = models.SlugField(
        validators=[MinLengthValidator(2)],
        max_length=4,
        unique=True,
        blank=True,
        null=True,
    )
