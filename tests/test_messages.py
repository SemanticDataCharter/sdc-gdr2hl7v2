"""The NHANES site profiles: every sample record a conformant HL7 v2.5.1 message; LOINC where the model binds it;
Exceptional Values in OBX-11 with an NTE, or lost where HL7 v2 has no place; refusals rather than guesses."""
from __future__ import annotations

import io
from pathlib import Path

import pytest
import yaml
from lxml import etree

from sdc_mapper import (DECLARED, DEGRADED, ERROR, LOOKUP, LOST, NOT_REPRESENTABLE, PRESERVED, VALID, Engine,
                        load_mapping)
from sdc_gdr2hl7v2 import HL7v2Mapper, mapping_path
from sdc_gdr2hl7v2.er7 import escape
from sdc_gdr2hl7v2.validate import errors

ROOT = Path(__file__).resolve().parents[1]
PARTICIPANT = ("nhanes-participant", "xy8upneajsb8vdcmnve01g6g")
PARTICIPANT_423 = ("nhanes-participant-4.2.3", "eehpfapwgvxtzdrofgstdcfs")   # E-2026-10-01 corrected
PARTICIPANT_424 = ("nhanes-participant-4.2.4", "tp5pg0u4dasqarie0b3ujn2u")   # E-2026-10-03 corrected value bindings
MEDICATION = ("nhanes-medication", "epbdfmvxc3gbh5f66hhb3o2m")
PARTICIPANT_430 = ("nhanes-participant-4.3.0", "drjvqb171q9pqwcdq6nxxrr4")   # FAIR 4.3.0: refused / don't know as EVs
MEDICATION_430 = ("nhanes-medication-4.3.0", "plc9gto1kzy244g1r2op257f")     # FAIR 4.3.0: EVs, NHANES prevention codes
PARTICIPANT_431 = ("nhanes-participant-4.3.1", "fafj69kdii37997sy7dpsz13")   # FAIR 4.3.1: NIH CDE answers without exact-match claims
PARTICIPANT_450 = ("nhanes-participant-4.5.0", "iaffblv1bi8vnevlw001yxln")   # FAIR 4.5.0: an Exceptional Value can stand for any value
MEDICATION_450 = ("nhanes-medication-4.5.0", "d2gn54secwgfuc02zjecjags")
SDC4 = "https://semanticdatacharter.com/ns/sdc4/"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    return Engine(schema_dir=tmp_path_factory.mktemp("schemas"))


def records(doc):
    return sorted((ROOT / "samples" / doc[0] / "records").glob("*.xml"))


def run(engine, doc, xml: bytes, mapping=None):
    return engine.map_record(xml, HL7v2Mapper(), mapping or load_mapping(mapping_path(doc[1])),
                             directory=str(ROOT / "samples" / doc[0]))


def segments(r):
    return [s.split("|") for s in r.files["message.hl7"].decode().split("\r") if s]


@pytest.mark.parametrize("doc", [PARTICIPANT, PARTICIPANT_423, PARTICIPANT_424, MEDICATION, PARTICIPANT_430, MEDICATION_430, PARTICIPANT_431,
                                 PARTICIPANT_450, MEDICATION_450],
                         ids=lambda d: d[0])
def test_every_record_is_a_conformant_message(engine, doc):
    for f in records(doc):
        r = run(engine, doc, f.read_bytes())
        assert r.outcome == VALID, (f.name, r.errors)
        assert not errors(r.files["message.hl7"].decode()), f.name
        allowed = {LOOKUP, DECLARED, NOT_REPRESENTABLE} | ({DEGRADED} if doc in (PARTICIPANT_430, MEDICATION_430, PARTICIPANT_431, PARTICIPANT_450, MEDICATION_450) else set())
        assert {v["class"] for v in r.report.values} <= allowed


def test_the_same_record_gives_the_same_bytes(engine):
    xml = records(PARTICIPANT)[0].read_bytes()
    assert run(engine, PARTICIPANT, xml).files == run(engine, PARTICIPANT, xml).files


