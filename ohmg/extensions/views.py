from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View

from ohmg.conf.http import JsonResponseNotFound
from ohmg.core.models import Layer, Map

from .atlascope import generate_atlascope_dissolved_footprints, generate_atlascope_extents


class IIIFSelectorView(View):
    def get(self, request, layerid):
        layer = get_object_or_404(Layer.objects.prefetch_related(), pk=layerid)
        return JsonResponse(layer.get_iiif_selector())


class IIIFGCPView(View):
    def get(self, request, layerid):
        layer = get_object_or_404(Layer.objects.prefetch_related(), pk=layerid)
        return JsonResponse(layer.get_iiif_gcps())


class IIIFResourceView(View):
    def get(self, request, layerid):
        trim = request.GET.get("trim", "false") == "true"
        layer = get_object_or_404(Layer.objects.prefetch_related(), pk=layerid)
        return JsonResponse(layer.as_iiif_annotation(trim=trim))


class IIIFMosaicView(View):
    def get(self, request, mapid, layerset_category):
        trim = request.GET.get("trim", "false") == "true"
        ls = Map.objects.get(pk=mapid).get_layerset(layerset_category)
        return JsonResponse(ls.as_iiif_annotation_page(trim=trim))


class AtlascopeDataView(View):
    def get(self, request, place, operation):
        data_name = request.GET.get("data-name")
        match operation:
            case "coverageDescriptiveList":
                return JsonResponse(
                    [{"name": str(place), "center": place.get_center()}], safe=False
                )

            case "volumeExtentsFile":
                topo_json = generate_atlascope_extents(place, override_data_name=data_name)
                return JsonResponse(topo_json)

            case "footprintsDissolved":
                geojson = generate_atlascope_dissolved_footprints(place)
                return JsonResponse(geojson)

            case _:
                return JsonResponseNotFound("invalid operation")
