"""Standalone offline simulation. No real scanner, Docker, provider or transport."""
from unittest.mock import patch

from scripts.rehearsal_demo import sandbox, r, c


def main():
    production = c.FORMAT
    print("SIMULATION ONLY | mock scanner and tests | LIVE PUBLICATION BLOCKED")
    with sandbox() as (args, _, _):
        agent, target, sid, scope = args
        for interrupted in (False, True):
            seen = []

            def mock_review(text):
                seen.append(text.split("\nAttempt ")[1].splitlines()[0])
                return True

            writer = r.private_record

            def write(path, data):
                if interrupted and path.name.endswith("-result.json"):
                    raise OSError
                writer(path, data)

            with patch.object(r, "private_record", write):
                status = r._review(*args, "Hinglish", "accept", mock_review)
            recorded = r.outcome(agent.store, target, sid, seen[0], "accept")
            if recorded != status or status != ("UNKNOWN" if interrupted else "SIMULATED_ACCEPTED"):
                raise RuntimeError("Unexpected simulation outcome")
            print(recorded, r.describe(recorded, "Hinglish"))
        with patch.object(c, "FORMAT", production):
            if r._review(*args, "English", "accept", lambda _: True) != "BLOCKED":
                raise RuntimeError("Simulation receipt accepted")
        print("Production format rejected simulation receipt")


if __name__ == "__main__":
    main()
