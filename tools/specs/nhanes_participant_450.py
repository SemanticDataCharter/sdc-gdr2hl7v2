"""The FAIR Data Demo's NHANES Participant 4.5.0 model as an HL7 v2.5.1 ORU^R01 message.

The 4.5.0 model revises 4.3.1 so that an Exceptional Value can stand in place of any value: every component the current
SDCStudio publisher writes differently is a revision with a new identifier. Labels, structure and concept links are
4.3.1's, so the rules are too; the mapping is its own, bound to the 4.5.0 model's schema.
"""
from nhanes_participant_431 import *  # noqa: F401,F403
from nhanes_participant_431 import RULES  # noqa: F401

TITLE = "NHANES Participant 4.5.0 (FAIR Data Demo) to HL7 v2.5.1 ORU^R01"
ID = "nhanes-participant-4.5.0-hl7v2-2.5.1"
DATE = "2026-12-24"
DESCRIPTION = ("The NHANES Participant 4.5.0 model's values in an HL7 v2.5.1 ORU^R01 message: the participant in PID, "
               "each section an OBR group, each value an OBX. A refused or unknown answer is an OBX with OBX-5 empty, "
               "OBX-11 X and an NTE naming the ISO 21090 code.")
