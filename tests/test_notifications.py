import re
import unittest
from datetime import date

from bot.notifications import format_no_data_reply, format_price_reply
from storage.models import Watch


def make_watch() -> Watch:
    return Watch("MOW", "LED", date(2026, 3, 10), date(2026, 3, 15))


class NotificationsTestCase(unittest.TestCase):
    def test_format_price_reply_contains_route_dates_and_price(self) -> None:
        message = format_price_reply(make_watch(), 42000)

        self.assertIn("MOW", message)
        self.assertIn("LED", message)
        self.assertIn("2026-03-10", message)
        self.assertIn("2026-03-15", message)
        self.assertIn("42000", message)
        self.assertIn("₽", message)

    def test_format_price_reply_does_not_mention_passenger_count(self) -> None:
        message = format_price_reply(make_watch(), 42000)

        self.assertIn("42000", message)
        lowered = message.lower()
        self.assertNotIn("пассажир", lowered)
        self.assertNotIn("билет", lowered)

    def test_format_no_data_reply_contains_route_and_no_data_message(self) -> None:
        message = format_no_data_reply(make_watch())

        self.assertIn("MOW", message)
        self.assertIn("LED", message)
        self.assertIn("нет данных", message.lower())

    def test_messages_are_in_russian(self) -> None:
        price_message = format_price_reply(make_watch(), 42000)
        no_data_message = format_no_data_reply(make_watch())

        self.assertRegex(price_message, re.compile("[а-яА-Я]"))
        self.assertRegex(no_data_message, re.compile("[а-яА-Я]"))
