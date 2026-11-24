# Drop legacy LeadConversion.member_id left behind when 0002 DROP COLUMN failed on SQLite.

from django.db import migrations


def _table_columns(schema_editor, table_name):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        if connection.vendor == 'postgresql':
            cursor.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = %s
                """,
                [table_name],
            )
            return {row[0] for row in cursor.fetchall()}
        cursor.execute(f'PRAGMA table_info({table_name})')
        return {row[1] for row in cursor.fetchall()}


def _drop_sqlite_indexes_for_column(schema_editor, table_name, column_name):
    connection = schema_editor.connection
    if connection.vendor != 'sqlite':
        return
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f'PRAGMA index_list({qn(table_name)})')
        indexes = list(cursor.fetchall())
        to_drop = []
        for row in indexes:
            index_name = row[1]
            cursor.execute(f'PRAGMA index_info({qn(index_name)})')
            cols = {info[2] for info in cursor.fetchall()}
            if column_name in cols:
                to_drop.append(index_name)
        for index_name in to_drop:
            schema_editor.execute(f'DROP INDEX IF EXISTS {qn(index_name)}')


def drop_legacy_member_id(apps, schema_editor):
    table = 'crm_leadconversion'
    column = 'member_id'
    if column not in _table_columns(schema_editor, table):
        return
    qn = schema_editor.connection.ops.quote_name
    _drop_sqlite_indexes_for_column(schema_editor, table, column)
    # Backfill converted_to_member from legacy member when missing
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        if 'converted_to_member_id' in _table_columns(schema_editor, table):
            cursor.execute(
                f"""
                UPDATE {qn(table)}
                SET converted_to_member_id = member_id
                WHERE converted_to_member_id IS NULL AND member_id IS NOT NULL
                """
            )
    schema_editor.execute(f'ALTER TABLE {qn(table)} DROP COLUMN {qn(column)}')


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0004_phase6_score_tier_and_group_classes'),
    ]

    operations = [
        migrations.RunPython(drop_legacy_member_id, migrations.RunPython.noop),
    ]
