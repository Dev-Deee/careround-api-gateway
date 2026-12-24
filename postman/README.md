# CareRound - API Gateway (Postman)

Import `CareRound-Gateway.postman_collection.json` and `CareRound-Gateway.postman_environment.json`, pick the
**CareRound - API Gateway** environment, set `superAdminPassword` and run the folders in order:

| Folder | Checks |
|---|---|
| 00 - Public routes | login, JWKS and the activation page need no JWT; gateway `/actuator/health` |
| 01 - 401 at the gateway | missing / non-Bearer / garbage token → 401 `{status,error,message,timestamp}` + `WWW-Authenticate: Bearer` |
| 02 - Routing | `/api/v1/wards/{id}` → ward-service, `/api/v1/wards/{id}/alerts` → notification-service; unrouted path and downstream actuator → 404 JSON |
| 03 - Correlation id | `X-Request-Id` generated, echoed, present on 401s |
| 04 - CORS | preflight from `http://localhost:5173` allowed; other origins 403 |
| 05 - Rate limit (run last) | the 11th login from this IP within a minute → 429 + `Retry-After`. Uses up the IP's login allowance for up to a minute |

An expired-token 401 is covered by the unit tests (`JwtAuthGlobalFilterTest`) because Postman cannot sign tokens.

The other services' collections also run through the gateway unchanged: point every `*BaseUrl` in their environment
at `http://localhost:8080`.

## Read side collection

