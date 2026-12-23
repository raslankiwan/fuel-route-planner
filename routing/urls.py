from django.urls import path

from . import views

app_name = "routing"

urlpatterns = [
    path("", views.PlannerView.as_view(), name="planner"),
    path("api/v1/route-plan/", views.RoutePlanView.as_view(), name="route-plan"),
    path("api/v1/places/", views.PlacesView.as_view(), name="places"),
    path("api/v1/places/nearest/", views.NearestPlaceView.as_view(), name="places-nearest"),
    path("map/<str:plan_id>/", views.map_view, name="map"),
    path("healthz", views.HealthView.as_view(), name="health"),
]
