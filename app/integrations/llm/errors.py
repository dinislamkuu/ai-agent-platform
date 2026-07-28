"""Типизированные ошибки LLM provider.

Ошибки не включают prompt или Authorization headers. Это позволяет безопасно
записывать `code` в events и API responses без риска утечки prompt/secrets.
"""


class LLMClientError(Exception):
    code = "llm_client_error"
    retryable = False


class LLMAuthenticationError(LLMClientError):
    code = "authentication_error"


class LLMRateLimitedError(LLMClientError):
    code = "provider_rate_limited"
    retryable = True

    def __init__(self, retry_after_seconds: int | None = None) -> None:
        super().__init__("provider rate limited request")
        self.retry_after_seconds = retry_after_seconds


class LLMProviderError(LLMClientError):
    code = "provider_5xx"
    retryable = True


class LLMTimeoutError(LLMClientError):
    code = "provider_timeout"
    retryable = True


class LLMInvalidResponseError(LLMClientError):
    code = "invalid_structured_output"


class LLMConfigurationError(LLMClientError):
    code = "provider_configuration_error"
