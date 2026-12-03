from temporalio.client import Client

from src.core.config import TEMPORAL_ADDRESS


async def get_client(address: str = TEMPORAL_ADDRESS) -> Client:
    return await Client.connect(address)
