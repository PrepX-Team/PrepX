from django.db import migrations, models


def freeze_existing_papers(apps, schema_editor):
    Question = apps.get_model('teachers', 'ConductedExamQuestion')
    papers = Question.objects.using(schema_editor.connection.alias)
    # Earlier bank revisions were never stored. Preserve the available version
    # without recalculating any existing answers or scores.
    for item in papers.exclude(exam__status='draft').select_related('question').iterator():
        snapshot = {
            field: getattr(item.question, field)
            for field in ('question_text', 'option_a', 'option_b', 'option_c',
                          'option_d', 'correct_option', 'explanation')
        }
        snapshot['marks'] = str(item.marks)
        papers.filter(pk=item.pk).update(snapshot=snapshot)


class Migration(migrations.Migration):
    dependencies = [('teachers', '0004_conductedexamanswer')]
    operations = [
        migrations.AddField(
            model_name='conductedexamquestion',
            name='snapshot',
            field=models.JSONField(default=dict, editable=False),
        ),
        migrations.RunPython(freeze_existing_papers, migrations.RunPython.noop),
    ]