def test_header_and_patient_come_from_the_record_and_the_site_profile(engine):
    f = records(PARTICIPANT)[0]
    r = run(engine, PARTICIPANT, f.read_bytes())
    msh, pid = segments(r)[:2]
    assert msh[8] == "ORU^R01^ORU_R01" and msh[11] == "2.5.1" and msh[10] == "T"
    assert msh[9] == r.report.record["instance_id"], "the control id is the record's identifier"
    assert pid[3].endswith("^^^NHANES^PI") and pid[5] == '""'
    seqn = next(v for v in r.report.values if v["label"] == "Respondent Sequence Number (SEQN)")
    assert seqn["class"] == DECLARED and seqn["location"] == "PID-3"


def test_loinc_bound_observations_are_lookups(engine):
    r = run(engine, PARTICIPANT, records(PARTICIPANT)[0].read_bytes())
    obx = {s[3].split("^")[0]: s for s in segments(r) if s[0] == "OBX"}
    assert obx["718-7"][3].endswith("^LN") and obx["718-7"][6].endswith("^UCUM"), "hemoglobin, LOINC, UCUM"
    hgb = next(v for v in r.report.values if v["label"] == "Hemoglobin")
    assert hgb["class"] == LOOKUP
    local = next(v for v in r.report.values if v["label"] == "Annual Household Income (INDHHIN2)")
    assert local["class"] == DECLARED, "no LOINC binding: the component's identifier is the local code"
    assert any(s[3].endswith("^99SDC") for s in obx.values())


def test_a_coded_cluster_is_one_cwe(engine):
    r = run(engine, MEDICATION, records(MEDICATION)[0].read_bytes())
    dx = [s for s in segments(r) if s[0] == "OBX" and s[3].split("^")[1] == "Diagnosis (ICD-10-CM)"]
    assert dx and all(s[2] == "CWE" and s[5].endswith("^I10C") for s in dx)


def test_mmhg_is_written_as_ucum_writes_it(engine):
    r = run(engine, PARTICIPANT, records(PARTICIPANT)[0].read_bytes())
    assert any(s[0] == "OBX" and s[6] == "mm[Hg]^mmHg^UCUM" for s in segments(r))


def test_escape():
    assert escape("a|b^c&d~e\\f") == "a\\F\\b\\S\\c\\T\\d\\R\\e\\E\\f"


# ---------------------------------------------------------------- Exceptional Values
def with_ev(doc, xml: bytes, label: str, code: str, name: str) -> bytes:
    from sdcreader import load_package, read_model
    model = read_model(load_package(ROOT / "samples" / doc[0], doc[1]))
    ids = {c.ct_id for c in model.components.values() if c.label == label}
    tree = etree.parse(io.BytesIO(xml))
    el = next(e for e in tree.getroot().iter() if isinstance(e.tag, str) and e.tag.startswith(f"{{{SDC4}}}ms-")
              and e.tag.split("ms-", 1)[1] in ids)
    after = el.find("sdc4:act", {"sdc4": SDC4})
    after = after if after is not None else el.find("label")
    ev = etree.Element(f"{{{SDC4}}}{code}")
    etree.SubElement(ev, "ev-name").text = name
    after.addnext(ev)
    return etree.tostring(tree)


def test_an_exceptional_observation_is_sent_with_its_status_and_an_nte(engine):
    xml = with_ev(PARTICIPANT, records(PARTICIPANT)[0].read_bytes(), "Hemoglobin", "ASKR", "Asked and Refused")
    r = run(engine, PARTICIPANT, xml)
    assert r.outcome == VALID, r.errors
    segs = segments(r)
    i = next(i for i, s in enumerate(segs) if s[0] == "OBX" and s[3].startswith("718-7^"))
    assert segs[i][5] == "" and segs[i][11] == "X"
    assert segs[i + 1][0] == "NTE" and "ASKR" in segs[i + 1][3]
    ev = r.report.exceptional[0]
    assert (ev["class"], ev["target_code"]) == (DEGRADED, "X") and "NASK" not in ev["merged_with"]
    assert not errors(r.files["message.hl7"].decode())


def test_not_asked_is_preserved(engine):
    xml = with_ev(PARTICIPANT, records(PARTICIPANT)[0].read_bytes(), "Hemoglobin", "NASK", "Not Asked")
    r = run(engine, PARTICIPANT, xml)
    assert [(e["class"], e["target_code"]) for e in r.report.exceptional] == [(PRESERVED, "N")]


