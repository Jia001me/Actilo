from unittest.mock import patch

import pytest

from actilo import registry
from actilo.powershell.utils import ps_quote


EXECUTE_COMMAND_PATH = "actilo.powershell.PowerShellExecutor.execute_command"


class TestPsQuote:
    def test_simple_string(self):
        assert ps_quote("hello") == "'hello'"

    def test_single_quote_escaping(self):
        assert ps_quote("it's") == "'it''s'"

    def test_double_quotes_not_escaped(self):
        assert ps_quote('say "hi"') == """'say "hi"'"""

    def test_dollar_sign_not_expanded(self):
        assert ps_quote("$env:PATH") == "'$env:PATH'"

    def test_empty_string(self):
        assert ps_quote("") == "''"

    def test_registry_path(self):
        result = ps_quote("HKCU:\\Software\\Test")
        assert result == "'HKCU:\\Software\\Test'"


class TestRegistryGet:
    def test_success(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("42\n", 0)):
            result = registry.get_value(path="HKCU:\\Software\\Test", name="MyValue")
        assert 'MyValue' in result
        assert '42' in result
        assert 'Error' not in result

    def test_failure(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("Property not found", 1)):
            with pytest.raises(OSError, match="Error reading registry.*Property not found"):
                registry.get_value(path="HKCU:\\Software\\Test", name="Missing")

    def test_command_uses_ps_quote(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("val", 0)) as mock_exec:
            registry.get_value(path="HKCU:\\Software\\O'Reilly", name="key's")
        cmd = mock_exec.call_args[0][0]
        assert "HKCU:\\Software\\O''Reilly" in cmd
        assert "key''s" in cmd


class TestRegistrySet:
    def test_success(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("", 0)):
            result = registry.set_value(path="HKCU:\\Software\\Test", name="MyKey", value="hello")
        assert 'set to' in result
        assert '"hello"' in result

    def test_failure(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("Access denied", 1)):
            with pytest.raises(OSError, match="Error writing registry"):
                registry.set_value(path="HKLM:\\Software\\Test", name="Key", value="val")

    def test_invalid_type(self):
        with patch(EXECUTE_COMMAND_PATH) as mock_exec:
            with pytest.raises(ValueError, match="Error: invalid registry type.*Invalid"):
                registry.set_value(path="HKCU:\\Test", name="Key", value="val", reg_type="Invalid")
        mock_exec.assert_not_called()

    def test_all_valid_types(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("", 0)):
            for reg_type in ("String", "ExpandString", "Binary", "DWord", "MultiString", "QWord"):
                result = registry.set_value(path="HKCU:\\Test", name="K", value="V", reg_type=reg_type)
                assert 'Error' not in result

    def test_creates_key_if_missing(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("", 0)) as mock_exec:
            registry.set_value(path="HKCU:\\Software\\NewKey", name="Val", value="1")
        cmd = mock_exec.call_args[0][0]
        assert "New-Item" in cmd
        assert "Test-Path" in cmd


class TestRegistryDelete:
    def test_delete_value(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("", 0)) as mock_exec:
            result = registry.delete_entry(path="HKCU:\\Software\\Test", name="MyValue")
        assert 'deleted' in result
        assert '"MyValue"' in result
        cmd = mock_exec.call_args[0][0]
        assert "Remove-ItemProperty" in cmd

    def test_delete_key(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("", 0)) as mock_exec:
            result = registry.delete_entry(path="HKCU:\\Software\\Test", name=None)
        assert 'key' in result.lower()
        assert 'deleted' in result
        cmd = mock_exec.call_args[0][0]
        assert "Remove-Item" in cmd
        assert "-Recurse" in cmd

    def test_delete_value_failure(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("Not found", 1)):
            with pytest.raises(OSError, match="Error deleting registry value"):
                registry.delete_entry(path="HKCU:\\Software\\Test", name="Missing")

    def test_delete_key_failure(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("Access denied", 1)):
            with pytest.raises(OSError, match="Error deleting registry key"):
                registry.delete_entry(path="HKCU:\\Software\\Protected")


class TestRegistryWildcards:
    def test_commands_use_literal_path(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("", 0)) as mock_exec:
            registry.delete_entry(path="HKCU:\\Software\\*", name=None)
            registry.list_key(path="HKCU:\\Software\\*")
        for call in mock_exec.call_args_list:
            assert "-LiteralPath" in call[0][0]
            assert " -Path " not in call[0][0]

    def test_wildcard_value_names_are_rejected(self):
        with patch(EXECUTE_COMMAND_PATH) as mock_exec:
            with pytest.raises(ValueError, match="wildcard"):
                registry.delete_entry(path="HKCU:\\Software\\Test", name="*")
            with pytest.raises(ValueError, match="wildcard"):
                registry.get_value(path="HKCU:\\Software\\Test", name="a?")
            with pytest.raises(ValueError, match="wildcard"):
                registry.set_value(path="HKCU:\\Software\\T*", name="k", value="v")
        mock_exec.assert_not_called()


class TestRegistryList:
    def test_success(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("Values:\nMyKey : hello\n\nSub-Keys:\nChild1", 0)):
            result = registry.list_key(path="HKCU:\\Software\\Test")
        assert 'MyKey' in result
        assert 'hello' in result
        assert 'Child1' in result

    def test_failure(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("Path not found", 1)):
            with pytest.raises(OSError, match="Error listing registry"):
                registry.list_key(path="HKCU:\\Software\\Missing")

    def test_empty(self):
        with patch(EXECUTE_COMMAND_PATH, return_value=("No values or sub-keys found.", 0)):
            result = registry.list_key(path="HKCU:\\Software\\Empty")
        assert 'No values or sub-keys found' in result
