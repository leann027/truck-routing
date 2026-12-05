from django.urls import path

from routing.views import plan_view

urlpatterns = [path("api/plan", plan_view)]
