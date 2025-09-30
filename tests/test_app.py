import sys
import os
import json

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import format_event


def test_format_push_event():
    ev = {
        "type": "PushEvent",
        "repo": {"name": "octocat/Hello-World"},
        "created_at": "2020-01-01T00:00:00Z",
        "payload": {"commits": [{}, {}]}
    }
    out = format_event(ev)
    assert "PushEvent" in out
    assert "pushed 2 commit" in out
