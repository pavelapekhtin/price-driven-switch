import os
from datetime import datetime

import aiohttp
import tibber
from dotenv import load_dotenv
from loguru import logger
from python_graphql_client import GraphqlClient  # type: ignore
from tibber.home import TibberHome

TIBBER_API_ENDPOINT = "https://api.tibber.com/v1-beta/gql"

PRICE_NO_TAX_QUERY = """
{
    viewer {
        homes {
        currentSubscription{
            priceInfo{
            today {
                total
            }
            tomorrow {
                total
            }
            }
        }
        }
    }
}
"""

load_dotenv("price_driven_switch/config/.env", verbose=True)


def current_token() -> str:
    """The token as stored now; a replaced token (PUT tibber-token) shows here."""
    return str(os.environ.get("TIBBER_TOKEN"))


logger.add(
    "./logs/tibber_connection.log",
    rotation="1 week",
    retention="7 days",
    level="INFO",
)


class TibberConnection:
    def __init__(self, api_token: str | None = None) -> None:
        # None follows the stored token, read on every call.
        self._api_token = api_token

    @property
    def api_token(self) -> str:
        return current_token() if self._api_token is None else self._api_token

    async def get_prices(self) -> dict:
        response = await self.connection.execute_async(
            PRICE_NO_TAX_QUERY, headers={"Authorization": self.api_token}
        )
        try:
            _ = response["errors"]  #  Check if there are any errors in the response
            if response["errors"][0]["extensions"]["code"] == "UNAUTHENTICATED":
                raise ConnectionRefusedError(
                    "Authentication failed. Check your Tibber API token."
                )
        except KeyError:  # no errors in response
            pass

        return response

    @property
    def connection(self) -> GraphqlClient:
        return GraphqlClient(endpoint=TIBBER_API_ENDPOINT)

    async def check_token_validity(self) -> bool:
        try:
            _ = await self.get_prices()
        except ConnectionRefusedError:
            return False
        return True


class TibberRealtimeConnection:
    def __init__(self, api_token: str | None = None) -> None:
        self.api_token = current_token() if api_token is None else api_token
        self.power_reading: int = 0
        self.subscription_status: bool = False
        self.last_reading_at: datetime | None = None
        self.tibber_connection: tibber.Tibber | None = None
        self.home: TibberHome | None = None
        self.session: aiohttp.ClientSession | None = None

    async def initialize_tibber(self) -> None:
        if not self.tibber_connection:
            # Create session only after event loop is running
            if self.session is None:
                self.session = aiohttp.ClientSession()

            self.tibber_connection = tibber.Tibber(
                self.api_token,
                websession=self.session,
                user_agent="price_driven_switch",
            )
            await self.tibber_connection.update_info()
            self.home = self.tibber_connection.get_homes()[0]

    def _update_callback(self, data: dict) -> None:
        live_measurement = data.get("data", {}).get("liveMeasurement")
        if live_measurement:
            self.power_reading = live_measurement.get("power")
            self.subscription_status = True
            self.last_reading_at = datetime.now()
            logger.debug(f"Power reading: {self.power_reading}")
        else:
            self.subscription_status = False

    async def subscribe_to_realtime_data(self) -> None:
        if self.home is None:
            await self.initialize_tibber()

        await self.home.rt_subscribe(self._update_callback)  # type: ignore
        logger.info("Subscribed to realtime data")

    async def close(self):
        # Add logic here to gracefully close any connections or sessions
        if self.tibber_connection:
            logger.debug("Disconnecting from Tibber realtime subscription")
            await self.tibber_connection.rt_disconnect()
        if self.session:
            await self.session.close()
            logger.debug("Closed aiohttp session")
