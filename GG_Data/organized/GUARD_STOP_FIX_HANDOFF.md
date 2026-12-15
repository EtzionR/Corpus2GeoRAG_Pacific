# Guard-stop P1 fix — frozen successor for re-review

**This is a narrowly scoped alternative safety policy for the new C/D route. The old run.py guard remains unchanged but is NOT invoked by this route. The route still requires explicit approval after this finding is closed. No real DB, CPU processing, full-corpus work, deployment, deletion or policy change was performed.**

The predecessor `../geoai_resource_gate_20261104` remains frozen and NO-GO. Inherited reports/manifests describe that predecessor; the current handoff is this file and `GUARD_STOP_FIX_MANIFEST.json`. Only `two_volume_resume.py` changed among inherited files. The successor was copied as code/small evidence only (3,935,663 B); no toy DBs, large outputs or source data were copied.

## Confirmed defect and fix

The independent counterexample was reproduced in a real subprocess before the fix: diagnostic `Path.write_text` raised OSError, only the observer died, and the process returned `SUCCESS_RETURNED` with exit 0.

The fixed caller:

- Latches any observed guard failure before attempting diagnostics, so a later lower reading cannot clear it.
- Writes diagnostics on a daemon thread as best effort; the join wait is at most 20 ms. Write errors, diagnostic thread errors and blocked diagnostic I/O cannot prevent `os._exit(83)` in `finally`.
- Treats resource-sampling exceptions and unexpected watcher exceptions as fatal, through the same stop path.
- Checks resources synchronously after export, stops/joins the watcher to complete any in-flight sample, refuses an unhealthy/failed watcher, and checks synchronously again before publishing the success result. No success file/return is allowed after a latched failure.

No numeric threshold, disk reserve, SQLite heap/page/temp cap, root rule, snapshot semantic, source authority or batch identity changed. The inherited real-input RAM/SQLite evidence was not recomputed because those paths are byte-identical. This fix adds only monitor/termination handling.

## Actual process evidence

`tests/test_guard_process_stop.py` never mocks `os._exit`. Each child uses tiny synthetic work stubs and temporary C paths; it never writes a model. Seven fault children must exit **83**, must have entered synthetic work, and must have neither `SUCCESS_RETURNED` nor the final `run_result.json`:

1. RSS violation plus diagnostic write OSError.
2. RSS violation plus diagnostic write blocked for 10 seconds.
3. Observer RSS sampling OSError.
4. Observer disk sampling OSError.
5. Sampling OSError plus diagnostic OSError.
6. Short work completing before periodic observation, with final synchronous RSS violation.
7. Short work with final synchronous sampling OSError.

A healthy short child exits **0** and returns/publishes success. Durable per-process records are under `guard_subprocess_evidence_0001/**/process_result.json`. That named evidence root is retained: do not reuse it as pytest --basetemp, because pytest can clear an existing basetemp. For re-review rerun the generic test command with default/new temporary space.

The focused 8 subprocess cases passed; all 113 focused package tests passed in 64.21 s. A final focused run retained the process records. Exact commands, outcomes and the preexisting pyreadline3 destructor warning after pytest exit 0 are in `GUARD_STOP_FIX_TEST_RESULTS.json`. The original independent test is a defect-reproduction test expecting unsafe behavior and mocking os._exit; the new regressions assert actual child termination instead.

## Review scope and remaining gate

Review `GUARD_STOP_FIX.patch`, `two_volume_resume.py`, `tests/test_guard_process_stop.py`, the per-child process records and the frozen manifest. Source hashes and all other inherited files are checked by the freeze script. No worker is active against this successor.

The result is ready for independent re-review, **not permission for real execution**. The C/D route remains an alternative policy whose activation needs explicit approval after closure of this P1. Prior resource limitations still apply: first fresh batch only, separately checked volumes, retained-partial inventory before any recovery, reasoned NTFS/QA margins, and no claim that a full model allocation has already been measured.
