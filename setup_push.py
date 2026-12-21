"""Create a persistent VAPID private key in the local ignored .env file."""

from pathlib import Path
from dotenv import dotenv_values, set_key
import push_alerts


def main():
    path = Path(".env")
    path.touch(exist_ok=True)
    values = dotenv_values(path)
    subject = (
        values.get("PUSH_SUBJECT") or input("Contact email for push services: ").strip()
    )
    if "://" not in subject and not subject.startswith("mailto:"):
        subject = "mailto:" + subject
    if not (
        subject.startswith("https://")
        or (subject.startswith("mailto:") and "@" in subject)
    ):
        raise SystemExit("Provide a real contact email or HTTPS contact URL.")
    if not values.get("PUSH_PRIVATE_KEY"):
        set_key(str(path), "PUSH_PRIVATE_KEY", push_alerts.make_key())
    set_key(str(path), "PUSH_SUBJECT", subject)
    print(
        "Wicket push configuration saved in .env. Restart the app. Keep the private key unchanged."
    )


if __name__ == "__main__":
    main()
