from django.urls import path

from .views import (
    ExecutionDetailView,
    ExecutionReceiptView,
    ExecutionStartView,
    SubmissionDetailView,
    SubmissionListView,
)

# IDs are matched as plain text and checked by the view, so a malformed ID gets the
# JSON 404 envelope instead of Django's HTML 404 page.
urlpatterns = [
    path("submissions/", SubmissionListView.as_view(), name="submission-list"),
    path(
        "submissions/<str:submission_id>/",
        SubmissionDetailView.as_view(),
        name="submission-detail",
    ),
    path(
        "submissions/<str:submission_id>/execution/",
        ExecutionStartView.as_view(),
        name="execution-start",
    ),
    path(
        "executions/<str:execution_id>/",
        ExecutionDetailView.as_view(),
        name="execution-detail",
    ),
    path(
        "executions/<str:execution_id>/receipt/",
        ExecutionReceiptView.as_view(),
        name="execution-receipt",
    ),
]
