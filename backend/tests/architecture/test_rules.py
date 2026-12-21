"""Every rule of the package, checked the same way against its baseline."""

from __future__ import annotations

import pytest

from architecture import (
    any_overrides,
    closed_sets,
    implementation_names,
    interface_names,
    message_imports,
    model_text,
    module_boundaries,
    module_size,
    policy_constants,
    settings_access,
    shared_helpers,
    suite_layout,
    typed_domain,
    unchecked_types,
)
from architecture.ratchet import Rule, fixed_breaks, new_breaks

RULES = [
    module_boundaries.RULE,
    module_size.RULE,
    typed_domain.RULE,
    closed_sets.RULE,
    unchecked_types.RULE,
    any_overrides.RULE,
    settings_access.RULE,
    policy_constants.RULE,
    model_text.RULE,
    implementation_names.RULE,
    message_imports.RULE,
    interface_names.RULE,
    suite_layout.IMPORTS_RULE,
    suite_layout.DOUBLES_RULE,
    shared_helpers.TEXT_RULE,
    shared_helpers.JSON_RULE,
    shared_helpers.NUMBERING_RULE,
    shared_helpers.PAGING_RULE,
    shared_helpers.RUN_LIMITS_RULE,
]


def _by_name(rule: Rule) -> str:
    return rule.name


@pytest.mark.parametrize("rule", RULES, ids=_by_name)
def test_new_code_keeps_the_rule(rule: Rule) -> None:
    broken = new_breaks(rule)
    assert not broken, f"{rule.advice}: {sorted(broken.items())}"


@pytest.mark.parametrize("rule", RULES, ids=_by_name)
def test_the_baseline_only_shrinks(rule: Rule) -> None:
    fixed = fixed_breaks(rule)
    assert not fixed, (
        f"lower these entries of {rule.baseline_name}, or remove the ones at 0: "
        f"{sorted(fixed.items())}"
    )