def test_an_exceptional_value_in_a_field_is_lost(engine):
    xml = with_ev(PARTICIPANT, records(PARTICIPANT)[0].read_bytes(), "Administrative Gender", "UNK", "Unknown")
    r = run(engine, PARTICIPANT, xml)
    assert r.outcome == VALID, r.errors
    assert [e["class"] for e in r.report.exceptional] == [LOST]
    assert len(segments(r)[1]) < 9 or segments(r)[1][8] == ""


def test_an_exceptional_patient_identifier_refuses_the_message(engine):
    xml = with_ev(PARTICIPANT, records(PARTICIPANT)[0].read_bytes(), "Respondent Sequence Number (SEQN)", "MSK",
                  "Masked")
    r = run(engine, PARTICIPANT, xml)
    assert r.outcome == ERROR and "PID" in r.errors[0]["reason"]


# ---------------------------------------------------------------- the mapping decides
def test_no_mapping_no_message(engine):
    r = engine.map_record(records(PARTICIPANT)[0].read_bytes(), HL7v2Mapper(), None,
                          directory=str(ROOT / "samples" / PARTICIPANT[0]))
    assert r.outcome == ERROR and "site profile" in r.errors[0]["reason"]


def test_a_value_no_rule_reaches_is_an_incomplete_mapping(engine, tmp_path):
    doc = yaml.safe_load(mapping_path(MEDICATION[1]).read_text())
    doc["rules"] = [r for r in doc["rules"] if r.get("to") != "PID-3"]
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(doc, sort_keys=False))
    r = run(engine, MEDICATION, records(MEDICATION)[0].read_bytes(), load_mapping(p))
    assert r.outcome == ERROR and "Respondent Sequence Number" in r.errors[0]["reason"]


def test_a_units_symbol_outside_the_table_is_an_error(engine, tmp_path):
    doc = yaml.safe_load(mapping_path(MEDICATION[1]).read_text())
    for rule in doc["rules"]:
        if "units" in rule:
            rule["units"]["table"] = {"nothing": "x"}
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(doc, sort_keys=False))
    r = run(engine, MEDICATION, records(MEDICATION)[0].read_bytes(), load_mapping(p))
    assert r.outcome == ERROR and "units table" in r.errors[0]["reason"]


def pregnancy_answers(engine, doc):
    """Every "Are you pregnant now?" OBX-5 in the sample, as (code, text)."""
    out = set()
    for f in records(doc):
        for seg in segments(run(engine, doc, f.read_bytes())):
            if seg[0] == "OBX" and "Are you pregnant now?" in seg[3]:
                code, text, system = seg[5].split("^")[:3]
                assert system == "LN"
                out.add((code, text))
    return out


def test_the_corrected_model_sends_the_right_loinc_answer_codes(engine):
    """E-2026-10-01: the NIH CDE record bound each answer to the next one's LOINC code. NHANES Participant 4.2.3
    composes the NIH CDE library's correction; the 4.2.0 model, kept for its published records, still carries the
    source's codes."""
    right = {("LA15173-0", "Yes"), ("LA26683-5", "No"), ("LA4489-6", "Unknown")}
    assert pregnancy_answers(engine, PARTICIPANT_423) == right
    assert pregnancy_answers(engine, PARTICIPANT_424) == right
    assert pregnancy_answers(engine, PARTICIPANT).isdisjoint(right)


def coded_values(engine, doc) -> dict[tuple[str, str], str]:
    """(SEQN, observation label) -> OBX-5, for every coded observation of the sample."""
    import re
    out = {}
    for f in records(doc):
        xml = f.read_bytes()
        seqn = re.search(rb"SEQN=(\d+)", xml).group(1).decode()
        for seg in segments(run(engine, doc, xml)):
            if seg[0] == "OBX" and seg[2] == "CWE" and "^" in seg[3]:
                out[(seqn, seg[3].split("^")[1])] = seg[5]
    return out


