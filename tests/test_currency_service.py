import unittest
from unittest.mock import Mock, patch

import requests

from services import currency_service


class CurrencyServiceTests(unittest.TestCase):
    def setUp(self):
        currency_service.get_exchange_rate.cache_clear()

    def tearDown(self):
        currency_service.get_exchange_rate.cache_clear()

    @patch("services.currency_service.requests.get")
    def test_successful_rate_response(self, mocked_get):
        response = Mock()
        response.json.return_value = {"rate": 1.25}
        mocked_get.return_value = response

        rate = currency_service.get_exchange_rate("USD", "EUR")

        self.assertEqual(rate, 1.25)
        mocked_get.assert_called_once_with(
            "https://api.frankfurter.dev/v2/rate/USD/EUR",
            timeout=5,
        )
        response.raise_for_status.assert_called_once()

    @patch("services.currency_service.requests.get")
    def test_http_error_becomes_currency_api_error(self, mocked_get):
        mocked_get.side_effect = requests.Timeout("network timeout")
        with self.assertRaises(currency_service.CurrencyAPIError):
            currency_service.get_exchange_rate("USD", "PHP")

    @patch("services.currency_service.requests.get")
    def test_missing_rate_becomes_currency_api_error(self, mocked_get):
        response = Mock()
        response.json.return_value = {}
        mocked_get.return_value = response
        with self.assertRaises(currency_service.CurrencyAPIError):
            currency_service.get_exchange_rate("USD", "PHP")

    @patch("services.currency_service.requests.get")
    def test_identical_currencies_return_one_without_request(self, mocked_get):
        self.assertEqual(currency_service.get_exchange_rate("PHP", "PHP"), 1.0)
        mocked_get.assert_not_called()
