from django.http import HttpResponse
from django.urls import path

from routing.views import plan_view

urlpatterns = [
    path("api/plan", plan_view),
    path("health", lambda request: HttpResponse("ok")),  # the container's health check
]
