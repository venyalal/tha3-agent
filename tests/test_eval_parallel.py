"""The call cap holds when several processes share one counter."""

import multiprocessing

from eval.backend import CountedBackend, StopRun, calls_used


class Echo:
    def generate(self, prompt, tag):
        return "{}"


def _spend(folder):
    backend = CountedBackend(Echo(), f"{folder}/calls.json", f"{folder}/raw.jsonl", cap=30)
    try:
        for _ in range(20):
            backend.generate("p", "t")
    except StopRun:
        pass


def test_cap_holds_across_processes(tmp_path):
    workers = [multiprocessing.Process(target=_spend, args=(str(tmp_path),)) for _ in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert [w.exitcode for w in workers] == [0, 0, 0, 0]
    assert calls_used(f"{tmp_path}/calls.json") == 30
