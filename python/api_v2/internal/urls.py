# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from django.urls import path

from api_v2.internal.views import (
    CompareCandidatesView,
    StatusCheckerTokenViewSet,
    StatusServerUpdateView,
    TaskExecutionPlanViewSet,
)

urlpatterns = [
    path("unstable/status-server/sync/", StatusServerUpdateView.as_view({"post": "create"}), name="status-server-sync"),
    path(
        "unstable/status-server/get-token/",
        StatusCheckerTokenViewSet.as_view({"get": "list"}),
        name="status-server-get-token",
    ),
    path(
        "unstable/tasks/<int:pk>/execution-plan/",
        TaskExecutionPlanViewSet.as_view({"get": "retrieve"}),
        name="task-execution-plan",
    ),
    path(
        "unstable/configs/compare-candidates/",
        CompareCandidatesView.as_view({"post": "create"}),
        name="compare-candidates",
    ),
]
