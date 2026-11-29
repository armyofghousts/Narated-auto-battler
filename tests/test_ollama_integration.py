"""Optional check that the configured Ollama model can call a tool.

Run with:
    .\\.venv\\Scripts\\python.exe -m pytest -m integration -o addopts=
"""

import pytest

from agent.client import OllamaClient, OllamaUnavailableError
from agent.tools import tool_specs


@pytest.mark.integration
def test_configured_model_can_request_a_tool():
    client = OllamaClient(timeout=180)
    try:
        response = client.chat(
            [
                {
                    "role": "system",
                    "content": "Call the get_units tool for the requested faction. Do not answer from memory.",
                },
                {"role": "user", "content": "Which units belong to The Empire?"},
            ],
            tools=tool_specs(),
        )
    except OllamaUnavailableError as exc:
        pytest.skip(str(exc))
    assert response.tool_calls, response.content
    assert response.tool_calls[0].name == "get_units"
