import pytest
import click
from click.exceptions import BadOptionUsage
from click.testing import CliRunner

@pytest.mark.req("R1")
def test_bad_option_usage_constructor_signature():
    """Verify that BadOptionUsage accepts the new suggested_usage parameter."""
    # Test with positional arguments (backwards compatibility)
    e1 = BadOptionUsage("foo", "message")
    assert e1.option_name == "foo"
    assert e1.message == "message"
    
    # Test with keyword argument for suggested_usage
    e2 = BadOptionUsage("foo", "message", suggested_usage="--bar")
    assert e2.option_name == "foo"
    assert e2.message == "message"
    assert "Did you mean: --bar?" in e2.format_message()

@pytest.mark.req("R2")
def test_bad_option_usage_format_message_with_suggestion():
    """Verify that format_message appends the suggestion when provided."""
    e = BadOptionUsage("foo", "Invalid usage", suggested_usage="--bar")
    formatted = e.format_message()
    assert "Invalid usage" in formatted
    assert "Did you mean: --bar?" in formatted

@pytest.mark.req("R2")
def test_bad_option_usage_format_message_without_suggestion():
    """Verify that format_message remains unchanged when no suggestion is provided."""
    e = BadOptionUsage("foo", "Invalid usage")
    formatted = e.format_message()
    assert formatted == "Invalid usage"
    assert "Did you mean:" not in formatted

@pytest.mark.req("R1", "R2")
def test_bad_option_usage_in_cli():
    """Verify that raising BadOptionUsage with a suggestion displays it in CLI output."""
    @click.command()
    def cli():
        raise BadOptionUsage("foo", "Invalid option", suggested_usage="--bar")

    runner = CliRunner()
    # Use default standalone_mode=True so Click catches the exception and calls .show()
    result = runner.invoke(cli, [])
    
    assert result.exit_code != 0
    assert "Error: Invalid option" in result.output
    assert "Did you mean: --bar?" in result.output

@pytest.mark.req("R1", "R2")
def test_bad_option_usage_no_suggestion_in_cli():
    """Verify that raising BadOptionUsage without a suggestion displays standard output."""
    @click.command()
    def cli():
        raise BadOptionUsage("foo", "Invalid option")

    runner = CliRunner()
    # Use default standalone_mode=True so Click catches the exception and calls .show()
    result = runner.invoke(cli, [])
    
    assert result.exit_code != 0
    assert "Error: Invalid option" in result.output
    assert "Did you mean:" not in result.output
