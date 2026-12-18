import logging
import urllib.parse
from typing import TYPE_CHECKING, Iterable

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.contrib.gis.db import models
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.contrib.postgres.fields import ArrayField
from django.utils.functional import cached_property
from django.utils.safestring import mark_safe

from ..storages import get_file_url
from ..utils import full_reverse
from ..utils.services import make_ohm_url, make_tilejson, make_titiler_wms_url, make_titiler_xyz_url

if TYPE_CHECKING:
    from .layer import Layer
# from .map import Map

logger = logging.getLogger(__name__)


class LayerSetCategory(models.Model):
    class Meta:
        verbose_name_plural = "Layer Set Categories"

    slug = models.CharField(max_length=50)
    description = models.CharField(max_length=200, null=True, blank=True)
    display_name = models.CharField(max_length=50)

    def __str__(self):
        return self.display_name if self.display_name else self.slug


class LayerSet(models.Model):
    class Meta:
        verbose_name_plural = "Layer Sets"

    map = models.ForeignKey(
        "core.Map",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
    )
    category = models.ForeignKey(
        LayerSetCategory,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
    )
    mosaic_geotiff = models.FileField(
        upload_to="mosaics",
        null=True,
        blank=True,
        max_length=255,
    )
    mosaic_json = models.FileField(
        upload_to="mosaics",
        null=True,
        blank=True,
        max_length=255,
    )
    extent = ArrayField(
        models.FloatField(),
        size=4,
        null=True,
        blank=True,
    )
    xyz_tiles_prefix = models.CharField(
        max_length=200,
        blank=True,
        null=True,
    )
    multimask_date = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return f"{self.map} - {self.category}"

    def layer_display_list(self):
        """For display in the admin interface only."""
        li = [
            f"<li><a href='/admin/core/layer/{i.pk}/change'>{i}</a></li>" for i in self.get_layers()
        ]
        return mark_safe("<ul>" + "".join(li) + "</ul>")

    layer_display_list.short_description = "Layers"

    def get_layers(self) -> Iterable["Layer"]:
        return self.layer_set.all()

    def get_latest_cog_job(self):
        from ohmg.georeference.models import Job

        ct = ContentType.objects.get_for_model(self)
        job = (
            Job.objects.filter(operation="layerset_to_cog", target_type=ct, target_id=self.pk)
            .order_by("-date_queued")
            .first()
        )
        return job

    def get_latest_xyz_job(self):
        from ohmg.georeference.models import Job

        ct = ContentType.objects.get_for_model(self)
        job = (
            Job.objects.filter(operation="layerset_to_xyz", target_type=ct, target_id=self.pk)
            .order_by("-date_queued")
            .first()
        )
        return job

    def as_iiif_annotation_page(self, trim: bool = True):
        return {
            "id": full_reverse("iiif_canvas_view", args=(self.map.pk, self.category.slug)),
            "type": "AnnotationPage",
            "@context": [
                "http://www.w3.org/ns/anno.jsonld",
            ],
            "label": str(self),
            "items": [i.as_iiif_annotation(trim=trim) for i in self.get_layers()],
        }

    @property
    def xyz_tiles_url(self):
        if self.xyz_tiles_prefix:
            if settings.ENABLE_S3_STORAGE:
                base_url = f"{settings.AWS_S3_ENDPOINT_URL}/{settings.AWS_STORAGE_BUCKET_NAME}"
            else:
                base_url = f"{settings.SITEURL.rstrip('/')}{settings.MEDIA_URL}"
            return f"{base_url.rstrip('/')}/{self.xyz_tiles_prefix}"
        else:
            return None

    @cached_property
    def centroid(self):
        if self.extent:
            return Polygon.from_bbox(self.extent).centroid
        else:
            return None

    @cached_property
    def urls(self) -> dict:
        cog_url = get_file_url(self, "mosaic_geotiff")
        lon, lat = self.centroid if self.centroid else 0, 0

        iiif_annotation = (
            f"{settings.SITEURL}iiif/mosaic/{self.map.identifier}/{self.category.slug}/"
        )
        resource_url_base = f"{settings.SITEURL}map/{self.map.identifier}/{self.category.slug}"

        return {
            "cog": cog_url,
            "dynamic_xyz_tiles": make_titiler_xyz_url(cog_url) if cog_url else None,
            "tilejson_permalink": resource_url_base + "/tilejson" if cog_url else None,
            "wms": make_titiler_wms_url(cog_url) if cog_url else None,
            "ohm_editor": make_ohm_url(cog_url, lat, lon) if cog_url else None,
            "ohm_permalink": resource_url_base + "/ohm" if cog_url else None,
            "static_xyz_tiles": f"{self.xyz_tiles_url}/{{z}}/{{x}}/{{y}}.png"
            if self.xyz_tiles_url
            else None,
            "static_xyz_archive": f"{self.xyz_tiles_url}/archive.tar.gz"
            if self.xyz_tiles_url
            else None,
            "iiif_annotation": iiif_annotation,
            "iiif_annotation_trim": (iiif_trimmed := iiif_annotation + "?trim=true"),
            "allmaps_url": f"https://viewer.allmaps.org/?url={urllib.parse.quote(iiif_trimmed, safe='')}",
        }

    @property
    def multimask_extent(self):
        """Calculate an extent based any existing masks of layers in this LayerSet.
        If no layer have masks then return None."""
        feature_polygons = []
        for feat in self.multimask_geojson["features"]:
            poly = Polygon(feat["geometry"]["coordinates"][0])
            feature_polygons.append(poly)
        return (
            MultiPolygon(feature_polygons, srid=4326).extent if len(feature_polygons) > 0 else None
        )

    @property
    def multimask_geojson(self) -> dict:
        """Collect all masks from layers in this layerset and return as GeoJSON Feature Collection"""
        fc = {"type": "FeatureCollection", "features": []}
        for layer in self.get_layers():
            mask_geojson = layer.mask_geojson_feature
            if mask_geojson:
                fc["features"].append(mask_geojson)
        return fc

    def get_tilejson(self):
        if file_url := get_file_url(self, "mosaic_geotiff"):
            return make_tilejson(file_url, self.centroid[1], self.centroid[0], self.extent)
        return None

    def queue_mosaic_cog(self) -> int:
        """Creates a new job to generate a mosaic cog from this layerset.
        If a job already exists for this action, it is re-queued.

        Returns the job id."""
        from ohmg.georeference.models import Job

        j, created = Job.objects.get_or_create(
            stage="queued",
            operation="layerset_to_cog",
            target_id=self.pk,
            target_type=ContentType.objects.get_for_model(self),
        )
        j.enqueue()
        return j.pk

    def queue_mosaic_tileset(self) -> int:
        """Creates a new job to generate a XYZ tileset from this layerset.
        If a job already exists for this action, it is re-queued.

        Returns the job id."""
        from ohmg.georeference.models import Job

        j, created = Job.objects.get_or_create(
            stage="queued",
            operation="layerset_to_xyz",
            target_id=self.pk,
            target_type=ContentType.objects.get_for_model(self),
        )
        j.enqueue()
        return j.pk

    def save(self, *args, **kwargs):
        if self._state.adding is False:
            extents = self.get_layers().values_list("extent", flat=True)
            layer_extents = []
            for extent in extents:
                if extent:
                    poly = Polygon().from_bbox(extent)
                    layer_extents.append(poly)
            if layer_extents:
                combined = MultiPolygon(layer_extents)
                self.extent = combined.extent

        return super(self.__class__, self).save(*args, **kwargs)
