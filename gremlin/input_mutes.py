"""Native input muting. Missing device keys inherit, empty lists explicitly allow."""
import logging
import uuid

import dinput

# DILL uses physical IDs, including sparse DirectInput axes.
INPUT_IDS = {
    f"{label}:{index}": (kind, index)
    for kind, (label, count) in enumerate((("axis", 8), ("button", 128), ("hat", 4)), 1)
    for index in range(1, count + 1)
}


def validated_mutes(mapping):
    result = {}
    if not isinstance(mapping, dict):
        return result
    for key, inputs in mapping.items():
        try:
            key = uuid.UUID(str(key)).hex
            if not isinstance(inputs, list) or any(item != "device" and item not in INPUT_IDS for item in inputs):
                raise ValueError
            result[key] = inputs
        except (TypeError, ValueError):
            logging.getLogger("system").warning("Ignoring invalid input mute settings for %s", key)
    return result


def native_rules(global_mutes, overrides):
    rules = []
    for key, inputs in (validated_mutes(global_mutes) | validated_mutes(overrides)).items():
        if not inputs or "device" in inputs:
            rules.append((key, 0, 0 if inputs else 1))
        else:
            rules.extend((key, *INPUT_IDS[item]) for item in inputs)
    return rules


def apply_input_mutes():
    """Send one complete snapshot, including unplugged devices, on each load."""
    import gremlin.config
    import gremlin.shared_state

    if not dinput.DILL.initialized or not dinput.DILL.supports_input_mutes:
        return
    settings = getattr(gremlin.shared_state.current_profile, "settings", None)
    rules = native_rules(gremlin.config.Configuration().input_mutes, getattr(settings, "input_mutes", {}))
    dinput.DILL.set_input_mutes(rules)
