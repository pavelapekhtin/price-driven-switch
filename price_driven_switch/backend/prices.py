from collections import defaultdict
from datetime import datetime, timedelta

from price_driven_switch.backend.configuration import load_settings_file
from price_driven_switch.backend.day_hours import (
    current_hour_index,
    hours_in_day,
    settings_timezone,
)
from price_driven_switch.backend.grid_rent import add_grid_rent_to_prices

_PRICE_SCALE = 1_000_000  # ties compared in micro-NOK, as in backend/scheduler.py


class Prices:
    def __init__(self, price_dict: dict, settings: dict | None = None) -> None:
        self.price_dict = price_dict
        self.settings = settings if settings is not None else load_settings_file()

    @staticmethod
    def _interleave_hours(hours: list[int]) -> list[int]:
        """Reorder hours to maximize spacing when selected sequentially.

        Uses binary tree traversal to distribute hours evenly.
        Example: [0,1,2,3,4,5,6,7] -> [3,1,5,0,2,4,6,7]
        So selecting first 3 gives [3,1,5] instead of [0,1,2]
        """
        if len(hours) <= 1:
            return hours

        result = []
        queue = [(0, len(hours) - 1)]  # (start, end) pairs

        while queue:
            start, end = queue.pop(0)
            if start > end:
                continue

            # Take the middle element
            mid = (start + end) // 2
            result.append(hours[mid])

            # Add left and right halves to queue
            queue.append((start, mid - 1))
            queue.append((mid + 1, end))

        return result

    @classmethod
    def _ranked_hours(cls, prices: list[float]) -> list[int]:
        """Hours of the day, cheapest first; tied hours interleaved.

        Prices are compared in micro-NOK (like backend/scheduler.py), so totals
        that are equal but differ by float noise (0.1 + 0.2 vs 0.3) still tie
        and a flat day spreads the same way as an exactly flat one.
        """
        price_groups: dict[int, list[int]] = defaultdict(list)
        for hour, price in enumerate(prices):
            price_groups[round(price * _PRICE_SCALE)].append(hour)
        return [
            hour
            for key in sorted(price_groups)
            for hour in cls._interleave_hours(price_groups[key])
        ]

    @classmethod
    def hour_offsets(cls, prices: list[float]) -> list[float]:
        """Offset (0-1) of every hour: its position among the day's sorted prices.

        Equal prices (to the micro-NOK) are interleaved so tied hours spread
        over the day. An appliance is on in an hour when its Setpoint is >= the
        hour's offset. Offsets span 0-1 on 23- and 25-hour (DST) days too.
        """
        offsets = [0.0] * len(prices)
        last = max(len(prices) - 1, 1)
        for position, hour in enumerate(cls._ranked_hours(prices)):
            offsets[hour] = position / last
        return offsets

    @property
    def offset_now(self) -> float:
        return self.hour_offsets(self.today_prices)[self._hour_now()]

    def get_price_at_offset_today(self, offset: float) -> float:
        return self.get_price_of_the_offset(self.today_prices, offset)

    def get_price_at_offset_tomorrow(self, offset: float) -> float:
        return self.get_price_of_the_offset(self.tomo_prices, offset)

    def get_price_of_the_offset(self, prices: list[float], offset: float) -> float:
        """Takes an offset value between 0 and 1, and returns the corresponding price.

        Returns the price that an appliance with this setpoint would see as its threshold.
        With the new offset calculation that distributes hours evenly, this returns
        the price just above the cutoff to show where the ON hours end.
        """
        if not prices:
            return 0

        if offset < 0 or offset > 1:
            raise ValueError("Offset must be between 0 and 1.")

        # Same order as hour_offsets: price, ties interleaved
        sorted_pairs = [(hour, prices[hour]) for hour in self._ranked_hours(prices)]

        # Calculate the position corresponding to the given offset
        position = int(round(offset * max(len(sorted_pairs) - 1, 1)))

        # Return the price at this position
        # This represents the threshold: hours with offset < setpoint will be ON
        if position >= len(sorted_pairs):
            position = len(sorted_pairs) - 1

        return sorted_pairs[position][1]

    @property
    def price_now(self) -> float:
        hour_now = self._hour_now()
        today_prices = self.today_prices
        price_now = today_prices[hour_now]
        return price_now

    @property
    def today_prices(self) -> list[float]:
        return self._with_grid_rent(self.energy_prices("today"), 0)

    @property
    def tomo_prices(self) -> list[float]:
        return self._with_grid_rent(self.energy_prices("tomorrow"), 1)

    def spot_prices(self, today_tomo: str) -> list[float]:
        """Spot prices (NOK/kWh) Tibber published for "today" or "tomorrow"."""
        return self._load_prices(today_tomo)

    def energy_prices(self, today_tomo: str) -> list[float]:
        """Energy part of the price (NOK/kWh): the Norgespris rate or spot."""
        settings = self.settings.get("Settings", {})
        if settings.get("UseNorgespris", False):
            norgespris_rate = settings.get("NorgesprisRate", 50.0)
            day = datetime.now().date() + timedelta(days=int(today_tomo != "today"))
            hours = hours_in_day(day, settings_timezone(self.settings))
            # Convert from øre to NOK to match Tibber API format; one price per
            # real hour, like Tibber (23 or 25 on DST days).
            return [norgespris_rate / 100.0] * hours
        return self._load_prices(today_tomo)

    def _with_grid_rent(self, base_prices: list[float], days_ahead: int) -> list[float]:
        settings = self.settings.get("Settings", {})
        if not settings.get("IncludeGridRent", True):
            return base_prices
        day = datetime.now().replace(
            hour=0, minute=0, second=0, microsecond=0
        ) + timedelta(days=days_ahead)
        return add_grid_rent_to_prices(
            base_prices,
            day,
            settings.get("GridRent", {}),
            settings_timezone(self.settings),
        )

    def _load_prices(self, today_tomo: str) -> list[float]:
        api_dict = self.price_dict
        today_energy = (
            api_dict.get("data", {})
            .get("viewer", {})
            .get("homes", [{}])[0]
            .get("currentSubscription", {})
            .get("priceInfo", {})
            .get(today_tomo, [])
        )
        energy_values = [item.get("total") for item in today_energy]
        return energy_values

    def _hour_now(self) -> int:
        """Position of the current hour in today's price list (DST-aware)."""
        index = current_hour_index(settings_timezone(self.settings))
        return min(index, max(len(self.today_prices) - 1, 0))
