# PrepX code walkthrough

## Start with a request

Django reads `config/settings.py` and dispatches URLs through `config/urls.py`. Each app's `urls.py` maps paths to views. Views check permissions, read or update models, and return HTML or JSON. The common shell is `templates/base.html`. `accounts/context_processors.py` supplies the role-specific navigation and `notifications/context_processors.py` supplies the unread count and preview.

## Accounts and catalogs

- `accounts` defines the user roles. The approval middleware ends revoked teacher sessions. The role decorator checks access to each protected view. The portal administrator role and Django staff permissions are distinct.
- `subjects` stores subjects and topics. Deactivation hides content from new practice and exam setup while keeping historical links intact. Restoring a subject preserves individual topic flags.
- `questions` validates four distinct options and an A-D key. Teachers can use their own questions and approved global questions. `question_bank.py` generates the bundled catalog. `questions/management/commands/seed_questions.py` performs the import and coverage check.

## Follow a practice test

1. `exams/views.py` loads the student, topic and test number. `exams/services/practice.py` checks availability, reuses an active attempt when possible and samples 20 eligible questions for a new attempt.
2. `static/js/exam.js` displays questions, queues saves and asks for confirmation. The server owns the deadline. Security events are processed in `security`.
3. `exams/services/submission.py` grades saved answers, records the finish time and updates `students.StudentProgress`. A score of 15 correct answers out of 20 reaches 75% and unlocks the next level. An already unlocked test stays available.
4. `results.Result` links to the finalized attempt. `analytics/services.py` summarizes performance. `recommendations/services.py` uses those summaries, recent mistakes and available question pools to recommend accessible practice levels.

## Follow a conducted exam

A teacher creates a draft, selects questions, sets marks, and launches a waiting room. Launch freezes the paper. Students join with the key. The teacher starts the shared timer. A student who loses the page can return while their participation is ongoing.

`static/js/conducted_exam.js` manages question navigation, save retries and submission review. `students/views.py` forwards answer changes and submissions to `results/services.py`. The shared finalizer locks the relevant records, grades against the frozen paper and links one result per participant. At timeout it ignores late changes. Closing the exam releases answer review. `teachers/reporting.py` keeps score percentage separate from question accuracy in reports and exports.

## Certificates, feedback and notifications

- `certificates/signals.py` invokes the eligibility service after practice submission. All ten distinct submitted levels for the same student and topic qualify. The certificate stores the recipient, subject and topic names at issuance. Reopening the certificate list also checks eligible historical attempts.
- `certificates/views.py` generates a private PDF and exposes a public verification page at `/certificates/verify/<uuid>/`. Uppercase and lowercase UUIDs work. The QR code points to the public page.
- In Django admin, open **Certificates**, select a certificate, check **Is revoked**, enter an internal reason if needed and save. Revocation is permanent in the application. The public page shows revocation and its date. New downloads stop. Previously downloaded copies remain in circulation, so check the live verification page.
- `feedback` stores student reports and reviewer updates. A conducted exam report is limited to its student, the exam owner and administrators. Teachers also review general reports.
- `notifications/services.py` records account decisions, publication and result releases, certificate issuance and feedback outcomes. Read actions are scoped to the current user.

## Where to look when something fails

| Symptom | First check |
| --- | --- |
| Practice is unavailable | Run `python manage.py seed_questions --check --verbosity 2` for bundled topics. Check active flags, approved global questions and unlocked progress. |
| A result is missing | Run `python manage.py backfill_results --dry-run`. |
| A certificate is missing | Check all ten distinct submitted practice levels and their end times. Conducted exams do not count. |
| A QR code opens the wrong hostname | Check the public host and TLS proxy settings in the [deployment guide](DEPLOYMENT.md). |
| Styling is missing in production | Check `STATIC_ROOT` and rerun `python manage.py collectstatic --noinput` as part of the build. |
