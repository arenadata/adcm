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

from adcm.permissions import VIEW_CLUSTER_PERM
from cm.models import Component, ConfigLog
from core.config import ConfigService
from core.types import ADCMHostGroupType
from guardian.shortcuts import assign_perm
from rest_framework.status import HTTP_200_OK
from tests.suites import ADCMDjangoAPISuite
from unittest_parametrize import parametrize

from api_v2.internal.compare_config import filter_compare_candidates_by_visible, to_compare_target

VIEW_OBJECT_CONFIG_PERM = "cm.view_objectconfig"

CONFIG_LOG_FIELDS = {"id", "isCurrent", "creationTime", "description", "createdBy"}


class TestConfigCompareCandidates(ADCMDjangoAPISuite):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        # second cluster with the same prototype as cluster_1
        cls.cluster_1b = cls.uc.add_cluster(bundle=cls.bundle_1, name="cluster_1b")

        cls.service_1 = cls.uc.add_services_to_cluster(names=["service_1"], cluster=cls.cluster_1)[0]
        cls.service_1b = cls.uc.add_services_to_cluster(names=["service_1"], cluster=cls.cluster_1b)[0]

        cls.component_1 = Component.objects.get(
            cluster=cls.cluster_1, service=cls.service_1, prototype__name="component_1"
        )
        cls.component_1b = Component.objects.get(
            cluster=cls.cluster_1b, service=cls.service_1b, prototype__name="component_1"
        )

        cls.provider_2 = cls.uc.add_provider(bundle=cls.provider_bundle, name="provider_2")

        cls.host_1 = cls.uc.add_host(provider=cls.provider, fqdn="host-1")
        cls.host_2 = cls.uc.add_host(provider=cls.provider, fqdn="host-2")

        cls.group_1 = cls.uc.add_config_host_group(owner=cls.cluster_1, name="group_1")
        cls.group_1b = cls.uc.add_config_host_group(owner=cls.cluster_1b, name="group_1b")

        # Give every object (the request's target and its candidates) a config history (initial + current)
        # and record all of its config versions.
        cls.objects_configs: dict[tuple[str, int], set[int]] = {}
        for type_, object_ in (
            ("cluster", cls.cluster_1),
            ("cluster", cls.cluster_1b),
            ("service", cls.service_1),
            ("service", cls.service_1b),
            ("component", cls.component_1),
            ("component", cls.component_1b),
            ("provider", cls.provider),
            ("provider", cls.provider_2),
            ("host", cls.host_1),
            ("host", cls.host_2),
            ("config_host_group", cls.group_1),
            ("config_host_group", cls.group_1b),
        ):
            cls.uc.change_config(owner=object_)
            cls.objects_configs[(type_, object_.id)] = set(
                ConfigLog.objects.filter(obj_ref_id=object_.config_id).values_list("id", flat=True)
            )

    def _assert_config_metadata(self, candidate: dict) -> None:
        self.assertTrue(candidate["configs"], candidate)
        for config in candidate["configs"]:
            self.assertEqual(set(config), CONFIG_LOG_FIELDS, config)

    def _assert_all_configs_present(self, candidate: dict) -> None:
        leaf = candidate["objects"][-1]
        self.assertEqual(
            {config["id"] for config in candidate["configs"]},
            self.objects_configs[(leaf["type"], leaf["id"])],
            candidate,
        )

    @staticmethod
    def _candidate_by_leaf_id(candidates: list[dict], object_id: int) -> dict:
        return next(candidate for candidate in candidates if candidate["objects"][-1]["id"] == object_id)

    def _post_compare_candidates(self, object_type: str, object_id: int):
        return (self.client.v2 / "internal" / "unstable" / "configs" / "compare-candidates").post(
            data={"object": {"type": object_type, "id": object_id}}, format_="json"
        )

    def test_cluster_compare_candidates(self):
        response = self._post_compare_candidates(object_type="cluster", object_id=self.cluster_1.id)

        self.assertEqual(response.status_code, HTTP_200_OK)
        candidates = response.json()
        self.assertEqual(len(candidates), 2)

        target = self._candidate_by_leaf_id(candidates, self.cluster_1.id)
        candidate = self._candidate_by_leaf_id(candidates, self.cluster_1b.id)

        self.assertEqual(target["objects"], [{"id": self.cluster_1.id, "type": "cluster", "name": self.cluster_1.name}])
        self.assertEqual(
            candidate["objects"],
            [{"id": self.cluster_1b.id, "type": "cluster", "name": self.cluster_1b.name}],
        )
        self._assert_config_metadata(target)
        self._assert_config_metadata(candidate)
        self._assert_all_configs_present(target)
        self._assert_all_configs_present(candidate)

    def test_service_compare_candidates(self):
        response = self._post_compare_candidates(object_type="service", object_id=self.service_1.id)

        self.assertEqual(response.status_code, HTTP_200_OK)
        candidates = response.json()
        self.assertEqual(len(candidates), 2)

        target = self._candidate_by_leaf_id(candidates, self.service_1.id)
        candidate = self._candidate_by_leaf_id(candidates, self.service_1b.id)

        self.assertEqual(
            target["objects"],
            [
                {"id": self.cluster_1.id, "type": "cluster", "name": self.cluster_1.name},
                {"id": self.service_1.id, "type": "service", "name": self.service_1.prototype.display_name},
            ],
        )
        self.assertEqual(
            candidate["objects"],
            [
                {"id": self.cluster_1b.id, "type": "cluster", "name": self.cluster_1b.name},
                {"id": self.service_1b.id, "type": "service", "name": self.service_1b.prototype.display_name},
            ],
        )
        self._assert_config_metadata(target)
        self._assert_config_metadata(candidate)
        self._assert_all_configs_present(target)
        self._assert_all_configs_present(candidate)

    def test_component_compare_candidates(self):
        response = self._post_compare_candidates(object_type="component", object_id=self.component_1.id)

        self.assertEqual(response.status_code, HTTP_200_OK)
        candidates = response.json()
        self.assertEqual(len(candidates), 2)

        target = self._candidate_by_leaf_id(candidates, self.component_1.id)
        candidate = self._candidate_by_leaf_id(candidates, self.component_1b.id)

        self.assertEqual(
            target["objects"],
            [
                {"id": self.cluster_1.id, "type": "cluster", "name": self.cluster_1.name},
                {"id": self.service_1.id, "type": "service", "name": self.service_1.prototype.display_name},
                {"id": self.component_1.id, "type": "component", "name": self.component_1.prototype.display_name},
            ],
        )
        self.assertEqual(
            candidate["objects"],
            [
                {"id": self.cluster_1b.id, "type": "cluster", "name": self.cluster_1b.name},
                {"id": self.service_1b.id, "type": "service", "name": self.service_1b.prototype.display_name},
                {"id": self.component_1b.id, "type": "component", "name": self.component_1b.prototype.display_name},
            ],
        )
        self._assert_config_metadata(target)
        self._assert_config_metadata(candidate)
        self._assert_all_configs_present(target)
        self._assert_all_configs_present(candidate)

    def test_provider_compare_candidates(self):
        response = self._post_compare_candidates(object_type="provider", object_id=self.provider.id)

        self.assertEqual(response.status_code, HTTP_200_OK)
        candidates = response.json()
        self.assertEqual(len(candidates), 2)

        target = self._candidate_by_leaf_id(candidates, self.provider.id)
        candidate = self._candidate_by_leaf_id(candidates, self.provider_2.id)

        self.assertEqual(target["objects"], [{"id": self.provider.id, "type": "provider", "name": self.provider.name}])
        self.assertEqual(
            candidate["objects"],
            [{"id": self.provider_2.id, "type": "provider", "name": self.provider_2.name}],
        )
        self._assert_config_metadata(target)
        self._assert_config_metadata(candidate)
        self._assert_all_configs_present(target)
        self._assert_all_configs_present(candidate)

    def test_host_compare_candidates(self):
        response = self._post_compare_candidates(object_type="host", object_id=self.host_1.id)

        self.assertEqual(response.status_code, HTTP_200_OK)
        candidates = response.json()
        self.assertEqual(len(candidates), 2)

        target = self._candidate_by_leaf_id(candidates, self.host_1.id)
        candidate = self._candidate_by_leaf_id(candidates, self.host_2.id)

        self.assertEqual(
            target["objects"],
            [
                {"id": self.provider.id, "type": "provider", "name": self.provider.name},
                {"id": self.host_1.id, "type": "host", "name": self.host_1.fqdn},
            ],
        )
        self.assertEqual(
            candidate["objects"],
            [
                {"id": self.provider.id, "type": "provider", "name": self.provider.name},
                {"id": self.host_2.id, "type": "host", "name": self.host_2.fqdn},
            ],
        )
        self._assert_config_metadata(target)
        self._assert_config_metadata(candidate)
        self._assert_all_configs_present(target)
        self._assert_all_configs_present(candidate)

    # for now both `config-group` and `config_host_group` supported as /compare-candidates/ request param
    @parametrize("object_type", [ADCMHostGroupType.CONFIG.value, "config_host_group"])
    def test_config_group_compare_candidates(self, object_type: str) -> None:
        response = self._post_compare_candidates(object_type=object_type, object_id=self.group_1.id)

        self.assertEqual(response.status_code, HTTP_200_OK)
        candidates = response.json()
        self.assertEqual(len(candidates), 2)

        target = self._candidate_by_leaf_id(candidates, self.group_1.id)
        candidate = self._candidate_by_leaf_id(candidates, self.group_1b.id)

        self.assertEqual(
            target["objects"],
            [
                {"id": self.cluster_1.id, "type": "cluster", "name": self.cluster_1.name},
                {"id": self.group_1.id, "type": "config_host_group", "name": self.group_1.name},
            ],
        )
        self.assertEqual(
            candidate["objects"],
            [
                {"id": self.cluster_1b.id, "type": "cluster", "name": self.cluster_1b.name},
                {"id": self.group_1b.id, "type": "config_host_group", "name": self.group_1b.name},
            ],
        )
        self._assert_config_metadata(target)
        self._assert_config_metadata(candidate)
        self._assert_all_configs_present(target)
        self._assert_all_configs_present(candidate)

    def test_cluster_candidates_filtered_by_view_permission(self):
        user = self.uc.create_user(username="limited_user", password="limited_user")
        assign_perm(VIEW_CLUSTER_PERM, user, self.cluster_1b)
        assign_perm(VIEW_OBJECT_CONFIG_PERM, user, self.cluster_1b.config)

        config_service = self.container.get(ConfigService)
        candidates = config_service.retrieve_compare_candidates(target=to_compare_target(self.cluster_1))
        visible = filter_compare_candidates_by_visible(candidates=candidates, object_=self.cluster_1, user=user)

        self.assertEqual({candidate.objects[-1]["id"] for candidate in visible}, {self.cluster_1b.id})

    def test_cluster_candidates_hidden_without_objectconfig_permission(self):
        user = self.uc.create_user(username="view_only_user", password="view_only_user")
        assign_perm(VIEW_CLUSTER_PERM, user, self.cluster_1b)

        config_service = self.container.get(ConfigService)
        candidates = config_service.retrieve_compare_candidates(target=to_compare_target(self.cluster_1))
        visible = filter_compare_candidates_by_visible(candidates=candidates, object_=self.cluster_1, user=user)

        self.assertEqual(visible, [])

    def test_cluster_candidates_with_different_permissions(self):
        username, password = "new_user", "new_user" * 2
        user = self.uc.create_user(username=username, password=password)
        self.client.login(username=username, password=password)
        # must not be visible for user
        self.uc.add_cluster(bundle=self.bundle_1, name="third_cluster")

        with self.subTest("No permissions"):
            # empty result without `view_object` permission
            response = self._post_compare_candidates(object_type="cluster", object_id=self.cluster_1.id)
            self.assertEqual(response.status_code, HTTP_200_OK, response.json())
            self.assertEqual(response.json(), [], response.json())

        with (
            self.subTest("Only view perms on self"),
            self.grant_permissions(to=user, on=[self.cluster_1], role_name="Manage cluster Maintenance mode"),
        ):
            # empty result without `view_config` permission
            response = self._post_compare_candidates(object_type="cluster", object_id=self.cluster_1.id)
            self.assertEqual(response.status_code, HTTP_200_OK, response.json())
            self.assertEqual(response.json(), [], response.json())

        with (
            self.subTest("Full perms on self"),
            self.grant_permissions(to=user, on=[self.cluster_1], role_name="Cluster Administrator"),
        ):
            # only the request's object is visible, so only its configs are returned
            response = self._post_compare_candidates(object_type="cluster", object_id=self.cluster_1.id)
            self.assertEqual(response.status_code, HTTP_200_OK, response.json())
            (candidate,) = response.json()
            self.assertEqual(
                candidate["objects"], [{"id": self.cluster_1.id, "type": "cluster", "name": self.cluster_1.name}]
            )
            self._assert_all_configs_present(candidate)

        with (
            self.subTest("Full perms on self, no config perms on second"),
            self.grant_permissions(to=user, on=[self.cluster_1], role_name="Cluster Administrator"),
            self.grant_permissions(to=user, on=[self.cluster_1b], role_name="Manage cluster Maintenance mode"),
        ):
            # only objects with `view config` permissions are shown
            response = self._post_compare_candidates(object_type="cluster", object_id=self.cluster_1.id)
            self.assertEqual(response.status_code, HTTP_200_OK, response.json())
            (candidate,) = response.json()
            self.assertEqual(
                candidate["objects"], [{"id": self.cluster_1.id, "type": "cluster", "name": self.cluster_1.name}]
            )
            self._assert_all_configs_present(candidate)

        with (
            self.subTest("Full perms on both clusters"),
            self.grant_permissions(to=user, on=[self.cluster_1, self.cluster_1b], role_name="Cluster Administrator"),
        ):
            response = self._post_compare_candidates(object_type="cluster", object_id=self.cluster_1.id)
            self.assertEqual(response.status_code, HTTP_200_OK, response.json())
            candidates = response.json()
            self.assertEqual(len(candidates), 2)

            target = self._candidate_by_leaf_id(candidates, self.cluster_1.id)
            candidate = self._candidate_by_leaf_id(candidates, self.cluster_1b.id)

            self.assertEqual(
                target["objects"],
                [{"id": self.cluster_1.id, "type": "cluster", "name": self.cluster_1.name}],
            )
            self.assertEqual(
                candidate["objects"],
                [{"id": self.cluster_1b.id, "type": "cluster", "name": self.cluster_1b.name}],
            )
            self._assert_all_configs_present(target)
            self._assert_all_configs_present(candidate)
