import pytest
from click.exceptions import BadOptionUsage

@pytest.mark.req("R1")
def test_bad_option_usage_strict_parameter_signature():
    """Verify that BadOptionUsage accepts the new 'strict' parameter."""
    # Test that we can pass strict=True/False without TypeError
    try:
        BadOptionUsage("--valid", "message", strict=True)
        BadOptionUsage("invalid", "message", strict=False)
    except TypeError as e:
        pytest.fail(f"BadOptionUsage did not accept 'strict' parameter: {e}")

@pytest.mark.req("R2")
def test_bad_option_usage_strict_validation_success():
    """Verify that valid option names pass strict validation."""
    # Should not raise ValueError
    try:
        BadOptionUsage("--valid", "message", strict=True)
        BadOptionUsage("-v", "message", strict=True)
    except ValueError as e:
        pytest.fail(f"Valid option name raised ValueError: {e}")

@pytest.mark.req("R2")
def test_bad_option_usage_strict_validation_failure():
    """Verify that invalid option names raise ValueError when strict=True."""
    with pytest.raises(ValueError, match="Invalid option name format: invalid"):
        BadOptionUsage("invalid", "message", strict=True)
    
    with pytest.raises(ValueError, match="Invalid option name format: opt"):
        BadOptionUsage("opt", "message", strict=True)

@pytest.mark.req("R2")
def test_bad_option_usage_strict_default_behavior():
    """Verify that strict=False (default) does not enforce prefix validation."""
    # Should not raise ValueError
    try:
        BadOptionUsage("invalid", "message", strict=False)
        BadOptionUsage("invalid", "message")
    except ValueError:
        pytest.fail("BadOptionUsage should not validate format when strict=False")

@pytest.mark.req("R1", "R2")
def test_bad_option_usage_backwards_compatibility():
    """Verify that existing positional argument usage remains unaffected."""
    # Ensure we can still instantiate with just the original positional arguments
    try:
        err = BadOptionUsage("opt", "msg")
        assert err.option_name == "opt"
    except TypeError:
        pytest.fail("BadOptionUsage constructor signature is not backwards compatible")
