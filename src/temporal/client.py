import asyncio

from temporalio.client import Client

from src.core.config import TEMPORAL_ADDRESS

_client: Client | None = None
_lock = asyncio.Lock()


async def get_client(address: str = TEMPORAL_ADDRESS) -> Client:
    return await Client.connect(address)


async def get_shared_client() -> Client:
    global _client
    if _client is None:
        async with _lock:
            if _client is None:
                _client = await Client.connect(TEMPORAL_ADDRESS)
    return _client


async def close_shared_client() -> None:
    global _client
    _client = None
