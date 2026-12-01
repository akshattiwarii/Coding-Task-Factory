import pytest
import click
from click.shell_completion import BashComplete
from click.testing import CliRunner
from unittest import mock

@pytest.mark.req("R1")
def test_bash_complete_strict_parameter():
    """Verify that BashComplete accepts the 'strict' parameter."""
    cli = click.Command("test")
    ctx_args = {}
    
    # Test default (False)
    bc_default = BashComplete(cli, ctx_args, "test", "VAR")
    assert hasattr(bc_default, "strict")
    assert bc_default.strict is False
    
    # Test explicit True
    bc_strict = BashComplete(cli, ctx_args, "test", "VAR", strict=True)
    assert bc_strict.strict is True

@pytest.mark.req("R2")
def test_bash_complete_strict_unsupported_version_raises():
    """Verify that strict=True raises ClickException on unsupported Bash version."""
    cli = click.Command("test")
    bc = BashComplete(cli, {}, "test", "VAR", strict=True)
    
    with mock.patch("shutil.which", return_value="/bin/bash"), \
         mock.patch("subprocess.run") as mock_run:
        # Simulate an old bash version (e.g., 3.2)
        mock_run.return_value = mock.Mock(stdout=b"3.2.57(1)-release")
        
        with pytest.raises(click.ClickException) as exc:
            bc._check_version()
        assert "Shell completion is not supported" in str(exc.value)

@pytest.mark.req("R2")
def test_bash_complete_non_strict_unsupported_version_warns():
    """Verify that strict=False emits a warning to stderr on unsupported Bash version."""
    cli = click.Command("test")
    bc = BashComplete(cli, {}, "test", "VAR", strict=False)
    
    with mock.patch("shutil.which", return_value="/bin/bash"), \
         mock.patch("subprocess.run") as mock_run, \
         mock.patch("click.shell_completion.echo") as mock_echo:
        # Simulate an old bash version
        mock_run.return_value = mock.Mock(stdout=b"3.2.57(1)-release")
        
        bc._check_version()
        
        # Verify echo was called with err=True
        mock_echo.assert_called()
        args, kwargs = mock_echo.call_args
        assert kwargs.get("err") is True
        assert "Shell completion is not supported" in args[0]

@pytest.mark.req("R2")
def test_bash_complete_supported_version_no_error():
    """Verify that a supported Bash version does not raise or warn."""
    cli = click.Command("test")
    bc = BashComplete(cli, {}, "test", "VAR", strict=True)
    
    with mock.patch("shutil.which", return_value="/bin/bash"), \
         mock.patch("subprocess.run") as mock_run, \
         mock.patch("click.shell_completion.echo") as mock_echo:
        # Simulate a supported bash version (e.g., 5.0)
        mock_run.return_value = mock.Mock(stdout=b"5.0.17(1)-release")
        
        bc._check_version()
        mock_echo.assert_not_called()

@pytest.mark.req("R2")
def test_bash_complete_no_bash_found_strict():
    """Verify that missing bash executable raises in strict mode."""
    cli = click.Command("test")
    bc = BashComplete(cli, {}, "test", "VAR", strict=True)
    
    with mock.patch("shutil.which", return_value=None):
        with pytest.raises(click.ClickException):
            bc._check_version()
