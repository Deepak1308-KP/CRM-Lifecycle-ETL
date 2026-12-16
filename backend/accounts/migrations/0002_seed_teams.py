from django.db import migrations


TEAM_ROWS = (
    ("Inside Sales", "inside_sales"),
    ("Enterprise Sales", "enterprise_sales"),
    ("Customer Success (Onboarding)", "customer_success_onboarding"),
    ("Service", "service"),
    ("Renewals", "renewals"),
    ("Win-back", "win_back"),
    ("Account Management", "account_management"),
    ("Marketing Nurture", "marketing_nurture"),
    ("Reactivation", "reactivation"),
)


def seed_teams(apps, schema_editor):
    Team = apps.get_model("accounts", "Team")
    for name, slug in TEAM_ROWS:
        Team.objects.using(schema_editor.connection.alias).get_or_create(
            slug=slug,
            defaults={"name": name},
        )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [migrations.RunPython(seed_teams, migrations.RunPython.noop)]
