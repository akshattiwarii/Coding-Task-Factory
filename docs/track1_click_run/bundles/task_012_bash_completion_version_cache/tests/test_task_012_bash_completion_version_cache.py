import pytest
import subprocess
from unittest import mock
import click
from click.shell_completion import BashComplete
from click.testing import CliRunner

@pytest.mark.req("R1", "R2")
def test_bash_complete_version_caching():
    """
    Verify that BashComplete._version_checked is used to cache the version check
    and that subprocess.run is called exactly once per process lifetime.
    """
    # Reset the class-level state for the test
    BashComplete._version_checked = False

    @click.command()
    def cli():
        pass

    # We need to mock subprocess.run to track calls
    with mock.patch("subprocess.run") as mock_run:
        # Mock the return value to simulate a successful version check
        mock_run.return_value = mock.Mock(stdout=b"5.0.18(1)-release")
        
        comp = BashComplete(cli, {}, "test_prog", "_TEST_COMPLETE")
        
        # First call to source()
        comp.source()
        assert BashComplete._version_checked is True
        assert mock_run.call_count == 1
        
        # Second call to source()
        comp.source()
        assert BashComplete._version_checked is True
        # Should still be 1
        assert mock_run.call_count == 1

@pytest.mark.req("R1", "R2")
def test_bash_complete_source_output_integrity():
    """
    Verify that BashComplete.source() still returns the expected script
    even with the caching mechanism in place.
    """
    BashComplete._version_checked = False
    
    @click.command()
    def cli():
        pass
        
    with mock.patch("subprocess.run") as mock_run:
        mock_run.return_value = mock.Mock(stdout=b"5.0.18(1)-release")
        
        comp = BashComplete(cli, {}, "my-cli", "MY_CLI_COMPLETE")
        script = comp.source()
        
        assert "my-cli" in script
        assert "_my_cli_completion" in script
        assert "MY_CLI_COMPLETE" in script
        assert BashComplete._version_checked is True

@pytest.mark.req("R1", "R2")
def test_bash_complete_no_regression_on_missing_bash():
    """
    Verify that if bash is not found, the cache still works and doesn't crash.
    """
    BashComplete._version_checked = False
    
    @click.command()
    def cli():
        pass
        
    with mock.patch("shutil.which", return_value=None):
        comp = BashComplete(cli, {}, "test_prog", "_TEST_COMPLETE")
        
        # Should not raise an exception
        comp.source()
        assert BashComplete._version_checked is True
        
        # Subsequent calls should not trigger logic again
        comp.source()
        assert BashComplete._version_checked is True
