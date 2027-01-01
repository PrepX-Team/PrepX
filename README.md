<div align="center">

# PrepX

**Practice by topic. Run timed exams. See where to improve.**

PrepX brings self-paced learning and teacher-led assessments into a single Django application. Students can work toward a verifiable certificate, while teachers can see how a class performed on each question.

![Python 3.13](https://img.shields.io/badge/Python-3.13-356D9A?logo=python&logoColor=white)
![Django 6.1](https://img.shields.io/badge/Django-6.1-135C44?logo=django&logoColor=white)
![Chart.js bundled locally](https://img.shields.io/badge/Chart.js-local-E8B358?logo=chartdotjs&logoColor=24201D)
![Practice questions](https://img.shields.io/badge/Practice_bank-1%2C500_questions-805436)

[Quickstart](#quickstart) · [Demo accounts](#demo-accounts) · [Screenshots](#screenshots) · [Architecture](#architecture) · [Deployment](DEPLOYMENT.md)

</div>

[![Student score trend and topic accuracy in PrepX](docs/screenshots/student-analytics.png)](docs/screenshots/student-analytics.png)

## What you can do

| Role | Workflows |
| --- | --- |
| **Student** | Practice at ten levels, resume a timed exam, review mistakes, follow revision recommendations, report question issues and download certificates. |
| **Approved teacher** | Manage topics and questions, prepare a draft, launch and monitor an exam, respond to feedback, and export reports as PDF, CSV or Excel. |
| **Administrator** | Review teacher applications, manage the question bank, restore inactive topics and oversee feedback. Authorized Django staff can revoke certificates. |

**Practice.** Each level draws 20 questions. Reach 75% accuracy to unlock the next level. Submitting all ten distinct levels in a topic earns a certificate with a public verification link. The bundled bank covers six topics with 25 verified questions per level.

**Exam reports.** Score percentage reflects marks earned, including penalties. Accuracy counts correct answers out of all questions, including unanswered ones. The teacher report groups negative scores separately. Each chart has a data table that opens automatically if the chart library is unavailable.

## Quickstart

Use Python 3.13 and a fresh development database. From the repository root in PowerShell, create the environment and generate a local key.

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

On Linux or macOS, activate with `source venv/bin/activate` and copy the example with `cp -n .env.example .env`.

For a new installation, paste the generated key into `DJANGO_SECRET_KEY` in `.env`. Keep an existing key unchanged. Set `DJANGO_DEBUG=true` locally and leave `DATABASE_URL` blank for SQLite. Confirm you are using a development database before seeding.

```sh
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open [PrepX on localhost](http://127.0.0.1:8000/) and sign in with one of the accounts below. The demo includes its own question bank and requires no superuser.

## Demo accounts

`python manage.py seed_demo` prints **one randomly generated password** for the three local accounts on the first run. Save it privately. If you lose it, reset an individual login with `python manage.py changepassword demo_student` or substitute another username.

| Username | Start here |
| --- | --- |
| `demo_student` | Open **Analytics** for 15 practice attempts across six topics. Visit **Certificates** for the completed Average journey, then check notifications and feedback. |
| `demo_teacher` | Open **Exam reports** for a 16-student assessment with negative marking. **Manage exams** also contains an editable draft. |
| `demo_admin` | Open **Feedback** to see an open suggestion and a resolved request. This account administers the portal and has no Django superuser privileges. |

The command runs in a transaction and refuses to run with debugging disabled. A repeat run preserves the existing demo and passwords. On first setup, a conflicting username or email rolls back the import. The 15 sample classmates cannot sign in. The command adds missing bank content, so use a separate database for demos.

<details>
<summary><strong>Set up a question bank without demo accounts</strong></summary>

After migrating, skip `seed_demo` and run the following commands.

```sh
python manage.py createsuperuser
python manage.py test questions.test_seed_bank
python manage.py seed_questions --dry-run
python manage.py seed_questions
python manage.py seed_questions --check
python manage.py runserver
```

Students and teachers register separately. An administrator approves teacher applications. Use [Django admin](http://127.0.0.1:8000/admin/) for staff tools. New topics need their own eligible questions.

</details>

## Screenshots

These [full-size screenshots](docs/screenshots/) use generated demo data. Switch themes with the sun or moon button in the navigation bar. PrepX follows your system preference until you choose a theme and remembers the choice in your browser.

| Student dashboard · Light | Administrator dashboard · Dark |
| --- | --- |
| [![Student overview with practice progress and certificate count](docs/screenshots/student-dashboard.png)](docs/screenshots/student-dashboard.png) | [![Admin overview with teacher approvals and question bank counts](docs/screenshots/admin-dashboard.png)](docs/screenshots/admin-dashboard.png) |

### Teacher exam report · Dark

[![Class score distribution and correct response rate for ten questions](docs/screenshots/teacher-report.png)](docs/screenshots/teacher-report.png)

[View student analytics in light mode](docs/screenshots/student-analytics.png)

## Architecture

```mermaid
flowchart LR
    Browser["Django templates + local JavaScript"] --> Access["Accounts and role checks"]
    Access --> Practice["Student practice"]
    Access --> Teaching["Teacher exam management"]
    Access --> Admin["Administration"]
    Admin --> Bank["Subjects, topics and questions"]
    Bank --> Practice
    Bank --> Teaching
    Practice --> Results["Grading and results"]
    Teaching --> Results
    Results --> Insights["Analytics and recommendations"]
    Results --> Reports["Teacher reports and exports"]
    Results --> Certs["Certificates and verification"]
    Access --> Feedback["Feedback"]
    Feedback --> Alerts["Notifications"]
    Certs --> Alerts
    Results --> Alerts
```

The Django ORM stores application data in SQLite locally or PostgreSQL via `DATABASE_URL`. WhiteNoise serves collected assets in production, including the [local Chart.js bundle](static/vendor/chart.js-4.4.9/LICENSE.md).

### Teacher-led exam flow

```mermaid
flowchart TD
    Draft["Draft and select questions"] --> Publish["Publish and freeze the paper"]
    Publish --> Waiting["Waiting room with exam key"]
    Waiting --> Start["Teacher starts the shared timer"]
    Start --> Active["Answer, autosave or rejoin"]
    Active --> Submit["Manual submission"]
    Active --> Timeout["Deadline reached"]
    Active --> Close["Teacher ends exam"]
    Submit --> Grade["Finalize each participant once"]
    Timeout --> Grade
    Close --> Grade
    Grade --> Release{"Exam officially closed?"}
    Release -->|No| Hold["Keep answer keys hidden"]
    Hold -->|Teacher closes exam| Review["Release answer review and notify students"]
    Release -->|Yes| Review
    Review --> Report["Class report and exports"]
```

The teacher shares the exam key separately. Publication notifications omit it. The server rejects late edits and grades only answers already saved by the deadline.

## Checks and maintenance

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
node --test exams/js_tests/autosave.test.cjs
```

Django creates a separate test database. The autosave tests use Node's built-in test runner. To inspect historical submissions missing a result, run `python manage.py backfill_results --dry-run`. Remove `--dry-run` to fill missing records without regrading.

- [Code walkthrough](SIMPLE_CODE_GUIDE.md)
- [Question bank and verification](QUESTION_SEED_GUIDE.md)
- [Deployment, HTTPS and recovery](DEPLOYMENT.md)

Keep secrets, database files, local backups and collected assets outside Git.
