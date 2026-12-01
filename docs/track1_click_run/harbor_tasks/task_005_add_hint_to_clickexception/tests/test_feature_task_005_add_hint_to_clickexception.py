import pytest
import click
from click.exceptions import ClickException, UsageError
from click.testing import CliRunner

@pytest.mark.req("R1")
def test_click_exception_hint_init():
    """Verify that ClickException accepts a hint parameter and stores it."""
    exc = ClickException("message", hint="try this")
    assert exc.message == "message"
    assert exc.hint == "try this"

@pytest.mark.req("R1")
def test_click_exception_no_hint_init():
    """Verify that ClickException works without a hint parameter."""
    exc = ClickException("message")
    assert exc.message == "message"
    assert getattr(exc, "hint", None) is None

@pytest.mark.req("R2")
def test_click_exception_show_with_hint():
    """Verify that show() displays the hint correctly via CLI runner."""
    @click.command()
    def cli():
        raise ClickException("something went wrong", hint="try again")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 1
    assert "Error: something went wrong" in result.output
    assert "Hint: try again" in result.output

@pytest.mark.req("R2")
def test_click_exception_show_without_hint():
    """Verify that show() does not display a hint if none is provided."""
    @click.command()
    def cli():
        raise ClickException("something went wrong")

    runner = CliRunner()
    result = runner.invoke(cli)
    assert result.exit_code == 1
    assert "Error: something went wrong" in result.output
    assert "Hint:" not in result.output

@pytest.mark.req("R1", "R2")
def test_click_exception_subclass_compatibility():
    """Verify that existing subclasses like UsageError remain functional."""
    @click.command()
    def cli():
        raise UsageError("usage error")
        
    runner = CliRunner()
    result = runner.invoke(cli)
    # UsageError exit code is 2
    assert result.exit_code == 2
    assert "Error: usage error" in result.output

@pytest.mark.req("R1")
def test_click_exception_positional_message():
    """Verify that positional message argument still works."""
    exc = ClickException("message")
    assert exc.message == "message"
    
    exc_with_hint = ClickException("message", hint="hint")
    assert exc_with_hint.message == "message"
    assert exc_with_hint.hint == "hint"

@pytest.mark.req("R2")
def test_click_exception_show_direct():
    """Verify that calling show() directly on the exception works."""
    import io
    exc = ClickException("direct message", hint="direct hint")
    f = io.StringIO()
    exc.show(file=f)
    output = f.getvalue()
    assert "Error: direct message" in output
    assert "Hint: direct hint" in output
