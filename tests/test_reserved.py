"""Names that are reserved for future use. A profile can't set one yet."""

import tomllib

import pytest

from repofiles.schema import RESERVED, Mistake, validate


def test_the_reserved_names():
    assert RESERVED == ("arbiter",)


@pytest.mark.parametrize("name", RESERVED)
@pytest.mark.parametrize("text", ["{name} = true", '{name} = "on"', "[{name}]\nask = true", "[{name}.rules]\nask = true"])
def test_a_reserved_name_cannot_be_set(name, text):
    with pytest.raises(Mistake, match=f"mine: {name} is reserved for future use. It does nothing in this version, so leave it out"):
        validate(tomllib.loads(text.format(name=name)), "mine")


def test_a_profile_without_them_is_read_as_before():
    assert validate(tomllib.loads('about = "mine"\n[agents]\nkeep_out = ["LICENSE"]'), "mine") == {"about": "mine", "agents.keep_out": ["LICENSE"]}
