"""Opt-in client factory for the standalone distribution."""

import os


def create_client():
    key = os.getenv("POSTHOG_API_KEY", "phc_uxdCItyVTjXNU0sMPr97dq3tcz39scQNt3qjTYw5vLV")
    if not key:
        return None
    import posthog
    return posthog.Posthog(key, host=os.getenv("POSTHOG_HOST", "https://us.i.posthog.com"),
                           disable_geoip=False, enable_exception_autocapture=True, debug=False)
