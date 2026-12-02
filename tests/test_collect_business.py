import unittest
from typing import Any
from unittest.mock import patch

from scripts import collect

SIGMA = next(s for s in collect.SOURCES if s.id == "tk-sigma")
MINUTKA = next(s for s in collect.SOURCES if s.id == "minutka")


class BusinessReferenceTests(unittest.TestCase):
    def setUp(self):
        self.row: dict[str, Any] = {"checkedAt": "2026-01-03", "evidence": {}}
        self.seller = "ООО «ЭЛЭМ», ИНН 7813671375, ОГРН 1237800036330"
        self.directory = "ООО «Элэм» ИНН 7813671375, КПП 783801001, ОГРН 1237800036330"

    def test_company_name_alone_does_not_match_an_unrelated_legal_entity(self):
        with (
            patch.object(collect, "download", return_value="User-agent: *"),
            patch.object(
                collect, "fetch_checked", return_value=self.directory.replace("7813671375", "7813671376")
            ),
            self.assertRaises(collect.SourceError),
        ):
            collect.verify_business_reference(MINUTKA, self.seller, self.row)
        self.assertNotIn("reputationLinks", self.row)

    def test_matching_inn_and_ogrn_have_evidence_on_both_sides(self):
        with (
            patch.object(collect, "download", return_value="User-agent: *") as get_policy,
            patch.object(collect, "fetch_checked", return_value=self.directory),
        ):
            collect.verify_business_reference(MINUTKA, self.seller, self.row)
        get_policy.assert_called_once_with("https://saby.ru/robots.txt", robots=True)
        (reference,) = self.row["reputationLinks"]
        self.assertEqual(reference["kind"], "business_directory")
        evidence = self.row["evidence"]["reputationLinks"]
        self.assertEqual(evidence["quote"], self.seller)
        self.assertEqual(evidence["counterpart"]["quote"], self.directory)
        self.assertEqual(evidence["counterpart"]["url"], reference["url"])

    def test_map_requires_the_supplier_link_and_back_reference(self):
        seller = "Москва, Калужское шоссе, 22-й км, д. 10, стр. 32"
        with (
            patch.object(collect, "download") as fetch,
            self.assertRaises(collect.SourceError),
        ):
            collect.verify_business_reference(SIGMA, seller, self.row)
        fetch.assert_not_called()
        assert SIGMA.business_reference is not None
        linked = seller + f'<a href="{SIGMA.business_reference.url}">Мы в 2ГИС</a>'
        with (
            patch.object(collect, "download", return_value="User-agent: *"),
            patch.object(collect, "fetch_checked", return_value="Калужское шоссе 22 километр, 10 ст32"),
            self.assertRaises(collect.SourceError),
        ):
            collect.verify_business_reference(SIGMA, linked, self.row)
        self.assertNotIn("reputationLinks", self.row)
