#!/usr/bin/python3
"""Runs field scenarios and decides pass or fail. Start it through dev/run-field.sh.

  run.py [--list] [--all] [NAME ...]

Without names it runs the suite: every scenario that states what the mod must
do. --all adds the probes, kept from the December 2026 field test: they record
what happens (a control run, a measurement of the old behaviour) and are not
part of the verdict unless named.

Each scenario gets its own server and its own clients on private displays.
FIELD_JOBS of them run at once (default 4), started 14 s apart. The exit
status is non-zero when a check fails, a scenario dies, a server or client log
holds a script or engine error, or a result is missing. Logs, results and
screenshots: .run/field/results/.
"""
import json
import os
import signal
import subprocess
import sys
import time

import rig
import scn


def registry():
    import fixes
    import scenarios
    return {**scenarios.SCENARIOS, **fixes.SCENARIOS}


def one(name):
    fn, kw = registry()[name]
    return scn.run(name, fn, **kw)


def result(name):
    path = os.path.join(scn.RESULTS, name + ".json")
    if not os.path.exists(path):
        return None
    return json.load(open(path))


def verdict(name, started):
    """(ok, one line) for a scenario, from the result it wrote in this run."""
    path = os.path.join(scn.RESULTS, name + ".json")
    res = result(name) if os.path.exists(path) and os.path.getmtime(path) >= started else None
    if not res:
        return False, "no result: the scenario died before writing one (see the log)"
    fails = [c for c in res["checks"] if not c["ok"]]
    line = f'{len(res["checks"]) - len(fails)} of {len(res["checks"])} checks, {res["seconds"]} s'
    if res.get("error"):
        return False, line + "; " + res["error"]
    if fails:
        return False, line + "; failed: " + "; ".join(f'{c["key"]} ({c["detail"][:160]})' for c in fails)
    return True, line


def many(names):
    jobs = int(os.environ.get("FIELD_JOBS", "4"))
    started, waiting, running = time.time(), list(names), {}
    last_start = 0

    def stop_all(*_):
        for p in running.values():
            p.send_signal(signal.SIGTERM)
        for p in running.values():
            p.wait()
        sys.exit(130)

    signal.signal(signal.SIGTERM, stop_all)
    signal.signal(signal.SIGINT, stop_all)
    while waiting or running:
        for n, p in list(running.items()):
            if p.poll() is not None:
                del running[n]
                ok, line = verdict(n, started)
                print(f'{"PASS" if ok else "FAIL"} {n}: {line}', flush=True)
        if waiting and len(running) < jobs and time.time() - last_start >= 14:
            n = waiting.pop(0)
            log = open(os.path.join(scn.RESULTS, n + ".log"), "w")
            running[n] = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--one", n], stdout=log,
                                          stderr=subprocess.STDOUT, cwd=rig.ROOT, start_new_session=True)
            last_start = time.time()
        time.sleep(1)
    verdicts = {n: verdict(n, started) for n in names}
    bad = [n for n, (ok, _) in verdicts.items() if not ok]
    checks = sum(len(result(n)["checks"]) for n in names if result(n))
    if bad:
        print(f"FAILED: {len(bad)} of {len(names)} scenarios ({', '.join(bad)})")
        return 1
    print(f"ALL PASS: {len(names)} scenarios, {checks} checks")
    return 0


def main(args):
    reg = registry()
    suite = [n for n, (_, kw) in reg.items() if not kw.get("probe")]
    if "--list" in args:
        for n, (_, kw) in reg.items():
            print(f'{n:28s} {"probe  " if kw.get("probe") else "       "}{"space-age  " if kw.get("dlc") else "base       "}{kw.get("title", "")}')
        return 0
    if args[:1] == ["--one"]:
        return 0 if one(args[1]) else 1
    names = [a for a in args if not a.startswith("--")] or (list(reg) if "--all" in args else suite)
    unknown = [n for n in names if n not in reg]
    if unknown:
        print("unknown scenario: " + ", ".join(unknown) + "   (--list shows them)")
        return 2
    if not os.access(rig.FACTORIO, os.X_OK):
        print(f"no Factorio binary at {rig.FACTORIO} (set FACTORIO=)")
        return 2
    return many(names)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
