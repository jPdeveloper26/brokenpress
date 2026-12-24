import pytest

from brokenpress import CAUSES, FAMILIES, generate


@pytest.mark.parametrize("family", list(FAMILIES))
def test_same_seed_same_scenario(family):
    a, b = generate(family, 7), generate(family, 7)
    assert a.facts == b.facts and a.ticket == b.ticket and a.reference == b.reference


@pytest.mark.parametrize("family", list(FAMILIES))
def test_seeds_produce_variety(family):
    facts = {repr(generate(family, seed).facts) for seed in range(20)}
    assert len(facts) >= 15


@pytest.mark.parametrize("family", list(FAMILIES))
def test_answer_key_is_complete(family):
    for seed in range(10):
        sc = generate(family, seed)
        assert sc.cause in CAUSES
        assert len(sc.wrong) >= 3
        diagnoses = [a for a in sc.reference if a.tool == "submit_diagnosis"]
        assert diagnoses and diagnoses[-1].args["cause"] == sc.cause
        assert all(a.tool in {"wp", "submit_diagnosis"} for a in sc.reference)


@pytest.mark.parametrize("family", list(FAMILIES))
def test_ticket_does_not_name_the_cause(family):
    sc = generate(family, 3)
    assert sc.cause not in sc.ticket
    assert "bp_" not in sc.ticket


def test_unknown_family():
    with pytest.raises(KeyError):
        generate("nope", 0)
