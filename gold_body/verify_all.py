"""ONE command that checks BOTH parts and the connection between them:   python verify_all.py

Stop the running bot first (Ctrl+C). MT5 must be open and logged in to the DEMO account.
Nothing is traded: the live safety tests use traps that block every order.
"""
import os
import subprocess
import sys

summary = []


def step(title, fn):
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)
    try:
        ok = bool(fn())
    except Exception as e:
        print(f"  FAIL  could not run this step -> {e!r}")
        ok = False
    summary.append((title, ok))


def pytest_in(folder, target=None):
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"] + ([target] if target else [])
    return subprocess.run(cmd, cwd=folder).returncode == 0


def main(exe=None):
    here = os.path.dirname(os.path.abspath(__file__))
    import goldmodel
    model_dir = os.path.dirname(os.path.dirname(goldmodel.__file__))

    step("1. BODY automatic tests (your part)", lambda: pytest_in(here))
    step("2. BRAIN automatic tests (teammate's part)", lambda: pytest_in(model_dir, "tests"))

    import verify_connection
    step("3. BRAIN + BODY: real model signals through the Body rules", verify_connection.run)

    import check_all
    step("4. LIVE MT5: every agent", lambda: check_all.run(exe))

    import live_safety_test
    step("5. LIVE MT5: safety rules (nothing is traded)", lambda: live_safety_test.run(exe))

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    for title, ok in summary:
        print(f"  {'PASS' if ok else 'FAIL'}  {title}")
    all_ok = all(ok for _, ok in summary)
    print("\nBOTH PARTS WORK TOGETHER. Safe to upload to GitHub." if all_ok else
          "\nSomething failed. Do NOT upload yet. Send me the first FAIL line.")
    return all_ok


if __name__ == "__main__":
    main()
