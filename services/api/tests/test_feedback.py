import uuid
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from unbubble_api.routers.feedback import StoryFeedback, submit_story_feedback
from unbubble_core.config import Settings
from unbubble_core.enums import Language


def test_feedback_pins_version_without_changing_publication():
    db = Mock()
    db.scalar.return_value = SimpleNamespace(id=uuid.uuid4())
    result = submit_story_feedback(
        "test",
        StoryFeedback(language=Language.DE, version=2, note="Wrong tone"),
        db,
        Settings(release_policy="private_alpha"),
        "1",
    )
    assert result == {"status": "recorded"}
    review = db.add.call_args.args[0]
    assert review.reviewer == "alpha:feedback"
    assert '"version": 2' in review.notes
    db.commit.assert_called_once()


@pytest.mark.parametrize(
    ("policy", "header", "code"),
    [
        ("reviewed", "1", 404),
        ("private_alpha", None, 403),
        ("private_alpha", "bad", 403),
    ],
)
def test_feedback_disabled_or_cross_site(policy, header, code):
    db = Mock()
    with pytest.raises(HTTPException) as error:
        submit_story_feedback(
            "test",
            StoryFeedback(language=Language.DE, version=1, note="Issue"),
            db,
            Settings(release_policy=policy),
            header,
        )
    assert error.value.status_code == code
    db.commit.assert_not_called()
