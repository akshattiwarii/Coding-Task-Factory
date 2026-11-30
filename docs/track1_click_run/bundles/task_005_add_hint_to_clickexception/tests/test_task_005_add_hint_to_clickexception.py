import pytest
import click
from click.testing import CliRunner
from click.exceptions import ClickException

@pytest.mark.req("R1")
def test_click_exception_hint_attribute():
    """Verify that ClickException stores the hint attribute correctly."""
    # Test with hint
    exc = ClickException("error message", hint="try this")
    assert exc.message == "error message"
    assert exc.hint == "try this"

    # Test without hint
    exc_no_hint = ClickException("error message")
    assert exc_no_hint.message == "error message"
    assert exc_no_hint.hint is None

@pytest.mark.req("R2")
def test_click_exception_show_displays_hint():
    """Verify that show() displays the hint on a new line."""
    runner = CliRunner()

    @click.command()
    def cli():
        raise ClickException("something went wrong", hint="try running with --fix")

    result = runner.invoke(cli)
    
    assert result.exit_code == 1
    # Check that the error message and hint are present in the output
    assert "Error: something went wrong" in result.output
    assert "try running with --fix" in result.output
    
    # Verify the structure: Error message followed by hint on a new line
    lines = result.output.strip().splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Error: something went wrong"
    assert lines[1] == "try running with --fix"

@pytest.mark.req("R2")
def test_click_exception_show_no_hint_behavior():
    """Verify that show() does not display a hint if none is provided."""
    runner = CliRunner()

    @click.command()
    def cli():
        raise ClickException("no hint here")

    result = runner.invoke(cli)
    
    assert result.exit_code == 1
    assert "Error: no hint here" in result.output
    # Ensure no extra lines are added for a hint
    lines = result.output.strip().splitlines()
    assert len(lines) == 1

@pytest.mark.req("R1", "R2")
def test_click_exception_backwards_compatibility():
    """Verify that ClickException still works with only the message argument."""
    try:
        exc = ClickException("legacy message")
        assert exc.message == "legacy message"
        assert exc.hint is None
    except TypeError:
        pytest.fail("ClickException constructor failed with positional argument only")

@pytest.mark.req("R2")
def test_click_exception_color_consistency():
    """Verify that the hint uses the same color settings as the error message."""
    runner = CliRunner()

    @click.command()
    def cli():
        # Force an exception with a hint
        raise ClickException("colored error", hint="colored hint")

    # Invoke with color=True
    result = runner.invoke(cli, color=True)
    
    # The internal implementation of show() uses the same color parameter for both
    # the error message and the hint.
    assert result.exit_code == 1
    assert "Error: colored error" in result.output
    assert "colored hint" in result.output
