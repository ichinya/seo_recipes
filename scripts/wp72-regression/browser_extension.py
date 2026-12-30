"""Interpret synthetic extension observations; never installs or controls a browser."""


def qualify(observation):
    """Return local evidence status, not a claim about a browser not observed."""
    if observation.get("executed") is not True:
        return "NOTRUN"
    if observation.get("browser") != "firefox-desktop":
        return "UNKNOWN"
    major = observation.get("browser_major")
    if type(major) is not int:
        return "UNKNOWN"
    if major < 140:
        return "UNSUPPORTED"
    required = (
        "official_package", "popup_scroll", "editor_correct_site",
        "admin_bar_toggle", "anonymous_control", "login_preserved",
        "site_a_storage_cleared", "site_b_unchanged",
        "permissions_reviewed", "network_reviewed",
    )
    if any(observation.get(key) is False for key in required):
        return "FAIL"
    if not all(observation.get(key) is True for key in required):
        return "UNKNOWN"
    return "PASS"
