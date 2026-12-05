"""Block UPDATE and DELETE on the points ledger at the database level.

Same guard as the audit log: points can only change by adding an entry.
"""

from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION chores_points_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'chores_pointstransaction is append-only (% blocked)', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER chores_points_no_update_delete
    BEFORE UPDATE OR DELETE ON chores_pointstransaction
    FOR EACH ROW EXECUTE FUNCTION chores_points_append_only();
"""

REVERSE = """
DROP TRIGGER IF EXISTS chores_points_no_update_delete ON chores_pointstransaction;
DROP FUNCTION IF EXISTS chores_points_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [("chores", "0002_pointstransaction")]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
