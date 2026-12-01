"""Bounded bridge declarations, not the final Glyph format or qualification."""

from glyph import GlyphError, available_forms
from glyph.work_state import has_work_state_profile, state_from_records


DESCRIPTION_PROFILE = "description"
STAGE_PROFILE = "glyph-stage-plan-1"
PROFILES_BY_KIND = {
    "image": frozenset({DESCRIPTION_PROFILE}),
    "text": frozenset({DESCRIPTION_PROFILE}),
    "conversation": frozenset({DESCRIPTION_PROFILE, "glyph.work-state/1", "glyph.work-state/2"}),
    "video": frozenset({DESCRIPTION_PROFILE, STAGE_PROFILE}),
}


def normalize_profiles(capabilities, profiles):
    """Accept an exact, bounded declaration; never infer a wildcard."""
    if (type(capabilities) is not list or not 1 <= len(capabilities) <= len(PROFILES_BY_KIND)
            or any(type(kind) is not str or kind not in PROFILES_BY_KIND for kind in capabilities)
            or len(set(capabilities)) != len(capabilities)
            or type(profiles) is not dict or set(profiles) != set(capabilities)):
        raise ValueError("Invalid receiver profile declaration.")
    result = {}
    for kind in sorted(capabilities):
        values = profiles[kind]
        if (type(values) is not list or len(values) > len(PROFILES_BY_KIND[kind])
                or any(type(value) is not str or value not in PROFILES_BY_KIND[kind] for value in values)
                or len(set(values)) != len(values)):
            raise ValueError("Invalid receiver profile declaration.")
        result[kind] = sorted(values)
    return result


def effective_profiles(agent):
    kinds = agent.get("capabilities")
    profiles = agent.get("profiles")
    if "profiles" not in agent and type(kinds) is list:
        # Historical media-kind advertisements do not establish support for
        # advanced profiles. Preserve ordinary image/text callers only.
        profiles = {kind: [DESCRIPTION_PROFILE] if kind in ("image", "text") else []
                    for kind in kinds if type(kind) is str}
    return normalize_profiles(kinds, profiles)


def required_profile(records, kind):
    """Derive the operation's profile from validated records, never prose hints."""
    records = tuple(records)
    forms = available_forms(records)
    if kind not in forms:
        raise GlyphError("requested realization kind is not declared by this creation")
    if has_work_state_profile(records):
        state = state_from_records(records)
        if kind != "conversation":
            raise GlyphError("work-state continuation requires the conversation form")
        return state["profile"]
    style = forms[kind]
    if kind == "video" and style.startswith("glyph-stage-plan-"):
        if not style.startswith(STAGE_PROFILE + "; "):
            raise GlyphError("unsupported or malformed stage video profile")
        return STAGE_PROFILE
    return DESCRIPTION_PROFILE


def supports_profile(agent, kind, profile):
    try:
        return type(profile) is str and profile in effective_profiles(agent).get(kind, [])
    except (ValueError, TypeError, AttributeError):
        return False


def compatibility_reason(agent, kind, profile):
    if kind is None:
        return "no_creation"
    if profile is None:
        return "creation_unavailable"
    if kind not in agent["capabilities"]:
        return "form_unsupported"
    if not effective_profiles(agent).get(kind):
        return "profile_unadvertised"
    return "compatible" if supports_profile(agent, kind, profile) else "profile_mismatch"
