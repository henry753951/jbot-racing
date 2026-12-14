import asyncio
import threading
from collections.abc import Iterator

import pytest
from fake_racer import FakeRacer


@pytest.fixture
def racer() -> Iterator[FakeRacer]:
    fake = FakeRacer()
    thread = threading.Thread(target=asyncio.run, args=(fake.run(),))
    thread.start()
    fake.wait_ready()
    yield fake
    fake.shut_down()
    thread.join(5)
    assert not thread.is_alive()
