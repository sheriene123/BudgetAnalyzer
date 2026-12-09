
import requests
from functools import lru_cache


class CurrencyAPIError(Exception):
    pass


@lru_cache(maxsize=50)
def get_exchange_rate(from_currency, to_currency):

    if from_currency == to_currency:
        return 1.0

    url = (
        f"https://api.frankfurter.dev/v2/rate/"
        f"{from_currency}/{to_currency}"
    )

    try:
        response = requests.get(url, timeout=5)
        response.raise_for_status()

        data = response.json()
        rate = float(data["rate"])

        return rate

    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise CurrencyAPIError(
            "Currency exchange service is currently unavailable."
        ) from exc
