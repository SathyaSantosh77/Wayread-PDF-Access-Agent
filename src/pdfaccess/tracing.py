import os


def tracer():
    """Return a Langfuse client, or None when tracing is off."""
    if os.environ.get("WAYREAD_TRACING") != "1":
        return None
    try:
        from langfuse import get_client
        return get_client()
    except Exception:
        return None
