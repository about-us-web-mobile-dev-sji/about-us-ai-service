import unittest

from app.shared.infrastructure.settings import DatabaseSettings

BASE = {"database_url": "postgresql://user:pass@localhost/db"}


class SearchMaxDistanceSettingTests(unittest.TestCase):
    def test_default_threshold(self):
        self.assertEqual(DatabaseSettings(_env_file=None, **BASE).search_max_distance, 0.40)

    def test_threshold_is_configurable(self):
        settings = DatabaseSettings(_env_file=None, **BASE, search_max_distance="0.5")
        self.assertEqual(settings.search_max_distance, 0.5)

    def test_off_or_empty_disables_the_threshold(self):
        for value in ("", "off", "none"):
            with self.subTest(value=value):
                settings = DatabaseSettings(_env_file=None, **BASE, search_max_distance=value)
                self.assertIsNone(settings.search_max_distance)

    def test_rejects_a_distance_out_of_range(self):
        for value in (0, -0.1, 2.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                DatabaseSettings(_env_file=None, **BASE, search_max_distance=value)
