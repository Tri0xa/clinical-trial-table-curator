"""Local web app for turning clinical-trial registry results into copyable tables."""

from __future__ import annotations

import json
import os
import re
import http.cookiejar
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
API_ROOT = "https://clinicaltrials.gov/api/v2"
CTG_SEARCH = "https://clinicaltrials.gov/search"
WHO_ROOT = "https://trialsearch.who.int/"
WHO_SEARCH = f"{WHO_ROOT}Default.aspx"
HTTP_TIMEOUT = 25
USER_AGENT = "ClinicalTrialTableCurator/0.1 (local research utility)"


class RegistryError(Exception):
    """An expected problem while looking up or interpreting a registry record."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (str, int, float)):
        return str(value)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _group_map(groups: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        _text(group.get("id")): group
        for group in groups
        if _text(group.get("id"))
    }


def _group_name(groups: dict[str, dict[str, Any]], group_id: Any) -> str:
    group = groups.get(_text(group_id), {})
    return _text(group.get("title")) or _text(group_id)


def _collect_arm_groups(*sources: list[dict[str, Any]]) -> list[dict[str, str]]:
    groups: list[dict[str, str]] = []
    by_title: dict[str, dict[str, str]] = {}
    for source in sources:
        for item in source:
            title = _text(item.get("title"))
            if not title:
                continue
            group = by_title.get(title)
            if group is None:
                group = {"title": title, "description": _text(item.get("description"))}
                by_title[title] = group
                groups.append(group)
            elif not group["description"] and item.get("description"):
                group["description"] = _text(item.get("description"))
    return groups


def _row(
    label: str,
    groups: list[dict[str, str]],
    values: dict[str, str] | None = None,
    *,
    kind: str = "data",
    merged: bool = False,
) -> dict[str, Any]:
    values = values or {}
    if merged and groups:
        cells = [label, values.get("", ""), *("" for _ in groups[1:])]
    else:
        cells = [label, *(values.get(group["title"], "") for group in groups)]
    spans = [1] * len(cells)
    if merged and groups:
        spans[1] = len(groups)
        spans[2:] = [0] * (len(groups) - 1)
    elif kind == "section":
        spans[0] = len(cells)
        spans[1:] = [0] * len(groups)
    return {"cells": cells, "colspans": spans, "kind": kind}


def _section_row(label: str, groups: list[dict[str, str]]) -> dict[str, Any]:
    return _row(label, groups, kind="section")


def _module_id_titles(module_groups: list[dict[str, Any]]) -> dict[str, str]:
    return {
        _text(group.get("id")): _text(group.get("title"))
        for group in module_groups
        if _text(group.get("id")) and _text(group.get("title"))
    }


def _values_by_title(
    items: list[dict[str, Any]],
    id_titles: dict[str, str],
    value_getter: Any,
) -> dict[str, str]:
    values: dict[str, str] = {}
    for item in items:
        group_title = id_titles.get(_text(item.get("groupId")), "")
        value = value_getter(item)
        if group_title:
            values[group_title] = value
    return values


def _format_measurement(measurement: dict[str, Any]) -> str:
    value = _text(measurement.get("value"))
    lower = _text(measurement.get("lowerLimit"))
    upper = _text(measurement.get("upperLimit"))
    spread = _text(measurement.get("spread"))
    if lower or upper:
        value += f" ({lower} to {upper})"
    elif spread:
        value += f" ({spread})"
    comment = _text(measurement.get("comment"))
    if comment:
        value = f"{value}\n{comment}" if value else comment
    return value


def _format_affected_at_risk(affected: Any, at_risk: Any) -> str:
    if affected is None:
        return ""
    affected_text = _text(affected)
    if at_risk is None:
        return affected_text
    at_risk_text = _text(at_risk)
    try:
        affected_value = Decimal(affected_text)
        at_risk_value = Decimal(at_risk_text)
    except InvalidOperation:
        return f"{affected_text}/{at_risk_text}"
    if not affected_value.is_finite() or not at_risk_value.is_finite():
        return f"{affected_text}/{at_risk_text}"
    if at_risk_value <= 0:
        return f"{affected_text}/{at_risk_text}"
    percentage = (affected_value / at_risk_value * 100).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )
    return f"{affected_text}/{at_risk_text} ({percentage}%)"


def _arm_rows(
    groups: list[dict[str, str]],
    *,
    include_descriptions: bool = True,
) -> list[dict[str, Any]]:
    rows = [_row("Arm/Group Title", groups, {g["title"]: g["title"] for g in groups}, kind="metadata")]
    if include_descriptions and any(group["description"] for group in groups):
        rows.append(
            _row(
                "Arm/Group Description",
                groups,
                {g["title"]: g["description"] for g in groups},
                kind="metadata",
            )
        )
    return rows


def _population_rows(
    descriptions: list[tuple[str, str]],
    groups: list[dict[str, str]],
) -> list[dict[str, Any]]:
    unique = _unique_text([description for _, description in descriptions if description])
    if not unique:
        return []
    if len(unique) == 1:
        return [
            _row(
                "Analysis Population Description",
                groups,
                {"": unique[0]},
                kind="metadata",
                merged=True,
            )
        ]
    return []


def _collect_categories(
    classes: list[dict[str, Any]],
) -> list[tuple[str, list[dict[str, Any]]]]:
    result: list[tuple[str, list[dict[str, Any]]]] = []
    for class_item in classes:
        class_title = _text(class_item.get("title"))
        categories = class_item.get("categories")
        if isinstance(categories, list):
            for category in categories:
                if not isinstance(category, dict):
                    continue
                category_title = _text(category.get("title"))
                label = " / ".join(
                    part for part in (class_title, category_title) if part
                )
                measurements = category.get("measurements")
                if isinstance(measurements, list):
                    result.append((label, measurements))
        measurements = class_item.get("measurements")
        if isinstance(measurements, list):
            result.append((class_title, measurements))
    return result


def _demographics_table(results: dict[str, Any]) -> dict[str, Any]:
    baseline = results.get("baselineCharacteristicsModule") or {}
    groups = _collect_arm_groups(baseline.get("groups", []))
    rows = _arm_rows(groups)
    if baseline.get("populationDescription"):
        rows.extend(
            _population_rows(
                [("Baseline Characteristics", _text(baseline["populationDescription"]))],
                groups,
            )
        )

    baseline_group_titles = _module_id_titles(baseline.get("groups", []))
    if baseline.get("measures"):
        rows.append(_section_row("Baseline Characteristics", groups))
    for measure in baseline.get("measures", []):
        title = _text(measure.get("title"))
        categories = _collect_categories(measure.get("classes", []))
        category_rows = [(category, measurements) for category, measurements in categories if category]
        measure_details = [
            title,
            _text(measure.get("paramType")),
            _text(measure.get("dispersionType")),
            _text(measure.get("unitOfMeasure")),
        ]
        measure_label = " | ".join(part for part in measure_details if part)
        if category_rows:
            rows.append(_section_row(measure_label, groups))
        for category, measurements in categories:
            label = category if category else measure_label
            values = _values_by_title(
                measurements,
                baseline_group_titles,
                _format_measurement,
            )
            rows.append(_row(label, groups, values))
    return {
        "title": "Patient demographics",
        "columns": ["", *(group["title"] for group in groups)],
        "rows": rows,
        "emptyMessage": (
            "The source record did not report Baseline Characteristics rows."
            if not rows
            else ""
        ),
    }


def _participant_flow_table(results: dict[str, Any]) -> dict[str, Any]:
    flow = results.get("participantFlowModule") or {}
    groups = _collect_arm_groups(flow.get("groups", []))
    rows = _arm_rows(groups)
    flow_group_titles = _module_id_titles(flow.get("groups", []))

    for field, label in (
        ("preAssignmentDetails", "Pre-assignment details"),
        ("recruitmentDetails", "Recruitment details"),
    ):
        detail = _text(flow.get(field))
        if detail:
            rows.append(_row(label, groups, {"": detail}, merged=True))

    for period in flow.get("periods", []):
        period_title = _text(period.get("title"))
        rows.append(_section_row(f"Period Title: {period_title}", groups))
        for milestone in period.get("milestones", []):
            status = _text(milestone.get("type"))
            status_label = {
                "STARTED": "Started",
                "COMPLETED": "Completed",
                "NOT COMPLETED": "Not Completed",
            }.get(status, status)
            counts = _values_by_title(
                milestone.get("achievements", []),
                flow_group_titles,
                lambda item: _text(item.get("numSubjects")),
            )
            rows.append(_row(status_label, groups, counts))
            comment = _text(milestone.get("comment"))
            if comment:
                rows.append(
                    _row(
                        f"{status_label} Description",
                        groups,
                        {"": comment},
                        merged=True,
                    )
                )
        if period.get("dropWithdraws"):
            rows.append(_section_row("Reason Not Completed", groups))
        for dropout in period.get("dropWithdraws", []):
            reason = _text(dropout.get("type"))
            values = _values_by_title(
                dropout.get("reasons", []),
                flow_group_titles,
                lambda item: _text(item.get("numSubjects")),
            )
            rows.append(_row(reason, groups, values))

    return {
        "title": "Further Comments",
        "columns": ["", *(group["title"] for group in groups)],
        "rows": rows,
        "emptyMessage": (
            "The source record did not report Participant Flow rows."
            if not any(
                (
                    flow.get("preAssignmentDetails"),
                    flow.get("recruitmentDetails"),
                    flow.get("periods"),
                )
            )
            else ""
        ),
    }


def _outcomes_table(results: dict[str, Any]) -> dict[str, Any]:
    module = results.get("outcomeMeasuresModule") or {}
    outcomes = module.get("outcomeMeasures", [])
    groups = _collect_arm_groups(*(outcome.get("groups", []) for outcome in outcomes))
    rows = _arm_rows(groups, include_descriptions=False)

    denominator_maps: list[tuple[str, dict[str, str]]] = []
    for outcome in outcomes:
        outcome_groups = _module_id_titles(outcome.get("groups", []))
        counts: dict[str, str] = {}
        for denominator in outcome.get("denoms", []):
            counts.update(
                _values_by_title(
                    denominator.get("counts", []),
                    outcome_groups,
                    lambda item: _text(item.get("value")),
                )
            )
        if counts:
            denominator_maps.append((_text(outcome.get("title")), counts))

    denominator_signatures = {
        tuple((group["title"], values.get(group["title"], "")) for group in groups)
        for _, values in denominator_maps
    }
    same_denominators_for_every_outcome = (
        len(denominator_maps) == len(outcomes)
        and len(denominator_signatures) == 1
    )
    if same_denominators_for_every_outcome:
        rows.append(
            _row(
                "Overall Number of Participants Analyzed",
                groups,
                denominator_maps[0][1],
                kind="metadata",
            )
        )
    for index, outcome in enumerate(outcomes, start=1):
        outcome_title = _text(outcome.get("title")) or f"Outcome {index}"
        outcome_groups = _module_id_titles(outcome.get("groups", []))
        outcome_type = _text(outcome.get("type"))
        heading = f"{index}. {outcome_title}"
        if outcome_type:
            heading += f"\nType: {outcome_type.title()}"
        rows.append(_section_row(heading, groups))
        if not same_denominators_for_every_outcome:
            denominator = next(
                (values for name, values in denominator_maps if name == outcome_title),
                {},
            )
            if denominator:
                rows.append(
                    _row(
                        "Overall Number of Participants Analyzed",
                        groups,
                        denominator,
                    )
                )
        for category, measurements in _collect_categories(outcome.get("classes", [])):
            measure_type = _text(outcome.get("paramType"))
            measure_type = measure_type.replace("_", " ").title()
            dispersion = _text(outcome.get("dispersionType"))
            unit = _text(outcome.get("unitOfMeasure"))
            measure_label = " ".join(
                part for part in (measure_type, f"({dispersion})" if dispersion else "") if part
            )
            if unit:
                measure_label += f" | Unit of Measure: {unit}"
            if category:
                measure_label = f"{measure_label} | {category}" if measure_label else category
            values = _values_by_title(
                measurements,
                outcome_groups,
                _format_measurement,
            )
            rows.append(_row(measure_label, groups, values))
        p_values = [
            _text(analysis.get("pValue"))
            for analysis in outcome.get("analyses", [])
            if analysis.get("pValue") is not None
        ]
        if p_values:
            rows.append(
                _row(
                    "P-Value",
                    groups,
                    {"": "\n".join(p_values)},
                    merged=True,
                )
            )
    return {
        "title": "Efficacy / General Explanation",
        "columns": ["", *(group["title"] for group in groups)],
        "rows": rows,
        "emptyMessage": (
            "The source record did not report outcome-measure rows."
            if not outcomes
            else ""
        ),
    }


def _adverse_event_tables(results: dict[str, Any]) -> list[dict[str, Any]]:
    module = results.get("adverseEventsModule") or {}
    event_groups = module.get("eventGroups", [])
    groups = _collect_arm_groups(event_groups)
    event_id_titles = _module_id_titles(event_groups)
    death_rows = _arm_rows(groups)
    if any(group.get("deathsNumAffected") is not None for group in event_groups):
        death_rows.append(
            _row(
                "",
                groups,
                {group["title"]: "Affected / at Risk (%)" for group in groups},
                kind="metadata",
            )
        )
        deaths = {
            _text(group.get("title")): _format_affected_at_risk(
                group.get("deathsNumAffected"),
                group.get("deathsNumAtRisk"),
            )
            for group in event_groups
            if group.get("deathsNumAffected") is not None
        }
        death_rows.append(_row("Deaths", groups, deaths))
    explanation = _text(module.get("description"))
    if explanation:
        death_rows.append(
            _row("Explanation", groups, {"": explanation}, merged=True)
        )

    selected_rows: list[dict[str, Any]] = _arm_rows(groups)
    all_event_rows: list[dict[str, Any]] = []

    for event_type, key in (
        ("Serious adverse event", "seriousEvents"),
        ("Other adverse event", "otherEvents"),
    ):
        events = module.get(key, [])
        if events:
            selected_rows.append(_section_row(f"{event_type}s", groups))
        for event in events:
            explicitly_selected = event.get("selected") is True or event.get(
                "isSelected"
            ) is True
            if not explicitly_selected:
                continue
            event_label = _text(event.get("term"))
            organ_system = _text(event.get("organSystem"))
            if organ_system:
                event_label += f" ({organ_system})"
            stats = event.get("stats", [])
            event_values = _values_by_title(
                stats,
                event_id_titles,
                lambda item: "; ".join(
                    part
                    for part in (
                        f"Events: {_text(item.get('numEvents'))}"
                        if item.get("numEvents") is not None
                        else "",
                        f"Affected: {_text(item.get('numAffected'))}"
                        if item.get("numAffected") is not None
                        else "",
                        f"At risk: {_text(item.get('numAtRisk'))}"
                        if item.get("numAtRisk") is not None
                        else "",
                    )
                    if part
                ),
            )
            selected_rows.append(_row(event_label, groups, event_values))
            details = "; ".join(
                f"{label}: {_text(event[key_name])}"
                for label, key_name in (
                    ("Source Vocabulary", "sourceVocabulary"),
                    ("Assessment Type", "assessmentType"),
                )
                if event.get(key_name)
            )
            if details:
                selected_rows.append(
                    _row("Event Details", groups, {"": details}, merged=True)
                )

    if not any(row["kind"] == "data" for row in selected_rows):
        selected_rows = []

    all_event_rows = _arm_rows(groups, include_descriptions=False)
    aggregate_totals = (
        ("Serious Adverse Events", "seriousNumAffected", "seriousNumAtRisk"),
        ("Other Adverse Events", "otherNumAffected", "otherNumAtRisk"),
    )
    has_aggregate_totals = any(
        group.get(affected_field) is not None
        for _, affected_field, _ in aggregate_totals
        for group in event_groups
    )
    if has_aggregate_totals:
        all_event_rows.append(
            _row(
                "",
                groups,
                {group["title"]: "Affected / at Risk (%)" for group in groups},
                kind="metadata",
            )
        )
    for label, affected_field, at_risk_field in aggregate_totals:
        if not any(group.get(affected_field) is not None for group in event_groups):
            continue
        values = {
            _text(group.get("title")): _format_affected_at_risk(
                group.get(affected_field),
                group.get(at_risk_field),
            )
            for group in event_groups
            if group.get(affected_field) is not None
        }
        all_event_rows.append(_section_row(label, groups))
        all_event_rows.append(_row("Total", groups, values))
    if len(all_event_rows) == 1:
        all_event_rows = []

    return [
        {
            "title": "All-cause mortality",
            "columns": ["", *(group["title"] for group in groups)],
            "rows": death_rows,
            "emptyMessage": (
                "The source record did not report all-cause mortality counts."
                if not death_rows
                else ""
            ),
        },
        {
            "title": "Selected adverse events",
            "columns": ["", *(group["title"] for group in groups)],
            "rows": selected_rows,
            "emptyMessage": (
                "No events are explicitly marked as selected in the retrieved "
                "registry data."
                if not selected_rows
                else ""
            ),
        },
        {
            "title": "Adverse events (serious and other)",
            "columns": ["", *(group["title"] for group in groups)],
            "rows": all_event_rows,
            "emptyMessage": (
                "The source record did not report serious or other adverse-event totals."
                if not all_event_rows
                else ""
            ),
        },
    ]


def _metadata(results: dict[str, Any]) -> list[dict[str, str]]:
    records: list[tuple[str, str]] = []
    groups_by_id: dict[str, dict[str, Any]] = {}
    denominator_sets: list[tuple[str, tuple[str, ...]]] = []
    for module_name in (
        "participantFlowModule",
        "baselineCharacteristicsModule",
        "outcomeMeasuresModule",
        "adverseEventsModule",
    ):
        module = results.get(module_name) or {}
        group_items: list[dict[str, Any]] = []
        if module_name == "outcomeMeasuresModule":
            for outcome in module.get("outcomeMeasures", []):
                group_items.extend(outcome.get("groups", []))
                population = _text(outcome.get("populationDescription"))
                if population:
                    records.append(("Analysis Population Description", population))
                denominator_values: list[str] = []
                group_map = _group_map(outcome.get("groups", []))
                for denominator in outcome.get("denoms", []):
                    units = _text(denominator.get("units"))
                    for count in denominator.get("counts", []):
                        group_title = _group_name(group_map, count.get("groupId"))
                        count_value = _text(count.get("value"))
                        if count_value:
                            denominator_values.append(
                                f"{group_title}: {count_value}"
                                + (f" {units}" if units else "")
                            )
                if denominator_values:
                    denominator_sets.append(
                        (_text(outcome.get("title")), tuple(denominator_values))
                    )
        else:
            group_items.extend(module.get("groups", []))
            if module_name == "adverseEventsModule":
                group_items.extend(module.get("eventGroups", []))
            population = _text(module.get("populationDescription"))
            if population:
                records.append(("Analysis Population Description", population))
        for group in group_items:
            group_id = _text(group.get("id"))
            if group_id:
                groups_by_id.setdefault(group_id, group)

    for group in groups_by_id.values():
        title = _text(group.get("title"))
        description = _text(group.get("description"))
        if title:
            records.append(("Arm/Group Title", title))
        if description:
            records.append(("Arm/Group Description", description))

    if denominator_sets:
        outcomes_by_denominator: dict[tuple[str, ...], list[str]] = {}
        for outcome_title, denominator_set in denominator_sets:
            outcomes_by_denominator.setdefault(denominator_set, []).append(
                outcome_title
            )
        denominator_details = []
        for denominator_set, outcome_titles in outcomes_by_denominator.items():
            titles = _unique_text(outcome_titles)
            label = (
                ""
                if len(outcomes_by_denominator) == 1
                else f"{', '.join(titles)}: "
            )
            denominator_details.append(label + "; ".join(denominator_set))
        records.append(
            (
                "Overall Number of Participants Analyzed",
                "\n".join(denominator_details),
            )
        )

    seen: set[tuple[str, str]] = set()
    metadata: list[dict[str, str]] = []
    for label, value in records:
        key = (label, value)
        if key not in seen:
            seen.add(key)
            metadata.append({"label": label, "value": value})
    return metadata


def _unique_text(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value and value not in seen:
            result.append(value)
            seen.add(value)
    return result


def _record_url(study: dict[str, Any]) -> str:
    identification = (
        study.get("protocolSection", {}).get("identificationModule", {})
    )
    nct_id = _text(identification.get("nctId"))
    return f"https://clinicaltrials.gov/study/{urllib.parse.quote(nct_id)}"


def _exact_identifier_match(study: dict[str, Any], identifier: str) -> bool:
    identification = (
        study.get("protocolSection", {}).get("identificationModule", {})
    )
    requested = identifier.strip().casefold()
    values = [
        _text(identification.get("nctId")),
        _text((identification.get("orgStudyIdInfo") or {}).get("id")),
    ]
    values.extend(
        _text(item.get("id"))
        for item in identification.get("secondaryIdInfos", [])
    )
    return any(value.casefold() == requested for value in values if value)


def _fetch_json(
    url: str,
    *,
    source: str = "ClinicalTrials.gov",
    accept: str = "application/json",
) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"Accept": accept, "User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            payload = response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise RegistryError(
                f"The requested identifier was not found in {source}.",
                404,
            ) from error
        raise RegistryError(
            f"{source} returned HTTP {error.code}. Try again later.",
            502,
        ) from error
    except urllib.error.URLError as error:
        raise RegistryError(
            f"Could not reach {source}: {error.reason}", 502
        ) from error
    try:
        document = json.loads(payload)
    except json.JSONDecodeError as error:
        raise RegistryError(
            f"{source} returned a response that was not valid JSON.", 502
        ) from error
    if not isinstance(document, dict):
        raise RegistryError(
            f"{source} returned an unexpected response shape.", 502
        )
    return document


class _ICTRPHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hidden_inputs: dict[str, str] = {}
        self.input_names: set[str] = set()
        self.rows: list[dict[str, Any]] = []
        self.links: list[dict[str, str]] = []
        self.title = ""
        self._title_parts: list[str] | None = None
        self._tables: list[dict[str, str]] = []
        self._row_stack: list[dict[str, Any]] = []
        self._cell_stack: list[dict[str, Any]] = []
        self._element_stack: list[tuple[str, bool]] = []
        self._suppressed_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        element_id = attributes.get("id") or ""
        if tag == "title":
            self._title_parts = []
        if tag == "input" and attributes.get("name"):
            self.input_names.add(attributes["name"])
        if tag == "input" and attributes.get("type", "").casefold() == "hidden":
            name = attributes.get("name")
            if name:
                self.hidden_inputs[name] = attributes.get("value") or ""
        if tag == "table":
            root_id = element_id or next(
                (
                    table["root_id"]
                    for table in reversed(self._tables)
                    if table["root_id"]
                ),
                "",
            )
            self._tables.append({"id": element_id, "root_id": root_id})
        elif tag == "tr" and self._tables:
            self._row_stack.append(
                {
                    "root_id": next(
                        (
                            table["root_id"]
                            for table in reversed(self._tables)
                            if table["root_id"]
                        ),
                        "",
                    ),
                    "cells": [],
                }
            )
        elif tag in {"td", "th"} and self._row_stack:
            cell: dict[str, Any] = {"parts": [], "links": []}
            self._cell_stack.append(cell)
        elif tag == "a":
            href = attributes.get("href") or ""
            self.links.append({"href": href})
            if href and self._cell_stack:
                self._cell_stack[-1]["links"].append(href)
        elif tag == "br" and self._cell_stack and not self._suppressed_depth:
            self._cell_stack[-1]["parts"].append("\n")

        suppressed = tag in {"span", "div"} and "time_frame" in element_id.casefold()
        if tag not in {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }:
            self._element_stack.append((tag, suppressed))
            if suppressed:
                self._suppressed_depth += 1

    def handle_startendtag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self._title_parts is not None:
            self._title_parts.append(data)
        if self._cell_stack and not self._suppressed_depth:
            self._cell_stack[-1]["parts"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._title_parts is not None:
            self.title = " ".join("".join(self._title_parts).split())
            self._title_parts = None
        elif tag in {"td", "th"} and self._cell_stack and self._row_stack:
            cell = self._cell_stack.pop()
            text = " ".join("".join(cell["parts"]).split())
            self._row_stack[-1]["cells"].append(
                {"text": text, "links": cell["links"]}
            )
        elif tag == "tr" and self._row_stack:
            self.rows.append(self._row_stack.pop())
        elif tag == "table" and self._tables:
            self._tables.pop()

        for index in range(len(self._element_stack) - 1, -1, -1):
            element_tag = self._element_stack[index][0]
            if element_tag == tag:
                removed = self._element_stack[index:]
                del self._element_stack[index:]
                self._suppressed_depth -= sum(
                    1 for _, was_suppressed in removed if was_suppressed
                )
                break


def _who_fetch(
    opener: Any,
    url: str,
    *,
    data: bytes | None = None,
    referer: str | None = None,
) -> str:
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "User-Agent": USER_AGENT,
    }
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if referer:
        headers["Referer"] = referer
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        with opener.open(request, timeout=HTTP_TIMEOUT) as response:
            payload = response.read(5_000_001)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise RegistryError(
                "The requested record was not found in the WHO ICTRP Search Portal.",
                404,
            ) from error
        raise RegistryError(
            f"WHO ICTRP returned HTTP {error.code}. Try again later.",
            502,
        ) from error
    except (urllib.error.URLError, TimeoutError) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        raise RegistryError(
            f"Could not reach the WHO ICTRP Search Portal: {reason}",
            502,
        ) from error
    if len(payload) > 5_000_000:
        raise RegistryError("The WHO ICTRP response exceeded the size limit.", 502)
    charset = "utf-8"
    return payload.decode(charset, errors="replace")


def _who_candidate_ids(parser: _ICTRPHTMLParser) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()
    for link in parser.links:
        parsed = urllib.parse.urlparse(link["href"])
        if parsed.netloc and parsed.netloc.casefold() != "trialsearch.who.int":
            continue
        if parsed.path.casefold().lstrip("/").rstrip("/") != "trial2.aspx":
            continue
        query = urllib.parse.parse_qs(parsed.query)
        identifier = next(
            (value[0] for key, value in query.items() if key.casefold() == "trialid"),
            "",
        )
        if identifier and identifier not in seen:
            candidates.append(identifier)
            seen.add(identifier)
    return candidates


_WHO_FIELD_ALIASES = {
    "main id": "All Trial Identifiers",
    "primary registry and trial identifying number": "All Trial Identifiers",
    "secondary id(s)": "All Trial Identifiers",
    "secondary identifying numbers": "All Trial Identifiers",
    "trial identifiers": "All Trial Identifiers",
    "pivotal trial": "Pivotal Trial",
    "public title": "Trial Title",
    "trial title": "Trial Title",
    "scientific title": "Further Comments",
    "official title": "Further Comments",
    "brief summary": "Further Comments",
    "drug name(s)": "Drug names",
    "drug names": "Drug names",
    "intervention(s)": "Drug names",
    "health condition(s) or problem(s) studied": "Disease",
    "disease": "Disease",
    "line of therapy": "Line of therapy",
    "phase": "Current Phase",
    "phases": "Current Phase",
    "phase(s)": "Current Phase",
    "current phase": "Current Phase",
    "recruitment status": "Trial Status",
    "trial status": "Trial Status",
    "target sample size": "Estimated Enrolment",
    "estimated enrolment": "Estimated Enrolment",
    "estimated enrollment": "Estimated Enrolment",
    "date of first enrollment": "Trial Start Date",
    "date of first enrolment": "Trial Start Date",
    "trial start date": "Trial Start Date",
    "date of study completion": "Trial End Date",
    "date of completion": "Trial End Date",
    "study completion date": "Trial End Date",
    "completion date": "Trial End Date",
    "trial end date": "Trial End Date",
    "primary completion date": "Primary End Date",
    "primary end date": "Primary End Date",
    "primary sponsor": "Sponsors",
    "sponsor": "Sponsors",
    "secondary sponsor(s)": "Collaborators",
    "secondary sponsors": "Collaborators",
    "secondary sponsor": "Collaborators",
    "collaborators": "Collaborators",
    "primary outcome(s)": "Primary Outcome Measures",
    "primary outcome measures": "Primary Outcome Measures",
    "key secondary outcomes": "Secondary Outcome Measures",
    "secondary outcome(s)": "Secondary Outcome Measures",
    "secondary outcome measures": "Secondary Outcome Measures",
    "allocation": "Experimental Design",
    "intervention model": "Experimental Design",
    "masking": "Experimental Design",
    "blinding": "Experimental Design",
    "primary purpose": "Experimental Design",
    "study type": "Experimental Design",
    "study design": "Experimental Design",
    "experimental design": "Experimental Design",
    "inclusion criteria": "Inclusion Criteria",
    "key inclusion criteria": "Inclusion Criteria",
    "exclusion criteria": "Exclusion Criteria",
    "key exclusion criteria": "Exclusion Criteria",
    "other inclusion criteria": "Other Inclusion Criteria",
    "age range": "Other Inclusion Criteria",
    "ages eligible for study": "Other Inclusion Criteria",
    "gender": "Other Inclusion Criteria",
    "sexes eligible for study": "Other Inclusion Criteria",
    "healthy volunteers": "Other Inclusion Criteria",
    "accepts healthy volunteers": "Other Inclusion Criteria",
}
_WHO_FIELD_ORDER = (
    "All Trial Identifiers",
    "Pivotal Trial",
    "Trial Title",
    "Drug names",
    "Disease",
    "Line of therapy",
    "Current Phase",
    "Trial Status",
    "Estimated Enrolment",
    "Trial Start Date",
    "Trial End Date",
    "Primary End Date",
    "Sponsors",
    "Collaborators",
    "Primary Outcome Measures",
    "Secondary Outcome Measures",
    "Experimental Design",
    "Further Comments",
    "Inclusion Criteria",
    "Exclusion Criteria",
    "Other Inclusion Criteria",
)


def _who_bullet_table(title: str, values: list[Any]) -> dict[str, Any]:
    reported_values = values or ["Not reported by this registry; not inferred."]
    return {
        "title": title,
        "format": "bullets",
        "columns": ["Source-reported value"],
        "rows": [
            {
                "cells": [value["text"]],
                "children": value["children"],
                "colspans": [1],
                "kind": "nested-criterion",
            }
            if isinstance(value, dict)
            else {"cells": [value], "colspans": [1], "kind": "data"}
            for value in reported_values
        ],
        "emptyMessage": "",
    }


def _who_further_comments_table(
    official_title: str,
    brief_summary: str,
) -> dict[str, Any]:
    missing_value = "Not reported by this registry; not inferred."
    return {
        "title": "Further Comments",
        "format": "nested-bullets",
        "columns": [],
        "rows": [
            {
                "kind": "official-title",
                "cells": ["Official Title:", official_title or missing_value],
            },
            {"kind": "brief-summary-heading", "cells": ["Brief Summary:"]},
            {
                "kind": "brief-summary",
                "cells": [brief_summary or missing_value],
            },
        ],
        "emptyMessage": "",
    }


def _parse_who_other_inclusion(
    text: str,
    fields: dict[str, list[str]],
) -> None:
    def add(label: str, value: str) -> None:
        item = f"{label}: {value}"
        if value and item not in fields["Other Inclusion Criteria"]:
            fields["Other Inclusion Criteria"].append(item)

    age_groups = re.findall(
        r"F\.1\.\d+\s+(.+?)\s+yes(?=\s|$)",
        text,
        flags=re.IGNORECASE,
    )
    if age_groups:
        add("Ages Eligible for Study", "; ".join(age_groups))

    age = re.search(
        r"Age minimum:\s*(.*?)\s*Age maximum:\s*(.*?)\s*(?=Gender:|$)",
        text,
        flags=re.IGNORECASE,
    )
    if not age_groups and age and (age.group(1).strip() or age.group(2).strip()):
        minimum = age.group(1).strip()
        maximum = age.group(2).strip()
        age_value = " to ".join(part for part in (minimum, maximum) if part)
        add("Ages Eligible for Study", age_value)
    if not any(
        value.startswith("Ages Eligible for Study:")
        for value in fields["Other Inclusion Criteria"]
    ):
        age_range = re.search(
            r"\b(\d+)\s+(?:through|to)\s+(\d+)\s+years?\b",
            text,
            flags=re.IGNORECASE,
        )
        if age_range:
            add(
                "Ages Eligible for Study",
                f"{age_range.group(1)} to {age_range.group(2)}",
            )

    gender = re.search(
        r"(?:Gender|Sexes Eligible for Study):\s*(.*?)(?=;|Accepts Healthy Volunteers:|$)",
        text,
        flags=re.IGNORECASE,
    )
    if gender and gender.group(1).strip().casefold() not in {
        "",
        "-",
        "--",
        "not reported",
        "not applicable",
    }:
        sexes = gender.group(1).strip()
        if re.search(r"Female:\s*yes", sexes, flags=re.IGNORECASE) and re.search(
            r"Male:\s*yes", sexes, flags=re.IGNORECASE
        ):
            sexes = "All"
        add("Sexes Eligible for Study", sexes)
    elif re.search(
        r"\b(?:male\s+or\s+female|female\s+or\s+male|both\s+males?\s+and\s+females?)\b",
        text,
        flags=re.IGNORECASE,
    ):
        add("Sexes Eligible for Study", "All")

    healthy_volunteers = re.search(
        r"Accepts Healthy Volunteers:\s*(.*?)(?=;|$)",
        text,
        flags=re.IGNORECASE,
    )
    if healthy_volunteers and healthy_volunteers.group(1).strip():
        add("Accepts Healthy Volunteers", healthy_volunteers.group(1).strip())


def _who_field_values(
    registration_rows: list[dict[str, Any]],
) -> tuple[dict[str, list[Any]], list[str], list[str]]:
    fields = {title: [] for title in _WHO_FIELD_ORDER}
    official_titles: list[str] = []
    brief_summaries: list[str] = []
    design_values = {
        "Allocation": [],
        "Intervention Model": [],
        "Masking": [],
        "Primary Purpose": [],
    }
    design_pattern = re.compile(
        r"(?<!\w)(Number of treatment arms in the trial|If controlled, specify comparator|"
        r"Other Medicinial Product|Intervention Model|Primary Purpose|Allocation|Masking|"
        r"Randomised|Randomized|Double blind|Single blind|Parallel group|Cross over|"
        r"Controlled|Placebo|Primary purpose|Other|Open)\s*:",
        flags=re.IGNORECASE,
    )
    criteria_pattern = re.compile(
        r"(?<!\w)(Inclusion Criteria|Exclusion Criteria)\s*:",
        flags=re.IGNORECASE,
    )
    intervention_pattern = re.compile(
        r"(?<!\w)(Product Name|Pharmaceutical form of the placebo)\s*:",
        flags=re.IGNORECASE,
    )

    def sentence_case_criterion(value: str) -> str:
        letters = [character for character in value if character.isalpha()]
        if not letters or sum(character.isupper() for character in letters) / len(letters) < 0.8:
            return value

        acronyms = (
            "COPD", "GERD", "IUD", "IV", "IP", "ECG", "HIV", "AIDS",
            "BMI", "ULN", "GFR", "CrCl", "ICS", "RNA", "DNA",
        )
        protected_terms = list(acronyms)
        for values in (fields["Sponsors"], fields["Collaborators"]):
            protected_terms.extend(
                re.findall(r"\b[A-Z][a-z]+(?:[ '-][A-Z]?[a-z]+)*\b", " ".join(values))
            )
        for country in (
            "Argentina", "Australia", "Belgium", "Brazil", "Canada", "Chile",
            "Colombia", "France", "Germany", "India", "Israel", "Mexico",
            "Netherlands", "New Zealand", "Peru", "Poland", "South Africa",
            "Sweden", "Thailand", "Ukraine", "United States",
        ):
            protected_terms.append(country)

        protected_values: dict[str, str] = {}
        for index, term in enumerate(sorted(set(protected_terms), key=len, reverse=True)):
            placeholder = f"\x00{index}\x00"
            value = re.sub(
                rf"(?<!\w){re.escape(term)}(?!\w)",
                placeholder,
                value,
                flags=re.IGNORECASE,
            )
            protected_values[placeholder] = term
        for abbreviation in ("e.g.", "i.e.", "etc."):
            placeholder = f"\x00abbr{len(protected_values)}\x00"
            value = re.sub(
                re.escape(abbreviation),
                placeholder,
                value,
                flags=re.IGNORECASE,
            )
            protected_values[placeholder] = abbreviation

        value = value.lower()
        value = re.sub(
            r"(^|[.!?]\s+)([a-z])",
            lambda match: f"{match.group(1)}{match.group(2).upper()}",
            value,
        )
        for placeholder, term in protected_values.items():
            value = value.replace(placeholder, term)
        return value

    def append_criteria_items(destination: str, text: str) -> None:
        text = text.strip(" \t\r\n-•;")
        parenthetical_markers = list(
            re.finditer(r"(?<!\w)\(([A-Z])\)\s*", text)
        )
        parenthetical_labels = [match.group(1) for match in parenthetical_markers]
        parenthetical_sequence = (
            len(parenthetical_labels) > 1
            and all(
                ord(label) == ord(parenthetical_labels[0]) + index
                for index, label in enumerate(parenthetical_labels)
            )
        )
        if parenthetical_sequence or (
            len(parenthetical_markers) == 1
            and parenthetical_markers[0].start() == 0
        ):
            prefix = text[:parenthetical_markers[0].start()].strip()
            items = []
            for index, marker in enumerate(parenthetical_markers):
                end = (
                    parenthetical_markers[index + 1].start()
                    if index + 1 < len(parenthetical_markers)
                    else len(text)
                )
                item = text[marker.end():end].strip(" \t\r\n-•;")
                if index == 0 and prefix:
                    item = f"{prefix} {item}".strip()
                if item:
                    items.append(item)
        else:
            items = []

        numbered_markers = list(
            re.finditer(r"(?<![\w.])\d+[.)]\s+", text)
        )
        if not items and numbered_markers and (
            len(numbered_markers) > 1 or numbered_markers[0].start() == 0
        ):
            prefix = text[:numbered_markers[0].start()].strip()
            items = []
            for index, marker in enumerate(numbered_markers):
                end = (
                    numbered_markers[index + 1].start()
                    if index + 1 < len(numbered_markers)
                    else len(text)
                )
                item = text[marker.end():end].strip(" \t\r\n-•;")
                if index == 0 and prefix:
                    item = f"{prefix} {item}".strip()
                if item:
                    items.append(item)
        elif not items:
            items = [
                item.strip(" \t\r\n;")
                for item in re.split(r"\s+-\s+|[•]\s*", text)
                if item.strip(" \t\r\n;")
            ]

        for item in items:
            subcriteria = list(
                re.finditer(r"(?<![\w.])([a-z])[.)]\s+", item)
            )
            labels = [match.group(1).casefold() for match in subcriteria]
            sequential_labels = (
                len(labels) > 1
                and all(
                    ord(label) == ord(labels[0]) + index
                    for index, label in enumerate(labels)
                )
            )
            if sequential_labels:
                parent = item[:subcriteria[0].start()].strip()
                children = []
                for index, marker in enumerate(subcriteria):
                    end = (
                        subcriteria[index + 1].start()
                        if index + 1 < len(subcriteria)
                        else len(item)
                    )
                    child = item[marker.end():end].strip(" \t\r\n;")
                    if child:
                        children.append(sentence_case_criterion(child))
                if parent and children:
                    fields[destination].append(
                        {
                            "text": sentence_case_criterion(parent),
                            "children": children,
                        }
                    )
                    continue
                if children:
                    fields[destination].extend(children)
                    continue
            fields[destination].append(sentence_case_criterion(item))

    def numbered_source_items(value: str) -> list[str]:
        first_item = re.search(r"\d+\.\s*[A-Za-z]", value)
        if not first_item:
            return [value.strip()]
        heading = value[:first_item.start()].strip()
        items = re.split(r"(?=\d+\.\s*[A-Za-z])", value[first_item.start():])
        return [
            f"{heading} {item.strip()}".strip()
            for item in items
            if item.strip()
        ]

    def endpoint_items(value: str, label: str) -> list[str]:
        marker = re.search(re.escape(label) + r"\s*:\s*", value, flags=re.IGNORECASE)
        text = value[marker.end():] if marker else value
        text = re.split(
            r"(?:^|[\s;])(?:Main Objective|Secondary Objective|"
            r"Timepoint\(s\) of evaluation[^:]*|Time frame)\s*:",
            text,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" \t\r\n;")
        items = numbered_source_items(text) if marker else re.split(r"\s*;\s*", text)
        return [
            re.sub(r"^\d+\.\s*", "", item).strip(" \t\r\n;")
            for item in items
            if item.strip(" \t\r\n;")
        ]

    def other_inclusion_value(label: str, value: str) -> None:
        fields["Other Inclusion Criteria"].append(f"{label}: {value}")

    for row in registration_rows:
        if row["kind"] != "data" or len(row["cells"]) < 2:
            continue
        source_item, value = row["cells"][:2]
        source_label = re.sub(r"\s+", " ", source_item.rstrip(":").strip())
        normalized_label = source_label.casefold()
        if not value or normalized_label == "last refreshed on":
            continue
        if normalized_label == "scientific title":
            official_titles.append(value)
            continue
        if normalized_label in {"brief summary", "brief description"}:
            brief_summaries.append(value)
            continue
        if normalized_label == "intervention(s)":
            matches = list(intervention_pattern.finditer(value))
            for index, match in enumerate(matches):
                end = matches[index + 1].start() if index + 1 < len(matches) else len(value)
                detail = value[match.end():end].strip()
                if match.group(1).casefold() == "product name" and detail:
                    drug_name = detail.split(" Product Code:", 1)[0].strip()
                    if drug_name and drug_name not in fields["Drug names"]:
                        fields["Drug names"].append(drug_name)
                elif match.group(1).casefold() == "pharmaceutical form of the placebo":
                    if "Placebo" not in fields["Drug names"]:
                        fields["Drug names"].append("Placebo")
            if not matches:
                administered_drugs = re.findall(
                    r"\b(?:receive|receives|received|receiving|recieve|recieves|recieved)"
                    r"\s+(?:the\s+)?([A-Z][A-Z0-9-]+)\s+(?=(?:by|via|as)\b)",
                    value,
                    flags=re.IGNORECASE,
                )
                for drug_name in administered_drugs:
                    if drug_name not in fields["Drug names"]:
                        fields["Drug names"].append(drug_name)
                if (
                    not administered_drugs
                    and len(value) <= 100
                    and not re.search(
                        r"\b(?:study|patient|visit|period|treatment|receive|administer)\b|[.!?]",
                        value,
                        flags=re.IGNORECASE,
                    )
                ):
                    for name in re.split(r"\s*(?:;|,|\band\b)\s*", value):
                        name = name.strip()
                        if name and name not in fields["Drug names"]:
                            fields["Drug names"].append(name)
            continue
        if normalized_label == "health condition(s) or problem(s) studied":
            condition = re.split(
                r"\s+(?:MedDRA version|Level|Classification code|Term|System Organ Class)\s*:",
                value,
                maxsplit=1,
            )[0].strip()
            if condition and not condition.casefold().startswith("therapeutic area:"):
                fields["Disease"].append(condition)
            continue
        if normalized_label in {"phase", "phases", "phase(s)", "current phase"}:
            positive_phases = re.findall(
                r"(?:Human pharmacology \(Phase I\)|Therapeutic exploratory \(Phase II\)|"
                r"Therapeutic confirmatory\s*-\s*\(Phase III\)|Therapeutic use \(Phase IV\))"
                r":\s*yes",
                value,
                flags=re.IGNORECASE,
            )
            fields["Current Phase"].extend(positive_phases or [value])
            continue
        if normalized_label in {"primary outcome(s)", "primary outcome measures"}:
            fields["Primary Outcome Measures"].extend(
                endpoint_items(value, "Primary end point(s)")
            )
            continue
        if normalized_label in {"secondary outcome(s)", "key secondary outcomes", "secondary outcome measures"}:
            fields["Secondary Outcome Measures"].extend(
                endpoint_items(value, "Secondary end point(s)")
            )
            continue
        if normalized_label in {
            "study design",
            "experimental design",
        }:
            matches = list(design_pattern.finditer(value))
            mask_values: list[str] = []
            for index, match in enumerate(matches):
                end = matches[index + 1].start() if index + 1 < len(matches) else len(value)
                detail = value[match.end():end].strip(" \t\r\n;,•-")
                if not detail:
                    continue
                source_design = match.group(1)
                normalized_design = source_design.casefold()
                if normalized_design == "allocation":
                    design_values["Allocation"].append(detail)
                elif normalized_design == "intervention model":
                    design_values["Intervention Model"].append(detail)
                elif normalized_design == "masking":
                    mask_values.append(detail)
                elif normalized_design == "blinding":
                    mask_values.append(detail)
                elif normalized_design == "primary purpose":
                    design_values["Primary Purpose"].append(detail)
                elif normalized_design in {"randomised", "randomized"}:
                    design_values["Allocation"].append(
                        f"{source_design}: {detail}"
                    )
                elif normalized_design == "parallel group":
                    design_values["Intervention Model"].append(
                        f"{source_design}: {detail}"
                    )
                elif normalized_design in {"open", "single blind", "double blind"}:
                    mask_values.append(f"{source_design}: {detail}")
                elif normalized_design == "primary purpose":
                    design_values["Primary Purpose"].append(detail)
            if mask_values:
                design_values["Masking"].append("; ".join(mask_values))
            continue
        if normalized_label in {"allocation", "intervention model", "masking", "blinding", "primary purpose"}:
            target = "Masking" if normalized_label == "blinding" else source_label
            if target in design_values:
                design_values[target].append(value)
            continue
        if normalized_label in {
            "key inclusion and exclusion criteria",
            "key inclusion & exclusion criteria",
            "inclusion and exclusion criteria",
            "inclusion criteria",
            "key inclusion criteria",
            "exclusion criteria",
            "key exclusion criteria",
        }:
            criteria_value = value
            trailing_text = ""
            metadata_start = re.search(
                r"\b(?:Age minimum|Age maximum|Gender|Sexes Eligible for Study|"
                r"Accepts Healthy Volunteers):",
                criteria_value,
                flags=re.IGNORECASE,
            )
            if metadata_start:
                trailing_text = criteria_value[metadata_start.start():]
                criteria_value = criteria_value[:metadata_start.start()].rstrip()
            matches = list(criteria_pattern.finditer(criteria_value))
            if matches:
                inclusion = next(
                    (match for match in matches if match.group(1).casefold().startswith("inclusion")),
                    None,
                )
                exclusion = next(
                    (match for match in matches if match.group(1).casefold().startswith("exclusion")),
                    None,
                )
                if inclusion:
                    end = (
                        exclusion.start()
                        if exclusion and exclusion.start() > inclusion.start()
                        else len(criteria_value)
                    )
                    inclusion_text = criteria_value[inclusion.end():end]
                    under_18 = re.search(
                        r"Are the trial subjects under 18\?",
                        inclusion_text,
                        flags=re.IGNORECASE,
                    )
                    if under_18:
                        trailing_text = " ".join(
                            part
                            for part in (
                                inclusion_text[under_18.start():],
                                trailing_text,
                            )
                            if part
                        )
                        inclusion_text = inclusion_text[:under_18.start()]
                    append_criteria_items("Inclusion Criteria", inclusion_text)
                if exclusion:
                    tail_start = exclusion.end()
                    trailing = re.search(
                        r"The above information is not intended|Are the trial subjects under 18\?",
                        criteria_value[tail_start:],
                        flags=re.IGNORECASE,
                    )
                    end = (
                        tail_start + trailing.start()
                        if trailing
                        else len(criteria_value)
                    )
                    append_criteria_items(
                        "Exclusion Criteria",
                        criteria_value[tail_start:end],
                    )
                    trailing_text = " ".join(
                        part
                        for part in (
                            trailing_text,
                            criteria_value[end:],
                        )
                        if part
                    )
                if trailing_text:
                    _parse_who_other_inclusion(trailing_text, fields)
                if not any(
                    value.startswith("Ages Eligible for Study:")
                    for value in fields["Other Inclusion Criteria"]
                ) or not any(
                    value.startswith("Sexes Eligible for Study:")
                    for value in fields["Other Inclusion Criteria"]
                ):
                    _parse_who_other_inclusion(criteria_value, fields)
            else:
                destination = (
                    "Exclusion Criteria"
                    if normalized_label in {"exclusion criteria", "key exclusion criteria"}
                    else "Inclusion Criteria"
                )
                append_criteria_items(destination, criteria_value)
                if trailing_text:
                    _parse_who_other_inclusion(trailing_text, fields)
                if not any(
                    value.startswith("Ages Eligible for Study:")
                    for value in fields["Other Inclusion Criteria"]
                ) or not any(
                    value.startswith("Sexes Eligible for Study:")
                    for value in fields["Other Inclusion Criteria"]
                ):
                    _parse_who_other_inclusion(criteria_value, fields)
            continue
        destination = _WHO_FIELD_ALIASES.get(normalized_label)
        if not destination:
            continue
        if destination == "Further Comments":
            if normalized_label == "official title":
                official_titles.append(value)
            elif value:
                brief_summaries.append(value)
            continue
        if destination == "Other Inclusion Criteria":
            if normalized_label in {"age range", "ages eligible for study"}:
                other_inclusion_value("Ages Eligible for Study", value)
            elif normalized_label in {"gender", "sexes eligible for study"}:
                _parse_who_other_inclusion(f"Gender: {value}", fields)
            elif normalized_label in {"healthy volunteers", "accepts healthy volunteers"}:
                other_inclusion_value("Accepts Healthy Volunteers", value)
            continue
        if destination == "Experimental Design":
            design_label = {
                "allocation": "Allocation",
                "intervention model": "Intervention Model",
                "masking": "Masking",
                "blinding": "Masking",
                "primary purpose": "Primary Purpose",
            }.get(normalized_label)
            if design_label:
                design_values[design_label].append(value)
            continue
        if destination in {"Primary Outcome Measures", "Secondary Outcome Measures"}:
            continue
        if destination == "Drug names":
            names = [
                part.strip()
                for part in re.split(r"\s*(?:;|,|\band\b)\s*", value)
                if part.strip()
            ]
            for name in names:
                if name not in fields["Drug names"]:
                    fields["Drug names"].append(name)
            continue
        fields[destination].append(value)

    if not fields["Disease"]:
        disease_sources = [
            *fields["Trial Title"],
            *official_titles,
            *fields["Inclusion Criteria"],
        ]
        disease_patterns = (
            re.compile(
                r"\bpatients?\s+with\s+(.+?)(?=\s+(?:who|requiring|receiving|"
                r"eligible|treated|undergoing)\b|[,;.]|$)",
                flags=re.IGNORECASE,
            ),
            re.compile(r"\bdiagnosis\s+of\s+([^.;]+)", flags=re.IGNORECASE),
        )
        for source_text in disease_sources:
            for pattern in disease_patterns:
                match = pattern.search(source_text)
                if match:
                    condition = match.group(1).strip(" \t\r\n,;.")
                    if condition:
                        fields["Disease"].append(condition)
                        break
            if fields["Disease"]:
                break

    for label in (
        "Ages Eligible for Study",
        "Sexes Eligible for Study",
        "Accepts Healthy Volunteers",
    ):
        if not any(
            value.startswith(f"{label}:")
            for value in fields["Other Inclusion Criteria"]
        ):
            other_inclusion_value(
                label,
                "Not reported by this registry; not inferred.",
            )

    fields["Experimental Design"] = [
        f"{label}: {('; '.join(values) if values else 'Not reported by this registry; not inferred.')}"
        for label, values in design_values.items()
    ]
    return fields, official_titles, brief_summaries


def _who_record_payload(identifier: str, parser: _ICTRPHTMLParser) -> dict[str, Any] | None:
    sections: dict[str, list[dict[str, Any]]] = {}
    for row in parser.rows:
        cells = row["cells"]
        if row["root_id"] and cells:
            sections.setdefault(row["root_id"], []).append(row)

    main_rows = sections.get("DataList3", [])
    main_fields: dict[str, str] = {}
    for row in main_rows:
        cells = row["cells"]
        if len(cells) >= 2 and cells[0]["text"]:
            main_fields[cells[0]["text"].rstrip(":").strip().casefold()] = cells[1]["text"]
    main_id = main_fields.get("main id", "")
    secondary_ids: list[str] = []
    for row in sections.get("DataList16", []):
        cells = row["cells"]
        if len(cells) == 1 and cells[0]["text"].casefold() not in {
            "secondary id(s)",
            "secondary identifiers",
        }:
            secondary_ids.append(cells[0]["text"])
    if not main_id or identifier.casefold() not in {
        item.casefold() for item in (main_id, *secondary_ids) if item
    }:
        return None

    def table_rows(
        section_ids: tuple[str, ...],
        *,
        include_section_headers: bool = False,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for section_id in section_ids:
            source_rows = sections.get(section_id, [])
            heading = next(
                (
                    source_row["cells"][0]["text"]
                    for source_row in source_rows
                    if len(source_row["cells"]) == 1
                    and source_row["cells"][0]["text"]
                ),
                "",
            )
            if heading and include_section_headers:
                rows.append(
                    {
                        "cells": [heading, ""],
                        "colspans": [2, 0],
                        "kind": "section",
                    }
                )
            for source_row in source_rows:
                values = [cell["text"] for cell in source_row["cells"]]
                if not any(values):
                    continue
                if all(not value for value in values[1:]):
                    if values[0].endswith(":"):
                        continue
                    values = [value for value in values if value]
                if len(values) == 1 and values[0] == heading:
                    continue
                if len(values) >= 2 and values[0].endswith(":"):
                    label = values[0]
                    value = " | ".join(values[1:])
                    if value:
                        rows.append(_who_data_row(label, value))
                    continue
                if len(values) >= 2:
                    for value in values:
                        rows.append(_who_data_row(heading or "Reported value", value))
                    continue
                value = values[0]
                if value.startswith("Note: This record shows only 24 elements"):
                    continue
                rows.append(_who_data_row(heading or "Reported value", value))
        return rows

    registration_section_ids = tuple(
        section_id
        for section_id in sections
        if section_id.startswith("DataList") and section_id != "DataListResults"
    )
    registration_rows = table_rows(
        registration_section_ids,
        include_section_headers=True,
    )
    result_rows = table_rows(("DataListResults",))
    result_values = {
        row["cells"][0].rstrip(":").strip().casefold(): row["cells"][1]
        for row in result_rows
    }
    title = main_fields.get("public title") or main_fields.get("scientific title") or main_id
    who_source_url = (
        f"{WHO_ROOT}Trial2.aspx?TrialID={urllib.parse.quote(main_id, safe='')}"
    )
    result_url = next(
        (
            cell["links"][0]
            for row in sections.get("DataListResults", [])
            for cell in row["cells"]
            if cell["links"] and cell["text"].startswith("http")
        ),
        "",
    )
    primary_url = main_fields.get("url", "")
    additional_links = []
    for label, url in (
        ("Open primary registry record", primary_url),
        ("Open linked results record", result_url),
    ):
        safe_url = _safe_external_url(url)
        if safe_url and safe_url != WHO_ROOT:
            additional_links.append({"label": label, "url": safe_url})

    availability = result_values.get("results available", "")
    if availability.casefold() == "yes":
        results_note = (
            "WHO ICTRP reports results available (Yes), but its record may provide "
            "only a status, summary, or source link rather than detailed results "
            "tables. Verify the linked primary-registry record."
        )
    elif availability:
        results_note = f"WHO ICTRP reports results available: {availability}."
    else:
        results_note = "WHO ICTRP did not report a results-availability value."
    notice = (
        "WHO ICTRP is a search portal, not the original trial registry. "
        f"{results_note} WHO ICTRP data may be used only for non-commercial "
        "purposes under WHO's terms."
    )
    last_refreshed = main_fields.get("last refreshed on", "")
    source = "WHO ICTRP Search Portal"
    if last_refreshed:
        source = f"{source} (record last refreshed: {last_refreshed})"
    fields, official_titles, brief_summaries = _who_field_values(registration_rows)
    if main_id:
        primary_label = main_fields.get("register", "Primary registry").strip()
        fields["All Trial Identifiers"] = [
            f"Primary ({primary_label}): {main_id}",
            *(f"Secondary: {secondary_id}" for secondary_id in secondary_ids),
        ]
    curation_tables = [
        (
            _who_further_comments_table(
                official_titles[0] if official_titles else "",
                brief_summaries[0] if brief_summaries else "",
            )
            if field == "Further Comments"
            else _who_bullet_table(field, fields[field])
        )
        for field in _WHO_FIELD_ORDER
    ]
    return {
        "inputIdentifier": identifier,
        "nctId": "",
        "title": title,
        "source": source,
        "sourceUrl": who_source_url,
        "inputWasLinkedIdentifier": False,
        "hasResults": availability.casefold() == "yes",
        "metadata": [],
        "presentation": "fields",
        "tables": curation_tables,
        "additionalLinks": additional_links,
        "notice": notice,
        "primaryRegistry": main_fields.get("register", ""),
        "primaryIdentifier": main_id,
        "resultsAvailable": availability,
        "recordLastRefreshed": last_refreshed,
    }


def _who_data_row(label: str, value: str) -> dict[str, Any]:
    return {
        "cells": [label, value],
        "colspans": [1, 1],
        "kind": "data",
    }


def _safe_external_url(value: str) -> str:
    parsed = urllib.parse.urlparse(value.strip())
    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.hostname:
        return ""
    if parsed.username or parsed.password:
        return ""
    return value.strip()


def _who_trial(identifier: str) -> dict[str, Any]:
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    initial_html = _who_fetch(opener, WHO_SEARCH)
    initial = _ICTRPHTMLParser()
    initial.feed(initial_html)
    if not {"__VIEWSTATE", "TextBox1"}.issubset(initial.input_names):
        raise RegistryError(
            "WHO ICTRP returned an unexpected search form; no record was selected.",
            502,
        )
    form_values = dict(initial.hidden_inputs)
    form_values.update({"TextBox1": identifier, "Button1": "Search"})
    search_html = _who_fetch(
        opener,
        WHO_SEARCH,
        data=urllib.parse.urlencode(form_values).encode("utf-8"),
        referer=WHO_SEARCH,
    )
    search = _ICTRPHTMLParser()
    search.feed(search_html)
    candidate_ids = _who_candidate_ids(search)
    if not candidate_ids:
        raise RegistryError(
            "No matching records were returned by the WHO ICTRP Search Portal.",
            404,
        )
    exact_candidate_ids = [
        candidate
        for candidate in candidate_ids
        if candidate.casefold() == identifier.casefold()
    ]
    if exact_candidate_ids:
        candidate_ids = exact_candidate_ids
    elif len(candidate_ids) > 30:
        raise RegistryError(
            "WHO ICTRP returned too many candidate records to verify safely. "
            "Try the registry's exact primary identifier.",
            409,
        )
    candidate_ids.sort(key=lambda candidate: candidate.casefold() != identifier.casefold())

    exact_primary: list[dict[str, Any]] = []
    exact_secondary: list[dict[str, Any]] = []
    for candidate_id in candidate_ids:
        record_url = (
            f"{WHO_ROOT}Trial2.aspx?TrialID="
            f"{urllib.parse.quote(candidate_id, safe='')}"
        )
        record_html = _who_fetch(opener, record_url, referer=WHO_SEARCH)
        record_parser = _ICTRPHTMLParser()
        record_parser.feed(record_html)
        payload = _who_record_payload(identifier, record_parser)
        if not payload:
            continue
        if payload["primaryIdentifier"].casefold() == identifier.casefold():
            exact_primary.append(payload)
        else:
            exact_secondary.append(payload)
    matches = exact_primary or exact_secondary
    if len(matches) > 1:
        candidates = "; ".join(
            f"{match['primaryRegistry']}: {match['primaryIdentifier']}"
            for match in matches
        )
        raise RegistryError(
            "The WHO ICTRP search returned multiple records with this exact "
            f"identifier ({candidates}). Enter one record's primary registry ID "
            "to select it.",
            409,
        )
    if not matches:
        raise RegistryError(
            "WHO ICTRP returned search results, but none contained the exact "
            "identifier in its Main ID or Secondary ID(s). No record was selected.",
            404,
        )
    return matches[0]


def _find_study(identifier: str) -> tuple[dict[str, Any], str]:
    if re.fullmatch(r"NCT\d{8}", identifier, flags=re.IGNORECASE):
        study = _fetch_json(
            f"{API_ROOT}/studies/{urllib.parse.quote(identifier.upper())}"
        )
        if not _exact_identifier_match(study, identifier.upper()):
            raise RegistryError(
                "The returned record does not match the requested NCT identifier.",
                502,
            )
        return study, identifier.upper()

    query = urllib.parse.urlencode(
        {"query.id": identifier, "pageSize": "100", "format": "json"}
    )
    document = _fetch_json(f"{API_ROOT}/studies?{query}")
    studies = document.get("studies", [])
    if not isinstance(studies, list):
        raise RegistryError(
            "ClinicalTrials.gov returned an unexpected search response.", 502
        )
    exact_matches = [
        study
        for study in studies
        if isinstance(study, dict) and _exact_identifier_match(study, identifier)
    ]
    if len(exact_matches) > 1:
        raise RegistryError(
            "This identifier matches multiple ClinicalTrials.gov records. "
            "Use an NCT ID to avoid selecting the wrong study.",
            409,
        )
    if exact_matches:
        return exact_matches[0], identifier
    raise RegistryError(
        "No exact linked identifier was found in ClinicalTrials.gov. "
        "Only ClinicalTrials.gov records are currently supported. Open the "
        "ClinicalTrials.gov or WHO ICTRP search link to locate the source record.",
        404,
    )


def _find_ctg_match(identifier: str) -> dict[str, Any] | None:
    try:
        study, _ = _find_study(identifier)
        return study
    except RegistryError as error:
        if error.status == 404:
            return None
        raise


def _ctg_has_posted_results(study: dict[str, Any]) -> bool:
    return bool(study.get("hasResults")) and bool(study.get("resultsSection"))


def _ctg_results_payload(study: dict[str, Any], identifier: str) -> dict[str, Any]:
    protocol = study.get("protocolSection") or {}
    identification = protocol.get("identificationModule") or {}
    results = study.get("resultsSection") or {}
    nct_id = _text(identification.get("nctId"))
    return {
        "inputIdentifier": identifier,
        "nctId": nct_id,
        "title": _text(identification.get("briefTitle")) or identifier,
        "source": "ClinicalTrials.gov API v2",
        "sourceUrl": _record_url(study),
        "inputWasLinkedIdentifier": identifier.casefold() != nct_id.casefold(),
        "hasResults": True,
        "metadata": _metadata(results),
        "tables": [
            _demographics_table(results),
            _participant_flow_table(results),
            *_adverse_event_tables(results),
            _outcomes_table(results),
        ],
    }


def _ctg_protocol_fields_payload(
    study: dict[str, Any],
    identifier: str,
) -> dict[str, Any]:
    protocol = study.get("protocolSection") or {}
    identification = protocol.get("identificationModule") or {}
    status = protocol.get("statusModule") or {}
    sponsor_module = protocol.get("sponsorCollaboratorsModule") or {}
    design = protocol.get("designModule") or {}
    design_info = design.get("designInfo") or {}
    eligibility = protocol.get("eligibilityModule") or {}
    description = protocol.get("descriptionModule") or {}
    conditions = protocol.get("conditionsModule") or {}
    interventions = protocol.get("armsInterventionsModule") or {}
    outcomes = protocol.get("outcomesModule") or {}
    nct_id = _text(identification.get("nctId"))
    missing = "Not reported by this registry; not inferred."
    fields: dict[str, list[Any]] = {title: [] for title in _WHO_FIELD_ORDER}

    identifiers = [f"Primary (ClinicalTrials.gov): {nct_id}"] if nct_id else []
    organization_id = _text(
        (identification.get("orgStudyIdInfo") or {}).get("id")
    )
    if organization_id:
        identifiers.append(f"Secondary: {organization_id}")
    for secondary in identification.get("secondaryIdInfos", []):
        value = _text(secondary.get("id"))
        if value:
            identifiers.append(f"Secondary: {value}")
    fields["All Trial Identifiers"] = identifiers

    brief_title = _text(identification.get("briefTitle"))
    official_title = _text(identification.get("officialTitle"))
    fields["Trial Title"] = [brief_title] if brief_title else []

    drug_names = [
        _text(item.get("name"))
        for item in interventions.get("interventions", [])
        if _text(item.get("type")).upper() in {"DRUG", "BIOLOGICAL"}
        and _text(item.get("name"))
    ]
    fields["Drug names"] = list(dict.fromkeys(drug_names))
    fields["Disease"] = [
        _text(condition)
        for condition in conditions.get("conditions", [])
        if _text(condition)
    ]

    phase_names = {
        "EARLY_PHASE1": "Early Phase 1",
        "PHASE1": "Phase 1",
        "PHASE2": "Phase 2",
        "PHASE3": "Phase 3",
        "PHASE4": "Phase 4",
        "NA": "Not Applicable",
    }
    fields["Current Phase"] = [
        phase_names.get(_text(phase).upper(), _text(phase))
        for phase in design.get("phases", [])
        if _text(phase)
    ]
    status_code = _text(status.get("overallStatus"))
    fields["Trial Status"] = [
        status_code.replace("_", " ").title() if status_code else ""
    ]
    enrollment = design.get("enrollmentInfo") or {}
    enrollment_count = _text(enrollment.get("count"))
    fields["Estimated Enrolment"] = [enrollment_count] if enrollment_count else []

    def protocol_date(module_key: str) -> list[str]:
        value = _text((status.get(module_key) or {}).get("date"))
        return [value] if value else []

    fields["Trial Start Date"] = protocol_date("startDateStruct")
    fields["Trial End Date"] = protocol_date("completionDateStruct")
    fields["Primary End Date"] = protocol_date("primaryCompletionDateStruct")

    lead_sponsor = sponsor_module.get("leadSponsor") or {}
    sponsor_name = _text(lead_sponsor.get("name"))
    fields["Sponsors"] = [sponsor_name] if sponsor_name else []
    fields["Collaborators"] = list(
        dict.fromkeys(
            _text(item.get("name"))
            for item in sponsor_module.get("collaborators", [])
            if _text(item.get("name"))
        )
    )

    def outcome_values(key: str) -> list[str]:
        values = []
        for item in outcomes.get(key, []):
            measure = _text(item.get("measure"))
            measure_description = _text(item.get("description"))
            if measure and measure_description:
                values.append(f"{measure}\n{measure_description}")
            elif measure or measure_description:
                values.append(measure or measure_description)
        return values

    fields["Primary Outcome Measures"] = outcome_values("primaryOutcomes")
    fields["Secondary Outcome Measures"] = outcome_values("secondaryOutcomes")

    allocation_names = {
        "RANDOMIZED": "Randomized",
        "NON_RANDOMIZED": "Non-Randomized",
    }
    model_names = {
        "PARALLEL": "Parallel Assignment",
        "CROSSOVER": "Crossover Assignment",
        "SINGLE_GROUP": "Single Group Assignment",
        "FACTORIAL": "Factorial Assignment",
        "SEQUENTIAL": "Sequential Assignment",
    }
    purpose_names = {
        "TREATMENT": "Treatment",
        "PREVENTION": "Prevention",
        "DIAGNOSTIC": "Diagnostic",
        "SUPPORTIVE_CARE": "Supportive Care",
        "BASIC_SCIENCE": "Basic Science",
        "HEALTH_SERVICES_RESEARCH": "Health Services Research",
        "DEVICE_FEASIBILITY": "Device Feasibility",
        "OTHER": "Other",
    }
    allocation = _text(design_info.get("allocation")).upper()
    fields["Experimental Design"] = [
        f"Allocation: {allocation_names.get(allocation, allocation) if allocation else missing}"
    ]
    model = _text(design_info.get("interventionModel")).upper()
    model_description = _text(design_info.get("interventionModelDescription"))
    model_value = model_names.get(model, model) if model else ""
    if model_value and model_description:
        model_value = f"{model_value} ({model_description})"
    fields["Experimental Design"].append(
        f"Intervention Model: {model_value or missing}"
    )
    masking_info = design_info.get("maskingInfo") or {}
    masking = _text(masking_info.get("masking")).upper()
    masking_names = {
        "NONE": "None (Open Label)",
        "SINGLE": "Single",
        "DOUBLE": "Double",
        "TRIPLE": "Triple",
        "QUADRUPLE": "Quadruple",
    }
    masking_value = masking_names.get(masking, masking) if masking else ""
    if masking_value and masking_info.get("whoMasked"):
        masking_value += " (" + ", ".join(masking_info["whoMasked"]) + ")"
    fields["Experimental Design"].append(
        f"Masking: {masking_value or missing}"
    )
    purpose = _text(design_info.get("primaryPurpose")).upper()
    fields["Experimental Design"].append(
        f"Primary Purpose: {purpose_names.get(purpose, purpose) if purpose else missing}"
    )

    criteria = _text(eligibility.get("eligibilityCriteria"))
    inclusion_match = re.search(
        r"\bInclusion Criteria\s*:\s*(.*?)(?=\bExclusion Criteria\s*:|$)",
        criteria,
        flags=re.IGNORECASE | re.DOTALL,
    )
    exclusion_match = re.search(
        r"\bExclusion Criteria\s*:\s*(.*)$",
        criteria,
        flags=re.IGNORECASE | re.DOTALL,
    )

    def split_criteria(value: str) -> list[str]:
        values = []
        start = 0
        marker_pattern = re.compile(
            r"(?:^|[\n;])\s*(\d+)[.)]\s*",
        )
        markers = list(marker_pattern.finditer(value))
        if markers:
            prefix = value[:markers[0].start()].strip(" \t\r\n;")
            if prefix:
                values.append(prefix)
            for index, marker in enumerate(markers):
                end = markers[index + 1].start() if index + 1 < len(markers) else len(value)
                item = value[marker.end():end].strip(" \t\r\n;")
                if item:
                    values.append(item)
            return values
        for line in value.splitlines():
            item = re.sub(r"^\s*[-•]\s*", "", line).strip(" \t\r\n;")
            if item:
                values.append(item)
        return values

    fields["Inclusion Criteria"] = (
        split_criteria(inclusion_match.group(1))
        if inclusion_match
        else []
    )
    fields["Exclusion Criteria"] = (
        split_criteria(exclusion_match.group(1))
        if exclusion_match
        else []
    )
    minimum_age = _text(eligibility.get("minimumAge"))
    maximum_age = _text(eligibility.get("maximumAge"))
    age = " to ".join(value for value in (minimum_age, maximum_age) if value)
    fields["Other Inclusion Criteria"] = []
    if age:
        fields["Other Inclusion Criteria"].append(f"Ages Eligible for Study: {age}")
    sex = _text(eligibility.get("sex")).upper()
    sex_value = {"ALL": "All", "MALE": "Male", "FEMALE": "Female"}.get(sex, sex)
    if sex_value:
        fields["Other Inclusion Criteria"].append(f"Sexes Eligible for Study: {sex_value}")
    healthy_volunteers = eligibility.get("healthyVolunteers")
    if isinstance(healthy_volunteers, bool):
        healthy_value = "Yes" if healthy_volunteers else "No"
        fields["Other Inclusion Criteria"].append(
            f"Accepts Healthy Volunteers: {healthy_value}"
        )

    tables = []
    for field in _WHO_FIELD_ORDER:
        if field == "Further Comments":
            tables.append(
                _who_further_comments_table(
                    official_title,
                    _text(description.get("briefSummary")),
                )
            )
        else:
            tables.append(_who_bullet_table(field, fields[field]))

    return {
        "inputIdentifier": identifier,
        "nctId": nct_id,
        "title": brief_title or official_title or identifier,
        "source": "ClinicalTrials.gov API v2 (protocol; no results posted)",
        "sourceUrl": _record_url(study),
        "inputWasLinkedIdentifier": identifier.casefold() != nct_id.casefold(),
        "hasResults": False,
        "metadata": [],
        "presentation": "fields",
        "tables": tables,
        "notice": (
            "ClinicalTrials.gov has not posted results for this study. "
            "The fields below come from its protocol record and are not trial results."
        ),
    }


def extract_trial(identifier: str) -> dict[str, Any]:
    identifier = identifier.strip()
    if not identifier or len(identifier) > 128:
        raise RegistryError("Enter a trial identifier between 1 and 128 characters.", 400)
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", identifier):
        raise RegistryError(
            "The identifier contains unsupported characters. Enter the registry ID only.",
            400,
        )

    study = _find_ctg_match(identifier)
    if study and _ctg_has_posted_results(study):
        return _ctg_results_payload(study, identifier)
    if study:
        return _ctg_protocol_fields_payload(study, identifier)

    try:
        who_payload = _who_trial(identifier)
    except RegistryError as error:
        if error.status == 404:
            if study:
                raise RegistryError(
                    "ClinicalTrials.gov has not posted results for this study, "
                    "and no exact identifier match was found in WHO ICTRP.",
                    404,
                ) from error
            raise RegistryError(
                "No exact matching record was found in ClinicalTrials.gov or "
                "WHO ICTRP. No record was substituted.",
                404,
            ) from error
        raise

    primary_identifier = who_payload["primaryIdentifier"]
    primary_registry = who_payload["primaryRegistry"].casefold()
    if (
        primary_registry == "clinicaltrials.gov"
        and re.fullmatch(r"NCT\d{8}", primary_identifier, flags=re.IGNORECASE)
    ):
        linked_study = study
        if linked_study:
            linked_nct_id = _text(
                (
                    linked_study.get("protocolSection") or {}
                ).get("identificationModule", {}).get("nctId")
            )
            if linked_nct_id.casefold() != primary_identifier.casefold():
                linked_study = None
                who_payload["notice"] += (
                    " The identifier matched a WHO record whose ClinicalTrials.gov "
                    "primary ID differs from the earlier ClinicalTrials.gov match; "
                    "no cross-record substitution was made."
                )
        if linked_study is None and not (
            study and who_payload["primaryIdentifier"]
        ):
            try:
                linked_study, _ = _find_study(primary_identifier)
            except RegistryError as error:
                who_payload["notice"] += (
                    " The linked ClinicalTrials.gov record could not be verified "
                    f"through API v2: {error}"
                )
        if linked_study and _ctg_has_posted_results(linked_study):
            return _ctg_results_payload(linked_study, identifier)
        if linked_study:
            return _ctg_protocol_fields_payload(linked_study, identifier)
    return who_payload


class TrialTableHandler(BaseHTTPRequestHandler):
    server_version = "ClinicalTrialTableCurator/0.1"

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self._serve_file(ROOT / "static" / "index.html", "text/html; charset=utf-8")
            return
        static_files = {
            "/static/app.js": (Path("static") / "app.js", "text/javascript; charset=utf-8"),
            "/static/style.css": (Path("static") / "style.css", "text/css; charset=utf-8"),
        }
        if parsed.path in static_files:
            relative_path, content_type = static_files[parsed.path]
            self._serve_file(ROOT / relative_path, content_type)
            return
        if parsed.path == "/api/trial":
            identifier = urllib.parse.parse_qs(parsed.query).get("id", [""])[0]
            try:
                payload = extract_trial(identifier)
            except RegistryError as error:
                links = {
                    "clinicalTrialsGov": CTG_SEARCH
                    + "?"
                    + urllib.parse.urlencode({"term": identifier}),
                    "whoIctrp": WHO_SEARCH,
                }
                self._send_json(
                    error.status,
                    {"error": str(error), "registryLinks": links},
                )
                return
            self._send_json(200, payload)
            return
        self.send_error(404, "Not found")

    def _serve_file(self, path: Path, content_type: str) -> None:
        try:
            content = path.read_bytes()
        except OSError as error:
            self.send_error(500, f"Could not read application asset: {error}")
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, status: int, value: dict[str, Any]) -> None:
        content = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format_string: str, *args: Any) -> None:
        print(f"{self.address_string()} - {format_string % args}")


def main() -> None:
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), TrialTableHandler)
    print(f"Clinical trial table curator available at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping local server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
