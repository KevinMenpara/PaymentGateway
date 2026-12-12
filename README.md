# PayMe

A Django app for signing up and logging in with **email two-factor verification**, that issues a PDF receipt for each registration. Built as the account and receipt layer for a payment flow.

## Security

- Passwords are stored as salted hashes (Django's PBKDF2 hasher), never in plain or reversible form. Accounts from the original version, which stored passwords encrypted, are upgraded to a hash on their next login (see `signUpLogin/legacy.py`).
- One-time codes are 6 digits from `secrets`, stored only as a hash, expire after 5 minutes and allow 5 attempts.
- Login gives the same answer for an unknown email and a wrong password.
- Receipts are stored outside the public media folder under unguessable names, and only their owner can download them.

## Run locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # set SECRET_KEY; email settings are optional
python manage.py migrate
python manage.py runserver
```

Without email settings, security codes are printed to the console.

## Tests

```bash
python manage.py test signUpLogin
```
