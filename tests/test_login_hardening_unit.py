"""safe_next_url: the post-login destination is a same-origin path only."""
import pytest

from mesflow.web.app import safe_next_url

pytestmark = pytest.mark.unit


@pytest.mark.parametrize('value', [None, '', 'https://evil.example', '//evil.example', '///evil', 'javascript:alert(1)',
                                   'JAVASCRIPT:x', 'data:text/html,x', '/\\evil.example', '/ok\nx', '/ok\x00', ' /app',
                                   'app', '\\\\evil'])
def test_rejects_anything_but_a_same_origin_path(value):
    assert safe_next_url(value) == '/app'


@pytest.mark.parametrize('value', ['/app', '/kiosk-management', '/po?id=5&x=%2F%2Fy#ops', '/a/b/c'])
def test_keeps_same_origin_paths(value):
    assert safe_next_url(value) == value
