# Practice question bank

The generator defines six topics. Each has ten levels with 25 deterministic questions per level. Practice selects 20 questions at random from the eligible pool.

| Subject | Topics |
| --- | --- |
| QA | Average, Profit & Loss, Ratio & Proportion |
| LR | Blood Relations, Coding-Decoding, Number/Letter Series |

## Import and verify

Back up an existing database first. Run migrations and create an active superuser if needed. Use a single import process.

```sh
python manage.py test questions.test_seed_bank
python manage.py seed_questions --dry-run
python manage.py seed_questions
python manage.py seed_questions --check --verbosity 2
```

`python seed_questions.py` runs the same command and accepts the same options. A dry run uses a transaction and rolls back inserted rows. The read-only check requires no superuser and never creates catalog entries.

The importer reuses subject and topic names case-insensitively and creates missing entries. It stops if a required entry is inactive. Restore it deliberately in **Subjects & topics**. New rows are approved, active, global, and attributed to the first active superuser by primary key. Existing questions with the same topic, level, and text are left untouched, even if private, inactive, or edited. Rerunning the command fills missing prompts without replacing existing work.

The check matches distinct eligible prompts against generated text, all four options, answer keys, and explanations. It requires at least 20 matching rows in each pool. Unrelated questions do not count toward this check. If a pool falls short, the import rolls back. Review the affected prompts and their status before retrying. Other eligible questions can still appear in practice. The check makes no claim about their correctness.

Tests check the generated keys, distinct options, numeric and letter series, catalog setup, repeat imports, rollback, and a ten-level student journey. Importing questions alone creates no attempts, results, or certificates.
