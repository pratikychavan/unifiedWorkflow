from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("runtime", "0002_idesession"),
    ]

    operations = [
        migrations.AddField(
            model_name="runtimejob",
            name="source_entrypoint",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="runtimejob",
            name="source_git_sha",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="runtimejob",
            name="source_snapshot",
            field=models.TextField(blank=True, default=""),
        ),
    ]
