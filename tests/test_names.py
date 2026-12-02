from datetime import date
from unittest import TestCase

from src.names import FEMALE_NAMES, MALE_NAMES, display_name
from tests.support import PostgresTestCase


class DisplayNameTest(TestCase):
    def test_name_is_deterministic_and_matches_sex(self):
        self.assertEqual(display_name(17, "Жен"), display_name(17, "Жен"))
        surname, name, patronymic = display_name(17, "Жен").split()
        self.assertIn(name, FEMALE_NAMES)
        self.assertTrue(patronymic.endswith(("вна", "чна")))
        self.assertTrue(surname.endswith(("а", "ая")))
        surname, name, patronymic = display_name(17, "Муж").split()
        self.assertIn(name, MALE_NAMES)
        self.assertTrue(patronymic.endswith(("вич", "ич")))

    def test_empty_sex_is_decided_by_hash_and_names_vary(self):
        names = {display_name(pid, None) for pid in range(1, 501)}
        self.assertGreater(len(names), 490)
        firsts = [display_name(pid, "").split()[1] for pid in range(1, 201)]
        self.assertTrue(any(name in FEMALE_NAMES for name in firsts))
        self.assertTrue(any(name in MALE_NAMES for name in firsts))


class NamesOnReadTest(PostgresTestCase):
    def test_reads_return_display_names_and_search_uses_them(self):
        from src.db.models import Patient
        from src.patients import get_patient_history, patient_names, search_patients
        from src.personalization import get_offers

        self.add_visit(1, date(2025, 1, 10), ("Консультация", 1000), sex="Жен")
        self.add_visit(2, date(2025, 2, 10), ("Консультация", 3000), sex="Муж")
        first, second = self.patient(1), self.patient(2)
        shown = display_name(first, "Жен")

        self.assertEqual(get_patient_history(first, session=self.session)["full_name"], shown)
        offers = get_offers(date(2026, 9, 30), session=self.session).set_index("patient_id")
        self.assertEqual(offers.loc[first, "full_name"], shown)
        names = patient_names(session=self.session).set_index("patient_id")["full_name"]
        self.assertEqual(names[second], display_name(second, "Муж"))

        found = search_patients(shown.split()[1].lower() + " " + shown.split()[0], session=self.session)
        self.assertEqual(found["patient_id"].tolist(), [first])
        self.assertEqual(found["full_name"].tolist(), [shown])
        self.assertTrue(search_patients("Пациент Тест", session=self.session).empty)
        everyone = search_patients("", session=self.session)
        self.assertEqual(everyone["patient_id"].tolist(), [second, first])
        self.assertEqual(self.session.get(Patient, first).full_name, "Пациент Тест 001")
