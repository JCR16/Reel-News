"""Persistence and validation for a user's saved filter sets."""

import json

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import CharField
from django.db.models.functions import Lower, Trim

from accounts.models import SavedFilterSet
from stories.models import Tag
from stories.services.saved_search import (
    COLLECTION_DATE_FILTERS,
    DATE_FILTERS,
    DATE_FILTER_LABELS,
    STORY_STATUS_LABELS,
    saved_date_filter_state,
    saved_story_status_state,
)

CONFIGURATION_VERSION = 1
CONFIGURATION_LIMIT_BYTES = 8 * 1024
FILTER_KEYS = {
    "topics",
    "tags",
    *COLLECTION_DATE_FILTERS,
    "story_status",
}


class SavedFilterSetError(Exception):
    """A validation or conflict error safe to return to the API client."""

    status_code = 400

    def __init__(self, message, *, errors=None):
        super().__init__(message)
        self.errors = errors or {}


class SavedFilterSetNotFound(SavedFilterSetError):
    status_code = 404


class SavedFilterSetConflict(SavedFilterSetError):
    status_code = 409


def _invalid(field, message):
    raise SavedFilterSetError(
        "The saved filter set is invalid.",
        errors={field: [message]},
    )


def _clean_name(value):
    if not isinstance(value, str):
        _invalid("name", "Enter a name.")
    name = value.strip()
    if not name:
        _invalid("name", "Name cannot be empty.")
    if "\x00" in name:
        _invalid("name", "Name cannot contain a null character.")
    if len(name) > 80:
        _invalid("name", "Name must be 80 characters or fewer.")
    return name


def _clean_description(value):
    if value is not None and not isinstance(value, str):
        _invalid("description", "Description must be text or null.")
    if value is not None and "\x00" in value:
        _invalid("description", "Description cannot contain a null character.")
    if value is not None and len(value) > 255:
        _invalid("description", "Description must be 255 characters or fewer.")
    return value


def _clean_tag_ids(values, tag_type, field, database):
    if not isinstance(values, list):
        _invalid(f"configuration.filters.{field}", "Must be a list of IDs.")

    normalized = []
    for value in values:
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value <= 0
            or value > 2_147_483_647
        ):
            _invalid(
                f"configuration.filters.{field}",
                "IDs must be integers from 1 to 2147483647.",
            )
        if value not in normalized:
            normalized.append(value)

    if normalized:
        existing = set(
            Tag.objects.using(database)
            .filter(type=tag_type, tagid__in=normalized)
            .values_list("tagid", flat=True)
        )
        missing = [tag_id for tag_id in normalized if tag_id not in existing]
        if missing:
            _invalid(
                f"configuration.filters.{field}",
                f"Unknown {field} IDs: {', '.join(map(str, missing))}.",
            )
    return normalized


def _clean_date_filter(key, value, date_params):
    field = f"configuration.filters.{key}"
    if not isinstance(value, dict):
        _invalid(field, "Must be an object with a period and optional custom dates.")
    unknown = set(value) - {"period", "from", "to"}
    if unknown:
        _invalid(field, f"Unsupported field: {sorted(unknown)[0]}.")

    period = value.get("period", "any")
    if not isinstance(period, str) or period not in DATE_FILTER_LABELS:
        _invalid(field, "Choose a supported date range.")

    start = value.get("from")
    end = value.get("to")
    if period == "custom":
        if not isinstance(start, str) or not isinstance(end, str):
            _invalid(field, "Custom ranges require both from and to dates.")
        date_params[f"{key}_from"] = start
        date_params[f"{key}_to"] = end
    elif "from" in value or "to" in value:
        _invalid(field, "from and to are only valid for a custom range.")

    date_params[key] = period
    return {"period": period, **({"from": start, "to": end} if period == "custom" else {})}


