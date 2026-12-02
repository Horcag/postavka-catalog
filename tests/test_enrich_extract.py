import unittest

from scripts.enrich_extract import extract_candidate

DAY = "2026-12-02"
SITE = "https://food-company.example"
EXPO = "https://expo.example/company/123"
CANDIDATE = {
    "id": "test-123",
    "name": "Поле, ООО",
    "website": SITE,
    "city": "Тула",
    "sourceUrl": EXPO,
    "profileCheckedAt": DAY,
    "rubrics": ["Сыры", "Молочная продукция"],
}
CONTACT = "Контакты\nООО «Поле», ИНН 1234567890\nОтдел продаж: opt@food-company.example\n"


def parse(text, *, proposal=None, candidate=CANDIDATE, reasons=None):
    return extract_candidate(
        candidate, [{"url": SITE + "/opt/", "text": text, "links": []}], DAY, proposal, reasons=reasons
    )


def model(field, value, quote, url=SITE + "/opt/"):
    return [{"field": field, "value": value, "url": url, "quote": quote}]


class ExtractTests(unittest.TestCase):
    def test_scoped_product_threshold_and_freight_terminal(self):
        text = CONTACT + "Поставляем сироп от 5 кг.\nДо ТК в Москве доставка бесплатная.\nАдрес: г. Тула."
        row = parse(text)
        self.assertEqual(row["id"], "auto-test-123")
        self.assertEqual(row["products"], ["Сироп"])
        self.assertEqual(row["minimum"], "Поставляем сироп от 5 кг")
        self.assertIn("До ТК в Москве", row["delivery"])
        self.assertEqual(row["regions"], [])
        self.assertEqual(row["city"], "Тула")
        for field in ("products", "minimum", "delivery", "email", "name", "city"):
            proof = row["evidence"][field]
            self.assertIn(proof["quote"], text)
            self.assertEqual(
                (proof["url"], proof["checkedAt"], proof["method"]), (SITE + "/opt/", DAY, "rule")
            )

    def test_lookalike_legal_name_and_lookalike_host_are_refused(self):
        text = CONTACT + "Поставляем рис. Минимальный заказ 80 кг."
        self.assertIsNone(parse(text.replace("«Поле»", "«Поле Плюс»")))
        self.assertIsNone(extract_candidate(CANDIDATE, [{"url": SITE + ".fake/opt", "text": text}], DAY))

    def test_contact_must_belong_to_supplier(self):
        text = CONTACT + "Поставляем рис. Минимальный заказ 80 кг."
        for email in ("ivan.petrov@food-company.example", "opt@another.example"):
            with self.subTest(email=email):
                self.assertIsNone(parse(text.replace("opt@food-company.example", email)))

    def test_no_products_from_industry_vocabulary_or_nonfood_objects(self):
        for item in (
            "мясорубки",
            "моторное масло",
            "овощерезки",
            "кофейные столы",
            "рыболовные снасти",
            "упаковку для сыра",
            "оборудование для фасовки кофе",
            "техническую воду",
        ):
            with self.subTest(item=item):
                self.assertIsNone(parse(CONTACT + f"Производим {item}.\nМинимальный заказ 80 кг."))
        self.assertIsNotNone(parse(CONTACT + "Производим масло подсолнечное.\nМинимальный заказ 80 кг."))
        self.assertIsNone(parse(CONTACT + "Сыр в рецепте нашего клиента.\nМинимальный заказ 80 кг."))

    def test_open_vocabulary_for_an_explicit_named_food_or_food_ingredient(self):
        for statement, name in (
            ("Изготавливаем пищевую пасту тахини.", "Пищевую пасту тахини"),
            ("Выпускаем амазаке для непосредственного употребления в пищу.", "Амазаке"),
        ):
            with self.subTest(statement=statement):
                card = parse(CONTACT + statement + "\nМинимальный заказ 80 кг.")
                self.assertEqual(card["productsByCategory"]["Пищевые ингредиенты"], [name])
        self.assertIsNone(
            parse(CONTACT + "Производим растительное масло для двигателей.\nМинимальный заказ 80 кг.")
        )

    def test_customer_review_and_foreign_partner_block_are_not_seller_evidence(self):
        for section in (
            "Отзывы клиентов\nООО «Мельница»\nПроизводим муку.\nМинимальный заказ 80 кг.",
            "Отзыв клиента ООО «Ромашка»:\n«Производим муку. Минимальный заказ 80 кг!»",
            "Наш партнёр в Китае:\nПроизводим рис.\nМинимальный заказ 20 кг.",
        ):
            with self.subTest(section=section):
                text = CONTACT + section
                self.assertIsNone(parse(text, proposal=model("products", "муку", "Производим муку.")))

    def test_package_weight_and_free_shipping_are_separate_from_order_minimum(self):
        text = CONTACT + "Поставляем сироп в канистрах от 5 кг.\nБесплатная доставка от 20 000 ₽."
        row = parse(text)
        self.assertEqual(row["products"], ["Сироп"])
        self.assertIsNone(row["minimum"])
        self.assertIn("20 000", row["delivery"])

    def test_conflicting_minima_do_not_create_a_commercial_fact(self):
        reasons = []
        self.assertIsNone(
            parse(CONTACT + "Поставляем сироп от 5 кг.\nПоставляем сироп от 7 кг.", reasons=reasons)
        )
        self.assertIn("conflicting_minimum", reasons)
        result = parse(CONTACT + "Поставляем сироп от 1 канистры.\nПоставляем сироп от 5 кг.")
        self.assertIn("от 5 кг", result["minimum"])

    def test_missing_gates_are_reported_without_claiming_unexamined_facts(self):
        reasons = []
        self.assertIsNone(parse("Каталог продуктов: сыр. О компании.", reasons=reasons))
        self.assertEqual(
            set(reasons),
            {
                "identity_unverified",
                "business_contact_missing",
                "product_unverified",
                "commercial_terms_missing",
            },
        )

    def test_model_can_rescue_a_verified_order_minimum_and_preserves_qualification(self):
        statement = "Принимаем оптовые заявки при объёме от 18 кг для первой поставки."
        text = CONTACT + "Производим сыр.\n" + statement
        self.assertIsNone(parse(text))
        row = parse(text, proposal=model("minimum", "от 18 кг", statement))
        self.assertIn("для первой поставки", row["minimum"])
        self.assertEqual(row["evidence"]["minimum"]["method"], "model")
        self.assertEqual(row["evidence"]["products"]["method"], "rule")

    def test_model_can_rescue_delivery_to_a_named_terminal_without_inferring_region(self):
        statement = "Отправляем заказы до терминала перевозчика по вторникам."
        text = CONTACT + "Выпускаем сыр.\n" + statement
        self.assertIsNone(parse(text))
        row = parse(text, proposal=model("delivery", "до терминала перевозчика", statement))
        self.assertEqual(row["evidence"]["delivery"]["method"], "model")
        self.assertEqual(row["regions"], [])
        self.assertIn("по вторникам", row["delivery"])

    def test_model_cannot_promote_discounts_packaging_or_shortened_foreign_quotes(self):
        for statement in (
            "Принимаем оптовые заявки со скидкой от 18 кг.",
            "Оплата от 18 кг по тарифу клиента.",
            "Фасовка от 18 кг.",
            "Без минимальной партии, скидка от 18 кг.",
            "Наш конкурент пишет: принимаем оптовые заявки от 18 кг.",
        ):
            with self.subTest(statement=statement):
                text = CONTACT + "Производим сыр.\n" + statement
                self.assertIsNone(parse(text, proposal=model("minimum", "от 18 кг", statement)))
        plain = CONTACT + "Производим сыр.\nНаш партнёр доставляет по вторникам."
        self.assertIsNone(
            parse(plain, proposal=model("delivery", "по вторникам", "доставляет по вторникам."))
        )

    def test_only_actual_model_selections_are_credited_even_if_rules_also_find_them(self):
        supply = "Поставляем сироп от 5 кг."
        terminal = "До ТК в Туле доставка бесплатная."
        text = CONTACT + "Телефон отдела продаж: +7 (495) 000-00-01\n" + supply + " " + terminal
        suggestions = [
            *model("identity", "ООО «Поле»", "ООО «Поле», ИНН 1234567890"),
            *model("products", "сироп", supply),
            *model("minimum", "5 кг", supply),
            *model("delivery", terminal, supply + " " + terminal),
            *model("phone", "+7 (495) 000-00-01", "Телефон отдела продаж: +7 (495) 000-00-01"),
            *model("email", "another@food-company.example", "another@food-company.example"),
        ]
        row = parse(text, proposal=suggestions)
        for key in ("name", "products", "minimum", "delivery", "phone"):
            self.assertEqual(row["evidence"][key]["method"], "model", key)
            self.assertTrue(row["evidence"][key]["alsoFoundByRule"])
            self.assertEqual(row["evidence"][key]["validatedBy"], "source_rule")
        self.assertEqual(row["evidence"]["email"]["method"], "rule")
        email = model("email", "opt@food-company.example", "Отдел продаж: opt@food-company.example")
        self.assertEqual(parse(text, proposal=email)["evidence"]["email"]["method"], "model")

    def test_non_semantic_selection_from_true_quote_does_not_get_model_credit(self):
        statement = "Поставляем сироп от 5 кг."
        row = parse(CONTACT + statement, proposal=model("minimum", "сироп", statement))
        self.assertEqual(row["evidence"]["minimum"]["method"], "rule")
        row = parse(CONTACT + statement, proposal=model("products", "кг", statement))
        self.assertEqual(row["evidence"]["products"]["method"], "rule")

    def test_model_requires_exact_source_and_in_scope_product(self):
        statement = "Сметана собственного производства доступна оптовым заказчикам."
        text = CONTACT + statement + "\nМинимальный заказ 50 кг."
        self.assertIsNone(parse(text))
        card = parse(text, proposal=model("products", "Сметана", statement))
        self.assertEqual(card["evidence"]["products"]["method"], "model")
        self.assertEqual(card["products"], ["Сметана"])
        self.assertIsNone(parse(text, proposal=model("products", "Сметана", statement, EXPO)))
        self.assertIsNone(parse(text, proposal=model("products", "Йогурт", statement)))
