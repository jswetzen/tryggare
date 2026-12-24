"""Retention for import runs: what is kept once the names in them must go."""

from django.db.models.functions import Coalesce

from families.dsar import REDACTED

from .models import ImportRun


def strip_import_runs(cutoff, *, dry_run: bool = False) -> int:
    """Removes the source file and the names in ``log``/``summary`` from runs
    that ended before ``cutoff``; counts and actions stay. A run with no date
    is left alone. Returns how many runs had something to remove."""
    stripped = 0
    runs = ImportRun.objects.annotate(
        ended_at=Coalesce("finished_at", "started_at")
    ).filter(ended_at__lt=cutoff)
    for run in runs.iterator():
        log = [
            {**entry, "details": REDACTED} if entry.get("details") else entry
            for entry in run.log or []
        ]
        summary = {
            # Free text that may quote a name; one marker says there was some.
            key: [REDACTED] if value and key in ("errors", "warnings") else value
            for key, value in (run.summary or {}).items()
        }
        if run.raw_data is None and log == run.log and summary == run.summary:
            continue
        stripped += 1
        if not dry_run:
            run.raw_data, run.log, run.summary = None, log, summary
            run.save(update_fields=["raw_data", "log", "summary"])
    return stripped
