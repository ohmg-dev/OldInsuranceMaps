import json

from django.test import tag

from ohmg.core.models import (
    LayerSet,
)

from .base import OHMGTestCase


@tag("iiif")
class IIIFAnnotationsTestCase(OHMGTestCase):
    uploaded_files = [("regions", OHMGTestCase.Files.new_iberia_p1__1)]

    cleanup_files = [
        ("regions", OHMGTestCase.Files.new_iberia_p1__1.name),
        ("layers", OHMGTestCase.Files.new_iberia_p1__1_lyr.name),
    ]

    fixtures = [
        OHMGTestCase.Fixtures.region_categories,
        OHMGTestCase.Fixtures.region_categories_sanborn,
        OHMGTestCase.Fixtures.layerset_categories,
        OHMGTestCase.Fixtures.layerset_categories_sanborn,
        OHMGTestCase.Fixtures.admin_user,
        OHMGTestCase.Fixtures.new_iberia_place,
        OHMGTestCase.Fixtures.new_iberia_map,
        OHMGTestCase.Fixtures.new_iberia_docs,
        OHMGTestCase.Fixtures.prepsession_new_iberia_p1_split,
        OHMGTestCase.Fixtures.new_iberia_reg_1__1,
        OHMGTestCase.Fixtures.new_iberia_reg_1__2,
        OHMGTestCase.Fixtures.new_iberia_reg_1__3,
        OHMGTestCase.Fixtures.prepsession_new_iberia_p2_no_split,
        OHMGTestCase.Fixtures.new_iberia_reg_2,
        OHMGTestCase.Fixtures.gcps_new_iberia_p1__1,
        OHMGTestCase.Fixtures.gcpgroup_new_iberia_p1__1,
        OHMGTestCase.Fixtures.new_iberia_main_layerset,
        OHMGTestCase.Fixtures.new_iberia_lyr,
    ]

    def test_layerset_as_annotation_page(self):
        ls = LayerSet.objects.get(pk=1)

        # with open("test-annotation-page.json", "w") as o:
        #     json.dump(ls.as_iiif_annotation_page(), o, indent=2)

        ## must set modified to null as it'll never match the control data
        with open(OHMGTestCase.Files.new_iberia_main_layerset_annotation_page, "r") as o:
            control_ap = json.load(o)
            for i in control_ap["items"]:
                i["modified"] = None

        ap = ls.as_iiif_annotation_page()
        for i in ap["items"]:
            i["modified"] = None

        self.assertDictEqual(control_ap, ap)
