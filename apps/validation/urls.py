from django.urls import path

from .views import FindingListView, ValidationListView, ValidationView

urlpatterns = [
    path("validations/", ValidationListView.as_view(), name="validation-list"),
    path(
        "submissions/<str:submission_id>/validation/",
        ValidationView.as_view(),
        name="validation-detail",
    ),
    path(
        "submissions/<str:submission_id>/validation/findings/",
        FindingListView.as_view(),
        name="validation-findings",
    ),
]
