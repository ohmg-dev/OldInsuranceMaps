import logging
from pathlib import Path
from typing import TYPE_CHECKING

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.contrib.gis.db import models
from django.contrib.gis.gdal import CoordTransform, SpatialReference
from django.contrib.gis.geos import Polygon
from django.contrib.postgres.fields import ArrayField
from django.core.files.base import ContentFile
from django.utils.functional import cached_property
from osgeo import gdal, osr

from ..utils import (
    full_reverse,
    slugify,
)
from ..utils.image import (
    generate_document_thumbnail_content,
    get_image_size,
)

if TYPE_CHECKING:
    from ohmg.georeference.models import GCPGroup

    from .map import Map

logger = logging.getLogger(__name__)


class RegionCategory(models.Model):
    class Meta:
        verbose_name_plural = "  Region Categories"

    slug = models.CharField(max_length=50)
    description = models.CharField(max_length=200, null=True, blank=True)
    display_name = models.CharField(max_length=50)

    def __str__(self):
        return self.display_name if self.display_name else self.slug


class Region(models.Model):
    class Meta:
        verbose_name_plural = "  Regions"
        ordering = ("nickname",)
        indexes = [models.Index(fields=["title", "nickname"])]

    title = models.CharField(max_length=200, default="untitled region")
    nickname = models.CharField(max_length=200, null=True, blank=True)
    slug = models.SlugField(max_length=100)
    boundary = models.PolygonField(
        null=True,
        blank=True,
    )
    document = models.ForeignKey("core.Document", on_delete=models.CASCADE, related_name="regions")
    division_number = models.IntegerField(null=True, blank=True)
    is_map = models.BooleanField(default=True)
    category = models.ForeignKey(RegionCategory, on_delete=models.PROTECT, null=True, blank=True)
    georeferenced = models.BooleanField(default=False)
    skipped = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="region_created_by",
    )
    created = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    last_updated = models.DateTimeField(auto_now=True, null=True, blank=True)
    file = models.FileField(
        upload_to="regions",
        null=True,
        blank=True,
        max_length=255,
    )
    image_size = ArrayField(
        models.IntegerField(),
        size=2,
        null=True,
        blank=True,
    )
    thumbnail = models.FileField(
        upload_to="thumbnails",
        null=True,
        blank=True,
        max_length=255,
    )

    def __str__(self):
        return self.title

    @cached_property
    def map(self) -> "Map":
        return self.document.map

    @property
    def gcpgroup(self) -> "GCPGroup":
        if hasattr(self, "gcpgroup"):
            return self.gcpgroup
        else:
            return None

    @property
    def transformation(self):
        return self.gcpgroup.transformation if self.gcpgroup else None

    @property
    def gcps_geojson(self):
        return self.gcpgroup.as_geojson if self.gcpgroup else None

    @property
    def lock(self):
        from ohmg.georeference.models import SessionLock

        ct = ContentType.objects.get_for_model(self)
        locks = SessionLock.objects.filter(target_type=ct, target_id=self.pk)
        if locks.exists():
            return locks[0]
        else:
            return None

    def get_layer(self):
        from .layer import Layer

        return Layer.objects.get(region=self)

    def as_iiif_target(self, mask_geojson: dict = None, extended=False):
        ## Ok, getting an extent or envelope from the region boundary produces cartesian x,y
        ## with 0,0 at the bottom left. However, the stored image GCP coords are with 0,0 at
        ## top left. Translating the GCP image coords is performed like this:
        ## 1) get the extent of the region, and from that the minX and maxY
        ##   Min X: This is added to the GCP x coord to "push" it the proper distance from the origin,
        ##          such that the GCP coord from the small region is now translated to the source doc
        ##   Max Y: The max Y is cartesion TOP of the small region, but this number needs to be
        ##          SUBTRACTED from the source height of the document, to get the distance from the
        ##          top of the small region to the top of the source document. Then, this distance
        ##          is added to the GCP x coord to "push" it down the proper distance from the top
        ##          of the source document

        d_width, d_height = self.document.image_size
        ## create coordinates for the selector
        coords_str = [f"{int(i[0])},{d_height - int(i[1])}" for i in self.boundary.coords[0]]

        ## next step is to look for the mask for this layer if one exists, and then
        ## transform it back to the selector coordinates.
        if mask_geojson:
            wgs84 = osr.SpatialReference()
            wgs84.ImportFromEPSG(4326)
            coords = mask_geojson["coordinates"][0]

            target_crs = f"EPSG:{self.gcpgroup.crs_epsg}"
            ct = CoordTransform(SpatialReference("WGS84"), SpatialReference(target_crs))
            polygon = Polygon(coords)
            polygon.transform(ct)

            in_path = self.file.url if self.file.url.startswith("http") else self.file.path

            g = self.gcpgroup.get_georeferencer()
            g.make_gcps_vrt(in_path)
            ds = gdal.Open(g.gcps_vrt.get_vsi_url())
            transformer = gdal.Transformer(
                # Source datasource
                ds,
                # Target datasource
                None,
                # Transformer options that are ultimately passed to 'GDALCreateGenImgProjTransformer2()'
                # https://gdal.org/api/gdal_alg.html#_CPPv432GDALCreateGenImgProjTransformer212GDALDatasetH12GDALDatasetHPPc
                g.make_transformer_options(),
            )
            transposed, status = transformer.TransformPoints(True, polygon.coords[0])
            coords_str = [f"{i[0]},{i[1]}" for i in transposed]

        coords_join = " ".join(coords_str)

        target = {
            "id": full_reverse("iiif_selector_view", args=(self.get_layer().pk,)),
            "type": "SpecificResource",
            "source": {
                "id": self.document.iiif_info,
                "type": "ImageService2",
                "height": d_height,
                "width": d_width,
            },
            "selector": {
                "type": "SvgSelector",
                "value": f'<svg><polygon points="{coords_join}" /></svg>',
            },
        }

        if extended:
            target["mask"] = mask_geojson

        return target

    def set_thumbnail(self):
        if self.file is not None:
            if self.thumbnail:
                self.thumbnail.delete()
            content = generate_document_thumbnail_content(self.file)
            tname = f"{Path(self.file.url).stem}-reg-thumb.jpg"
            self.thumbnail.save(tname, ContentFile(content))

    def save(
        self,
        set_slug: bool = False,
        set_thumbnail: bool = False,
        set_image_size: bool = False,
        skip_map_lookup_update: bool = False,
        *args,
        **kwargs,
    ):
        # attach this flag which is checked on the post_save signal receiver
        self.skip_map_lookup_update = skip_map_lookup_update

        if set_thumbnail or (self.file and not self.thumbnail):
            self.set_thumbnail()

        if set_slug or not self.slug:
            display_name = self.document.__str__()
            if self.division_number:
                display_name += f" [{self.division_number}]"
            self.slug = slugify(display_name, join_char="_")

        self.title = self.document.title
        if self.division_number:
            self.title += f" [{self.division_number}]"

        self.nickname = self.document.nickname
        if self.division_number and self.nickname:
            self.nickname += f" [{self.division_number}]"

        if set_image_size or not self.image_size:
            self.image_size = get_image_size(self.file) if self.file else None

        return super(self.__class__, self).save(*args, **kwargs)
