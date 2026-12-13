from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.application.access_control import AccessControlService
from app.application.acquisition_survey import SurveyUpdate, read_survey, save_survey, survey_summary
from tests.admin_setup import register_admin

ANSWERS = {"role": "accounting", "task": "import", "frequency": "weekly", "alternative": "manual", "source": "search"}


def test_answers_resume_across_conversions_and_retries_without_duplicate_people(tmp_path):
    service = AccessControlService(state_file=tmp_path / "state.json", token_secret="test")
    identity = service.resolve_identity(anonymous_fingerprint="browser", user_token=None)
    assert read_survey(service, identity=identity)["answers"] == {}
    save_survey(service, identity=identity, update=SurveyUpdate())
    save_survey(service, identity=identity, update=SurveyUpdate(answers={"role": "accounting"}))
    assert read_survey(service, identity=identity)["answers"] == {"role": "accounting"}
    for _ in range(2):
        result = save_survey(service, identity=identity, update=SurveyUpdate(answers=ANSWERS))
        assert result["complete"]
    assert save_survey(service, identity=identity, update=SurveyUpdate())["answers"] == ANSWERS
    summary = survey_summary(service)
    assert (summary["exposed"], summary["started"], summary["completed"]) == (1, 1, 1)
    assert summary["segments"][0] == {**ANSWERS, "count": 1}
    service.close()
    reopened = AccessControlService(state_file=tmp_path / "state.json", token_secret="test")
    assert read_survey(reopened, identity=identity)["complete"]
    reopened.close()


def test_cohort_period_identity_admin_exclusion_and_opt_out(tmp_path):
    clock = {"now": datetime(2026, 12, 13, 15, tzinfo=timezone.utc)}
    service = AccessControlService(state_file=tmp_path / "state.json", token_secret="test", now_provider=lambda: clock["now"])
    anonymous = service.resolve_identity(anonymous_fingerprint="old", user_token=None)
    save_survey(service, identity=anonymous, update=SurveyUpdate(answers=ANSWERS))
    clock["now"] += timedelta(days=10)
    # A repeat visit does not move the first-exposure cohort into a new period.
    save_survey(service, identity=anonymous, update=SurveyUpdate())
    assert survey_summary(service, days=7)["exposed"] == 0
    user = service.register_user(name="User", email="user@example.test", password="test-password")
    identity = service.resolve_identity(anonymous_fingerprint=None, user_token=user.token)
    save_survey(service, identity=identity, update=SurveyUpdate(answers={**ANSWERS, "source": "skip"}))
    admin = register_admin(service, name="Admin", email="admin@example.test", password="test-password")
    save_survey(service, identity=service.resolve_identity(anonymous_fingerprint=None, user_token=admin.token),
                update=SurveyUpdate(answers=ANSWERS))
    opted_out = service.resolve_identity(anonymous_fingerprint="declined", user_token=None)
    assert save_survey(service, identity=opted_out, update=SurveyUpdate(dismissed=True))["dismissed"]
    assert read_survey(service, identity=opted_out)["dismissed"]
    summary = survey_summary(service, days=7)
    assert (summary["exposed"], summary["started"], summary["completed"], summary["dismissed"]) == (2, 1, 1, 1)
    assert summary["questions"][-1]["answered"] == 0
    assert survey_summary(service, days=7, identity_type="registered")["exposed"] == 1
    assert survey_summary(service, days=7, identity_type="anonymous")["exposed"] == 1
    service.close()


@pytest.mark.parametrize("payload", [
    {"answers": {"email": "person@example.test"}}, {"answers": {"role": "invented"}},
    {"answers": {"role": 1}}, {"tracking": "unexpected"}, {"dismissed": "yes"},
])
def test_only_fixed_survey_codes_are_accepted(payload):
    with pytest.raises(ValidationError):
        SurveyUpdate(**payload)