def test_the_4_2_4_model_sends_the_codes_its_terminologies_confirm(engine):
    """E-2026-10-03 (the FAIR Data Demo's SOURCE-ERRATA.md): 4.2.3 bound every level of the difficulty scale to NCIt
    C17998 Unknown, both pregnancy-at-exam answers to C25191, citizenship to C41130 and Mexican American to C67175. The
    two samples hold the same participants."""
    old, new = coded_values(engine, PARTICIPANT_423), coded_values(engine, PARTICIPANT_424)
    assert old.keys() == new.keys()
    assert new[("100913", "Difficulty Lifting or Carrying (PFQ061E)")] == "C121736^No difficulty^NCIT"
    assert old[("100913", "Difficulty Lifting or Carrying (PFQ061E)")] == "C17998^No difficulty^NCIT"
    assert new[("100913", "Pregnancy Status at Exam (RIDEXPRG)")] == "C82475^Not pregnant at exam^NCIT"
    assert new[("100913", "Citizenship Status (DMDCITZN)")] == "C90516^Citizen by birth or naturalization^NCIT"
    assert new[("93946", "Race/Hispanic Origin with NH Asian (RIDRETH3)")] == "C67114^Mexican American^NCIT"
    assert not {v.split("^")[0] for v in new.values()} & {"C25191", "C41130", "C67175", "C39303"}
    assert {v for v in new.values() if v.startswith("C17998^")} <= {"C17998^Cannot ascertain if pregnant at exam^NCIT"}


@pytest.mark.parametrize("doc", [PARTICIPANT, PARTICIPANT_423, PARTICIPANT_424, PARTICIPANT_430, PARTICIPANT_431, PARTICIPANT_450], ids=lambda d: d[0])
def test_a_value_defined_by_a_codebook_is_sent_as_text_never_as_a_code(engine, doc):
    """A value the model defines by an agency codebook page (DEMO_J.htm#DMDCITZN) carries no code: OBX-5 is its text,
    with no identifier and no coding system. A coded OBX-5 is a LOINC, SNOMED CT or NCIt code under its own system."""
    import re
    systems = {"LN": re.compile(r"^(LA)?[0-9]+-[0-9]$"), "SCT": re.compile(r"^[0-9]+$"), "NCIT": re.compile(r"^C[0-9]+$")}
    for value in coded_values(engine, doc).values():
        if not value:
            continue   # an Exceptional Value: OBX-5 empty, OBX-11 X (test_a_refused_or_unknown_answer_is_never_sent_as_a_value)
        ident, text, system = (value.split("^") + ["", "", ""])[:3]
        assert text and "://" not in value, value
        if ident or system:
            assert system in systems and systems[system].match(ident), value
    texts = [v for v in coded_values(engine, doc).values() if v.startswith("^")]
    if doc is PARTICIPANT_424:
        assert "^Not a citizen of the US" in texts and "^Do not do this activity" in texts



@pytest.mark.parametrize("doc", [PARTICIPANT_430, MEDICATION_430, PARTICIPANT_431, PARTICIPANT_450, MEDICATION_450], ids=lambda d: d[0])
def test_a_refused_or_unknown_answer_is_never_sent_as_a_value(engine, doc):
    """FAIR 4.3.0: every observation whose answer is an Exceptional Value has OBX-5 empty, OBX-11 X and an NTE naming
    the ISO 21090 code; the samples carry some."""
    seen = 0
    for f in records(doc):
        segs = segments(run(engine, doc, f.read_bytes()))
        for i, s in enumerate(segs):
            if s[0] == "OBX" and len(s) > 11 and s[11] == "X":
                seen += 1
                assert s[5] == "", (f.name, "|".join(s))
                assert segs[i + 1][0] == "NTE" and "ISO 21090 null flavor" in segs[i + 1][3], f.name
    assert seen, "the sample carries Exceptional Values"


def test_an_exceptional_code_in_a_coded_cluster_sends_no_partial_answer(engine):
    """4.0.5: a medication reason NHANES records as unknown, refused or don't know (55555, 77777, 99999) was sent as
    `^^I10C` with status F, an empty ICD-10-CM answer; it is OBX-5 empty, OBX-11 X, as any exceptional answer."""
    seen = 0
    for f in records(MEDICATION_430):
        for s in segments(run(engine, MEDICATION_430, f.read_bytes())):
            if s[0] == "OBX" and s[2] == "CWE":
                assert not (s[5].startswith("^") and s[5].endswith("I10C")), (f.name, "|".join(s))
                seen += s[3].split("^")[1:2] == ["Diagnosis (ICD-10-CM)"] and s[11] == "X"
    assert seen


