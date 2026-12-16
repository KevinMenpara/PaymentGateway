# PayMe

A Django app for signing up and logging in with **email two-factor verification**, that issues a PDF receipt for each registration, and lets a logged-in user **pay a merchant from their balance**.

## Payment flow

1. A merchant sends the customer to `/pay/<transaction-id>/<amount>/` (the transaction id is a UUID the merchant chooses).
2. If the customer isn't logged in, the payment is remembered and they log in with the emailed code; afterwards they come straight back to it.
3. They confirm their date of birth and a payment method. The amount is taken from their balance in one database transaction, and they see a confirmation page.

A payment is refused, and nothing is taken, when the amount is zero or above the balance, the account has expired, the date of birth is wrong 5 times, or the transaction id was already paid.

## Security

- Passwords are stored as salted hashes (Django's PBKDF2 hasher), never in plain or reversible form. Accounts from the original version, which stored passwords encrypted, are upgraded to a hash on their next login (see `signUpLogin/legacy.py`).
- One-time codes are 6 digits from `secrets`, stored only as a hash, expire after 5 minutes and allow 5 attempts.
- Login gives the same answer for an unknown email and a wrong password.
- The payer is always the logged-in user from the session, never an email address from the link, and each transaction id can be paid only once.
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
python manage.py test
```
