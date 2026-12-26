
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


# Ensure project root is importable when running this script directly.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models import Base, Conversation, Shipment
import backend.agent as agent_module
from backend.agent import handle_customer_message


class NoNetworkTMS:
    """Prevent accidental TMS network calls during offline evaluation."""

    def __getattr__(self, name: str):
        raise AssertionError(
            f"Unexpected TMS method call during offline evaluation: {name}"
        )


def normalize_action(value: Any) -> str:
    if value is None:
        return "unknown"

    return (
        str(value)
        .strip()
        .lower()
        .replace("-", "_")
        .replace(" ", "_")
    )


def get_actual_action(
    conversation: Conversation,
    captured_intents: list[str],
    captured_reply_intents: list[str],
) -> str:

    # Prefer the final outcome recorded by the application.
    if conversation.outcome:
        return normalize_action(conversation.outcome)

    # Check whether an action is awaiting customer confirmation.
    pending = conversation.pending_action or {}

    if isinstance(pending, dict):
        outcome = pending.get("outcome")

        if outcome:
            return normalize_action(outcome)

        action = pending.get("action")

        if action:
            action = normalize_action(action)

            if action == "address":
                return "address_update"

            if action == "payment_mode":
                return "prepaid"

            return action

    # Prefer the actual bot response intent.
    if captured_reply_intents:
        return normalize_action(captured_reply_intents[-1])

    # Fall back to the internal classifier intent.
    if captured_intents:
        return normalize_action(captured_intents[-1])

    return "unknown"


def load_dataset(
    dataset_path: Path,
    limit: int | None,
) -> list[dict[str, Any]]:

    records = []

    with dataset_path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            try:
                record = json.loads(line)

            except json.JSONDecodeError:
                print(f"Skipping invalid JSON at line {line_number}")
                continue

            if not isinstance(record, dict):
                print(f"Skipping invalid record at line {line_number}")
                continue

            records.append(record)

            if limit is not None and len(records) >= limit:
                break

    return records


def evaluate_record(
    record: dict[str, Any],
    index: int,
    SessionLocal,
    tms,
    base_date: date,
) -> dict[str, Any]:

    conversation_id = str(
        record.get("conversation_id", f"case-{index}")
    )

    reason_code = str(record.get("reason_code") or "UNKNOWN")
    language = str(record.get("language") or "en")
    brand = str(record.get("brand") or "default")
    city = str(record.get("city") or "")

    customer_turns = record.get("customer_turns")
    gold = record.get("gold")

    if not isinstance(gold, dict) or not gold.get("action"):
        return {
            "conversation_id": conversation_id,
            "reason_code": reason_code,
            "status": "skipped",
            "reason": "Missing gold.action",
        }

    expected = normalize_action(gold["action"])

    if not isinstance(customer_turns, list):
        return {
            "conversation_id": conversation_id,
            "reason_code": reason_code,
            "expected": expected,
            "status": "skipped",
            "reason": "Invalid customer_turns format",
        }

    # No customer message means the bot must remain silent.
    if not customer_turns:
        actual = "no_reply"

        return {
            "conversation_id": conversation_id,
            "reason_code": reason_code,
            "expected": expected,
            "actual": actual,
            "status": "passed" if actual == expected else "failed",
            "turn_count": 0,
        }

    if any(not isinstance(turn, str) for turn in customer_turns):
        return {
            "conversation_id": conversation_id,
            "reason_code": reason_code,
            "expected": expected,
            "status": "skipped",
            "reason": "Non-string customer turn",
        }

    captured_intents: list[str] = []
    captured_reply_intents: list[str] = []

    session = SessionLocal()

    try:
        tenant_hash = hashlib.sha256(
            conversation_id.encode("utf-8")
        ).hexdigest()[:32]

        shipment = Shipment(
            tenant_hash=tenant_hash,
            awb=f"EVAL-{index}-{conversation_id[:12]}",
            reason_code=reason_code,
            brand=brand,
            city=city,
            pincode="",
            preferred_language=language,
            source="eval",
        )

        session.add(shipment)
        session.flush()

        conversation = Conversation(
            shipment_id=shipment.id,
            language=language,
            state="OPEN",
        )

        session.add(conversation)
        session.flush()

        # Capture local classifier intents for diagnostic fallback.
        original_classifier = agent_module.classify_message

        def capture_classifier(*args, **kwargs):
            result = original_classifier(*args, **kwargs)

            if isinstance(result, tuple) and result:
                classification = result[0]

                if isinstance(classification, dict):
                    intent = classification.get("intent")

                    if intent:
                        captured_intents.append(str(intent))

            return result

        agent_module.classify_message = capture_classifier

        try:
            # Process all turns in order using the same conversation.
            for customer_text in customer_turns:

                replies = handle_customer_message(
                    session=session,
                    conv=conversation,
                    shipment=shipment,
                    customer_text=customer_text,
                    tms=tms,
                    api_key=None,
                    use_llm=False,
                    base_date=base_date,
                )

                # Capture what the bot actually returned.
                for reply in replies:
                    if isinstance(reply, dict) and reply.get("intent"):
                        captured_reply_intents.append(
                            str(reply["intent"])
                        )

                session.flush()

        finally:
            # Always restore the original classifier.
            agent_module.classify_message = original_classifier

        actual = get_actual_action(
            conversation,
            captured_intents,
            captured_reply_intents,
        )

        initial_intent = (
            normalize_action(captured_intents[0])
            if captured_intents
            else "unknown"
        )

        return {
            "conversation_id": conversation_id,
            "reason_code": reason_code,
            "expected": expected,
            "actual": actual,
            "initial_intent": initial_intent,
            "expected_intent": None,
            "intent_match": None,
            "status": "passed" if actual == expected else "failed",
            "turn_count": len(customer_turns),
        }

    except Exception as exc:
        session.rollback()

        # Never include customer message contents in error reports.
        return {
            "conversation_id": conversation_id,
            "reason_code": reason_code,
            "status": "error",
            "error": f"{type(exc).__name__}: {str(exc)[:250]}",
        }

    finally:
        session.close()


