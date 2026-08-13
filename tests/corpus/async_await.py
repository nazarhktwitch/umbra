"""async/await: coroutines run through asyncio."""

import asyncio


async def fetch(item):
    await asyncio.sleep(0)
    return item * 2


async def main_coro():
    results = await asyncio.gather(*(fetch(i) for i in range(4)))
    return sorted(results)


def main():
    return asyncio.run(main_coro())
