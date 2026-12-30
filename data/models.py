import uuid
from django.contrib.gis.db import models
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinLengthValidator

# Abstract base model shared by Limnolio models.
class BaseModel(models.Model):
    # Generate a UUID for each new record.
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    class Meta:
        abstract = True

# Extend Django’s user model with a UUID primary key and an optional slug.
class User(AbstractUser, BaseModel):
    # NULL allows multiple users to omit the slug while keeping assigned slugs unique.
    slug = models.SlugField(
        validators=[MinLengthValidator(2)],
        max_length=4,
        unique=True,
        blank=True,
        null=True,
    )


# Grant funding provider.
class GrantProvider(BaseModel):
    abbreviation = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=255, unique=True)

    def __str__(self):
        return self.abbreviation

# Research projects and their funding providers.
class Project(BaseModel):
    abbreviation = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=255)
    grant_provider = models.ForeignKey(
        GrantProvider,
        on_delete=models.PROTECT,
        related_name="projects",
    )
    code = models.CharField(max_length=100, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()

    def __str__(self):
        return self.name


# Sampling events linked to research projects.
class Sampling(BaseModel):
    project = models.ForeignKey(
        Project,
        on_delete=models.PROTECT,
        related_name="samplings",
        null=True,
        blank=True,
    )
    participants = models.ManyToManyField(
        User,
        related_name="samplings",
        blank=True,
    )
    sampling_date = models.DateField()
    reference_code = models.CharField(max_length=32, unique=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return self.reference_code