from sqlalchemy import select

from app.models import FmiDefinition, SpnDefinition
from app.services.knowledge_base import KnowledgeBase


def test_seed_is_complete_sourced_and_idempotent(db):
    knowledge = KnowledgeBase(db)
    first = knowledge.load_seed()
    second = knowledge.load_seed()
    assert first.written == 70  # 32 FMIs + 32 SPNs + six guidance rows
    assert first.conflicts == 0
    assert second.written == 0
    assert second.skipped == 70
    with db.session() as session:
        fmis = session.scalars(select(FmiDefinition)).all()
        spns = session.scalars(select(SpnDefinition)).all()
    assert {row.fmi for row in fmis} == set(range(32))
    assert 30 <= len(spns) <= 60
    assert all(row.source for row in fmis + spns)


def test_seed_preserves_verified_or_user_entered_rows(db):
    with db.session() as session:
        session.add(
            SpnDefinition(
                spn=102,
                name_en="Workshop verified name",
                name_fr="Nom vérifié par l'atelier",
                unit="kPa",
                system="engine",
                source="workshop licensed reference",
                source_reference="local licence",
                verification_status="verified",
                licence_note="local",
                user_entered=True,
                seed_version=None,
            )
        )
    result = KnowledgeBase(db).load_seed()
    assert result.conflicts == 1
    assert KnowledgeBase(db).spn(102).name_en == "Workshop verified name"


def test_specific_guidance_wins_over_generic(db):
    knowledge = KnowledgeBase(db)
    knowledge.load_seed()
    guidance = knowledge.guidance(102, 3)
    assert guidance is not None
    assert guidance.fmi == 3
    assert "mechanical boost gauge" in guidance.checks_en[3]
