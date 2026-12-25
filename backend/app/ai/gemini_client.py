def generate_text(
    prompt: str,
    api_key: str = "",
    model: str = "gemini-3.8-flash",
) -> str | None:
    """Generate text with Gemini when its optional SDK and API key exist.

    The application remains runnable without Gemini: callers already provide
    grounded local fallbacks for commentary, moderation, and match Q&A.
    """
    if not api_key:
        return None

    try:
        from google import genai
    except ImportError:
        return None

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(model=model, contents=prompt)
    result = response.text
    return result.strip() if result else None
