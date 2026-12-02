from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_passwordrecoverychallenge")]

    operations = [
        migrations.AddField(
            model_name="passwordrecoverychallenge",
            name="verified_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
