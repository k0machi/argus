import asyncio

from argus.backend.service.staging_snapshot import run_units


async def test_runs_every_unit_with_at_most_the_given_workers():
    running = 0
    peak = 0
    done = []
    created = 0

    async def unit(index: int) -> None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0)
        done.append(index)
        running -= 1

    def units():
        nonlocal created
        for index in range(200):
            created += 1
            assert created - len(done) <= 3
            yield lambda index=index: unit(index)

    await run_units(units(), workers=3)

    assert sorted(done) == list(range(200))
    assert peak == 3