def clean_configuration(value, database, *, require_active=False):
    if not isinstance(value, dict):
        _invalid("configuration", "Configuration must be a JSON object.")
    if set(value) != {"version", "filters"}:
        _invalid("configuration", "Configuration must contain only version and filters.")
    version = value["version"]
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or version != CONFIGURATION_VERSION
    ):
        _invalid("configuration.version", "Unsupported configuration version.")

    filters = value["filters"]
    if not isinstance(filters, dict):
        _invalid("configuration.filters", "Filters must be a JSON object.")
    unknown = set(filters) - FILTER_KEYS
    if unknown:
        _invalid(
            "configuration.filters",
            f"Unsupported filter: {sorted(unknown)[0]}.",
        )

    cleaned = {
        "topics": _clean_tag_ids(
            filters.get("topics", []), Tag.Type.TOPIC, "topics", database,
        ),
        "tags": _clean_tag_ids(
            filters.get("tags", []), Tag.Type.TAG, "tags", database,
        ),
    }

    date_params = {}
    categories = COLLECTION_DATE_FILTERS if "date_added" in filters else DATE_FILTERS
    for key in categories:
        cleaned[key] = _clean_date_filter(
            key, filters.get(key, {"period": "any"}), date_params,
        )
    date_states, _ = saved_date_filter_state(date_params, categories=categories)
    for key, state in date_states.items():
        if state["error"]:
            _invalid(f"configuration.filters.{key}", state["error"])

    status = filters.get("story_status", "all")
    if not isinstance(status, str) or status not in STORY_STATUS_LABELS:
        _invalid(
            "configuration.filters.story_status",
            "Choose all, active, or archived.",
        )
    cleaned["story_status"] = saved_story_status_state(
        {"story_status": status},
    )["value"]

    if require_active and not (
        cleaned["topics"]
        or cleaned["tags"]
        or cleaned["story_status"] != "all"
        or any(
            cleaned[key]["period"] != "any"
            for key in categories
        )
    ):
        _invalid(
            "configuration.filters",
            "Select at least one filter to save a set.",
        )

    configuration = {"version": CONFIGURATION_VERSION, "filters": cleaned}
    try:
        encoded = json.dumps(
            configuration,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        _invalid("configuration", "Configuration contains unsupported JSON values.")
    if len(encoded) > CONFIGURATION_LIMIT_BYTES:
        _invalid("configuration", "Configuration must be 8 KB or smaller.")
    return configuration


def _duplicate_name(queryset, name, *, exclude_id=None):
    normalized_name = name.lower()
    queryset = queryset.annotate(
        _normalized_name=Lower(Trim("name", output_field=CharField())),
    ).filter(_normalized_name=normalized_name)
    if exclude_id is not None:
        queryset = queryset.exclude(pk=exclude_id)
    return queryset.exists()


def _serialize(filter_set):
    return {
        "id": filter_set.filtersetid,
        "name": filter_set.name,
        "description": filter_set.description,
        "configuration": filter_set.configuration,
        "created_at": filter_set.createdat.isoformat(),
        "updated_at": filter_set.updatedat.isoformat(),
    }


def list_filter_sets(user):
    database = user._state.db
    filter_sets = SavedFilterSet.objects.using(database).filter(
        userid_id=user.pk,
    ).order_by("createdat", "filtersetid")
    return [_serialize(filter_set) for filter_set in filter_sets]


def _lock_user(user, database):
    user_model = user.__class__
    user_model.objects.using(database).select_for_update().get(pk=user.pk)


def create_filter_set(user, payload):
    unknown = set(payload) - {"name", "description", "configuration"}
    if unknown:
        _invalid("request", f"Unsupported field: {sorted(unknown)[0]}.")
    database = user._state.db
    name = _clean_name(payload.get("name"))
    description = _clean_description(payload.get("description"))
    if "configuration" not in payload:
        _invalid("configuration", "Configuration is required.")
    configuration = clean_configuration(
        payload["configuration"], database, require_active=True,
    )

    try:
        with transaction.atomic(using=database):
            _lock_user(user, database)
            filter_sets = SavedFilterSet.objects.using(database).filter(
                userid_id=user.pk,
            )
            if _duplicate_name(filter_sets, name):
                raise SavedFilterSetConflict(
                    "A filter set with this name already exists.",
                    errors={"name": ["A filter set with this name already exists."]},
                )
            limit = int(getattr(settings, "SAVED_FILTER_SET_LIMIT", 25))
            if filter_sets.count() >= limit:
                raise SavedFilterSetConflict(
                    f"You can save at most {limit} filter sets.",
                    errors={"limit": [f"You can save at most {limit} filter sets."]},
                )
            filter_set = SavedFilterSet.objects.using(database).create(
                userid_id=user.pk,
                name=name,
                description=description,
                configuration=configuration,
            )
    except IntegrityError:
        filter_sets = SavedFilterSet.objects.using(database).filter(
            userid_id=user.pk,
        )
        if _duplicate_name(filter_sets, name):
            raise SavedFilterSetConflict(
                "A filter set with this name already exists.",
                errors={"name": ["A filter set with this name already exists."]},
            ) from None
        raise
    return _serialize(filter_set)


def update_filter_set(user, filter_set_id, payload):
    allowed = {"name", "description", "configuration"}
    unknown = set(payload) - allowed
    if unknown:
        _invalid("request", f"Unsupported field: {sorted(unknown)[0]}.")
    if not payload:
        _invalid("request", "Provide at least one field to update.")

    database = user._state.db
    name = _clean_name(payload["name"]) if "name" in payload else None
    description = (
        _clean_description(payload["description"])
        if "description" in payload else None
    )
    configuration = (
        clean_configuration(
            payload["configuration"], database, require_active=True,
        )
        if "configuration" in payload else None
    )

    try:
        with transaction.atomic(using=database):
            _lock_user(user, database)
            try:
                filter_set = (
                    SavedFilterSet.objects.using(database)
                    .select_for_update()
                    .get(userid_id=user.pk, filtersetid=filter_set_id)
                )
            except SavedFilterSet.DoesNotExist:
                raise SavedFilterSetNotFound("Filter set not found.") from None

            if name is not None:
                filter_sets = SavedFilterSet.objects.using(database).filter(
                    userid_id=user.pk,
                )
                if _duplicate_name(filter_sets, name, exclude_id=filter_set_id):
                    raise SavedFilterSetConflict(
                        "A filter set with this name already exists.",
                        errors={"name": ["A filter set with this name already exists."]},
                    )
                filter_set.name = name
            if "description" in payload:
                filter_set.description = description
            if "configuration" in payload:
                filter_set.configuration = configuration
            filter_set.save(using=database, update_fields=[
                field for field in ("name", "description", "configuration")
                if field in payload
            ] + ["updatedat"])
    except IntegrityError:
        if name is not None and _duplicate_name(
            SavedFilterSet.objects.using(database).filter(userid_id=user.pk),
            name,
            exclude_id=filter_set_id,
        ):
            raise SavedFilterSetConflict(
                "A filter set with this name already exists.",
                errors={"name": ["A filter set with this name already exists."]},
            ) from None
        raise
    return _serialize(filter_set)


def delete_filter_set(user, filter_set_id):
    database = user._state.db
    with transaction.atomic(using=database):
        _lock_user(user, database)
        deleted, _ = SavedFilterSet.objects.using(database).filter(
            userid_id=user.pk,
            filtersetid=filter_set_id,
        ).delete()
    if not deleted:
        raise SavedFilterSetNotFound("Filter set not found.")
