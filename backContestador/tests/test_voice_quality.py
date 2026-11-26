import unittest
from types import SimpleNamespace

from app.api.calls import _redact_call_for_role, _viewer_phone_search_suffix
from app.services.address_catalog import delivery_coverage_status, normalize_address_name
from app.services.voice_realtime import _join_transcript_pieces
from app.services.voice_tools import MenuResolver, OrderTools
from app.services.orders import OrderValidationError


class TranscriptAssemblyTests(unittest.TestCase):
    def test_repeated_fragments_are_preserved(self):
        self.assertEqual(_join_transcript_pieces(["Sí,", " sí"]), "Sí, sí")

    def test_fragments_keep_provider_spacing(self):
        self.assertEqual(_join_transcript_pieces(["Gra", "cias por", " lla", "mar."]), "Gracias por llamar.")

    def test_sentence_after_punctuation_gets_space(self):
        self.assertEqual(_join_transcript_pieces(["Hola.", "Quiero tacos"]), "Hola. Quiero tacos")

    def test_punctuation_does_not_gain_a_space(self):
        self.assertEqual(_join_transcript_pieces(["¿Qué tal", "?"]), "¿Qué tal?")


class CallPrivacyTests(unittest.TestCase):
    def test_viewer_payload_hides_conversation_and_masks_phone(self):
        payload = {
            "phone_number": "+52 686 123 4567",
            "transcript": "Quiero enviar el pedido a avenida...",
            "ai_summary": "Cliente pidió comida en ...",
            "draft_cart": {"version": 1, "revision": 4, "items": [{"name": "Taco"}]},
            "tool_calls": [{"tool_name": "resolve_delivery_address"}],
        }
        redacted = _redact_call_for_role(payload, "viewer")
        self.assertEqual(redacted["phone_number"], "••••4567")
        self.assertIsNone(redacted["transcript"])
        self.assertIsNone(redacted["ai_summary"])
        self.assertEqual(redacted["draft_cart"]["items"], [])
        self.assertEqual(redacted["tool_calls"], [])

    def test_viewer_phone_search_is_limited_to_last_four_digits(self):
        self.assertEqual(_viewer_phone_search_suffix("+52 686 123 4567"), "4567")
        self.assertIsNone(_viewer_phone_search_suffix("456"))


class AddressNormalizationTests(unittest.TestCase):
    def test_road_type_and_accents_normalize_for_candidate_search(self):
        self.assertEqual(normalize_address_name("Avenida Reforma"), "reforma")
        self.assertEqual(normalize_address_name("Reformá"), "reforma")

    def test_coverage_requires_the_business_locality(self):
        business = SimpleNamespace(
            locality_code="0001",
            geo_catalog_version_id=7,
            delivery_zones=[SimpleNamespace(is_active=True, settlement_keys=["settlement-1"])],
        )
        self.assertEqual(
            delivery_coverage_status(
                business=business,
                settlement_key="settlement-1",
                locality_code="0001",
                catalog_version_id=7,
            ),
            "in_coverage",
        )
        self.assertEqual(
            delivery_coverage_status(
                business=business,
                settlement_key="settlement-1",
                locality_code="0002",
                catalog_version_id=7,
            ),
            "out_of_coverage",
        )
        self.assertEqual(
            delivery_coverage_status(
                business=business,
                settlement_key="settlement-1",
                locality_code="0001",
                catalog_version_id=8,
            ),
            "unknown",
        )
        self.assertEqual(
            delivery_coverage_status(
                business=business,
                settlement_key="same-name-but-different-key",
                locality_code="0001",
                catalog_version_id=7,
            ),
            "out_of_coverage",
        )


class MenuResolverTests(unittest.TestCase):
    @staticmethod
    def product(product_id, name, aliases=()):
        return SimpleNamespace(
            id=product_id,
            name=name,
            aliases=list(aliases),
            category=None,
        )

    def test_alias_resolves_without_adding_to_cart(self):
        product = self.product(1, "Hamburguesa de la Casa", ["la de la casa"])
        result = MenuResolver.resolve("la de la casa", [product])
        self.assertEqual(result["status"], "exact_match")
        self.assertEqual(result["candidates"][0]["id"], 1)

    def test_shared_generic_name_stays_ambiguous(self):
        products = [
            self.product(1, "Tacos al pastor rojo"),
            self.product(2, "Tacos al pastor verde"),
        ]
        result = MenuResolver.resolve("tacos al pastor", products)
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(len(result["candidates"]), 2)


