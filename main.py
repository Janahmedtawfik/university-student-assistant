"""The assistant in the terminal, with the same login and the same answers as the web app."""
import getpass

from src import config
from src.auth.authentication import LockedOut
from src.web.app import build_services


def show(reply):
    print("\n" + reply.text)
    if reply.table:
        print("  " + " | ".join(reply.table["columns"]))
        for row in reply.table["rows"]:
            print("  " + " | ".join(str(value) for value in row))
    for item in reply.items:
        print("  - " + item)
    if reply.note:
        print("  " + reply.note)
    for link in reply.links:
        print("  " + link)


def main():
    config.INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    services = build_services(config.DATA_DIR, config.INSTANCE_DIR)
    registration_number = input("Registration number: ").strip()
    password = getpass.getpass("Password: ")
    student = services.db.students.get(registration_number)

    def verify():
        matches = services.provider.authenticate(registration_number, password)
        return bool(student) and matches

    try:
        if not services.guard.check(registration_number, "terminal", verify):
            print("The registration number or password is incorrect. "
                  "Run app.py once to create the demonstration accounts.")
            return
    except LockedOut:
        print("Too many failed attempts. Try again in 15 minutes.")
        return
    print(f"Welcome back, {student.full_name}. Type a question, or 'logout' to finish.")
    context = None
    while True:
        try:
            message = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if message.lower() in ("logout", "exit", "quit"):
            break
        if message:
            reply, context, _ = services.assistant.reply(registration_number, message, context)
            show(reply)
    print("Logged out.")


if __name__ == "__main__":
    main()
