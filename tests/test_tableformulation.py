import json
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch
from urllib.request import urlopen

import tableformulation


def fixture_study():
    return {
        "hasResults": True,
        "protocolSection": {
            "identificationModule": {
                "nctId": "NCT04092582",
                "briefTitle": "A study title",
                "secondaryIdInfos": [{"id": "2019-000795-41"}],
            }
        },
        "resultsSection": {
            "participantFlowModule": {
                "groups": [{"id": "FG0", "title": "Treatment", "description": "Reported arm text."}],
                "preAssignmentDetails": "Verbatim pre-assignment details.",
                "periods": [
                    {
                        "title": "Randomized period",
                        "milestones": [
                            {
                                "type": "STARTED",
                                "achievements": [{"groupId": "FG0", "numSubjects": "12"}],
                            }
                        ],
                        "dropWithdraws": [
                            {
                                "type": "Death",
                                "reasons": [{"groupId": "FG0", "numSubjects": "1"}],
                            }
                        ],
                    }
                ],
            },
            "baselineCharacteristicsModule": {
                "populationDescription": "Baseline population.",
                "groups": [{"id": "BG0", "title": "Treatment", "description": "Reported arm text."}],
                "measures": [
                    {
                        "title": "Age",
                        "timeFrame": "At baseline",
                        "classes": [
                            {
                                "categories": [
                                    {
                                        "title": "Mean",
                                        "measurements": [
                                            {"groupId": "BG0", "value": "51.2", "spread": "8.3"}
                                        ],
                                    }
                                ]
                            }
                        ],
                    }
                ],
            },
            "outcomeMeasuresModule": {
                "outcomeMeasures": [
                    {
                        "title": "Primary outcome",
                        "type": "PRIMARY",
                        "description": "Verbatim outcome description.",
                        "populationDescription": "Analysis population.",
                        "timeFrame": "Week 12",
                        "groups": [{"id": "OG0", "title": "Treatment", "description": "Reported arm text."}],
                        "denoms": [
                            {
                                "units": "Participants",
                                "counts": [{"groupId": "OG0", "value": "12"}],
                            }
                        ],
                        "classes": [
                            {
                                "categories": [
                                    {
                                        "title": "Mean change",
                                        "measurements": [
                                            {
                                                "groupId": "OG0",
                                                "value": "3.4",
                                                "comment": "Verbatim result note.",
                                            }
                                        ],
                                    }
                                ]
                            }
                        ],
                        "analyses": [
                            {
                                "groupIds": ["OG0"],
                                "nonInferiorityType": "SUPERIORITY",
                                "pValue": "0.01",
                                "statisticalMethod": "Regression",
                                "paramType": "Hazard Ratio (HR)",
                                "paramValue": "0.90",
                                "ciPctValue": "95",
                                "ciLowerLimit": "0.55",
                                "ciUpperLimit": "1.47",
                            }
                        ],
                    }
                ]
            },
            "adverseEventsModule": {
                "description": "Verbatim adverse-event explanation.",
                "timeFrame": "During treatment",
                "eventGroups": [
                    {
                        "id": "EG0",
                        "title": "Treatment",
                        "description": "Reported arm text.",
                        "deathsNumAffected": 1,
                        "deathsNumAtRisk": 12,
                        "seriousNumAffected": 1,
                        "seriousNumAtRisk": 12,
                        "otherNumAffected": 2,
                        "otherNumAtRisk": 12,
                    }
                ],
                "seriousEvents": [
                    {
                        "term": "Serious event",
                        "organSystem": "System",
                        "assessmentType": "SYSTEMATIC_ASSESSMENT",
                        "stats": [
                            {
                                "groupId": "EG0",
                                "numEvents": 1,
                                "numAffected": 1,
                                "numAtRisk": 12,
                            }
                        ],
                    }
                ],
                "otherEvents": [
                    {
                        "term": "Other event",
                        "stats": [
                            {
                                "groupId": "EG0",
                                "numEvents": 2,
                                "numAffected": 2,
                                "numAtRisk": 12,
                            }
                        ],
                    }
                ],
            },
        },
    }


def fixture_who_record(
    main_id="CTRI/2021/03/032079",
    secondary_id="NCT12345678",
    register="CTRI",
    results_available="Yes",
):
    results_url = "https://ctri.nic.in/Clinicaltrials/pmaindet2.php?trialid=32079"
    return f"""
    <html><head><title>ICTRP trial record</title></head><body>
      <table id="DataList3">
        <tr><td>Main</td></tr>
        <tr><td><table>
          <tr><td>Register:</td><td>{register}</td></tr>
          <tr><td>Last refreshed on:</td><td>9 November 2026</td></tr>
          <tr><td>Main ID:</td><td>{main_id}</td></tr>
          <tr><td>Public title:</td><td>Source-reported trial title</td></tr>
          <tr><td>Scientific Title:</td><td>Source-reported official title</td></tr>
          <tr><td>Brief Summary:</td><td>Source-reported summary sentence.</td></tr>
          <tr><td>Primary Sponsor:</td><td>Source sponsor</td></tr>
          <tr><td>Secondary Sponsor(s):</td><td>Source collaborator</td></tr>
          <tr><td>Phase:</td><td>2</td></tr>
          <tr><td>Recruitment Status:</td><td>Completed</td></tr>
          <tr><td>Target Sample Size:</td><td>160</td></tr>
          <tr><td>Date of First Enrollment:</td><td>31 Oct 2019</td></tr>
          <tr><td>Date of Study Completion:</td><td>19 May 2022</td></tr>
          <tr><td>Primary Completion Date:</td><td>19 May 2022</td></tr>
          <tr><td>Line of Therapy:</td><td>2nd Line or greater</td></tr>
          <tr><td>URL:</td><td><a href="{results_url}">{results_url}</a></td></tr>
        </table></td></tr>
      </table>
      <table id="DataList8">
        <tr><td>Health Condition(s) or Problem(s) studied</td></tr>
        <tr><td>Asthma</td></tr>
      </table>
      <table id="DataList10">
        <tr><td>Intervention(s)</td></tr>
        <tr><td>MTPS9579A</td></tr>
      </table>
      <table id="DataList12">
        <tr><td>Primary Outcome(s)</td></tr>
        <tr><td>Primary end point(s): Primary endpoint text <span id="DataList12_ctl01_Time_Frame2Label">[Time Frame: Week 12]</span></td></tr>
      </table>
      <table id="DataList15">
        <tr><td>Key Secondary Outcomes</td></tr>
        <tr><td>Secondary end point(s): Source-reported secondary outcome.</td></tr>
      </table>
      <table id="DataList13">
        <tr><td>Inclusion Criteria</td></tr>
        <tr><td>Source inclusion text.</td></tr>
      </table>
      <table id="DataList14">
        <tr><td>Exclusion Criteria</td></tr>
        <tr><td>Source exclusion text.</td></tr>
      </table>
      <table id="DataList17">
        <tr><td>Allocation</td></tr>
        <tr><td>Randomized</td></tr>
      </table>
      <table id="DataList18">
        <tr><td>Intervention Model</td></tr>
        <tr><td>Parallel Assignment</td></tr>
      </table>
      <table id="DataList19">
        <tr><td>Masking</td></tr>
        <tr><td>Quadruple (Participant, Care Provider, Investigator, Outcomes Assessor)</td></tr>
      </table>
      <table id="DataList20">
        <tr><td>Primary Purpose</td></tr>
        <tr><td>Treatment</td></tr>
      </table>
      <table id="DataList21">
        <tr><td>Ages Eligible for Study</td></tr>
        <tr><td>18 Years to 75 Years (Adult, Older Adult)</td></tr>
      </table>
      <table id="DataList22">
        <tr><td>Sexes Eligible for Study</td></tr>
        <tr><td>All</td></tr>
      </table>
      <table id="DataList23">
        <tr><td>Accepts Healthy Volunteers</td></tr>
        <tr><td>No</td></tr>
      </table>
      <table id="DataList16">
        <tr><td>Secondary ID(s)</td></tr>
        <tr><td>{secondary_id}</td></tr>
      </table>
      <table id="DataListResults">
        <tr><td>Results</td></tr>
        <tr><td><table>
          <tr><td>Results available:</td><td>{results_available}</td></tr>
          <tr><td>URL:</td><td><a href="{results_url}">{results_url}</a></td></tr>
          <tr><td>Date Posted:</td><td>14/08/2023</td></tr>
          <tr><td>Results summary:</td><td></td></tr>
          <tr><td>Baseline characteristics:</td><td></td></tr>
          <tr><td>Adverse events:</td><td></td></tr>
          <tr><td>Outcome measures:</td><td></td></tr>
        </table></td></tr>
      </table>
    </body></html>
    """


