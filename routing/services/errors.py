"""Domain errors. Each one carries the HTTP status the API returns for it."""


class PlannerError(Exception):
    status_code = 500
    code = "planner_error"

    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.message = message
        self.extra = extra

    def as_dict(self) -> dict:
        return {"error": self.code, "detail": self.message, **self.extra}


class LocationError(PlannerError):
    status_code = 400
    code = "invalid_location"


class NoFeasiblePlan(PlannerError):
    status_code = 422
    code = "no_feasible_plan"


class RouteNotFound(PlannerError):
    status_code = 422
    code = "route_not_found"


class RoutingProviderError(PlannerError):
    status_code = 502
    code = "routing_provider_error"


class RoutingNotConfigured(PlannerError):
    status_code = 503
    code = "routing_not_configured"


class StationDataMissing(PlannerError):
    status_code = 503
    code = "station_data_missing"
