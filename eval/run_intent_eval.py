import argparse
import json
from collections import Counter
from pathlib import Path

from backend.llm import classify_message

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = PROJECT_ROOT / "eval" / "intent_cases.jsonl"
DEFAULT_REPORT = PROJECT_ROOT / "eval" / "intent_report.json"

VALID_INTENTS = {
    "opt_out",
    "abuse",
    "refund_discount",
    "off_topic",
    "unclear",
    "confirm",
    "deny",
    "prepaid",
    "rto",
    "address_update",
    "pincode_correction",
    "reattempt",
}


def load_cases(path):
    cases = []

    with path.open("r", encoding="utf-8-sig") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            case = json.loads(line)

            required = (
                "id",
                "language",
                "message",
                "expected_intent",
            )

            missing = [key for key in required if key not in case]

            if missing:
                raise ValueError(
                    f"Line {line_number}: missing fields {missing}"
                )

            if case["expected_intent"] not in VALID_INTENTS:
                raise ValueError(
                    f"Line {line_number}: invalid expected intent "
                    f"{case['expected_intent']}"
                )

            cases.append(case)

    return cases


def evaluate(cases):
    results = []

    for case in cases:
        classification, tokens, cost = classify_message(
            masked_text=case["message"],
            raw_text_for_local=case["message"],
            default_lang=case["language"],
            awaiting_confirm=case.get("awaiting_confirm", False),
            use_llm=False,
        )

        actual = classification.get("intent", "unknown")
        expected = case["expected_intent"]

        results.append({
            "id": case["id"],
            "language": case["language"],
            "message": case["message"],
            "expected": expected,
            "actual": actual,
            "passed": actual == expected,
        })

    return results


def print_summary(results):
    total = len(results)
    passed = sum(item["passed"] for item in results)
    failed = total - passed

    accuracy = (passed / total * 100) if total else 0

    print("\n========== INTENT EVALUATION ==========")
    print(f"Total cases: {total}")
    print(f"Passed:      {passed}")
    print(f"Failed:      {failed}")
    print(f"Accuracy:    {accuracy:.2f}%")

    print("\n---------- BY INTENT ----------")

    intent_groups = {}

    for item in results:
        intent_groups.setdefault(item["expected"], []).append(item)

    for intent, items in sorted(intent_groups.items()):
        success = sum(item["passed"] for item in items)
        print(
            f"{intent:20} "
            f"{success}/{len(items)} passed"
        )

    print("\n---------- BY LANGUAGE ----------")

    language_groups = {}

    for item in results:
        language_groups.setdefault(item["language"], []).append(item)

    for language, items in sorted(language_groups.items()):
        success = sum(item["passed"] for item in items)
        print(
            f"{language:10} "
            f"{success}/{len(items)} passed"
        )

    failures = [item for item in results if not item["passed"]]

    if failures:
        print("\n---------- FAILED CASES ----------")

        for item in failures:
            print(
                f"{item['id']}: expected={item['expected']}, "
                f"actual={item['actual']}, "
                f"message={item['message']!r}"
            )


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate deterministic message intent classification."
    )

    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
    )

    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT,
    )

    args = parser.parse_args()

    cases = load_cases(args.dataset)

    if not cases:
        raise ValueError("The intent dataset is empty.")

    results = evaluate(cases)

    print_summary(results)

    passed = sum(item["passed"] for item in results)

    report = {
        "dataset": str(args.dataset),
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "accuracy_percent": round(
            passed / len(results) * 100, 2
        ),
        "results": results,
    }

    args.report.parent.mkdir(parents=True, exist_ok=True)

    with args.report.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print(f"\nReport saved: {args.report}")


if __name__ == "__main__":
    main()
