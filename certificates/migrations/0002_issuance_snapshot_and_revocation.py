from django.db import migrations, models


def snapshot_existing(apps, schema_editor):
    certificates = apps.get_model('certificates', 'Certificate').objects.using(schema_editor.connection.alias)
    rows = certificates.select_related('student', 'topic__subject').order_by('pk')
    batch = []
    for row in rows.iterator(chunk_size=500):
        user = row.student
        row.recipient_name = f'{user.first_name} {user.last_name}'.strip() or user.username
        row.subject_name = row.topic.subject.name
        row.topic_name = row.topic.name
        batch.append(row)
        if len(batch) == 500:
            certificates.bulk_update(batch, ['recipient_name', 'subject_name', 'topic_name'])
            batch.clear()
    if batch:
        certificates.bulk_update(batch, ['recipient_name', 'subject_name', 'topic_name'])


class Migration(migrations.Migration):
    dependencies = [('certificates', '0001_initial')]
    operations = [
        migrations.AddField(
            model_name='certificate', name='recipient_name',
            field=models.CharField(default='', max_length=301, editable=False), preserve_default=False,
        ),
        migrations.AddField(
            model_name='certificate', name='subject_name',
            field=models.CharField(default='', max_length=100, editable=False), preserve_default=False,
        ),
        migrations.AddField(
            model_name='certificate', name='topic_name',
            field=models.CharField(default='', max_length=100, editable=False), preserve_default=False,
        ),
        migrations.RunPython(snapshot_existing, migrations.RunPython.noop),
        migrations.AddField(
            model_name='certificate', name='is_revoked', field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='certificate', name='revoked_at',
            field=models.DateTimeField(null=True, blank=True, editable=False),
        ),
        migrations.AddField(
            model_name='certificate', name='revocation_reason',
            field=models.TextField(blank=True, help_text='Internal note, hidden from public verification.'),
        ),
    ]
