# -*- coding: utf-8 -*-

from Products.urban.schedule.delay import UrbanBaseDelay

import unittest


class TestUrbanBaseDelay(unittest.TestCase):
    def test_get_delay_value(self):
        # Archetypes default value of delay fields is [""]
        self.assertEqual(UrbanBaseDelay.get_delay_value([""]), "")

    def test_get_delay_value_empty_iterable(self):
        self.assertEqual(UrbanBaseDelay.get_delay_value([]), "")
        self.assertEqual(UrbanBaseDelay.get_delay_value(()), "")

    def test_get_delay_value_list(self):
        self.assertEqual(UrbanBaseDelay.get_delay_value(["30j"]), "30j")

    def test_get_delay_value_tuple(self):
        self.assertEqual(UrbanBaseDelay.get_delay_value(("30j",)), "30j")
        self.assertEqual(UrbanBaseDelay.get_delay_value(("",)), "")

    def test_get_delay_value_string(self):
        self.assertEqual(UrbanBaseDelay.get_delay_value("30j"), "30j")
        self.assertEqual(UrbanBaseDelay.get_delay_value(u"30j"), u"30j")
        self.assertEqual(UrbanBaseDelay.get_delay_value(""), "")

    def test_get_delay_value_integer(self):
        self.assertEqual(UrbanBaseDelay.get_delay_value(30), 30)
        self.assertEqual(UrbanBaseDelay.get_delay_value(0), 0)

    def test_get_delay_value_multiple_values(self):
        with self.assertRaises(ValueError):
            UrbanBaseDelay.get_delay_value(["30j", "60j"])
        with self.assertRaises(ValueError):
            UrbanBaseDelay.get_delay_value(("30j", "60j"))
