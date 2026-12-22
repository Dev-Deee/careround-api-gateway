# Seed data for live checks

`seed-data.py` creates, through the gateway, the data the live checks use. Run it after the services are up and the
super-admin exists (auth-service seeds that account from `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PHONE` /
`SEED_ADMIN_PASSWORD` in its `.env` on first start, if no ADMIN exists yet).

```bash
CAREROUND_ROOT=<folder with the careround-* repos> \
NOTIFICATION_LOG=<notification-service console log> \
SEED_STATE=<output file outside the repo> \
python3 infra/seed-data.py
```

| Creates | Notes |
|---|---|
| Morning (07:00–19:00) and Night (19:00–07:00) shifts | reused when they already exist; the Postman collections pick the current shift by these names |
| Hospital-default staffing rules, NURSE and DOCTOR, both shifts | created only with a shift the run creates (ward-service accepts duplicates and cannot list rules); floor 1, so the last nurse or doctor on shift cannot clock out (409) |
| A ward; task types MEDICATION/HIGH, nursing HIGH, nursing LOW | new each run |
| Admin (`MANAGE_SYSTEM_CONFIG`, `GRANT_PERMISSIONS`), doctor, charge nurse, second nurse | activated from the links in the notification log; random passwords |
| Charge of the ward for the current shift, to the charge nurse, who is clocked in | ids in `SEED_STATE` are the token `sub` (the id the services use); `authPublicId` is what create-user returned |
| One admitted patient with a next-of-kin | |

The super-admin password is read from auth-service's `.env`, and activation tokens from the log. Neither is printed
or passed on the command line. `SEED_STATE` gets ids and the new accounts' passwords with mode 600: keep it out of
git and delete it when you are done. Each run adds new data; nothing is deleted.
