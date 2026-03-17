"""
test_llm.py — Tests for llm.py Gateway bridge.

Run with: python3 test_llm.py
"""

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from llm import chat, chat_json, LLMClient


def run(label: str, fn):
    try:
        fn()
        print(f"  PASS  {label}")
    except Exception as e:
        print(f"  FAIL  {label}: {e}")


def t1_basic_pong():
    r = chat("reply PONG only", max_tokens=10, temperature=0)
    assert "PONG" in r.upper(), f"Expected PONG, got: {r!r}"


def t2_model_hint_gpt5mini():
    r = chat(
        "What is 6*7? Reply with the number only.",
        model="github-copilot/gpt-5-mini",
        max_tokens=10,
        temperature=0,
    )
    assert "42" in r, f"Expected 42, got: {r!r}"


def t3_model_hint_gpt4o():
    r = chat(
        "Reply with the word HELLO in all caps, nothing else.",
        model="github-copilot/gpt-4o",
        max_tokens=10,
        temperature=0,
    )
    assert "HELLO" in r.upper(), f"Expected HELLO, got: {r!r}"


def t4_system_prompt_zorp():
    r = chat(
        "What is your name?",
        system="You are a robot named ZORP. Always introduce yourself as ZORP.",
        max_tokens=30,
        temperature=0,
    )
    assert "ZORP" in r.upper(), f"Expected ZORP, got: {r!r}"


def t5_json_response():
    data = chat_json('Return exactly this JSON object: {"status": "ok"}', max_tokens=30)
    assert isinstance(data, dict), f"Expected dict, got: {type(data)}"
    assert data.get("status") == "ok", f"Expected status=ok, got: {data!r}"


def t6_llm_client():
    client = LLMClient(max_tokens=20, temperature=0)
    r = client.complete("Say READY in all caps, nothing else.")
    assert "READY" in r.upper(), f"Expected READY, got: {r!r}"


def t7_yes_no_action_email():
    prompt = """You are classifying an email to decide if it requires an AI assistant to take action.

Email subject: Project deadline update
Email body (first 1500 chars):
Hi team, could you please update the deadline for the project from Friday to next Monday? We need to adjust the schedule.

Does this email contain a request, question, instruction, or task that requires the AI assistant to DO something?

Reply with ONLY one word: YES or NO."""
    r = chat(prompt, max_tokens=5, temperature=0)
    assert r.strip().upper().startswith("YES"), f"Expected YES, got: {r!r}"


def t8_yes_no_no_action_email():
    prompt = """You are classifying an email to decide if it requires an AI assistant to take action.

Email subject: Document attached
Email body (first 1500 chars):
Please find attached the document you requested last week. Let me know if you have any questions.

Does this email contain a request, question, instruction, or task that requires the AI assistant to DO something?

Reply with ONLY one word: YES or NO."""
    r = chat(prompt, max_tokens=5, temperature=0)
    assert r.strip().upper().startswith("NO"), f"Expected NO, got: {r!r}"


if __name__ == "__main__":
    print("Running LLM bridge tests...\n")
    run("T1: Basic chat → PONG", t1_basic_pong)
    run("T2: Model hint gpt-5-mini → 42", t2_model_hint_gpt5mini)
    run("T3: Model hint gpt-4o → HELLO", t3_model_hint_gpt4o)
    run("T4: System prompt → ZORP", t4_system_prompt_zorp)
    run("T5: JSON response → {status: ok}", t5_json_response)
    run("T6: LLMClient instance", t6_llm_client)
    run("T7: YES/NO action email → YES", t7_yes_no_action_email)
    run("T8: YES/NO non-action email → NO", t8_yes_no_no_action_email)
    print("\nDone.")
