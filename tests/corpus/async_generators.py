"""Async generators and async context managers."""

import asyncio


async def gen():
    for i in range(3):
        await asyncio.sleep(0)
        yield i


class AsyncCtx:
    def __init__(self):
        self.events = []

    async def __aenter__(self):
        self.events.append("enter")
        return self

    async def __aexit__(self, *exc):
        self.events.append("exit")
        return False


async def main_coro():
    collected = [x async for x in gen()]
    ctx = AsyncCtx()
    async with ctx:
        ctx.events.append("body")
    return {"items": collected, "events": ctx.events}


def main():
    return asyncio.run(main_coro())