`CareRound-ReadSide.postman_collection.json` + `CareRound-ReadSide.postman_environment.json` (single
`gatewayBaseUrl`, default `http://localhost:8080`) cover the paged/filtered read endpoints end to end through the
gateway. Set `superAdminEmail`/`superAdminPassword`, run folders **00–01**, activate the three new accounts from the
emailed links (folder 02's manual step: set `nursePassword`, `otherNursePassword`, `doctorPassword`), then run
**02–06**.

| Folder | Checks |
|---|---|
| 00 - Bootstrap | admin login (fresh `runId`), a ward for the run, the shift running now |
| 01 - Setup Staff | charge nurse, other nurse, doctor on that ward |
| 02 - Activate and Log In | logins; ids captured from the JWT `sub` |
| 03 - Data for the reads | charge grant, two patients, three doctor orders (one overdue), unknown patient → 404, medication details + administration, a round, clock-in, a handover with a note |
| 04 - Reads | directory (no email/phone) + batch, patient paging, care-task list (paging, sort, `overdueDerived`, `mine`, `unassigned`), medication log, ward task stats, round lists and `/patients`, attendance, handovers list/detail, paged wards, admin user list, admin notifications (masked, `/failed`) |
| 05 - Denials and bad input | nurse on medication log, non-charge nurse / doctor on stats, rounds and attendance, nurse/doctor on admin lists → 403; no scope filter, malformed id, 101 ids → 400; size clamp |
| 06 - Cleanup | admin override clock-out of the run's nurse |
| 07 - Another ward (11b) | a doctor of another ward gets 403 `REASON_REQUIRED` for the patient, notes, tasks and a round until the request carries `X-Access-Reason`; a nurse who is not in charge cannot create a round; the admin list shows the access flagged; the audit chain is intact |

Medication task types are created with `defaultPriorityLevel: HIGH` and orders with `priorityLevel` (Phase 10a).
Order 1 is created already late, so it is stored `OVERDUE` within one timer poll; the collection waits 3 s before
reading it.

Login rate limit: the gateway allows 10 logins per IP per minute, so leave a minute between collection runs.

## Overdue and targeted alerts collection

`CareRound-Overdue.postman_collection.json` + `CareRound-Overdue.postman_environment.json` (single `gatewayBaseUrl`).
Same procedure: folders **00–01**, activate `doctor`, `chargeNurse`, `otherNurse` (folder 02's manual step; the
console line is `NOTIFICATION [EMAIL -> d***@careround.com] key=user-registered-<userId>: ... <link>`), then **02–07**.
Folders 04 and 06 wait (14 s and 10 s) for the real timer, outbox and consumer.

| Folder | Checks |
|---|---|
| 03 - Ward data | charge granted, patient, a medication type defaulting to HIGH, a nursing type |
| 04 - Timers fire | a medication order, a HIGH and a LOW nursing task due in 3 s all become `OVERDUE` with `overdueAt` |
| 05 - Targeted and ward alerts | doctor and charge nurse each have exactly one CRITICAL `MEDICATION_OVERDUE` in `/alerts/mine`; the other nurse has none; the ward replay has one HIGH `TASK_OVERDUE`, nothing for the LOW task and no targeted alerts; ack by other nurse / charge nurse → 403, by the doctor → 200, repeat idempotent |
| 06 - Medication administered | completing a medication order gives the prescriber one INFO alert (`requiresAck=false`), dismissable; the overdue order is claimed (stays OVERDUE) and completed late |
| 07 - Cleanup | cancels the open nursing tasks |

"Exactly one per recipient" is the redelivery guard as seen from the API. Real Kafka redelivery is covered by
notification-service's unit tests and the Phase 10a live run.

## Alert escalation collection

`CareRound-Escalation.postman_collection.json` + `CareRound-Escalation.postman_environment.json` (single
`gatewayBaseUrl`). Same procedure: folders **00–01**, activate `doctor`, `chargeNurse`, `otherNurse`, then **02–10**.

**Short windows, test run only.** Start notification-service with
`APP_ESCALATION_LEVEL1_SECONDS=20 APP_ESCALATION_LEVEL2_SECONDS=20` (Spring's environment form of
`app.escalation.level1-seconds` / `level2-seconds`). Do not change the 90 s defaults in `application.properties`. The
waits in folders 04–08 are tuned to 20 s; the run takes about 7 minutes.

| Folder | Checks |
|---|---|
| 04 - Acknowledged at level 0 | no copy, no escalation |
| 05 - Charge nurse acknowledges the copy | one CRITICAL level-1 copy; its ack marks the ward original acknowledged and stops the ladder |
| 06 - Nobody acknowledges | exactly one OPEN automatic escalation; admin resolves (idempotent); charge nurse cannot |
| 07 - Medication overdue | the charge nurse already has an alert → the event skips to level 2; one escalation for both recipients; a late ack resolves it and leaves the sibling unacknowledged; priority defaults from the task type |
| 08 - Handled stops the ladder | a resolved emergency, and an overdue task completed late, do not escalate |
| 09 - Manual escalation and denials | ALERT / TASK / ROUND; 400, 401, 403, 404; size cap |
| 10 - Cleanup | resolves escalations and emergencies, acknowledges what is left |

The admin STOMP feed and real Kafka redelivery cannot be exercised from Postman; they are live checks, and "exactly
one" is the redelivery guard as seen from the API.

## Discharge collection (Phase 10c)

`CareRound-Discharge.postman_collection.json` + `CareRound-Discharge.postman_environment.json` (single
`gatewayBaseUrl`). Set `superAdminEmail`/`superAdminPassword`, run folders **00–01**, activate `doctor`, `otherDoctor`
and `nurse` from the emailed links (folder 02's manual step), then run **02–06**. Folder 06 waits 10 s twice for the
patient-service outbox and the round-service and care-task consumers.

| Folder | Checks |
|---|---|
| 00 - Bootstrap | admin login (fresh `runId`), two wards, a task type |
| 01 - Setup Staff | a doctor on the ward, a doctor on the other ward, a nurse on the ward |
| 02 - Activate and Log In | logins; ids captured from the JWT `sub` |
| 03 - Gate (FR-4.1) | `POST /patients/{id}/discharge` → 409 with no note, with only a DRAFT discharge note, with only a COMMITTED ROUND note, and with only another patient's COMMITTED discharge note; the patient stays ADMITTED in its bed |
| 04 - Wrong roles and states | nurse, doctor of another ward and admin → 403; no token → 401; unknown patient → 404; `PATCH /status` with DISCHARGED → 409; a patient with an active emergency → 409 |
| 05 - Discharge and read side | the ward's doctor discharges: DISCHARGED, `wardId`/`bedNumber` null, `dischargedBy`/`dischargedFromWardId`/`dischargedAt`/`dischargeNoteId` set; a repeat returns the stored result; the record and notes stay readable; the ward list drops the patient, `includeDischarged=true` and `status=DISCHARGED` still list it |
| 06 - Reviews and tasks close | after discharge the patient's review is DISCHARGED while the other patient's stays PENDING, the round stays IN_PROGRESS, the open task is CANCELLED with reason `PATIENT_DISCHARGED`; discharging the other patient lets the round derive COMPLETED |

Only a doctor whose token ward is the patient's ward may discharge. Stopping round-service (discharge then fails
closed with 503), Kafka redelivery, alerts and concurrency are live checks outside this collection.
