import pytest
import click
from click.testing import CliRunner
from click.core import Argument

@pytest.mark.req("R1", "R2")
def test_argument_transform_basic():
    """Verify that the transform hook is called and its result is passed to the callback."""
    runner = CliRunner()

    def my_transform(ctx, value):
        return value.upper()

    @click.command()
    @click.argument("name", transform=my_transform)
    def cli(name):
        click.echo(name)

    result = runner.invoke(cli, ["hello"])
    assert result.exit_code == 0
    assert result.output.strip() == "HELLO"

@pytest.mark.req("R1", "R2")
def test_argument_transform_with_type_conversion():
    """Verify that the transform hook runs after type conversion."""
    runner = CliRunner()

    def my_transform(ctx, value):
        # value is already an int here
        return value * 10

    @click.command()
    @click.argument("num", type=int, transform=my_transform)
    def cli(num):
        click.echo(num)

    result = runner.invoke(cli, ["5"])
    assert result.exit_code == 0
    assert result.output.strip() == "50"

@pytest.mark.req("R1", "R2")
def test_argument_transform_receives_context():
    """Verify that the transform hook receives the correct context."""
    runner = CliRunner()

    def my_transform(ctx, value):
        assert isinstance(ctx, click.Context)
        return f"{ctx.info_name}:{value}"

    @click.command()
    @click.argument("arg", transform=my_transform)
    def cli(arg):
        click.echo(arg)

    result = runner.invoke(cli, ["val"])
    assert result.exit_code == 0
    assert result.output.strip() == "cli:val"

@pytest.mark.req("R1", "R2")
def test_argument_transform_backwards_compatibility():
    """Verify that arguments without a transform hook still work."""
    runner = CliRunner()

    @click.command()
    @click.argument("name")
    def cli(name):
        click.echo(name)

    result = runner.invoke(cli, ["world"])
    assert result.exit_code == 0
    assert result.output.strip() == "world"

@pytest.mark.req("R1", "R2")
def test_argument_transform_error_handling():
    """Verify that the transform hook can raise a BadParameter exception."""
    runner = CliRunner()

    def my_transform(ctx, value):
        if value == "bad":
            raise click.BadParameter("Invalid value provided")
        return value

    @click.command()
    @click.argument("arg", transform=my_transform)
    def cli(arg):
        click.echo(arg)

    result = runner.invoke(cli, ["bad"])
    assert result.exit_code == 2
    # The error message format for parameters includes quotes around the parameter name
    assert "Invalid value for 'ARG': Invalid value provided" in result.output

@pytest.mark.req("R1", "R2")
def test_argument_transform_manual_instantiation():
    """Verify that the Argument class accepts the transform parameter directly."""
    
    def my_transform(ctx, value):
        return value + "!"

    arg = Argument(["name"], transform=my_transform)
    assert hasattr(arg, "transform")
    assert callable(arg.transform)
    
    # Test that it is stored correctly
    assert arg.transform(None, "test") == "test!"