class SpokenMenuNameTests(unittest.TestCase):
    def product(self, product_id, name):
        return SimpleNamespace(id=product_id, name=name, aliases=[], category=None, is_sold_out=False)

    def test_plural_and_fillers_match_menu_name(self):
        result = MenuResolver.resolve("unos taco pastor", [self.product(1, "Tacos de pastor")])
        self.assertEqual(result["status"], "exact_match")

    def test_different_product_is_not_matched(self):
        result = MenuResolver.resolve("tacos de asada", [self.product(1, "Tacos de pastor")])
        self.assertNotEqual(result["status"], "exact_match")


class LineNotesTests(unittest.TestCase):
    def test_notes_are_trimmed_and_limited(self):
        self.assertEqual(OrderTools._line_notes("  salsa   aparte "), "salsa aparte")
        self.assertIsNone(OrderTools._line_notes("   "))
        self.assertEqual(len(OrderTools._line_notes("x" * 500)), 200)


class RequiredModifierTests(unittest.TestCase):
    def setUp(self):
        self.tool = OrderTools.__new__(OrderTools)
        self.product = SimpleNamespace(
            name="Combo",
            modifiers=[SimpleNamespace(
                id=5,
                name="Grande",
                price="10.00",
                group_name="Tamaño",
                action="choice",
                is_active=True,
                is_required=True,
                sort_order=1,
            )],
        )

    def test_required_choice_must_be_selected(self):
        with self.assertRaises(OrderValidationError):
            self.tool._validated_modifiers(self.product, [])

    def test_valid_required_choice_is_returned(self):
        ids, modifiers, total = self.tool._validated_modifiers(self.product, [5])
        self.assertEqual(ids, [5])
        self.assertEqual(modifiers[0]["group"], "Tamaño")
        self.assertEqual(total, 10)


class CompactPayloadTests(unittest.TestCase):
    def test_product_payload_keeps_only_what_the_bot_uses(self):
        from app.services.voice_tools import _product_payload
        mod = lambda i, name, action, price="0", req=False: SimpleNamespace(id=i, name=name, action=action, price=price, is_required=req, is_active=True, sort_order=i, group_name="G")
        product = SimpleNamespace(id=1, name="Taco", price="25", is_sold_out=False, description="largo", aliases=["x"],
                                  modifiers=[mod(1, "Cebolla", "remove"), mod(2, "Grande", "choice", "10", True)])
        payload = _product_payload(product)
        self.assertEqual(payload["includes"], {"Cebolla": 1})
        self.assertEqual(payload["options"], [{"id": 2, "label": "Grande", "group": "G", "price": "10.00", "total": "35.00", "required": True}])
        self.assertNotIn("description", payload)
        self.assertNotIn("aliases", payload)

    def test_unknown_cart_action_is_rejected(self):
        with self.assertRaises(OrderValidationError):
            OrderTools.__new__(OrderTools)._cart({"action": "explode"})


class SepomexTests(unittest.TestCase):
    def test_settlements_map_to_inegi_locality_by_city(self):
        from app.services.address_catalog import _sepomex_settlements
        text = (
            "El Catálogo Nacional de Códigos Postales...\n"
            "d_codigo|d_asenta|d_tipo_asenta|D_mnpio|d_estado|d_ciudad|d_CP|c_estado|c_oficina|c_CP|c_tipo_asenta|c_mnpio|id_asenta_cpcons|d_zona|c_cve_ciudad\n"
            "21000|Pueblo Nuevo|Colonia|Mexicali|Baja California|Mexicali|21001|02|21001||09|002|0001|Urbano|01\n"
            "22000|Zona Centro|Colonia|Tijuana|Baja California|Tijuana|22001|02|22001||09|004|0001|Urbano|02\n"
        )
        rows = _sepomex_settlements(text, "002", {"0001": {"normalized_name": "mexicali"}})
        self.assertEqual([(r["name"], r["locality_code"]) for r in rows.values()], [("Pueblo Nuevo", "0001")])


class ToolSelectionTests(unittest.TestCase):
    def names(self, **settings):
        from app.services.voice_tools import voice_function_declarations
        base = {"voice_menu_v2_enabled": False, "voice_address_mode": "off", "delivery_enabled": True}
        business = SimpleNamespace(settings=SimpleNamespace(**{**base, **settings}), human_transfer_number=None)
        return {item["name"] for item in voice_function_declarations(business)}

    def test_basic_business_gets_only_the_tools_it_uses(self):
        names = self.names()
        self.assertIn("get_business_info", names)
        self.assertIn("submit_order", names)
        for skipped in ("get_item_options", "list_menu_categories", "resolve_delivery_address", "transfer_to_human"):
            self.assertNotIn(skipped, names)

    def test_candidate_address_mode_keeps_catalog_tools(self):
        names = self.names(voice_address_mode="candidate")
        self.assertIn("resolve_delivery_address", names)
        self.assertIn("confirm_delivery_address", names)


if __name__ == "__main__":
    unittest.main()
