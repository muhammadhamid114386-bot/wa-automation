"""Safe diagnostic messages: never return provider responses or credentials."""
class AIConnectionError(Exception):
    pass


def connection_error_message(error):
    text = str(error).lower()
    status = getattr(getattr(error, "response", None), "status_code", None) or getattr(error, "status_code", None)
    if "access is denied" in text or "permission denied" in text and not status:
        return "The server cannot reach the AI provider because network access is blocked. Restart the backend with network access enabled."
    if status == 429 or any(word in text for word in ("quota", "rate limit", "resource_exhausted")):
        return "The AI provider quota or rate limit has been reached. Check the project's quota and billing, then retry."
    if status == 401 or any(word in text for word in ("api_key_invalid", "api key not valid", "invalid api key", "incorrect api key")):
        return "The AI provider rejected the saved API key. Ask the admin to replace it with a valid key for this provider."
    if status == 403:
        return "The saved key does not have access. Check its API restrictions and project permissions."
    if status == 404 or "model" in text and any(word in text for word in ("not found", "not supported", "not_found")):
        return "The selected AI model is unavailable for this key. Choose an available model in AI Settings."
    if "timeout" in text or "timed out" in text:
        return "The AI provider took too long to respond. Please retry."
    return "Cannot connect to the AI provider. Check the saved key, model and server network connection."
