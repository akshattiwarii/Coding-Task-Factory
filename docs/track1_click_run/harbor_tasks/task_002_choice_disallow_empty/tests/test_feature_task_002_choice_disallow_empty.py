import pytest
import click
from click.testing import CliRunner

@pytest.mark.req("R1")
def test_choice_disallow_empty_init():
    """Verify that Choice accepts the disallow_empty parameter."""
    choice = click.Choice(["a", "b"], disallow_empty=True)
    assert choice.disallow_empty is True
    
    choice_default = click.Choice(["a", "b"])
    assert choice_default.disallow_empty is False

@pytest.mark.req("R2")
def test_choice_disallow_empty_validation():
    """Verify that Choice raises BadParameter when disallow_empty=True and input is empty."""
    runner = CliRunner()

    @click.command()
    @click.option("--val", type=click.Choice(["a", "b"], disallow_empty=True))
    def cli(val):
        click.echo(val)

    # Test empty string input
    result = runner.invoke(cli, ["--val", ""])
    assert result.exit_code != 0
    assert "Value cannot be empty." in result.output

    # Test valid input
    result = runner.invoke(cli, ["--val", "a"])
    assert result.exit_code == 0
    assert result.output.strip() == "a"

@pytest.mark.req("R2")
def test_choice_disallow_empty_false_behavior():
    """Verify that Choice behavior remains unchanged when disallow_empty=False."""
    runner = CliRunner()

    @click.command()
    @click.option("--val", type=click.Choice(["a", "b"], disallow_empty=False))
    def cli(val):
        click.echo(val)

    # If "" is not in choices, it should fail with standard error
    result = runner.invoke(cli, ["--val", ""])
    assert result.exit_code != 0
    assert "is not one of" in result.output

@pytest.mark.req("R2")
def test_choice_disallow_empty_with_empty_in_choices():
    """Verify that if empty string is a valid choice, disallow_empty=True still rejects it."""
    runner = CliRunner()

    @click.command()
    @click.option("--val", type=click.Choice(["", "a"], disallow_empty=True))
    def cli(val):
        click.echo(f"val:{val}")

    # Even if "" is in the list, disallow_empty=True should trigger validation failure
    result = runner.invoke(cli, ["--val", ""])
    assert result.exit_code != 0
    assert "Value cannot be empty." in result.output

    # But 'a' should still work
    result = runner.invoke(cli, ["--val", "a"])
    assert result.exit_code == 0
    assert result.output.strip() == "val:a"

@pytest.mark.req("R2")
def test_choice_disallow_empty_false_with_empty_in_choices():
    """Verify that if empty string is a valid choice, disallow_empty=False accepts it."""
    runner = CliRunner()

    @click.command()
    @click.option("--val", type=click.Choice(["", "a"], disallow_empty=False))
    def cli(val):
        # Use a marker to distinguish empty string from None
        if val == "":
            click.echo("val:EMPTY")
        else:
            click.echo(f"val:{val}")

    result = runner.invoke(cli, ["--val", ""])
    assert result.exit_code == 0
    assert result.output.strip() == "val:EMPTY"