def test_an_nhanes_prevention_code_goes_out_in_a_local_system_never_icd_10_cm(engine):
    """NHANES's prevention reason codes (I21.P, prevent heart attack) are not ICD-10-CM: 99NHANES, never I10C."""
    import re
    seen = 0
    for f in records(MEDICATION_430):
        for s in segments(run(engine, MEDICATION_430, f.read_bytes())):
            if s[0] != "OBX" or s[2] != "CWE":
                continue
            code, _, system = (s[5].split("^") + ["", "", ""])[:3]
            if re.fullmatch(r"[A-TV-Z][0-9][0-9AB]\.[0-9A-TV-Z]{0,3}P", code):
                assert system == "99NHANES", (f.name, "|".join(s))
                seen += 1
    assert seen



def test_431_messages_match_430_apart_from_identifiers(engine):
    """FAIR 4.3.1 changes only the NIH CDE answers' concept links, which no OBX reads: for the same participants, every
    4.3.1 message is the 4.3.0 one with the model's identifiers in place of the old ones."""
    import re
    def ids(ct):
        return re.findall(r"\b[a-z0-9]{24}\b", mapping_path(ct).read_text())
    alias = dict(zip(ids(PARTICIPANT_431[1]), ids(PARTICIPANT_430[1])))
    seqn = re.compile(rb"<label>Respondent Sequence Number \(SEQN\)</label>\s*<xdstring-value>([^<]+)</xdstring-value>")
    def msgs(doc):
        out = {}
        for f in records(doc):
            x = f.read_bytes()
            m = run(engine, doc, x).files["message.hl7"].decode()
            m = re.sub(r"\b[a-z0-9]{24}\b", lambda k: alias.get(k.group(0), k.group(0)), m)
            m = re.sub(r"(MSH(?:\|[^|\r]*){9})", "MSH", m)                    # control id and timestamp
            out[seqn.search(x).group(1)] = [s for s in m.split("\r") if s and not s.startswith("MSH")]
        return out
    old, new = msgs(PARTICIPANT_430), msgs(PARTICIPANT_431)
    assert set(old) == set(new)
    differing = {k for k in old if [re.sub(r"\b[a-z0-9]{24}\b", "ID", s) for s in old[k]] != [re.sub(r"\b[a-z0-9]{24}\b", "ID", s) for s in new[k]]}
    assert not differing, sorted(differing)[:3]


PAIRS_450 = [(PARTICIPANT_431, PARTICIPANT_450), (MEDICATION_430, MEDICATION_450)]


@pytest.mark.parametrize("pair", PAIRS_450, ids=["participant", "medication"])
def test_450_output_matches_the_model_it_revises(engine, pair):
    """FAIR 4.5.0 gives revised components new identifiers and changes no label, structure or concept link. For the
    same source rows, the output holds what the earlier model's does, apart from identifiers, creation times and the
    order the model lists its values in, and both reports give every value the same class."""
    import re
    row = re.compile(rb"urn:fair-data-demo:activity:[^<]+")
    stamp = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[^\s\",|]*|\b20\d{12}\b")

    def clean(text):
        text = stamp.sub("TIME", re.sub(r"[a-z0-9]{24}", "ID", text))
        return re.sub(r"4\.(3\.0|3\.1|5\.0)", "V", text)

    def lines(files):
        """The message's segments without their set numbers, each OBX with its own OBR, in no order."""
        out, group, last = [], "", ""
        for s in clean(files["message.hl7"].decode()).split("\r"):
            f = s.split("|")
            if f[0] in ("OBR", "OBX", "NTE") and len(f) > 1:
                f[1] = "#"
            s = "|".join(f)
            if f[0] == "OBR":
                group = s
            if f[0] == "NTE":                 # a note belongs to the segment before it
                s = f"{last} {s}"
            else:
                last = s
            out.append((group, s))
        return sorted(out)

    def outputs(doc):
        out = {}
        for f in records(doc):
            x = f.read_bytes()
            r = run(engine, doc, x)
            assert r.outcome == VALID, (f.name, r.errors)
            out[row.search(x).group(0)] = (lines(r.files), sorted((v["label"], v["class"]) for v in r.report.values))
        return out
    old, new = pair
    a, b = outputs(old), outputs(new)
    assert len(a) == 200 and set(a) == set(b)
    differing = [k for k in a if a[k] != b[k]]
    assert not differing, (new, differing[:3])
