# Access and billing

## Who can use the app

| Account | `Profile.access_level` | Access |
| --- | --- | --- |
| Existed when paid plans launched | `grandfathered` | Everything, permanently, no charge |
| Stripe subscription `active`, `trialing` or `past_due` | `subscribed` | Everything |
| Within 7 days of account creation | `trial` | Everything |
| Anything else | `expired` | Settings, billing and saved review links only; review emails pause |

Superusers are never locked out. Migration `0019` marks every profile that exists at
deploy time as a founding account. It is deliberately irreversible, and billing code never
clears `is_grandfathered`.

## Waitlist and invitations

1. A visitor submits `/waitlist` (Turnstile and a honeypot field apply).
2. `core.tasks.notify_waitlist_signup` emails `WAITLIST_NOTIFY_EMAIL` with `Reply-To` set
   to the applicant, and posts to `APPRISE_NOTIFY_URL` when it is set.
3. Rasul replies personally, then invites from `/admin-panel` or the Django admin action
   "Send invitation email". The email contains `/invite/<token>/`.
4. Opening the link stores the token in the session; `/accounts/signup/` and GitHub signup
   only work while that session holds a valid, unused invitation.
5. Creating the account marks the entry accepted, verifies the invited address and starts
   the trial (`TRIAL_DAYS`, default 7).

The form shows the same confirmation for new, repeated and already-registered addresses.

## Trial emails

`core.tasks.send_trial_notices` runs hourly (django-q schedule "Trial Notices", created by
migration `0022`). It sends one plain-text email from Rasul about 48 hours before a trial ends
and one after it has ended, to accounts that are neither founding accounts nor subscribed.
Each is sent once per account (`trial_ending_notice_sent_at`, `trial_ended_notice_sent_at`);
a failed delivery is retried on the next run.

## Stripe

- One product, one monthly price (`STRIPE_PRICE_ID`), shown as `PRO_PRICE_DISPLAY`.
- `/billing/checkout/` opens Stripe Checkout. If more than 49 hours of trial remain, the
  subscription starts in Stripe's trial state and the first charge waits for the trial end.
- `/billing/portal/` opens the Stripe customer portal for cards, invoices and cancellation.
- `/stripe/webhook/` verifies the signature and handles `checkout.session.completed` and
  `customer.subscription.created|updated|deleted`. Handling is idempotent.
- `past_due` keeps access while Stripe retries the card; `unpaid` and `canceled` do not.

## Production setup

Web and worker services both need `STRIPE_SECRET_KEY`, `STRIPE_PRICE_ID`,
`STRIPE_WEBHOOK_SECRET`, `WAITLIST_NOTIFY_EMAIL` and `APPRISE_NOTIFY_URL`. Values live in
Infisical under `/projects/staleaway`; never commit them.
