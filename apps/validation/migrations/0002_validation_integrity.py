"""Protect validation records on both new databases and existing 0001 installs."""

from django.db import migrations, models


# Django's single-column result FK alone cannot bind a finding's copied identity
# or require FLAGGED. PostgreSQL checks all five columns even for bulk inserts
# and updates to either side. SQLite cannot add a composite FK with ALTER TABLE.
_POSTGRES_FK = """
    ALTER TABLE validation_fieldfinding
    ADD CONSTRAINT val_finding_parent_fk
    FOREIGN KEY (result_id, run_id, staged_record_id, check_code, result_status)
    REFERENCES validation_rowcheckresult (id, run_id, staged_record_id, check_code, status)
    NOT DEFERRABLE
"""

_SQLITE_PARENT = """
    SELECT 1 FROM validation_rowcheckresult AS r
    WHERE r.id = NEW.result_id AND r.run_id = NEW.run_id
      AND r.staged_record_id = NEW.staged_record_id
      AND r.check_code = NEW.check_code AND r.status = NEW.result_status
"""


def add_finding_guard(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    if vendor == "postgresql":
        schema_editor.execute(_POSTGRES_FK)
        return
    if vendor != "sqlite":
        raise NotImplementedError("Validation finding integrity requires PostgreSQL or SQLite.")

    # Triggers only inspect future writes. Fail closed on inconsistent old rows,
    # without editing a previous run or including its input in an error.
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM validation_fieldfinding AS f WHERE NOT EXISTS ("
            + _SQLITE_PARENT.replace("NEW.", "f.")
            + ") LIMIT 1"
        )
        if cursor.fetchone():
            raise ValueError("An existing finding does not match its flagged result.")

    for event in ("INSERT", "UPDATE"):
        schema_editor.execute(
            f"""
            CREATE TRIGGER val_finding_parent_{event.lower()}
            BEFORE {event} ON validation_fieldfinding
            WHEN NOT EXISTS ({_SQLITE_PARENT})
            BEGIN
                SELECT RAISE(ABORT, 'val_finding_parent_fk');
            END
            """
        )
    schema_editor.execute(
        """
        CREATE TRIGGER val_result_parent_update
        BEFORE UPDATE OF id, run_id, staged_record_id, check_code, status
        ON validation_rowcheckresult
        WHEN EXISTS (
            SELECT 1 FROM validation_fieldfinding AS f
            WHERE f.result_id = OLD.id AND (
                NEW.id <> f.result_id OR NEW.run_id <> f.run_id
                OR NEW.staged_record_id <> f.staged_record_id
                OR NEW.check_code <> f.check_code OR NEW.status <> f.result_status
            )
        )
        BEGIN
            SELECT RAISE(ABORT, 'val_finding_parent_fk');
        END
        """
    )


def remove_finding_guard(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(
            "ALTER TABLE validation_fieldfinding DROP CONSTRAINT val_finding_parent_fk"
        )
    elif schema_editor.connection.vendor == "sqlite":
        schema_editor.execute("DROP TRIGGER val_result_parent_update")
        schema_editor.execute("DROP TRIGGER val_finding_parent_update")
        schema_editor.execute("DROP TRIGGER val_finding_parent_insert")


class Migration(migrations.Migration):
    dependencies = [("validation", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="fieldfinding",
            name="result_status",
            field=models.CharField(max_length=20, default="FLAGGED", editable=False),
        ),
        migrations.AddConstraint(
            model_name="validationrun",
            constraint=models.CheckConstraint(
                condition=~models.Q(status="FAILED") | models.Q(row_count__isnull=True),
                name="val_failed_no_count",
            ),
        ),
        migrations.AddConstraint(
            model_name="validationrun",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        failure_code="INTERNAL_ERROR",
                        failure_code__isnull=False,
                        failure_error_class__isnull=False,
                        failure_error_class__regex=r"^[A-Za-z_][A-Za-z0-9_]{0,127}$",
                    )
                    | (
                        ~models.Q(failure_code="INTERNAL_ERROR")
                        & models.Q(failure_error_class__isnull=True)
                    )
                ),
                name="val_internal_error_class",
            ),
        ),
        migrations.AddConstraint(
            model_name="rowcheckresult",
            constraint=models.UniqueConstraint(
                fields=["id", "run", "staged_record", "check_code", "status"],
                name="val_result_parent_identity",
            ),
        ),
        migrations.AddConstraint(
            model_name="rowcheckresult",
            constraint=models.CheckConstraint(
                condition=~models.Q(first_staged_record=models.F("staged_record")),
                name="val_result_no_self_link",
            ),
        ),
        migrations.AddConstraint(
            model_name="rowcheckresult",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(duplicate_basis__isnull=True, unconfirmed_fields=[])
                    | models.Q(duplicate_basis="CONFIRMED", unconfirmed_fields=[])
                    | (
                        models.Q(duplicate_basis="NOT_CONFIRMED", duplicate_basis__isnull=False)
                        & ~models.Q(unconfirmed_fields=[])
                    )
                ),
                name="val_result_marks",
            ),
        ),
        migrations.AddConstraint(
            model_name="fieldfinding",
            constraint=models.CheckConstraint(
                condition=models.Q(result_status="FLAGGED"),
                name="val_finding_flagged",
            ),
        ),
        migrations.AddConstraint(
            model_name="rowpolicystatus",
            constraint=models.CheckConstraint(
                condition=~models.Q(duplicate_of=models.F("staged_record")),
                name="val_policy_no_self_link",
            ),
        ),
        migrations.AddConstraint(
            model_name="datasetcheckresult",
            constraint=models.CheckConstraint(
                condition=models.Q(status__in=["PASSED", "WARNING", "FAILED", "NOT_ASSESSED"]),
                name="val_dataset_status",
            ),
        ),
        migrations.AddConstraint(
            model_name="datasetcheckresult",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(check_code__in=["DS01", "DS02"], subject="")
                    | models.Q(
                        check_code="DS03",
                        subject__in=[
                            "VALUE_UNREADABLE",
                            "DATE_UNRESOLVED",
                            "INVOICE_NUMBER_REQUIRED",
                            "REQUIRED_VALUE_MISSING",
                            "UNIT_PRICE_NEGATIVE",
                            "SIGN_CONFLICT_UNEXPLAINED",
                        ],
                    )
                ),
                name="val_dataset_subject",
            ),
        ),
        migrations.RunPython(add_finding_guard, remove_finding_guard),
    ]