WHO_SEARCH_FORM = """
<html><form>
  <input type="hidden" name="__VIEWSTATE" value="view-state">
  <input type="hidden" name="__EVENTVALIDATION" value="event-validation">
  <input type="text" name="TextBox1">
</form></html>
"""


WHO_SEARCH_RESULTS = """
<html><a href="Trial2.aspx?TrialID=CTRI%2F2021%2F03%2F032079">record</a></html>
"""


class ClinicalTrialTableTests(unittest.TestCase):
    def test_patient_demographics_contains_baseline_characteristics_only(self):
        table = tableformulation._demographics_table(fixture_study()["resultsSection"])
        self.assertEqual(table["title"], "Patient demographics")
        labels = [row["cells"][0] for row in table["rows"]]
        self.assertIn("Arm/Group Title", labels)
        self.assertIn("Arm/Group Description", labels)
        self.assertIn("Baseline Characteristics", labels)
        self.assertNotIn("Period Title: Randomized period", labels)
        self.assertNotIn("Started", labels)
        self.assertNotIn("Reason Not Completed", labels)
        self.assertNotIn("Verbatim pre-assignment details.", [cell for row in table["rows"] for cell in row["cells"]])
        self.assertFalse(any("Time Frame" in cell for row in table["rows"] for cell in row["cells"]))
        title_row = next(row for row in table["rows"] if row["cells"][0] == "Arm/Group Title")
        self.assertEqual(title_row["cells"][1:], ["Treatment"])
        self.assertEqual(len(table["columns"]), 2)

    def test_participant_flow_is_in_further_comments_with_arm_metadata_once(self):
        table = tableformulation._participant_flow_table(fixture_study()["resultsSection"])
        self.assertEqual(table["title"], "Further Comments")
        labels = [row["cells"][0] for row in table["rows"]]
        self.assertEqual(labels[:2], ["Arm/Group Title", "Arm/Group Description"])
        self.assertIn("Pre-assignment details", labels)
        self.assertIn("Period Title: Randomized period", labels)
        self.assertIn("Started", labels)
        self.assertIn("Reason Not Completed", labels)
        self.assertEqual(labels.count("Arm/Group Title"), 1)
        self.assertEqual(labels.count("Arm/Group Description"), 1)

    def test_baseline_categories_are_rows_under_a_measure_heading(self):
        results = fixture_study()["resultsSection"]
        results["baselineCharacteristicsModule"]["measures"].append(
            {
                "title": "Sex: Female, Male",
                "paramType": "COUNT_OF_PARTICIPANTS",
                "unitOfMeasure": "Participants",
                "classes": [
                    {
                        "categories": [
                            {
                                "title": "Female",
                                "measurements": [
                                    {"groupId": "BG0", "value": "7"}
                                ],
                            }
                        ]
                    }
                ],
            }
        )
        table = tableformulation._demographics_table(results)
        labels = [row["cells"][0] for row in table["rows"]]
        self.assertIn(
            "Sex: Female, Male | COUNT_OF_PARTICIPANTS | Participants",
            labels,
        )
        self.assertIn("Female", labels)
        self.assertNotIn(
            "Sex: Female, Male | COUNT_OF_PARTICIPANTS | Participants | Female",
            labels,
        )

    def test_adverse_events_are_split_by_source_selection_tag(self):
        results = fixture_study()["resultsSection"]
        results["adverseEventsModule"]["eventGroups"].append(
            {
                "id": "EG1",
                "title": "Control",
                "description": "Control arm description.",
                "seriousNumAffected": 3,
                "seriousNumAtRisk": 4,
                "otherNumAffected": 4,
                "otherNumAtRisk": 7,
            }
        )
        tables = tableformulation._adverse_event_tables(results)
        selected, remaining = tables[1], tables[2]
        self.assertEqual(selected["rows"], [])
        self.assertIn("No events are explicitly marked", selected["emptyMessage"])
        self.assertEqual(remaining["columns"], ["", "Treatment", "Control"])
        self.assertEqual(
            [row["cells"][0] for row in remaining["rows"]],
            [
                "Arm/Group Title",
                "",
                "Serious Adverse Events",
                "Total",
                "Other Adverse Events",
                "Total",
            ],
        )
        self.assertEqual(
            [row["cells"] for row in remaining["rows"]],
            [
                ["Arm/Group Title", "Treatment", "Control"],
                ["", "Affected / at Risk (%)", "Affected / at Risk (%)"],
                ["Serious Adverse Events", "", ""],
                ["Total", "1/12 (8.33%)", "3/4 (75.00%)"],
                ["Other Adverse Events", "", ""],
                ["Total", "2/12 (16.67%)", "4/7 (57.14%)"],
            ],
        )
        self.assertNotIn(
            "Arm/Group Description",
            [row["cells"][0] for row in remaining["rows"]],
        )
        death_table_rows = tables[0]["rows"]
        death_rows = {row["cells"][0]: row["cells"][1] for row in death_table_rows}
        header_row = next(row for row in death_table_rows if row["cells"][0] == "")
        self.assertEqual(
            header_row["cells"],
            ["", "Affected / at Risk (%)", "Affected / at Risk (%)"],
        )
        self.assertEqual(death_rows["Deaths"], "1/12 (8.33%)")
        self.assertNotIn("Number at Risk", death_rows)
        self.assertEqual(death_rows["Explanation"], "Verbatim adverse-event explanation.")

    def test_adverse_event_sections_omit_unreported_categories_and_keep_zero_totals(self):
        results = fixture_study()["resultsSection"]
        event_group = results["adverseEventsModule"]["eventGroups"][0]
        event_group["seriousNumAffected"] = 0
        event_group["seriousNumAtRisk"] = 12
        event_group.pop("otherNumAffected")
        event_group.pop("otherNumAtRisk")

        remaining = tableformulation._adverse_event_tables(results)[2]
        self.assertEqual(
            [row["cells"][0] for row in remaining["rows"]],
            ["Arm/Group Title", "", "Serious Adverse Events", "Total"],
        )
        self.assertEqual(remaining["rows"][-1]["cells"], ["Total", "0/12 (0.00%)"])
        self.assertEqual(
            remaining["rows"][1]["cells"],
            ["", "Affected / at Risk (%)"],
        )

        event_group.pop("seriousNumAffected")
        event_group.pop("seriousNumAtRisk")
        remaining = tableformulation._adverse_event_tables(results)[2]
        self.assertEqual(remaining["rows"], [])
        self.assertIn("did not report", remaining["emptyMessage"])

    def test_explicitly_selected_event_is_excluded_from_combined_table(self):
        results = fixture_study()["resultsSection"]
        results["adverseEventsModule"]["otherEvents"][0]["selected"] = True
        selected, remaining = tableformulation._adverse_event_tables(results)[1:]
        self.assertIn("Other event", [row["cells"][0] for row in selected["rows"]])
        self.assertNotIn("Other event", [row["cells"][0] for row in remaining["rows"]])

    def test_outcomes_are_combined_and_timeframe_is_not_a_column(self):
        table = tableformulation._outcomes_table(fixture_study()["resultsSection"])
        self.assertEqual(table["title"], "Efficacy / General Explanation")
        result_row = next(row for row in table["rows"] if "Mean change" in row["cells"][0])
        self.assertEqual(result_row["cells"][1], "3.4\nVerbatim result note.")
        self.assertIn("1. Primary outcome\nType: Primary", [row["cells"][0] for row in table["rows"]])
        labels = [row["cells"][0] for row in table["rows"]]
        self.assertNotIn("Arm/Group Description", labels)
        self.assertNotIn("Description", labels)
        self.assertNotIn("Analysis Population Description", labels)
        self.assertFalse(any("Time Frame" in column for column in table["columns"]))
        self.assertEqual(result_row["kind"], "data")
        self.assertFalse(any("Statistical Analysis" in label for label in labels))
        p_value_row = next(row for row in table["rows"] if row["cells"][0] == "P-Value")
        self.assertEqual(p_value_row["cells"][1], "0.01")
        self.assertEqual(p_value_row["colspans"], [1, 1])
        self.assertNotIn(
            "Regression",
            "\n".join(cell for row in table["rows"] for cell in row["cells"]),
        )
        self.assertNotIn(
            "Hazard Ratio",
            "\n".join(cell for row in table["rows"] for cell in row["cells"]),
        )
        self.assertEqual(table["rows"][0]["cells"][0], "Arm/Group Title")

    def test_pharmacokinetic_and_dynamic_outcomes_remain_in_efficacy(self):
        results = fixture_study()["resultsSection"]
        outcomes = results["outcomeMeasuresModule"]["outcomeMeasures"]
        outcomes[0]["title"] = "General outcome"
        outcomes[0]["description"] = "General description."
        pharmacokinetic = {
            "title": "Pharmacokinetic parameter (Cmax)",
            "type": "PRIMARY",
            "description": "Peak plasma concentration.",
            "timeFrame": "Over 96 hours",
            "groups": [{"id": "PK0", "title": "Treatment", "description": "Arm text."}],
            "classes": [
                {
                    "categories": [
                        {
                            "title": "Mean",
                            "measurements": [
                                {"groupId": "PK0", "value": "12.4"}
                            ],
                        }
                    ]
                }
            ],
        }
        pharmacodynamic = {
            "title": "PD response",
            "type": "SECONDARY",
            "groups": [{"id": "PK0", "title": "Treatment", "description": "Arm text."}],
            "classes": [
                {
                    "measurements": [
                        {"groupId": "PK0", "value": "7"}
                    ]
                }
            ],
        }
        outcomes.extend([pharmacokinetic, pharmacodynamic])

        efficacy = tableformulation._outcomes_table(results)
        efficacy_labels = [row["cells"][0] for row in efficacy["rows"]]

        self.assertIn("1. General outcome\nType: Primary", efficacy_labels)
        self.assertIn(
            "2. Pharmacokinetic parameter (Cmax)\nType: Primary",
            efficacy_labels,
        )
        self.assertIn("3. PD response\nType: Secondary", efficacy_labels)
        self.assertIn("12.4", [row["cells"][1] for row in efficacy["rows"]])
        self.assertNotIn(
            "Over 96 hours",
            "\n".join(cell for row in efficacy["rows"] for cell in row["cells"]),
        )
        payload = fixture_study()
        payload["resultsSection"] = results
        tables = tableformulation._ctg_results_payload(payload, "NCT04092582")["tables"]
        titles = [table["title"] for table in tables]
        self.assertIn("Efficacy / General Explanation", titles)
        self.assertNotIn("Pharmacokinetics and Pharmacodynamics", titles)

    def test_row_spans_cover_the_full_table_width(self):
        tables = [
            tableformulation._demographics_table(fixture_study()["resultsSection"]),
            tableformulation._participant_flow_table(fixture_study()["resultsSection"]),
            *tableformulation._adverse_event_tables(fixture_study()["resultsSection"]),
            tableformulation._outcomes_table(fixture_study()["resultsSection"]),
        ]
        for table in tables:
            for row in table["rows"]:
                self.assertEqual(sum(row["colspans"]), len(table["columns"]))

    def test_metadata_deduplicates_shared_arm_and_population_values(self):
        metadata = tableformulation._metadata(fixture_study()["resultsSection"])
        labels = [item["label"] for item in metadata]
        values = [item["value"] for item in metadata]
        self.assertEqual(values.count("Reported arm text."), 1)
        self.assertEqual(values.count("Treatment"), 1)
        self.assertEqual(values.count("Analysis population."), 1)
        self.assertIn("Arm/Group Title", labels)
        self.assertEqual(
            values.count("Treatment: 12 Participants"),
            1,
        )
        self.assertEqual(labels.count("Overall Number of Participants Analyzed"), 1)

    def test_outcome_denominators_are_reported_once_in_metadata(self):
        results = fixture_study()["resultsSection"]
        second_outcome = dict(results["outcomeMeasuresModule"]["outcomeMeasures"][0])
        second_outcome["title"] = "Second outcome"
        results["outcomeMeasuresModule"]["outcomeMeasures"].append(second_outcome)
        metadata = tableformulation._metadata(results)
        denominator_fields = [
            item for item in metadata
            if item["label"] == "Overall Number of Participants Analyzed"
        ]
        self.assertEqual(len(denominator_fields), 1)
        self.assertEqual(denominator_fields[0]["value"], "Treatment: 12 Participants")

    def test_different_outcome_denominators_are_listed_once_with_outcome_names(self):
        results = fixture_study()["resultsSection"]
        second_outcome = dict(results["outcomeMeasuresModule"]["outcomeMeasures"][0])
        second_outcome["title"] = "Second outcome"
        second_outcome["denoms"] = [
            {
                "units": "Participants",
                "counts": [{"groupId": "OG0", "value": "10"}],
            }
        ]
        results["outcomeMeasuresModule"]["outcomeMeasures"].append(second_outcome)
        metadata = tableformulation._metadata(results)
        denominator_fields = [
            item for item in metadata
            if item["label"] == "Overall Number of Participants Analyzed"
        ]
        self.assertEqual(len(denominator_fields), 1)
        self.assertIn("Primary outcome", denominator_fields[0]["value"])
        self.assertIn("Second outcome", denominator_fields[0]["value"])

    def test_linked_identifier_is_resolved_only_by_exact_id(self):
        with patch.object(tableformulation, "_fetch_json", return_value={
            "studies": [fixture_study()]
        }) as fetch:
            study, matched = tableformulation._find_study("2019-000795-41")
        self.assertEqual(matched, "2019-000795-41")
        self.assertEqual(study["protocolSection"]["identificationModule"]["nctId"], "NCT04092582")
        self.assertIn("query.id=2019-000795-41", fetch.call_args.args[0])

    def test_who_record_maps_registration_fields_and_omits_timeframe(self):
        parser = tableformulation._ICTRPHTMLParser()
        parser.feed(fixture_who_record())
        payload = tableformulation._who_record_payload(
            "CTRI/2021/03/032079",
            parser,
        )
        self.assertIsNotNone(payload)
        self.assertEqual(payload["primaryRegistry"], "CTRI")
        self.assertEqual(payload["primaryIdentifier"], "CTRI/2021/03/032079")
        self.assertIn("9 November 2026", payload["source"])
        expected_fields = [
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
        ]
        self.assertEqual(
            [table["title"] for table in payload["tables"][:len(expected_fields)]],
            expected_fields,
        )
        field_tables = {table["title"]: table for table in payload["tables"]}
        self.assertEqual(field_tables["Trial Title"]["rows"][0]["cells"],
                         ["Source-reported trial title"])
        self.assertEqual(field_tables["Further Comments"]["format"], "nested-bullets")
        self.assertEqual(
            field_tables["Further Comments"]["rows"],
            [
                {"kind": "official-title", "cells": ["Official Title:", "Source-reported official title"]},
                {"kind": "brief-summary-heading", "cells": ["Brief Summary:"]},
                {"kind": "brief-summary", "cells": ["Source-reported summary sentence."]},
            ],
        )
        self.assertEqual(
            field_tables["Pivotal Trial"]["rows"][0]["cells"],
            ["Not reported by this registry; not inferred."],
        )
        self.assertEqual(field_tables["All Trial Identifiers"]["rows"][0]["cells"],
                         ["Primary (CTRI): CTRI/2021/03/032079"])
        self.assertEqual(field_tables["All Trial Identifiers"]["rows"][1]["cells"],
                         ["Secondary: NCT12345678"])
        self.assertEqual(field_tables["Current Phase"]["rows"][0]["cells"], ["2"])
        self.assertEqual(field_tables["Trial Status"]["rows"][0]["cells"], ["Completed"])
        self.assertEqual(field_tables["Estimated Enrolment"]["rows"][0]["cells"], ["160"])
        self.assertEqual(field_tables["Trial Start Date"]["rows"][0]["cells"], ["31 Oct 2019"])
        self.assertEqual(field_tables["Trial End Date"]["rows"][0]["cells"], ["19 May 2022"])
        self.assertEqual(field_tables["Primary End Date"]["rows"][0]["cells"], ["19 May 2022"])
        self.assertEqual(field_tables["Sponsors"]["rows"][0]["cells"], ["Source sponsor"])
        self.assertEqual(field_tables["Collaborators"]["rows"][0]["cells"], ["Source collaborator"])
        self.assertEqual(field_tables["Drug names"]["rows"][0]["cells"], ["MTPS9579A"])
        self.assertEqual(field_tables["Disease"]["rows"][0]["cells"], ["Asthma"])
        self.assertEqual(field_tables["Line of therapy"]["rows"][0]["cells"], ["2nd Line or greater"])
        self.assertEqual(field_tables["Primary Outcome Measures"]["rows"][0]["cells"],
                         ["Primary endpoint text"])
        self.assertEqual(field_tables["Secondary Outcome Measures"]["rows"][0]["cells"],
                         ["Source-reported secondary outcome."])
        self.assertEqual(field_tables["Inclusion Criteria"]["rows"][0]["cells"],
                         ["Source inclusion text."])
        self.assertEqual(field_tables["Exclusion Criteria"]["rows"][0]["cells"],
                         ["Source exclusion text."])
        self.assertEqual(
            [row["cells"][0] for row in field_tables["Experimental Design"]["rows"]],
            [
                "Allocation: Randomized",
                "Intervention Model: Parallel Assignment",
                "Masking: Quadruple (Participant, Care Provider, Investigator, Outcomes Assessor)",
                "Primary Purpose: Treatment",
            ],
        )
        self.assertEqual(
            [row["cells"][0] for row in field_tables["Other Inclusion Criteria"]["rows"]],
            [
                "Ages Eligible for Study: 18 Years to 75 Years (Adult, Older Adult)",
                "Sexes Eligible for Study: All",
                "Accepts Healthy Volunteers: No",
            ],
        )
        for table in field_tables.values():
            if table.get("format") == "bullets":
                self.assertEqual(table["columns"], ["Source-reported value"])
                self.assertTrue(all(len(row["cells"]) == 1 for row in table["rows"]))
        self.assertFalse(
            any(
                "time frame" in cell.casefold()
                for table in payload["tables"]
                for row in table["rows"]
                for cell in row["cells"]
            )
        )
        self.assertEqual(payload["presentation"], "fields")
        self.assertNotIn("Results", field_tables)
        self.assertNotIn("Other registry fields", field_tables)

    def test_who_live_style_fields_split_into_copyable_curation_values(self):
        registration_rows = [
            {"kind": "data", "cells": ["Intervention(s)", "Product Name: MTPS9579A Product Code: RO7198434 Pharmaceutical Form: Solution for injection/infusion"]},
            {"kind": "data", "cells": ["Health Condition(s) or Problem(s) studied", "Asthma MedDRA version: 20.0 Level: LLT"]},
            {"kind": "data", "cells": ["Phase", "Human pharmacology (Phase I): no Therapeutic exploratory (Phase II): yes Therapeutic confirmatory - (Phase III): no Therapeutic use (Phase IV): no"]},
            {"kind": "data", "cells": ["Primary Outcome(s)", "Primary end point(s): 1.Time to first event Main Objective: To evaluate efficacy Secondary Objective: To evaluate safety Timepoint(s) of evaluation: Week 50"]},
            {"kind": "data", "cells": ["Secondary Outcome(s)", "Timepoint(s) of evaluation: Week 50"]},
            {"kind": "data", "cells": ["Secondary Outcome(s)", "Secondary end point(s): 1.Rate of asthma exacerbations"]},
            {"kind": "data", "cells": ["Study design", "Controlled: yes Randomised: yes Open: no Single blind: no Double blind: yes Parallel group: no Cross over: no Other: no If controlled, specify comparator, Other Medicinial Product: no Placebo: yes Other: no Number of treatment arms in the trial: 2"]},
            {"kind": "data", "cells": ["Key inclusion & exclusion criteria", "Inclusion criteria: - Ability to comply - Age 18-75 years Exclusion criteria: - Recent history of smoking The above information is not intended to contain all considerations. Age minimum: Age maximum: Gender: Female: yes Male: yes"]},
        ]
        fields, _, _ = tableformulation._who_field_values(registration_rows)
        self.assertEqual(fields["Drug names"], ["MTPS9579A"])
        self.assertEqual(fields["Disease"], ["Asthma"])
        self.assertEqual(fields["Current Phase"], ["Therapeutic exploratory (Phase II): yes"])
        self.assertEqual(
            fields["Primary Outcome Measures"],
            ["Time to first event"],
        )
        self.assertEqual(
            fields["Secondary Outcome Measures"],
            ["Rate of asthma exacerbations"],
        )
        self.assertTrue(all("Timepoint" not in item for item in fields["Primary Outcome Measures"]))
        self.assertTrue(all("Timepoint" not in item for item in fields["Secondary Outcome Measures"]))
        self.assertIn("Allocation: Randomised: yes", fields["Experimental Design"])
        self.assertIn("Double blind: yes", fields["Experimental Design"][2])
        self.assertIn("Intervention Model: Parallel group: no", fields["Experimental Design"])
        self.assertEqual(
            fields["Inclusion Criteria"],
            ["Ability to comply", "Age 18-75 years"],
        )
        self.assertEqual(fields["Exclusion Criteria"], ["Recent history of smoking"])
        self.assertIn("Ages Eligible for Study: Not reported by this registry; not inferred.", fields["Other Inclusion Criteria"])
        self.assertIn("Sexes Eligible for Study: All", fields["Other Inclusion Criteria"])
        self.assertIn("Accepts Healthy Volunteers: Not reported by this registry; not inferred.", fields["Other Inclusion Criteria"])

    def test_who_outcomes_without_endpoint_prefix_are_extracted_as_bullets(self):
        registration_rows = [
            {
                "kind": "data",
                "cells": [
                    "Primary Outcome(s)",
                    "ACQ-5 score;FEV1/expected value;AQLQ-S score;times of unscheduled visits to hospital;",
                ],
            },
            {
                "kind": "data",
                "cells": [
                    "Secondary Outcome(s)",
                    "the number of Th1 cells in peripheral blood,;serum IL-2;serum IFN-?;Peripheral blood PBMC transcription factor T-bet;",
                ],
            },
        ]

        fields, _, _ = tableformulation._who_field_values(registration_rows)

        self.assertEqual(
            fields["Primary Outcome Measures"],
            [
                "ACQ-5 score",
                "FEV1/expected value",
                "AQLQ-S score",
                "times of unscheduled visits to hospital",
            ],
        )
        self.assertEqual(
            fields["Secondary Outcome Measures"],
            [
                "the number of Th1 cells in peripheral blood,",
                "serum IL-2",
                "serum IFN-?",
                "Peripheral blood PBMC transcription factor T-bet",
            ],
        )

    def test_who_explicit_design_criteria_and_pivotal_values_are_not_rewritten(self):
        registration_rows = [
            {
                "kind": "data",
                "cells": ["Pivotal Trial", "Yes"],
            },
            {
                "kind": "data",
                "cells": [
                    "Study Design",
                    "Allocation: Randomized; Intervention Model: Parallel Assignment",
                ],
            },
            {
                "kind": "data",
                "cells": [
                    "Key inclusion and exclusion criteria",
                    "Inclusion Criteria: Adults; Exclusion Criteria: Pregnancy",
                ],
            },
        ]
        fields, _, _ = tableformulation._who_field_values(registration_rows)
        self.assertEqual(fields["Pivotal Trial"], ["Yes"])
        self.assertEqual(
            fields["Experimental Design"],
            [
                "Allocation: Randomized",
                "Intervention Model: Parallel Assignment",
                "Masking: Not reported by this registry; not inferred.",
                "Primary Purpose: Not reported by this registry; not inferred.",
            ],
        )
        self.assertEqual(fields["Inclusion Criteria"], ["Adults"])
        self.assertEqual(fields["Exclusion Criteria"], ["Pregnancy"])

    def test_who_numbered_criteria_become_separate_bullets_with_nested_subcriteria(self):
        registration_rows = [
            {
                "kind": "data",
                "cells": [
                    "Key inclusion and exclusion criteria",
                    (
                        "Inclusion Criteria: 1) First inclusion criterion. "
                        "2) Second inclusion criterion. "
                        "Exclusion Criteria: 1) Organ function must meet criteria: "
                        "a. Liver function is within range. "
                        "b. Renal function is within range. "
                        "2) A separate exclusion criterion."
                    ),
                ],
            },
        ]

        fields, _, _ = tableformulation._who_field_values(registration_rows)

        self.assertEqual(
            fields["Inclusion Criteria"],
            ["First inclusion criterion.", "Second inclusion criterion."],
        )
        self.assertEqual(
            fields["Exclusion Criteria"],
            [
                {
                    "text": "Organ function must meet criteria:",
                    "children": [
                        "Liver function is within range.",
                        "Renal function is within range.",
                    ],
                },
                "A separate exclusion criterion.",
            ],
        )
        exclusion_table = tableformulation._who_bullet_table(
            "Exclusion Criteria",
            fields["Exclusion Criteria"],
        )
        self.assertEqual(
            exclusion_table["rows"][0],
            {
                "cells": ["Organ function must meet criteria:"],
                "children": [
                    "Liver function is within range.",
                    "Renal function is within range.",
                ],
                "colspans": [1],
                "kind": "nested-criterion",
            },
        )

    def test_who_parenthesized_capital_criteria_are_top_level_and_map_age_and_sex(self):
        registration_rows = [
            {
                "kind": "data",
                "cells": [
                    "Public title",
                    "An extension study for patients with eosinophilic asthma who completed a prior study",
                ],
            },
            {
                "kind": "data",
                "cells": [
                    "Intervention(s)",
                    "Patients will RECIEVE RESLIZUMAB BY IV INFUSION every 4 weeks.",
                ],
            },
            {
                "kind": "data",
                "cells": [
                    "Key inclusion & exclusion criteria",
                    (
                        "Inclusion criteria: (A) Adults aged 12 through 75 years "
                        "of age, male or female. (B) Signed informed consent. "
                        "Exclusion criteria: (A) Confounding conditions (e.g., COPD) "
                        "or other conditions (e.g., asthma). (B) Current smoker. "
                        "Age minimum: 12 Age maximum: 75 Gender: --"
                    ),
                ],
            },
        ]

        fields, _, _ = tableformulation._who_field_values(registration_rows)

        self.assertEqual(
            fields["Inclusion Criteria"],
            [
                "Adults aged 12 through 75 years of age, male or female.",
                "Signed informed consent.",
            ],
        )
        self.assertEqual(
            fields["Exclusion Criteria"],
            [
                "Confounding conditions (e.g., COPD) or other conditions (e.g., asthma).",
                "Current smoker.",
            ],
        )
        self.assertEqual(
            fields["Other Inclusion Criteria"],
            [
                "Ages Eligible for Study: 12 to 75",
                "Sexes Eligible for Study: All",
                "Accepts Healthy Volunteers: Not reported by this registry; not inferred.",
            ],
        )
        self.assertEqual(fields["Disease"], ["eosinophilic asthma"])
        self.assertEqual(fields["Drug names"], ["RESLIZUMAB"])

    def test_who_all_caps_criteria_are_sentence_cased_and_keep_acronyms(self):
        registration_rows = [
            {
                "kind": "data",
                "cells": [
                    "Key inclusion & exclusion criteria",
                    (
                        "Inclusion criteria: (A) THE PATIENT HAS COPD, GERD, "
                        "AND ASTHMA. (B) PATIENTS IN INDIA AND ARGENTINA ARE "
                        "ELIGIBLE WHILE PARTICIPATING. Exclusion criteria: "
                        "(A) USE AN IUD OR IV INFUSION FOR CHRONIC OBSTRUCTIVE "
                        "PULMONARY DISEASE."
                    ),
                ],
            },
        ]

        fields, _, _ = tableformulation._who_field_values(registration_rows)

        self.assertEqual(
            fields["Inclusion Criteria"],
            [
                "The patient has COPD, GERD, and asthma.",
                "Patients in India and Argentina are eligible while participating.",
            ],
        )
        self.assertEqual(
            fields["Exclusion Criteria"],
            ["Use an IUD or IV infusion for chronic obstructive pulmonary disease."],
        )

    def test_primary_end_date_is_not_filled_from_trial_end_date(self):
        record = fixture_who_record().replace(
            "<tr><td>Primary Completion Date:</td><td>19 May 2022</td></tr>",
            "",
        )
        parser = tableformulation._ICTRPHTMLParser()
        parser.feed(record)
        payload = tableformulation._who_record_payload(
            "CTRI/2021/03/032079",
            parser,
        )
        self.assertIsNotNone(payload)
        fields = {table["title"]: table for table in payload["tables"]}
        self.assertEqual(fields["Trial End Date"]["rows"][0]["cells"], ["19 May 2022"])
        self.assertEqual(
            fields["Primary End Date"]["rows"][0]["cells"],
            ["Not reported by this registry; not inferred."],
        )

    def test_who_search_posts_identifier_and_follows_exact_record(self):
        record = fixture_who_record()

        def fake_who_fetch(opener, url, *, data=None, referer=None):
            if url == tableformulation.WHO_SEARCH and data is None:
                return WHO_SEARCH_FORM
            if url == tableformulation.WHO_SEARCH:
                posted_fields = urllib.parse.parse_qs(data.decode("utf-8"))
                self.assertEqual(posted_fields["TextBox1"], ["CTRI/2021/03/032079"])
                self.assertEqual(posted_fields["Button1"], ["Search"])
                return WHO_SEARCH_RESULTS
            if "Trial2.aspx?TrialID=" in url:
                return record
            self.fail(f"Unexpected WHO request: {url}")

        with (
            patch.object(tableformulation, "_find_ctg_match", return_value=None),
            patch.object(tableformulation, "_who_fetch", side_effect=fake_who_fetch),
        ):
            payload = tableformulation.extract_trial("CTRI/2021/03/032079")
        self.assertEqual(payload["source"].split(" (")[0], "WHO ICTRP Search Portal")
        self.assertEqual(payload["primaryIdentifier"], "CTRI/2021/03/032079")
        self.assertEqual(payload["resultsAvailable"], "Yes")
        self.assertIn("Verify the linked primary-registry record", payload["notice"])
        self.assertEqual(payload["additionalLinks"][1]["label"], "Open linked results record")

    def test_who_external_links_reject_non_web_schemes(self):
        self.assertEqual(
            tableformulation._safe_external_url("javascript:alert(1)"),
            "",
        )
        self.assertEqual(
            tableformulation._safe_external_url("https://registry.example/trial"),
            "https://registry.example/trial",
        )

    def test_who_search_can_match_an_exact_secondary_identifier(self):
        record = fixture_who_record(secondary_id="NCT12345678")

        def fake_who_fetch(opener, url, *, data=None, referer=None):
            if url == tableformulation.WHO_SEARCH and data is None:
                return WHO_SEARCH_FORM
            if url == tableformulation.WHO_SEARCH:
                return WHO_SEARCH_RESULTS
            if "Trial2.aspx?TrialID=" in url:
                return record
            self.fail(f"Unexpected WHO request: {url}")

        with (
            patch.object(tableformulation, "_find_ctg_match", return_value=None),
            patch.object(tableformulation, "_who_fetch", side_effect=fake_who_fetch),
        ):
            payload = tableformulation.extract_trial("NCT12345678")
        self.assertEqual(payload["primaryIdentifier"], "CTRI/2021/03/032079")

    def test_who_linked_clinicaltrials_gov_results_take_priority(self):
        parser = tableformulation._ICTRPHTMLParser()
        parser.feed(
            fixture_who_record(
                main_id="NCT04092582",
                secondary_id="2019-000795-41",
                register="ClinicalTrials.gov",
            )
        )
        who_payload = tableformulation._who_record_payload(
            "2019-000795-41",
            parser,
        )
        with (
            patch.object(tableformulation, "_find_ctg_match", return_value=None),
            patch.object(tableformulation, "_who_trial", return_value=who_payload),
            patch.object(
                tableformulation,
                "_find_study",
                return_value=(fixture_study(), "NCT04092582"),
            ) as find_study,
        ):
            payload = tableformulation.extract_trial("2019-000795-41")
        self.assertEqual(payload["source"], "ClinicalTrials.gov API v2")
        self.assertTrue(payload["inputWasLinkedIdentifier"])
        find_study.assert_called_once_with("NCT04092582")

    def test_unmatched_identifier_does_not_use_a_partial_search_hit(self):
        with patch.object(tableformulation, "_fetch_json", return_value={
            "studies": [fixture_study()]
        }):
            with self.assertRaises(tableformulation.RegistryError) as error:
                tableformulation._find_study("2019-000795-99")
        self.assertEqual(error.exception.status, 404)

    def test_linked_registry_id_returns_only_clinicaltrials_gov_results(self):
        study = fixture_study()
        with patch.object(tableformulation, "_find_ctg_match", return_value=study):
            payload = tableformulation.extract_trial("2019-000795-41")
        self.assertEqual(payload["source"], "ClinicalTrials.gov API v2")
        self.assertEqual(payload["nctId"], "NCT04092582")
        self.assertTrue(payload["inputWasLinkedIdentifier"])

    def test_ctg_protocol_without_results_maps_curation_fields(self):
        study = {
            "hasResults": False,
            "protocolSection": {
                "identificationModule": {
                    "nctId": "NCT04739774",
                    "orgStudyIdInfo": {"id": "CLI-06001AA1-11"},
                    "secondaryIdInfos": [
                        {"id": "2020-003769-21", "type": "EUDRACT_NUMBER"}
                    ],
                    "briefTitle": "Study brief title",
                    "officialTitle": "Study official title",
                },
                "statusModule": {
                    "overallStatus": "COMPLETED",
                    "startDateStruct": {"date": "2021-02-22", "type": "ACTUAL"},
                    "primaryCompletionDateStruct": {
                        "date": "2021-04-20",
                        "type": "ACTUAL",
                    },
                    "completionDateStruct": {
                        "date": "2021-04-26",
                        "type": "ACTUAL",
                    },
                },
                "sponsorCollaboratorsModule": {
                    "leadSponsor": {"name": "Source sponsor"},
                    "collaborators": [{"name": "Source collaborator"}],
                },
                "designModule": {
                    "phases": ["PHASE1"],
                    "designInfo": {
                        "allocation": "NON_RANDOMIZED",
                        "interventionModel": "CROSSOVER",
                        "interventionModelDescription": "one sequence cross-over design",
                        "primaryPurpose": "OTHER",
                        "maskingInfo": {"masking": "NONE"},
                    },
                    "enrollmentInfo": {"count": 24, "type": "ACTUAL"},
                },
                "armsInterventionsModule": {
                    "interventions": [
                        {"type": "DRUG", "name": "CHF6001 DPI"},
                        {"type": "DRUG", "name": "Itraconazole"},
                    ]
                },
                "conditionsModule": {
                    "conditions": ["Chronic Obstructive Pulmonary Disease"]
                },
                "descriptionModule": {
                    "briefSummary": "Source brief summary.",
                },
                "outcomesModule": {
                    "primaryOutcomes": [
                        {
                            "measure": "Pharmacokinetic parameter (Cmax)",
                            "description": "Peak Plasma Concentration (Cmax) for CHF6001",
                            "timeFrame": "Over 96 hours",
                        }
                    ],
                    "secondaryOutcomes": [
                        {
                            "measure": "Pharmacokinetic parameter (AUC0-96)",
                            "description": "Area under plasma concentration from 0 to 96 hours",
                            "timeFrame": "Over 96 hours",
                        }
                    ],
                },
                "eligibilityModule": {
                    "eligibilityCriteria": (
                        "Inclusion Criteria:\n\n"
                        "1. Subject's written informed consent obtained;\n"
                        "2. Healthy male and female subjects aged 18-55 years inclusive\n\n"
                        "Exclusion Criteria:\n\n"
                        "1. Positive HIV1 or HIV2 serology"
                    ),
                    "healthyVolunteers": True,
                    "sex": "ALL",
                    "minimumAge": "18 Years",
                    "maximumAge": "55 Years",
                },
            },
        }

        with (
            patch.object(tableformulation, "_find_ctg_match", return_value=study),
            patch.object(tableformulation, "_who_trial") as who_trial,
        ):
            payload = tableformulation.extract_trial("NCT04739774")

        fields = {table["title"]: table for table in payload["tables"]}
        self.assertEqual(payload["presentation"], "fields")
        self.assertFalse(payload["hasResults"])
        self.assertIn("no results posted", payload["source"])
        self.assertEqual(fields["Trial Title"]["rows"][0]["cells"][0], "Study brief title")
        self.assertEqual(
            [row["cells"][0] for row in fields["All Trial Identifiers"]["rows"]],
            [
                "Primary (ClinicalTrials.gov): NCT04739774",
                "Secondary: CLI-06001AA1-11",
                "Secondary: 2020-003769-21",
            ],
        )
        self.assertEqual(
            fields["Disease"]["rows"][0]["cells"][0],
            "Chronic Obstructive Pulmonary Disease",
        )
        self.assertEqual(fields["Current Phase"]["rows"][0]["cells"][0], "Phase 1")
        self.assertEqual(fields["Estimated Enrolment"]["rows"][0]["cells"][0], "24")
        self.assertEqual(fields["Trial Start Date"]["rows"][0]["cells"][0], "2021-02-22")
        self.assertEqual(fields["Trial End Date"]["rows"][0]["cells"][0], "2021-04-26")
        self.assertEqual(fields["Primary End Date"]["rows"][0]["cells"][0], "2021-04-20")
        self.assertEqual(fields["Sponsors"]["rows"][0]["cells"][0], "Source sponsor")
        self.assertEqual(
            fields["Collaborators"]["rows"][0]["cells"][0],
            "Source collaborator",
        )
        self.assertEqual(
            fields["Further Comments"]["rows"][0]["cells"][1],
            "Study official title",
        )
        self.assertEqual(
            fields["Further Comments"]["rows"][2]["cells"][0],
            "Source brief summary.",
        )
        self.assertEqual(
            fields["Primary Outcome Measures"]["rows"][0]["cells"][0],
            "Pharmacokinetic parameter (Cmax)\nPeak Plasma Concentration (Cmax) for CHF6001",
        )
        self.assertEqual(
            fields["Secondary Outcome Measures"]["rows"][0]["cells"][0],
            "Pharmacokinetic parameter (AUC0-96)\nArea under plasma concentration from 0 to 96 hours",
        )
        self.assertEqual(
            [row["cells"][0] for row in fields["Experimental Design"]["rows"]],
            [
                "Allocation: Non-Randomized",
                "Intervention Model: Crossover Assignment (one sequence cross-over design)",
                "Masking: None (Open Label)",
                "Primary Purpose: Other",
            ],
        )
        self.assertEqual(
            [row["cells"][0] for row in fields["Inclusion Criteria"]["rows"]],
            [
                "Subject's written informed consent obtained",
                "Healthy male and female subjects aged 18-55 years inclusive",
            ],
        )
        self.assertEqual(
            [row["cells"][0] for row in fields["Exclusion Criteria"]["rows"]],
            ["Positive HIV1 or HIV2 serology"],
        )
        self.assertEqual(
            [row["cells"][0] for row in fields["Other Inclusion Criteria"]["rows"]],
            [
                "Ages Eligible for Study: 18 Years to 55 Years",
                "Sexes Eligible for Study: All",
                "Accepts Healthy Volunteers: Yes",
            ],
        )
        self.assertEqual(
            [row["cells"][0] for row in fields["Drug names"]["rows"]],
            ["CHF6001 DPI", "Itraconazole"],
        )
        self.assertEqual(fields["Trial Status"]["rows"][0]["cells"][0], "Completed")
        self.assertNotIn(
            "Over 96 hours",
            "\n".join(
                cell
                for table in payload["tables"]
                for row in table["rows"]
                for cell in row["cells"]
            ),
        )
        who_trial.assert_not_called()

    def test_linked_ctg_without_results_uses_verified_protocol_fields(self):
        study = fixture_study()
        study["hasResults"] = False
        study.pop("resultsSection")
        study["protocolSection"]["identificationModule"]["officialTitle"] = (
            "Linked protocol title"
        )
        with patch.object(tableformulation, "_find_ctg_match", return_value=study):
            payload = tableformulation.extract_trial("2019-000795-41")
        self.assertEqual(
            payload["source"],
            "ClinicalTrials.gov API v2 (protocol; no results posted)",
        )
        self.assertTrue(payload["inputWasLinkedIdentifier"])
        self.assertEqual(payload["presentation"], "fields")
        self.assertNotIn(
            "Patient demographics",
            [table["title"] for table in payload["tables"]],
        )

    def test_unlinked_registry_id_does_not_trigger_a_direct_registry_fallback(self):
        with (
            patch.object(tableformulation, "_find_ctg_match", return_value=None),
            patch.object(
                tableformulation,
                "_who_trial",
                side_effect=tableformulation.RegistryError("No exact WHO record.", 404),
            ),
        ):
            with self.assertRaises(tableformulation.RegistryError) as error:
                tableformulation.extract_trial("CTRI/2021/03/032079")
        self.assertEqual(error.exception.status, 404)
        self.assertIn("No record was substituted", str(error.exception))

    def test_http_server_serves_app_assets(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), tableformulation.TrialTableHandler)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}"
            with urlopen(base_url) as response:
                page = response.read().decode("utf-8")
                self.assertIn("Trial Table Curator", page)
                self.assertIn("© 2026 Pratiksha Balaji", page)
                self.assertIn("pratiksha.balaji@molecularconnections.com", page)
            with urlopen(f"{base_url}/static/app.js") as response:
                app_js = response.read().decode("utf-8")
                self.assertIn("Copy all as Markdown", app_js)
                self.assertIn("Copy formatted table", app_js)
                self.assertIn("formattedTableHtml", app_js)
                self.assertIn("WHO ICTRP search", app_js)
            with urlopen(f"{base_url}/static/style.css") as response:
                css = response.read().decode("utf-8")
                self.assertIn(".table-card", css)
                self.assertIn("border: 1px solid #aeb8c1", css)
            response_value = {
                "title": "A study title",
                "tables": [],
                "metadata": [],
            }
            with patch.object(
                tableformulation,
                "extract_trial",
                return_value=response_value,
            ):
                with urlopen(f"{base_url}/api/trial?id=NCT04092582") as response:
                    self.assertEqual(json.loads(response.read()), response_value)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
