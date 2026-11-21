import json

import pytest

from installer.jsonpatch import patch_member


@pytest.mark.parametrize("source", ["", "   ", "\n\n", "// only a comment\n", "/* block */"])
def test_blank_or_comment_only_files_start_a_fresh_object(source):
    patched = patch_member(source, ["mcpServers", "windows-mcp"], {"command": "x"})
    assert json.loads(patched[patched.index("{"):]) == {"mcpServers": {"windows-mcp": {"command": "x"}}}


def test_existing_members_and_comments_are_preserved():
    source = '{\n  // keep me\n  "a": 1\n}'
    patched = patch_member(source, ["b"], 2)
    assert "// keep me" in patched
    assert '"a": 1' in patched
    assert '"b": 2' in patched
