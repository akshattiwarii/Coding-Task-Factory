import pytest
import click
from click import Context, Command
from click.testing import CliRunner

@pytest.mark.req("R1")
def test_context_depth_property():
    """
    Verify that the 'depth' property on the Context class correctly
    reflects the nesting level of the context hierarchy.
    """
    cmd = Command("test")
    
    # Root context
    with Context(cmd) as root_ctx:
        assert root_ctx.depth == 0
        
        # Child context
        child_ctx = Context(cmd, parent=root_ctx)
        with child_ctx:
            assert child_ctx.depth == 1
            
            # Grandchild context
            grandchild_ctx = Context(cmd, parent=child_ctx)
            with grandchild_ctx:
                assert grandchild_ctx.depth == 2

@pytest.mark.req("R1")
def test_context_depth_read_only():
    """
    Verify that the 'depth' property is read-only.
    """
    cmd = Command("test")
    with Context(cmd) as ctx:
        with pytest.raises(AttributeError):
            ctx.depth = 5

@pytest.mark.req("R1")
def test_context_depth_with_cli_runner():
    """
    Verify depth property behavior during standard CLI invocation.
    """
    @click.group()
    @click.pass_context
    def cli(ctx):
        # Root command
        assert ctx.depth == 0

    @cli.group()
    @click.pass_context
    def sub(ctx):
        # Subcommand (Group)
        assert ctx.depth == 1

    @sub.command()
    @click.pass_context
    def subsub(ctx):
        # Sub-subcommand (Command)
        assert ctx.depth == 2

    runner = CliRunner()
    result = runner.invoke(cli, ["sub", "subsub"])
    assert result.exit_code == 0
    assert result.exception is None
