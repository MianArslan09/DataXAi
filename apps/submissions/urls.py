from django.urls import path

from .views import (
    ExecutionDetailView,
    ExecutionReceiptView,
    ExecutionStartView,
    ImportSourceDetailView,
    ImportSourceListView,
    SubmissionDetailView,
    SubmissionInspectionView,
    SubmissionListView,
    SubmissionMappingView,
    SubmissionPreviewView,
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
    # Import mapping (S1.2, docs/import-mapping-contract.md §10).
    path("import-sources/", ImportSourceListView.as_view(), name="import-source-list"),
    path(
        "import-sources/<str:source_id>/",
        ImportSourceDetailView.as_view(),
        name="import-source-detail",
    ),
    path(
        "submissions/<str:submission_id>/inspection/",
        SubmissionInspectionView.as_view(),
        name="submission-inspection",
    ),
    path(
        "submissions/<str:submission_id>/preview/",
        SubmissionPreviewView.as_view(),
        name="submission-preview",
    ),
    path(
        "submissions/<str:submission_id>/mapping/",
        SubmissionMappingView.as_view(),
        name="submission-mapping",
    ),
]
