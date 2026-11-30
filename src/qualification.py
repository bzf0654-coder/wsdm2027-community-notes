"""Run qualification with logs suitable for a public Actions repository."""

import argparse
import re
import subprocess
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

import dotenv

from check_scores import _evaluation_outcomes, get_all_test_notes_written
from cnapi.x_api import ERROR_REASONS, XApiError, has_oauth_credentials
from main import _check_setup, _xurl_error_details
from main import main as run_writer


def _http_status(details: str) -> str:
    match = re.search(
        r'(?i)(?:error making request:\s*|"status"\s*:\s*|HTTP\s+)([45]\d{2})\b',
        details,
    )
    if not match:
        return "HTTP status unavailable"
    reason = next(
        (reason for reason in ERROR_REASONS if f"[{reason}]" in details), None
    )
    return f"HTTP {match[1]} [{reason}]" if reason else f"HTTP {match[1]}"


def _print_scores(notes: list[dict]) -> None:
    evaluators = ("ClaimOpinion", "UrlValidity", "HarassmentAbuse")
    buckets = ("high", "medium", "low")
    counts: Counter[tuple[str, str]] = Counter()
    pending = 0
    for note in notes:
        outcomes = _evaluation_outcomes(note)
        if not outcomes:
            pending += 1
        for outcome in outcomes:
            evaluator = outcome.get("evaluator_type")
            bucket = outcome.get("evaluator_score_bucket")
            if evaluator in evaluators and bucket in buckets:
                counts[evaluator, bucket] += 1

    print(f"X reports {len(notes)} test notes, {pending} awaiting evaluation.")
    for evaluator in evaluators:
        statistics = ", ".join(
            f"{bucket}={counts[evaluator, bucket]}" for bucket in buckets
        )
        print(f"{evaluator} (all returned notes): {statistics}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--num-posts", type=int, default=5)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--submit-test-notes", action="store_true")
    parser.add_argument("--scores-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.num_posts <= 100 or not 1 <= args.concurrency <= args.num_posts:
        parser.error(
            "Provide 1 to 100 posts and concurrency between 1 and the post count."
        )

    if not has_oauth_credentials():
        print("The runner is missing at least one of its four X OAuth secrets.")
        return 1

    errors = StringIO()
    try:
        with redirect_stdout(errors), redirect_stderr(errors):
            dotenv.load_dotenv()
            if args.scores_only:
                notes = get_all_test_notes_written()
            else:
                _check_setup()
                counts = run_writer(
                    num_posts=args.num_posts,
                    dry_run=not args.submit_test_notes,
                    concurrency=args.concurrency,
                    test_mode=True,
                )
    except SystemExit as exc:
        message = str(exc)
        if message.startswith("XAI_API_KEY is not set"):
            print("Missing Actions secret XAI_API_KEY.")
        elif message.startswith("xurl is not installed"):
            print("The runner could not find xurl.")
        else:
            print(f"X eligible-post request failed ({_http_status(message)}).")
        return 1
    except (subprocess.CalledProcessError, XApiError) as exc:
        print(f"X scores request failed ({_http_status(_xurl_error_details(exc))}).")
        return 1
    except Exception:  # noqa: BLE001 - Exception details can include private feed data.
        print(
            "Qualification could not finish because of an unexpected response or runner error."
        )
        return 1

    if args.scores_only:
        _print_scores(notes)
        return 0

    print(f"Mode: {'test submission' if args.submit_test_notes else 'dry run'}")
    print(
        f"X returned {counts.total()} eligible posts (requested up to {args.num_posts})."
    )
    reviewed = (
        counts["drafted"]
        + counts["skipped"]
        + counts["submitted"]
        + counts["submission_error"]
    )
    print(
        f"Grok decisions: {reviewed}. Drafts: {counts['drafted']}. Skips: {counts['skipped']}."
    )
    print(f"X test notes accepted: {counts['submitted']}.")
    print(
        f"Research errors: {counts['research_error']}. Submission errors: {counts['submission_error']}."
    )

    if counts["research_error"] or counts["submission_error"]:
        print(_http_status(errors.getvalue()))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
