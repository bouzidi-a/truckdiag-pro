from app.protocols.j1939.dm import Dtc, DmType
from app.services.fault_engine import FaultEngine
from app.services.knowledge_base import KnowledgeBase


def _dtc(spn=102, fmi=3, oc=2, cm=0):
    return Dtc(spn=spn, fmi=fmi, oc=oc, cm=cm, raw=b"\x00" * 4, source_address=0)


def test_known_fault_preserves_reported_facts_and_spec_guidance(db):
    knowledge = KnowledgeBase(db)
    knowledge.load_seed()
    fault = FaultEngine(knowledge).interpret(_dtc(), dm_type=DmType.DM1)
    assert fault.classifications == ("active", "ecu_reported")
    assert fault.reported.occurrence_count == 2
    assert fault.parameter_name == "Engine intake manifold pressure"
    assert "5 V reference" in fault.suggested_checks[1]
    assert "mechanical boost gauge" in fault.suggested_checks[3]
    assert "charge-air hoses" in fault.suggested_checks[4]
    assert fault.verification_warning == "requires OEM verification"


def test_previous_unknown_and_legacy_fault_is_honest(db):
    knowledge = KnowledgeBase(db)
    knowledge.load_seed()
    fault = FaultEngine(knowledge).interpret(_dtc(999999, 4, 127, 1), dm_type=DmType.DM2)
    assert fault.classifications == ("previously_active", "ecu_reported")
    assert fault.parameter_name == "Unknown SPN 999999"
    assert fault.reported.occurrence_count is None
    assert "Voltage below normal" in fault.failure_description
    assert fault.legacy_warning == "legacy format — requires verification"


def test_french_output_and_communication_observation(db):
    knowledge = KnowledgeBase(db)
    knowledge.load_seed()
    engine = FaultEngine(knowledge)
    fault = engine.interpret(_dtc(), dm_type=DmType.DM1, language="fr")
    assert fault.parameter_name == "Pression du collecteur d'admission moteur"
    communication = engine.communication_fault(3, "timeout", "fr")
    assert communication.classifications == ("communication", "app_suggestion")
    assert not communication.is_ecu_reported
    assert communication.is_app_suggestion
