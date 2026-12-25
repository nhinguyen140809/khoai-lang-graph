"""Where the traces go and how much of the content they carry."""

from __future__ import annotations

from pydantic import field_validator

from khoailanggraph.shared.observability.tracing import PayloadMode, TracingOptions
from khoailanggraph.shared.settings.env import EnvSettings


class TracingSettings(EnvSettings):
    """The tracing of the process; nothing is sent until an endpoint is set."""

    # The two variables have the names and the form that OpenTelemetry gives them: the base address
    # of the viewer, and `name=value` pairs with a comma between them.
    otel_exporter_otlp_endpoint: str | None = None
    otel_exporter_otlp_headers: str = ""
    trace_payloads: PayloadMode = PayloadMode.FULL

    @field_validator("otel_exporter_otlp_endpoint")
    @classmethod
    def _empty_is_unset(cls, value: str | None) -> str | None:
        return value or None

    def options(self) -> TracingOptions:
        """The settings as the tracing takes them."""
        pairs = (pair.partition("=") for pair in self.otel_exporter_otlp_headers.split(","))
        return TracingOptions(
            endpoint=self.otel_exporter_otlp_endpoint,
            headers={name.strip(): value.strip() for name, _, value in pairs if name.strip()},
            payloads=self.trace_payloads,
        )
