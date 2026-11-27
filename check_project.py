"""Run the full regression and swap verification suites."""
from pathlib import Path
import sys
import traceback
import unittest

ROOT = Path(__file__).resolve().parent


def run_unittest_suite() -> tuple[int, unittest.TestResult]:
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'), top_level_dir=str(ROOT))
    if suite.countTestCases() == 0:
        print('No tests discovered in tests/', file=sys.stderr)
        return 0, unittest.TestResult()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    for status, failed_cases in (
        ('FAIL', (test for test, _ in result.failures)),
        ('ERROR', (test for test, _ in result.errors)),
        ('UNEXPECTED_SUCCESS', result.unexpectedSuccesses),
    ):
        for test in failed_cases:
            print(f'{status} {test.id()}')
    successful = result.testsRun > 0 and result.wasSuccessful()
    print(f'TEST SUMMARY total={result.testsRun} failures={len(result.failures)} '
          f'errors={len(result.errors)} skipped={len(result.skipped)} '
          f'expected_failures={len(result.expectedFailures)} '
          f'unexpected_successes={len(result.unexpectedSuccesses)} '
          f'result={"PASS" if successful else "FAIL"}')
    return result.testsRun, result


def run_swap_verification() -> tuple[int, list[tuple[str, str]]]:
    import swap_cases

    cases = (
        ('press-first-A-rejected', lambda: swap_cases.reject_case('A')),
        ('press-first-B-rejected', lambda: swap_cases.reject_case('B')),
        ('both-clean-swapped', swap_cases.swapped_case),
    )
    failures = []
    for name, case in cases:
        try:
            case()
        except BaseException:
            failures.append((name, traceback.format_exc()))
            print(f'SWAP FAIL {name}')
        else:
            print(f'SWAP PASS {name}')
    print(f'SWAP SUMMARY total={len(cases)} failures={len(failures)} '
          f'result={"PASS" if not failures else "FAIL"}')
    return len(cases), failures


def main():
    _, test_result = run_unittest_suite()
    swap_total, swap_failures = run_swap_verification()
    tests_successful = test_result.testsRun > 0 and test_result.wasSuccessful()
    successful = tests_successful and not swap_failures
    print(f'OVERALL SUMMARY regression={"PASS" if tests_successful else "FAIL"} '
          f'swap_cases={swap_total} swap_failures={len(swap_failures)} '
          f'result={"PASS" if successful else "FAIL"}')
    if swap_failures:
        for name, trace in swap_failures:
            print(f'SWAP ERROR DETAIL {name}\n{trace}', file=sys.stderr)
    return 0 if successful else 1


if __name__ == '__main__':
    raise SystemExit(main())
