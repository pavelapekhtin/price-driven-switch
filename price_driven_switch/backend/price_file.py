import datetime as dt
import json
import os

from price_driven_switch.backend.tibber_connection import TibberConnection

# After this time of day a cache without tomorrow's prices is fetched again.
TOMORROW_REFRESH_TIME = dt.time(13, 20)


class PriceFile:
    def __init__(
        self,
        tibber_connection: TibberConnection | None = None,
        path: str = "price_driven_switch/config/prices.json",
    ) -> None:
        # The default connection reads the stored token on every fetch.
        self.tibber_connection = tibber_connection or TibberConnection()
        self.path = path

    async def load_prices(self) -> dict:
        await self._check_file()
        _, api_dict = self._load_price_file()
        return api_dict

    async def _check_file(self) -> None:
        if not os.path.exists(self.path):
            await self._update_price_file()
        else:
            file_date, _ = self._load_price_file()
            if self._check_out_of_date(file_date):
                self._write_prices_file(await self._load_prices_from_server())

    def cached(self) -> tuple[dt.datetime | None, dict]:
        """The cached prices and when they were fetched, without calling Tibber.

        ``(None, {})`` when there is no cache file yet.
        """
        if not os.path.exists(self.path):
            return None, {}
        file_date, api_dict = self._load_price_file()
        fetched_at = (
            dt.datetime.strptime(file_date, "%Y-%m-%d %H:%M") if file_date else None
        )
        return fetched_at, api_dict or {}

    def _check_out_of_date(self, date: str) -> bool:
        file_date = dt.datetime.strptime(date, "%Y-%m-%d %H:%M")
        time_now = dt.datetime.now()

        # Create datetime objects for today's midnight and 1:20 PM based on time_now
        today_midnight = dt.datetime(time_now.year, time_now.month, time_now.day, 0, 0)
        today_1_20_pm = dt.datetime.combine(time_now.date(), TOMORROW_REFRESH_TIME)

        # Check if file_date is before today's midnight
        if file_date < today_midnight:
            return True

        # Check if file_date is before today's 1:20 PM and time_now is past 1:20 PM
        return bool(file_date < today_1_20_pm and time_now >= today_1_20_pm)

    def _load_price_file(self) -> tuple[str, dict]:
        with open(self.path, encoding="utf-8") as json_file:
            json_data = json.load(json_file)
            api_response = json_data.get("api_response")
            file_date = json_data.get("timestamp")
            return file_date, api_response

    async def _update_price_file(self) -> None:
        self._write_prices_file(await self._load_prices_from_server())

    async def _load_prices_from_server(self) -> dict:
        api_response = await self.tibber_connection.get_prices()
        file_data = {
            "timestamp": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "api_response": api_response,
        }
        return file_data

    def _write_prices_file(self, api_response: dict) -> None:
        with open(self.path, mode="w", encoding="utf-8") as json_file:
            json.dump(api_response, json_file)
