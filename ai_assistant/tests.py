from django.test import SimpleTestCase

from .inventory import guard_search_plan, normalize_search_plan


class SearchPlanTests(SimpleTestCase):
    def test_normalizes_untrusted_search_plan(self):
        plan = normalize_search_plan(
            {
                "entity": "INVALID",
                "terms": ["ABC-123", ""],
                "status": "Pending",
                "warehouse": "Brisbane",
                "stock": "INVALID",
                "limit": 500,
            }
        )

        self.assertEqual(plan["entity"], "all")
        self.assertEqual(plan["terms"], ["ABC-123"])
        self.assertEqual(plan["stock"], "all")
        self.assertEqual(plan["limit"], 25)

    def test_preserves_valid_plan(self):
        plan = normalize_search_plan(
            {
                "entity": "parts",
                "terms": ["fan"],
                "status": "",
                "warehouse": "",
                "stock": "need_stock",
                "limit": 5,
            }
        )

        self.assertEqual(plan["entity"], "parts")
        self.assertEqual(plan["stock"], "need_stock")
        self.assertEqual(plan["limit"], 5)

    def test_explicit_query_language_overrides_small_model_errors(self):
        plan = guard_search_plan(
            "Show parts that need stock in Brisbane",
            normalize_search_plan(
                {
                    "entity": "all",
                    "terms": ["need_stock"],
                    "status": "show",
                    "warehouse": "Brisbane",
                    "stock": "in_stock",
                    "limit": 10,
                }
            ),
        )

        self.assertEqual(plan["entity"], "parts")
        self.assertEqual(plan["terms"], [])
        self.assertEqual(plan["status"], "")
        self.assertEqual(plan["warehouse"], "Brisbane")
        self.assertEqual(plan["stock"], "need_stock")
