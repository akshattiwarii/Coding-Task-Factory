import pytest
import click
from click.core import Argument, Context, Command

@pytest.mark.req("R1")
def test_argument_init_memoize_param():
    """Verify that Argument accepts the new memoize_help_record parameter."""
    arg = Argument(["test"], memoize_help_record=True)
    assert arg.memoize_help_record is True

    arg_default = Argument(["test"])
    assert arg_default.memoize_help_record is False

@pytest.mark.req("R2")
def test_argument_get_help_record_caching():
    """Verify that get_help_record caches the result when memoize_help_record is True."""
    # Create a mock context
    cmd = click.Command("test")
    ctx = Context(cmd)
    
    # Create an argument that uses a dynamic help string or logic
    # We use a subclass or just verify the behavior of the base class
    arg = Argument(["test"], help="Help text", memoize_help_record=True)
    
    # First call
    record1 = arg.get_help_record(ctx)
    
    # Modify the internal state that would change the output if it weren't cached
    # Since get_help_record returns a tuple (name, help), we change the help
    arg.help = "New help text"
    
    # Second call
    record2 = arg.get_help_record(ctx)
    
    # If cached, record2 should be the same as record1
    assert record1 == record2
    assert record2[1] == "Help text"

@pytest.mark.req("R2")
def test_argument_no_caching_when_disabled():
    """Verify that get_help_record does NOT cache when memoize_help_record is False."""
    cmd = click.Command("test")
    ctx = Context(cmd)
    
    arg = Argument(["test"], help="Help text", memoize_help_record=False)
    
    # First call
    record1 = arg.get_help_record(ctx)
    
    # Modify the help
    arg.help = "New help text"
    
    # Second call
    record2 = arg.get_help_record(ctx)
    
    # If not cached, record2 should reflect the change
    assert record1 != record2
    assert record2[1] == "New help text"

@pytest.mark.req("R1", "R2")
def test_argument_integration_with_command():
    """Verify that using the argument in a command works as expected."""
    @click.command()
    @click.argument("foo", memoize_help_record=True)
    def cli(foo):
        pass

    # Check that the argument was registered correctly
    arg = cli.params[0]
    assert isinstance(arg, Argument)
    assert arg.memoize_help_record is True

    # Ensure help generation doesn't crash
    ctx = Context(cli)
    help_record = arg.get_help_record(ctx)
    assert help_record is not None
    assert help_record[0] == "FOO"
