"""The FAIR Data Demo's NHANES Medication 4.5.0 model as an HL7 v2.5.1 ORU^R01 message.

The 4.5.0 model revises 4.3.0 so that an Exceptional Value can stand in place of any value: every component the current
SDCStudio publisher writes differently is a revision with a new identifier. Labels, structure and concept links are
4.3.0's, so the rules are too; the mapping is its own, bound to the 4.5.0 model's schema.
"""
from nhanes_medication_430 import *  # noqa: F401,F403
from nhanes_medication_430 import RULES  # noqa: F401

TITLE = "NHANES Medication 4.5.0 (FAIR Data Demo) to HL7 v2.5.1 ORU^R01"
ID = "nhanes-medication-4.5.0-hl7v2-2.5.1"
DATE = "2026-12-24"
DESCRIPTION = ("The NHANES Medication 4.5.0 model's values in an HL7 v2.5.1 ORU^R01 message: the reported medicine as an "
               "OBR group of observations; each reason an ICD-10-CM CWE (I10C) or an NHANES prevention reason CWE "
               "(99NHANES, not ICD-10-CM); an unknown, refused or don't-know value as OBX-5 empty with OBX-11 X.")
