import pytest

from app.contracts import DomainError


def test_case_lock_and_fixed_slots_survive_reopen(tmp_path):
    from scripts.verify_cloud_case import CaseLedger

    path = tmp_path / "case.json"
    with CaseLedger(path) as ledger:
        entry = ledger.slot("asr", 0, "a" * 64)
        entry["job_id"] = "saved-before-restart"
        ledger.save()
        with pytest.raises(DomainError):
            with CaseLedger(path):
                pass
        with pytest.raises(DomainError):
            ledger.slot("asr", 2, "b" * 64)
        with pytest.raises(DomainError):
            ledger.slot("text", 1, "b" * 64)
    with CaseLedger(path) as ledger:
        assert ledger.slot("asr", 0, "a" * 64)["job_id"] == "saved-before-restart"
        with pytest.raises(DomainError):
            ledger.slot("asr", 0, "c" * 64)
