import pytest
import click
from click.exceptions import BadParameter
from click.testing import CliRunner

@pytest.mark.req("R1")
def test_badparameter_custom_formatter():
    """Test that BadParameter uses the custom format_func when provided."""
    def custom_formatter(param_hint: str, message: str) -> str:
        return f"CUSTOM: {param_hint} -> {message}"

    err = BadParameter(
        "invalid value", 
        param_hint="my-param", 
        format_func=custom_formatter
    )
    
    assert err.format_message() == "CUSTOM: my-param -> invalid value"

@pytest.mark.req("R1")
def test_badparameter_custom_formatter_with_param():
    """Test that BadParameter uses the custom format_func even when a param object is provided."""
    @click.command()
    @click.option("--foo", type=int)
    def cli(foo):
        pass

    ctx = click.Context(cli)
    param = cli.params[0]
    
    def custom_formatter(param_hint: str, message: str) -> str:
        return f"OVERRIDE: {param_hint} is bad: {message}"

    err = BadParameter(
        "not an int", 
        ctx=ctx, 
        param=param, 
        format_func=custom_formatter
    )
    
    # param.get_error_hint(ctx) for --foo returns "'--foo'"
    assert err.format_message() == "OVERRIDE: '--foo' is bad: not an int"

@pytest.mark.req("R2")
def test_badparameter_default_formatter():
    """Test that BadParameter falls back to default formatting when format_func is None."""
    err = BadParameter("invalid value", param_hint="my-param")
    
    # Default behavior: "Invalid value for {param_hint}: {message}"
    assert err.format_message() == "Invalid value for my-param: invalid value"

@pytest.mark.req("R1", "R2")
def test_badparameter_integration():
    """Test that the custom formatter works when raised inside a command."""
    runner = CliRunner()

    def custom_formatter(param_hint: str, message: str) -> str:
        return f"ERROR[{param_hint}]: {message}"

    @click.command()
    @click.option("--val")
    def cli(val):
        raise BadParameter("bad input", param_hint="val", format_func=custom_formatter)

    result = runner.invoke(cli, ["--val", "test"])
    assert result.exit_code == 2
    assert "ERROR[val]: bad input" in result.output

@pytest.mark.req("R2")
def test_badparameter_no_hint_default():
    """Test default behavior when no param_hint or param is provided."""
    err = BadParameter("something went wrong")
    assert err.format_message() == "Invalid value: something went wrong"

@pytest.mark.req("R1")
def test_badparameter_constructor_signature():
    """Ensure the constructor still accepts existing arguments."""
    # Verify we can still instantiate with just message
    err = BadParameter("msg")
    assert err.message == "msg"
    
    # Verify we can still instantiate with positional/keyword args
    ctx = click.Context(click.Command("test"))
    err = BadParameter("msg", ctx=ctx)
    assert err.ctx == ctx
