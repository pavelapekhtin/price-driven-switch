from pydantic import BaseModel


class RootInfo(BaseModel):
    message: str
    endpoints: dict[str, str]


class SubscriptionInfo(BaseModel):
    power_reading: int | None
    # A live connection reports a bool, which `int | str` serialises as 1/0;
    # without a connection this is the string "Not connected".
    subscription_status: int | str


class ApplianceList(BaseModel):
    appliances: list[str]
