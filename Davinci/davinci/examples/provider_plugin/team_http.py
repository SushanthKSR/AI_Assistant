from davinci.providers import HTTPProvider, ProviderResult


class TeamHTTP(HTTPProvider):
    """Example endpoint returns {prediction: ...}; normalize its response for Da Vinci."""

    version = "1"

    def invoke(self, model, payload, request_id):
        result = super().invoke(model, payload, request_id)
        return ProviderResult(output=result.output["prediction"])