def main():

    parser = argparse.ArgumentParser(
        description="Offline evaluation for the NDR Rescue agent"
    )

    parser.add_argument(
        "--dataset",
        required=True,
        help="Path to the JSONL evaluation dataset",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Evaluate only the first N conversations",
    )

    parser.add_argument(
        "--base-date",
        default=date.today().isoformat(),
        help="Reference date in YYYY-MM-DD format",
    )

    args = parser.parse_args()

    dataset_path = Path(args.dataset)

    if not dataset_path.exists():
        raise FileNotFoundError(
            f"Dataset not found: {dataset_path}"
        )

    base_date = date.fromisoformat(args.base_date)

    records = load_dataset(
        dataset_path,
        args.limit,
    )

    if not records:
        print("No valid dataset records found.")
        return

    # Create a fresh in-memory SQLite database.
    engine = create_engine("sqlite:///:memory:")

    Base.metadata.create_all(engine)

    SessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    # No real TMS client is used.
    tms = NoNetworkTMS()

    results = []

    print(f"\nEvaluating {len(records)} conversations...")
    print("Groq: DISABLED")
    print("TMS write-backs: DISABLED")
    print("Database: isolated in-memory SQLite")
    print()

    for index, record in enumerate(records, start=1):

        result = evaluate_record(
            record=record,
            index=index,
            SessionLocal=SessionLocal,
            tms=tms,
            base_date=base_date,
        )

        results.append(result)

        if index % 50 == 0:
            print(f"Processed {index}/{len(records)}")

    # Calculate final metrics.
    passed = sum(
        result["status"] == "passed"
        for result in results
    )

    failed = sum(
        result["status"] == "failed"
        for result in results
    )

    errors = sum(
        result["status"] == "error"
        for result in results
    )

    skipped = sum(
        result["status"] == "skipped"
        for result in results
    )

    evaluated = passed + failed

    accuracy = (
        passed / evaluated * 100
        if evaluated
        else 0.0
    )

    # Measure first-message intent classification separately.
    intent_results = [
        result
        for result in results
        if result.get("status") in ("passed", "failed")
        and result.get("expected") != "no_reply"
        and result.get("expected_intent") is not None
        and result.get("initial_intent") not in (None, "unknown")
    ]

    intent_evaluated = len(intent_results)
    intent_passed = sum(
        result.get("intent_match") is True
        for result in intent_results
    )
    intent_failed = intent_evaluated - intent_passed

    intent_accuracy = (
        intent_passed / intent_evaluated * 100
        if intent_evaluated
        else 0.0
    )

    action_distribution = Counter(
        result["expected"]
        for result in results
        if result["status"] in ("passed", "failed")
    )

    report = {
        "dataset": str(dataset_path),
        "base_date": base_date.isoformat(),
        "total_records": len(records),
        "evaluated": evaluated,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "skipped": skipped,
        "accuracy_percent": round(accuracy, 2),
        "intent_evaluated": intent_evaluated,
        "intent_passed": intent_passed,
        "intent_failed": intent_failed,
        "intent_accuracy_percent": round(intent_accuracy, 2),
        "action_distribution": dict(action_distribution),
        "results": results,
    }

    report_path = PROJECT_ROOT / "eval" / "report.json"

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n========== EVALUATION REPORT ==========")
    print(f"Total records:   {len(records)}")
    print(f"Evaluated:       {evaluated}")
    print(f"Passed:          {passed}")
    print(f"Failed:          {failed}")
    print(f"Errors:          {errors}")
    print(f"Skipped:         {skipped}")
    print(f"Workflow accuracy: {accuracy:.2f}%")
    print(f"Intent evaluated:  {intent_evaluated}")
    print(f"Intent passed:     {intent_passed}")
    print(f"Intent failed:     {intent_failed}")
    if intent_evaluated:
        print(f"Intent accuracy:   {intent_accuracy:.2f}%")
    else:
        print("Intent accuracy:   N/A (no expected intent labels)")

    print(f"\nReport saved: {report_path}")

    issues = [
        result
        for result in results
        if result["status"] in ("failed", "error", "skipped")
    ]

    if issues:
        print("\n---------- ISSUES ----------")

        for result in issues[:30]:
            print(
                f"{result.get('conversation_id')} | "
                f"{result.get('reason_code', '')} | "
                f"expected={result.get('expected', '')} | "
                f"actual={result.get('actual', '')} | "
                f"status={result['status']} | "
                f"{result.get('error', result.get('reason', ''))}"
            )

    engine.dispose()


if __name__ == "__main__":
    main()
