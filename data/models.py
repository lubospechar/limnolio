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

# Classification of water bodies.
class WaterbodyType(BaseModel):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


# Water bodies and their geographical boundaries.
class Locality(BaseModel):
    # Original identifier from the source database.
    original_id = models.PositiveIntegerField(
        unique=True,
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255)
    waterbody_type = models.ForeignKey(
        WaterbodyType,
        on_delete=models.PROTECT,
        related_name="localities",
    )

    # Locality boundary in S-JTSK / Krovak East North.
    boundary = models.PolygonField(
        srid=5514,
        null=True,
        blank=True,
    )
    notes = models.TextField(blank=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Locality"
        verbose_name_plural = "Localities"


# Sample identification, sampling site and optional coordinates.
class Sample(BaseModel):
    original_id = models.PositiveIntegerField(unique=True)

    sampling = models.ForeignKey(
        Sampling,
        on_delete=models.PROTECT,
        related_name="samples",
    )

    locality = models.ForeignKey(
        Locality,
        on_delete=models.PROTECT,
        related_name="samples",
    )

    # Keep the full site name as recorded during sampling.
    sampling_site = models.CharField(max_length=255, blank=True)

    point = models.PointField(
        srid=5514,
        null=True,
        blank=True,
    )

    def __str__(self):
        return f"{self.original_id} - {self.sampling_site or self.locality}"

# Measured parameter and its unit of measurement.
class Parameter(BaseModel):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=32, blank=True)

    def __str__(self):
        return f"{self.name} [{self.unit}]" if self.unit else self.name


# One result per sample and parameter.
class Measurement(BaseModel):
    sample = models.ForeignKey(
        Sample,
        on_delete=models.PROTECT,
        related_name="measurements",
    )
    parameter = models.ForeignKey(
        Parameter,
        on_delete=models.PROTECT,
        related_name="measurements",
    )
    operator = models.CharField(
        max_length=1,
        choices=[("=", "="), ("<", "<"), (">", ">")],
        default="=",
    )
    value = models.FloatField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["sample", "parameter"],
                name="unique_sample_parameter",
            ),
            models.CheckConstraint(
                condition=models.Q(operator__in=["=", "<", ">"]),
                name="valid_measurement_operator",
            ),
        ]

    def __str__(self):
        return f"{self.sample} - {self.parameter} {self.operator} {self.value}"

# Saved form selections of individual users.
class Selection(BaseModel):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="selections",
    )
    # Selected form fields, stored under their form field names.
    data = models.JSONField()
    name = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name or str(self.id)

