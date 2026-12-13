from django.db import migrations


def backfill_display_ids(apps, schema_editor):
    db_alias = schema_editor.connection.alias
    TaskInstance = apps.get_model("tasks", "TaskInstance")
    TaskNumberSequence = apps.get_model("tasks", "TaskNumberSequence")
    seq, _ = TaskNumberSequence.objects.db_manager(db_alias).get_or_create(
        pk=1, defaults={"last_value": 0}
    )
    n = seq.last_value
    for task in TaskInstance.objects.using(db_alias).order_by("created_at"):
        if task.display_id and task.task_number:
            n = max(n, task.task_number)
            continue
        n += 1
        task.task_number = n
        task.display_id = f"TASK-{n:05d}"
        if not task.title:
            try:
                task.title = task.template_version.template.name
            except Exception:  # noqa: BLE001
                task.title = task.display_id
        task.save(update_fields=["task_number", "display_id", "title"])
    seq.last_value = n
    seq.save(update_fields=["last_value"])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("tasks", "0003_tasknumbersequence_taskinstance_display_id_and_more"),
    ]

    operations = [
        migrations.RunPython(backfill_display_ids, noop_reverse),
    ]
