"""Measure five equivalent catalogue queries and actual native reference reuse."""
from pathlib import Path
import argparse
import json
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--families', nargs='+', help='Also compare serial and two-worker execution of these registered families')
    args = parser.parse_args()
    from reproducibility.check_bootstrap import native_windows_information
    native_windows_information()
    from reproducibility import run, workflow
    from reproducibility.workflow_engine import MetadataCache, atomic_json, source_identity, preflight
    admission = preflight(args.output, 128 * 1024 ** 2)
    if not admission['passed']:
        raise RuntimeError('; '.join(admission['errors']))
    args.output.mkdir(parents=True, exist_ok=False)
    before = source_identity(ROOT, run.verification_sources())
    result = {'schema_version': 1, 'passed': False, 'status': 'running', 'sources': before, 'versions': run.versions()}
    def checkpoint(stage):
        result['stage'] = stage
        atomic_json(args.output / 'benchmark.json', result)
        print(stage, flush=True)
    checkpoint('catalogue-rebuild-baseline')
    cache = MetadataCache(args.output / 'inventory-cache')
    run._INVENTORY_CACHE = cache
    # Baseline rebuilds the identical immutable facts for every query, matching
    # the original repeated-work mechanism; status scoring is measured separately.
    started = time.perf_counter()
    baseline = [run._build_inventory() for _ in range(5)]
    baseline_seconds = time.perf_counter() - started
    result['rebuild_five_seconds'] = baseline_seconds
    checkpoint('verified-catalogue-first-and-repeat')
    started = time.perf_counter()
    fresh = run.inventory()
    first_seconds = time.perf_counter() - started
    started = time.perf_counter()
    repeat = [run.inventory() for _ in range(4)]
    repeat_seconds = time.perf_counter() - started
    assert all(value == baseline[0] for value in baseline)
    expected = [dict(row, executed_subcontracts='') for row in baseline[0]['rows']]
    assert fresh == expected and all(value == expected for value in repeat)
    result.update({'workload': 'five complete unchanged callable/options catalogue queries',
              'rebuild_five_seconds': baseline_seconds, 'first_verified_query_seconds': first_seconds,
              'four_repeat_queries_seconds': repeat_seconds,
              'verified_five_seconds': first_seconds + repeat_seconds,
              'complete_rows_equal': True})
    checkpoint('catalogue-finished')
    if args.native:
        checkpoint('native-reference-first-and-reuse')
        from reproducibility import reference_runtime as native
        os.environ['PYFLASH_VERIFICATION_CACHE'] = str(args.output / 'reference-cache')
        queries = [{'key': 'ordinary-and-nonfinite', 'code': 'c(1,2,NA_real_,Inf,-Inf)'}]
        token = workflow._REQUEST.set({'fresh': False})
        try:
            started = time.perf_counter()
            first = native.execute_queries(queries, args.output / 'native-first', name='ordinary')
            native_first = time.perf_counter() - started
            started = time.perf_counter()
            second = native.execute_queries(queries, args.output / 'native-repeat', name='ordinary')
            native_repeat = time.perf_counter() - started
            assert first == second
            result['native'] = {'first_seconds': native_first, 'verified_reuse_seconds': native_repeat,
                                'complete_payload_equal': True}
        finally:
            workflow._REQUEST.reset(token)
    if args.families:
        checkpoint('families-serial')
        identity = workflow.family_identity({'sources': [{'path': key, 'sha256': value} for key, value in before.items()],
                                             'versions': result['versions']})
        started = time.perf_counter()
        serial = workflow.run_families(args.output / 'families-serial', args.families, identity, fresh=True)
        serial_seconds = time.perf_counter() - started
        checkpoint('families-two-workers')
        started = time.perf_counter()
        parallel = workflow.run_families(args.output / 'families-parallel', args.families, identity, workers=2, fresh=True)
        parallel_seconds = time.perf_counter() - started
        assert serial == parallel
        result['families'] = {'names': args.families, 'serial_seconds': serial_seconds,
                              'two_workers_seconds': parallel_seconds, 'complete_rows_equal': True}
    after = source_identity(ROOT, run.verification_sources())
    result['source_changes'] = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    result['passed'] = not result['source_changes']
    result['status'] = 'finished'
    atomic_json(args.output / 'benchmark.json', result)
    print(json.dumps({key: value for key, value in result.items() if key not in {'sources', 'versions'}}, indent=2))
    if not result['passed']:
        raise SystemExit(1)


def main():
    try:
        _main()
    except BaseException as error:
        # A failed benchmark must not leave its last checkpoint looking active.
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument('--output', type=Path)
        args, _ = parser.parse_known_args()
        if args.output and (args.output / 'benchmark.json').is_file():
            import traceback
            from reproducibility.workflow_engine import atomic_json
            path = args.output / 'benchmark.json'
            result = json.loads(path.read_text(encoding='utf-8'))
            result.update(status='failed', passed=False,
                          error=type(error).__name__ + ': ' + str(error),
                          traceback=traceback.format_exc())
            atomic_json(path, result)
        raise


if __name__ == '__main__':
    main()
