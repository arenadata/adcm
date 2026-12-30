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

from collections.abc import Iterable
from operator import attrgetter, itemgetter
from typing import NamedTuple, TypeAlias

from cm.converters import orm_object_to_core_type
from cm.models import Cluster, Component, ConfigHostGroup, ConfigLog, Host, Provider, Service
from rest_framework.response import Response
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_409_CONFLICT,
)
from tests.client import WithID
from tests.suites import SETUP_WITH_RBAC, ADCMDjangoAPISuite

CONFIG_GROUPS = "config-groups"
HOST_CANDIDATES = "host-candidates"

ObjectWithCHG: TypeAlias = Cluster | Service | Component | Provider


class BaseClusterCHGTestCase(ADCMDjangoAPISuite):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.cluster_1_host_group = cls.uc.add_config_host_group(
            owner=cls.cluster_1, name="config_host_group", description="test description"
        )
        cls.host_fqdn = "host"
        cls.host = cls.uc.add_host(provider=cls.provider, fqdn=cls.host_fqdn, cluster=cls.cluster_1)
        cls.cluster_1_host_group.hosts.add(cls.host)
        cls.new_host_fqdn = "new_host"
        cls.new_host = cls.uc.add_host(provider=cls.provider, fqdn=cls.new_host_fqdn, cluster=cls.cluster_1)

        cls.service_1, *_ = cls.uc.add_services_to_cluster(names=["service_1"], cluster=cls.cluster_1)
        cls.service_2, *_ = cls.uc.add_services_to_cluster(names=["service_2"], cluster=cls.cluster_1)
        cls.test_user_credentials = {"username": "test_user_username", "password": "test_user_password"}
        cls.test_user = cls.uc.create_user(**cls.test_user_credentials)


class BaseServiceCHGTestCase(BaseClusterCHGTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.service_1_host_group = cls.uc.add_config_host_group(owner=cls.service_1, name="service_1_config_host_group")
        cls.service_2_host_group = cls.uc.add_config_host_group(owner=cls.service_2, name="service_2_config_host_group")
        cls.service_1_host_group.hosts.add(cls.host)
        cls.host_for_service = cls.uc.add_host(provider=cls.provider, fqdn="host_for_service", cluster=cls.cluster_1)
        cls.host_in_cluster = cls.uc.add_host(provider=cls.provider, fqdn="host_in_cluster", cluster=cls.cluster_1)

        cls.component_1 = Component.objects.get(service=cls.service_1, prototype__name="component_1")
        cls.component_2 = Component.objects.get(service=cls.service_1, prototype__name="component_2")
        cls.uc.set_hostcomponent(
            cluster=cls.cluster_1, entries=[(cls.host, cls.component_1), (cls.host_for_service, cls.component_1)]
        )
        cls.service_1_host_group.hosts.add(cls.host)


class TestCHGNaming(BaseServiceCHGTestCase):
    def test_create_group_with_same_name_for_different_entities_of_same_type_success(self) -> None:
        service_2, *_ = self.uc.add_services_to_cluster(names=["service_1_clone"], cluster=self.cluster_1)
        component_of_service_2 = Component.objects.get(service=service_2, prototype__name=self.component_1.name)

        with self.subTest("Cluster"):
            self.assertEqual(ConfigHostGroup.objects.filter(name=self.cluster_1_host_group.name).count(), 1)

            response = self.client.v2[self.cluster_2, CONFIG_GROUPS].post(
                data={"name": self.cluster_1_host_group.name, "description": "group-config-new"},
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            self.assertEqual(ConfigHostGroup.objects.filter(name=self.cluster_1_host_group.name).count(), 2)

        with self.subTest("Service"):
            self.assertEqual(ConfigHostGroup.objects.filter(name=self.service_1_host_group.name).count(), 1)

            response = self.client.v2[service_2, CONFIG_GROUPS].post(
                data={"name": self.service_1_host_group.name, "description": "group-config-new"}
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            self.assertEqual(ConfigHostGroup.objects.filter(name=self.service_1_host_group.name).count(), 2)

        with self.subTest("Component"):
            name = "component_group"
            self.assertEqual(ConfigHostGroup.objects.filter(name=name).count(), 0)

            response = self.client.v2[component_of_service_2, CONFIG_GROUPS].post(
                data={"name": name, "description": "group-config-new"}
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            self.assertEqual(ConfigHostGroup.objects.filter(name=name).count(), 1)

            response = self.client.v2[self.component_1, CONFIG_GROUPS].post(
                data={"name": name, "description": "group-config-new"}
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            self.assertEqual(ConfigHostGroup.objects.filter(name=name).count(), 2)


class TestClusterCHG(BaseClusterCHGTestCase):
    suite_setup = SETUP_WITH_RBAC

    def test_list_success(self):
        response = self.client.v2[self.cluster_1, CONFIG_GROUPS].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["results"][0]["id"], self.cluster_1_host_group.pk)

    def test_retrieve_success(self):
        response = self.client.v2[self.cluster_1_host_group].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.json()["id"], self.cluster_1_host_group.pk)

    def test_create_success(self):
        response = self.client.v2[self.cluster_1, CONFIG_GROUPS].post(
            data={"name": "group-config-new", "description": "group-config-new"}
        )

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertEqual(response.json()["name"], "group-config-new")

    def test_create_no_permissions_fail(self):
        initial_host_group_ids = set(ConfigHostGroup.objects.values_list("id", flat=True))

        user_password = "user_password"
        user_with_view_rights = self.create_user(username="user_with_view_rights", password=user_password)
        with self.grant_permissions(
            to=user_with_view_rights, on=self.cluster_1, role_name="View cluster configurations"
        ):
            self.client.login(username=user_with_view_rights.username, password=user_password)

            response = self.client.v2[self.cluster_1_host_group].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

            response = self.client.v2[self.cluster_1, CONFIG_GROUPS].post(
                data={"name": "group-config-new", "description": "group-config-new"},
            )

        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)
        self.assertSetEqual(initial_host_group_ids, set(ConfigHostGroup.objects.values_list("id", flat=True)))

    def test_delete_success(self):
        response = self.client.v2[self.cluster_1_host_group].delete()

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

    def test_list_hosts_success(self):
        response = self.client.v2[self.cluster_1_host_group, "hosts"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)

    def test_add_host_success(self):
        response = self.client.v2[self.cluster_1_host_group, "hosts"].post(data={"hostId": self.new_host.pk})

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertDictEqual(response.json(), {"id": self.new_host.id, "name": "new_host"})

    def test_add_host_from_another_config_host_group_fail(self):
        new_host_group = self.uc.add_config_host_group(owner=self.cluster_1, name="new_config_host_group")

        response = self.client.v2[new_host_group, "hosts"].post(data={"hostId": self.host.pk})

        self.assertEqual(response.status_code, HTTP_409_CONFLICT)
        self.assertDictEqual(
            response.json(),
            {
                "code": "GROUP_CONFIG_HOST_ERROR",
                "desc": (
                    "host is not available for this object, or host already is a member of another group of this object"
                ),
                "level": "error",
            },
        )

    def test_host_candidates(self):
        with self.subTest("Group"):
            response = self.client.v2[self.cluster_1_host_group, "host-candidates"].get()

            self.assertEqual(response.status_code, HTTP_200_OK)
            self.assertEqual(len(response.json()), 1)
            self.assertEqual(response.json()[0]["name"], self.new_host.name)

        with self.subTest("Own Group"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS, "host-candidates"].get()

            self.assertEqual(response.status_code, HTTP_200_OK)
            self.assertEqual(len(response.json()), 1)
            self.assertEqual(response.json()[0]["name"], self.new_host.name)

        new_host = self.uc.add_host(provider=self.provider, fqdn="new-host", cluster=self.cluster_1)
        response = self.client.v2[self.cluster_1_host_group, "hosts"].post(data={"hostId": self.new_host.pk})
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        with self.subTest("Own Group When One Added To Group"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS, "host-candidates"].get()

            self.assertEqual(response.status_code, HTTP_200_OK)
            self.assertEqual(len(response.json()), 1)
            self.assertEqual(response.json()[0]["name"], new_host.name)

    def test_host_candidates_natural_ordering(self):
        """ADCM-8513: config-group host candidates are sorted by name in natural (numeric) order."""
        for fqdn in ("host-10", "host-2", "host-20", "host-1"):
            self.uc.add_host(provider=self.provider, fqdn=fqdn, cluster=self.cluster_1)

        expected_names = ["host-1", "host-2", "host-10", "host-20"]

        with self.subTest("Own group"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS, "host-candidates"].get()

            self.assertEqual(response.status_code, HTTP_200_OK)
            self.assertListEqual(
                [entry["name"] for entry in response.json() if entry["name"] in set(expected_names)],
                expected_names,
            )

        with self.subTest("Group"):
            response = self.client.v2[self.cluster_1_host_group, "host-candidates"].get()

            self.assertEqual(response.status_code, HTTP_200_OK)
            self.assertListEqual(
                [entry["name"] for entry in response.json() if entry["name"] in set(expected_names)],
                expected_names,
            )

    def test_hosts_natural_ordering(self):
        """ADCM-8513: config-group hosts are sorted by name in natural (numeric) order."""
        for fqdn in ("host-10", "host-2", "host-20", "host-1"):
            host = self.uc.add_host(provider=self.provider, fqdn=fqdn, cluster=self.cluster_1)
            self.cluster_1_host_group.hosts.add(host)

        response = self.client.v2[self.cluster_1_host_group, "hosts"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertListEqual(
            [entry["name"] for entry in response.json() if entry["name"] in {"host-1", "host-2", "host-10", "host-20"}],
            ["host-1", "host-2", "host-10", "host-20"],
        )

    def test_delete_host_success(self):
        response = self.client.v2[self.cluster_1_host_group, "hosts", self.host].delete()

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)
        self.assertEqual(self.host, Host.objects.get(id=self.host.pk))
        self.assertNotIn(self.host, self.cluster_1_host_group.hosts.all())

    def test_adcm_5199_config_description_inheritance(self):
        config_data = {
            "config": {
                "activatable_group": {"integer": 500},
                "boolean": False,
                "group": {"float": 2.7},
                "list": ["value1", "value23", "value32", "value44"],
                "variant_not_strict": "value55",
            },
            "adcmMeta": {"/activatable_group": {"isActive": False}},
            "description": "new description",
        }

        response = self.client.v2[self.cluster_1, CONFIG_GROUPS].post(
            data={"name": "Test group config", "description": ""}
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        host_group = ConfigHostGroup.objects.get(pk=response.json()["id"])
        self.assertEqual(ConfigLog.objects.get(pk=host_group.config.current).description, "init")

        response = self.client.v2[self.cluster_1, "configs"].post(data=config_data)
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        host_group.refresh_from_db()
        self.assertEqual(ConfigLog.objects.get(pk=host_group.config.current).description, config_data["description"])

    def test_permissions_another_model_role_list_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=[], role_name="View any object configuration"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS].get()

            self.assertEqual(response.status_code, HTTP_200_OK)

    def test_permissions_another_object_role_list_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.cluster_1, role_name="Cluster Administrator"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS].get()

            self.assertEqual(response.status_code, HTTP_200_OK)

    def test_permissions_another_object_role_create_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.cluster_1, role_name="Cluster Administrator"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS].post(
                data={"name": "group-config-new", "description": "group-config-new"}
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)

    def test_permissions_another_object_role_create_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS].post(data={})

            self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_another_object_role_retrieve_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.cluster_1_host_group].get()

            self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_another_object_role_list_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS].get()

            self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)


class TestServiceCHG(BaseServiceCHGTestCase):
    suite_setup = SETUP_WITH_RBAC

    def test_list_success(self):
        response = self.client.v2[self.service_1, CONFIG_GROUPS].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["results"][0]["id"], self.service_1_host_group.pk)

    def test_retrieve_success(self):
        response = self.client.v2[self.service_1_host_group].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.json()["id"], self.service_1_host_group.pk)

    def test_create_success(self):
        response = self.client.v2[self.service_1, CONFIG_GROUPS].post(
            data={"name": "service-group-config-new", "description": "service-group-config-new"},
        )

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertEqual(response.json()["name"], "service-group-config-new")

    def test_adcm_5285_create_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.service_1, CONFIG_GROUPS].post(
                data={"name": "service-group-config-new", "description": "service-group-config-new"},
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            self.assertEqual(response.json()["name"], "service-group-config-new")

    def test_create_no_permissions_fail(self):
        initial_host_group_ids = set(ConfigHostGroup.objects.values_list("id", flat=True))

        user_password = "user_password"
        user_with_view_rights = self.create_user(username="user_with_view_rights", password=user_password)
        with self.grant_permissions(
            to=user_with_view_rights, on=self.service_1, role_name="View service configurations"
        ):
            self.client.login(username=user_with_view_rights.username, password=user_password)

            response = self.client.v2[self.service_1_host_group].get()

            self.assertEqual(response.status_code, HTTP_200_OK)

            response = self.client.v2[self.service_1, CONFIG_GROUPS].post(
                data={"name": "group-config-new", "description": "group-config-new"},
            )

        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)
        self.assertSetEqual(initial_host_group_ids, set(ConfigHostGroup.objects.values_list("id", flat=True)))

    def test_adcm_5285_edit_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.service_1, CONFIG_GROUPS].post(
                data={"name": "service-group-config-new", "description": "service-group-config-new"},
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)

            host_group = ConfigHostGroup.objects.get(pk=response.json()["id"])

            new_config = {
                "config": {
                    "group": {"password": "newpassword"},
                    "activatable_group": {"text": "new text"},
                    "string": "new string",
                },
                "adcmMeta": {
                    "/activatable_group": {"isActive": True, "isSynchronized": False},
                    "/activatable_group/text": {"isSynchronized": False},
                    "/group/password": {"isSynchronized": False},
                    "/string": {"isSynchronized": False},
                },
                "description": "new config",
            }

            response = self.client.v2[host_group, "configs"].post(data=new_config)

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            self.assertEqual(response.json()["description"], "new config")

    def test_delete_success(self):
        response = self.client.v2[self.service_1_host_group].delete()

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

        response = self.client.v2[self.service_1_host_group].get()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_adcm_5285_delete_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.service_1_host_group].delete()
            self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

            response = self.client.v2[self.service_1_host_group].get()
            self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_list_hosts_success(self):
        response = self.client.v2[self.service_1_host_group, "hosts"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["name"], self.host.name)

    def test_add_host_success(self):
        response = self.client.v2[self.service_1_host_group, "hosts"].post(data={"hostId": self.host_for_service.pk})

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertDictEqual(response.json(), {"id": self.host_for_service.id, "name": self.host_for_service.name})

    def test_add_not_mapped_host_fail(self):
        initial_hosts_count = self.service_1_host_group.hosts.count()

        response = self.client.v2[self.service_1_host_group, "hosts"].post(data={"hostId": self.host_in_cluster.pk})

        self.assertEqual(response.status_code, HTTP_409_CONFLICT)
        self.assertDictEqual(
            response.json(),
            {
                "code": "GROUP_CONFIG_HOST_ERROR",
                "level": "error",
                "desc": "host is not available for this object, "
                "or host already is a member of another group of this object",
            },
        )
        self.assertEqual(self.service_1_host_group.hosts.count(), initial_hosts_count)

    def test_delete_host_success(self):
        response = self.client.v2[self.service_1_host_group, "hosts", self.host].delete()

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)
        self.assertEqual(self.host, Host.objects.get(id=self.host.pk))
        self.assertIn(self.host, self.cluster_1_host_group.hosts.all())
        self.assertNotIn(self.host, self.service_1_host_group.hosts.all())

    def test_host_candidates_success(self):
        response = self.client.v2[self.service_1_host_group, "host-candidates"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["name"], self.host_for_service.name)

    def test_adcm_5199_config_description_inheritance(self):
        config_data = {
            "config": {
                "group": {"password": "new_password"},
                "activatable_group": {"text": "new_text"},
                "string": "new_string",
            },
            "adcmMeta": {"/activatable_group": {"isActive": True}},
            "description": "new config description",
        }

        response = self.client.v2[self.service_1, CONFIG_GROUPS].post(
            data={"name": "Test group config", "description": ""}
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        host_group = ConfigHostGroup.objects.get(pk=response.json()["id"])
        self.assertEqual(ConfigLog.objects.get(pk=host_group.config.current).description, "init")

        response = self.client.v2[self.service_1, "configs"].post(data=config_data)
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        host_group.refresh_from_db()
        self.assertEqual(ConfigLog.objects.get(pk=host_group.config.current).description, config_data["description"])

    def test_permissions_another_model_role_list_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=[], role_name="View any object configuration"):
            response = self.client.v2[self.service_1, CONFIG_GROUPS].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

    def test_permissions_another_object_role_list_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.cluster_1, role_name="Cluster Administrator"):
            response = self.client.v2[self.service_1, CONFIG_GROUPS].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

    def test_permissions_another_object_role_create_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.cluster_1, role_name="Cluster Administrator"):
            response = self.client.v2[self.service_2, CONFIG_GROUPS].post(
                data={"name": "service-group-config-new", "description": "service-group-config-new"},
            )
            self.assertEqual(response.status_code, HTTP_201_CREATED)

    def test_permissions_another_object_role_retrieve_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(
            to=self.test_user, on=self.service_2, role_name="Service Action: action_1_service_2"
        ):
            with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
                response = self.client.v2[self.service_2, CONFIG_GROUPS].post(data={})
                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_another_object_role_create_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(
            to=self.test_user, on=self.service_2, role_name="Service Action: action_1_service_2"
        ):
            with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
                response = self.client.v2[self.service_2, CONFIG_GROUPS].post(data={})
                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_another_object_role_list_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(
            to=self.test_user, on=self.service_2, role_name="Service Action: action_1_service_2"
        ):
            with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
                response = self.client.v2[self.service_2, CONFIG_GROUPS].get()

                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)


class TestComponentCHG(BaseServiceCHGTestCase):
    suite_setup = SETUP_WITH_RBAC

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.component_1_host_group = cls.uc.add_config_host_group(
            owner=cls.component_1, name="component_1_config_host_group"
        )
        cls.component_2_host_group = cls.uc.add_config_host_group(
            owner=cls.component_2, name="component_2_config_host_group"
        )

        cls.host_for_component = cls.uc.add_host(
            provider=cls.provider, fqdn="host_for_component", cluster=cls.cluster_1
        )
        cls.uc.set_hostcomponent(
            cluster=cls.cluster_1, entries=[(cls.host, cls.component_1), (cls.host_for_component, cls.component_1)]
        )
        cls.component_1_host_group.hosts.add(cls.host)

    def test_list_success(self):
        response = self.client.v2[self.component_1, CONFIG_GROUPS].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["results"][0]["id"], self.component_1_host_group.pk)

    def test_retrieve_success(self):
        response = self.client.v2[self.component_1_host_group].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.json()["id"], self.component_1_host_group.pk)

    def test_create_success(self):
        response = self.client.v2[self.component_1, CONFIG_GROUPS].post(
            data={"name": "component-group-config-new", "description": "component-group-config-new"},
        )

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertEqual(response.json()["name"], "component-group-config-new")

    def test_adcm_5285_create_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.component_1, CONFIG_GROUPS].post(
                data={"name": "component-group-config-new", "description": "component-group-config-new"},
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            self.assertEqual(response.json()["name"], "component-group-config-new")

    def test_create_no_permissions_fail(self):
        initial_host_group_ids = set(ConfigHostGroup.objects.values_list("id", flat=True))

        user_password = "user_password"
        user_with_view_rights = self.create_user(username="user_with_view_rights", password=user_password)
        with self.grant_permissions(
            to=user_with_view_rights, on=self.component_1, role_name="View component configurations"
        ):
            self.client.login(username=user_with_view_rights.username, password=user_password)

            response = self.client.v2[self.component_1_host_group].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

            response = self.client.v2[self.component_1, CONFIG_GROUPS].post(
                data={"name": "group-config-new", "description": "group-config-new"},
            )

        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)
        self.assertSetEqual(initial_host_group_ids, set(ConfigHostGroup.objects.values_list("id", flat=True)))

    def test_adcm_5285_edit_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.component_1, CONFIG_GROUPS].post(
                data={"name": "component-group-config-new", "description": "component-group-config-new"},
            )

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            host_group = ConfigHostGroup.objects.get(pk=response.json()["id"])

            new_config = {
                "config": {
                    "group": {"file": "new content"},
                    "activatable_group": {"secretfile": "new content"},
                    "secrettext": "new secrettext",
                },
                "adcmMeta": {
                    "/activatable_group": {"isActive": True, "isSynchronized": False},
                    "/activatable_group/secretfile": {"isSynchronized": False},
                    "/group/file": {"isSynchronized": False},
                    "/secrettext": {"isSynchronized": False},
                },
                "description": "new config",
            }

            response = self.client.v2[host_group, "configs"].post(data=new_config)

            self.assertEqual(response.status_code, HTTP_201_CREATED)
            self.assertEqual(response.json()["description"], "new config")

    def test_delete_success(self):
        response = self.client.v2[self.component_1_host_group].delete()
        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

        response = self.client.v2[self.component_1_host_group].get()
        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_adcm_5285_delete_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.service_1, role_name="Service Administrator"):
            response = self.client.v2[self.component_1_host_group].delete()
            self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

            response = self.client.v2[self.component_1_host_group].get()
            self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_list_hosts(self):
        response = self.client.v2[self.component_1_host_group, "hosts"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["name"], self.host.name)

    def test_add_host_config_host_group_not_found_fail(self):
        non_existing_id = self.component_1_host_group.pk + 1000
        response = self.client.v2[self.component_1, CONFIG_GROUPS, non_existing_id, "hosts"].post(
            data={"hostId": self.host_for_component.pk},
        )

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_add_host_success(self):
        response = self.client.v2[self.component_1_host_group, "hosts"].post(
            data={"hostId": self.host_for_component.pk}
        )

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertDictEqual(
            d1=response.json(), d2={"id": self.host_for_component.pk, "name": self.host_for_component.name}
        )

    def test_list_host_candidates_success(self):
        response = self.client.v2[self.component_1_host_group, "host-candidates"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["name"], self.host_for_component.name)

    def test_delete_host_success(self):
        response = self.client.v2[self.component_1_host_group, "hosts", self.host].delete()

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)
        self.assertEqual(self.host, Host.objects.get(id=self.host.pk))
        self.assertIn(self.host, self.cluster_1_host_group.hosts.all())
        self.assertIn(self.host, self.service_1_host_group.hosts.all())
        self.assertNotIn(self.host, self.component_1_host_group.hosts.all())

    def test_adcm_5199_config_description_inheritance(self):
        config_data = {
            "config": {
                "group": {"file": "new_content"},
                "activatable_group": {"secretfile": "new_content"},
                "secrettext": "new_secrettext",
            },
            "adcmMeta": {"/activatable_group": {"isActive": True}},
            "description": "New description",
        }

        response = self.client.v2[self.component_1, CONFIG_GROUPS].post(
            data={"name": "Test group config", "description": ""}
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        host_group = ConfigHostGroup.objects.get(pk=response.json()["id"])
        self.assertEqual(ConfigLog.objects.get(pk=host_group.config.current).description, "init")

        response = self.client.v2[self.component_1, "configs"].post(data=config_data)
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        host_group.refresh_from_db()
        self.assertEqual(ConfigLog.objects.get(pk=host_group.config.current).description, config_data["description"])

    def test_permissions_another_model_role_list_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=[], role_name="View any object configuration"):
            response = self.client.v2[self.component_1, CONFIG_GROUPS].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

    def test_permissions_another_object_role_list_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.cluster_1, role_name="Cluster Administrator"):
            response = self.client.v2[self.component_1, CONFIG_GROUPS].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

    def test_permissions_another_object_role_create_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(
            to=self.test_user, on=self.component_2, role_name="Component Action: action_1_comp_2"
        ):
            with self.grant_permissions(
                to=self.test_user, on=self.component_1, role_name="View component configurations"
            ):
                response = self.client.v2[self.component_2, CONFIG_GROUPS].post(data={})
                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_another_object_role_retrieve_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(
            to=self.test_user, on=self.component_2, role_name="Component Action: action_1_comp_2"
        ):
            with self.grant_permissions(
                to=self.test_user, on=self.component_1, role_name="View component configurations"
            ):
                response = self.client.v2[self.component_2_host_group].get()
                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_another_object_role_list_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(
            to=self.test_user, on=self.component_2, role_name="Component Action: action_1_comp_2"
        ):
            with self.grant_permissions(
                to=self.test_user, on=self.component_1, role_name="View component configurations"
            ):
                response = self.client.v2[self.component_2, CONFIG_GROUPS].get()

                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_adcm_5967_move_host_in_context_of_one_service(self):
        self.assertEqual(self.component_1_host_group.hosts.count(), 1)
        self.assertEqual(self.service_1_host_group.hosts.count(), 1)

        self.uc.set_hostcomponent(
            cluster=self.cluster_1, entries=[(self.host_for_component, self.component_1), (self.host, self.component_2)]
        )

        self.assertEqual(self.component_1_host_group.hosts.count(), 0)
        self.assertEqual(self.service_1_host_group.hosts.count(), 1)
        self.assertListEqual(list(self.service_1_host_group.hosts.all()), [self.host])

    def test_adcm_5967_remove_host_from_service(self):
        self.assertEqual(self.component_1_host_group.hosts.count(), 1)
        self.assertEqual(self.service_1_host_group.hosts.count(), 1)

        self.uc.set_hostcomponent(
            cluster=self.cluster_1,
            entries=[(self.host_for_component, self.component_1), (self.host_for_component, self.component_2)],
        )

        self.assertEqual(self.component_1_host_group.hosts.count(), 0)
        self.assertEqual(self.service_1_host_group.hosts.count(), 0)


class TestProviderCHG(ADCMDjangoAPISuite):
    suite_setup = SETUP_WITH_RBAC

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.host = cls.uc.add_host(provider=cls.provider, fqdn="host")
        cls.new_host = cls.uc.add_host(provider=cls.provider, fqdn="new-host")
        cls.host_group = cls.uc.add_config_host_group(owner=cls.provider, name="config_host_group")
        cls.host_group.hosts.add(cls.host)
        cls.test_user_credentials = {"username": "test_user_username", "password": "test_user_password"}
        cls.test_user = cls.uc.create_user(**cls.test_user_credentials)

    def test_list_success(self):
        response = self.client.v2[self.provider, CONFIG_GROUPS].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(
            response.json()["results"],
            [
                {
                    "description": "",
                    "hosts": [{"id": self.host.id, "name": "host"}],
                    "id": self.host_group.id,
                    "name": "config_host_group",
                }
            ],
        )

    def test_retrieve_success(self):
        response = self.client.v2[self.host_group].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertDictEqual(
            response.json(),
            {
                "description": "",
                "hosts": [{"id": self.host.id, "name": "host"}],
                "id": self.host_group.id,
                "name": "config_host_group",
            },
        )

    def test_create_success(self):
        response = self.client.v2[self.provider, CONFIG_GROUPS].post(
            data={"name": "group-config-new", "description": "group config new"}
        )

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertDictEqual(
            response.json(),
            {
                "description": "group config new",
                "hosts": [],
                "id": ConfigHostGroup.objects.last().id,
                "name": "group-config-new",
            },
        )

    def test_create_without_config_fail(self):
        provider_no_config_bundle_path = self.test_bundles_dir / "provider_no_config"
        provider_no_config_bundle = self.uc.upload_bundle(provider_no_config_bundle_path)
        provider_no_config = self.uc.add_provider(bundle=provider_no_config_bundle, name="provider_no_config")

        initial_host_groups_count = ConfigHostGroup.objects.count()

        response = self.client.v2[provider_no_config, CONFIG_GROUPS].post(
            data={"name": "group-config-new", "description": "group config new"},
        )

        self.assertEqual(response.status_code, HTTP_409_CONFLICT)
        self.assertEqual(ConfigHostGroup.objects.count(), initial_host_groups_count)

    def test_create_no_permissions_fail(self):
        initial_host_group_ids = set(ConfigHostGroup.objects.values_list("id", flat=True))

        user_password = "user_password"
        user_with_view_rights = self.create_user(username="user_with_view_rights", password=user_password)
        with self.grant_permissions(
            to=user_with_view_rights, on=self.provider, role_name="View provider configurations"
        ):
            self.client.login(username=user_with_view_rights.username, password=user_password)

            response = self.client.v2[self.host_group].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

            response = self.client.v2[self.provider, CONFIG_GROUPS].post(
                data={"name": "group-config-new", "description": "group-config-new"},
            )

        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)
        self.assertSetEqual(initial_host_group_ids, set(ConfigHostGroup.objects.values_list("id", flat=True)))

    def test_delete_success(self):
        response = self.client.v2[self.host_group].delete()

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

    def test_list_hosts_success(self):
        response = self.client.v2[self.host_group, "hosts"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertListEqual(response.json(), [{"id": self.host.id, "name": "host"}])

    def test_add_host_success(self):
        response = self.client.v2[self.host_group, "hosts"].post(data={"hostId": self.new_host.pk})

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertDictEqual(response.json(), {"id": self.new_host.id, "name": "new-host"})

    def test_add_self_host_fail(self):
        response = self.client.v2[self.host_group, "hosts"].post(data={"hostId": self.host.pk})

        self.assertEqual(response.status_code, HTTP_409_CONFLICT)
        self.assertDictEqual(
            response.json(),
            {
                "code": "GROUP_CONFIG_HOST_EXISTS",
                "desc": "the host is already a member of this group ",
                "level": "error",
            },
        )

    def test_host_candidates(self):
        response = self.client.v2[self.host_group, "host-candidates"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertListEqual(response.json(), [{"id": self.new_host.id, "name": "new-host"}])

    def test_delete_host_success(self):
        response = self.client.v2[self.host_group, "hosts", self.host].delete()

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)
        self.assertNotIn(self.host, self.host_group.hosts.all())

    def test_adcm_5199_config_description_inheritance(self):
        config_data = {
            "config": {
                "group": {"map": {"integer_key": "99", "string_key": "new_string"}},
                "activatable_group": {
                    "secretmap": {
                        "integer_key": "101",
                        "string_key": "new-string",
                    }
                },
                "json": '{"key": "value", "new key": "new value"}',
            },
            "adcmMeta": {"/activatable_group": {"isActive": True}},
            "description": "brand new config",
        }

        response = self.client.v2[self.provider, CONFIG_GROUPS].post(
            data={"name": "Test group config", "description": ""}
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        host_group = ConfigHostGroup.objects.get(pk=response.json()["id"])
        self.assertEqual(ConfigLog.objects.get(pk=host_group.config.current).description, "init")

        response = self.client.v2[self.provider, "configs"].post(data=config_data)
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        host_group.refresh_from_db()
        self.assertEqual(ConfigLog.objects.get(pk=host_group.config.current).description, config_data["description"])

    def test_permissions_another_model_role_list_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=[], role_name="View any object configuration"):
            response = self.client.v2[self.provider, CONFIG_GROUPS].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

    def test_permissions_another_object_role_list_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.provider, role_name="Provider Administrator"):
            response = self.client.v2[self.provider, CONFIG_GROUPS].get()
            self.assertEqual(response.status_code, HTTP_200_OK)

    def test_permissions_another_object_role_create_success(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.provider, role_name="Provider Administrator"):
            response = self.client.v2[self.host_group, "hosts"].post(data={"hostId": self.new_host.pk})

            self.assertEqual(response.status_code, HTTP_201_CREATED)

    def test_permissions_provider_another_object_role_create_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.provider, role_name="Provider Action: provider_action"):
            with self.grant_permissions(to=self.test_user, on=self.host, role_name="Manage Maintenance mode"):
                response = self.client.v2[self.host_group].get()
                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_provider_another_object_role_retrieve_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.provider, role_name="Provider Action: provider_action"):
            with self.grant_permissions(to=self.test_user, on=self.host, role_name="Manage Maintenance mode"):
                response = self.client.v2[self.host_group].get()
                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_provider_another_object_role_list_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.provider, role_name="Provider Action: provider_action"):
            with self.grant_permissions(to=self.test_user, on=self.host, role_name="Manage Maintenance mode"):
                response = self.client.v2[self.provider, CONFIG_GROUPS].get()

                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_cluster_another_object_role_create_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.cluster_1, role_name="Map hosts"):
            with self.grant_permissions(to=self.test_user, on=self.host, role_name="Manage Maintenance mode"):
                response = self.client.v2[self.cluster_1, CONFIG_GROUPS].post(data={})
                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_cluster_another_object_role_retrieve_denied(self):
        group = self.uc.add_config_host_group(owner=self.cluster_1, name="config_host_group")
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.cluster_1, role_name="Map hosts"):
            with self.grant_permissions(to=self.test_user, on=self.host, role_name="Manage Maintenance mode"):
                response = self.client.v2[group].get()
                self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_permissions_cluster_another_object_role_list_denied(self):
        self.client.login(**self.test_user_credentials)
        with self.grant_permissions(to=self.test_user, on=self.cluster_1, role_name="Map hosts"):
            response = self.client.v2[self.cluster_1, CONFIG_GROUPS].get()

            self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)


class TestHostCandidateForConfigHostsGroups(ADCMDjangoAPISuite):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.cluster = cls.cluster_1
        cls.service, *_ = cls.uc.add_services_to_cluster(names=["service_1"], cluster=cls.cluster_1)
        cls.component_1 = cls.service.components.get(prototype__name="component_1")
        cls.component_2 = cls.service.components.get(prototype__name="component_2")

        cls.hosts = tuple(cls.uc.add_host(provider=cls.provider, fqdn=f"host-{i}") for i in range(4))

    class Case(NamedTuple):
        target: ObjectWithCHG
        # hosts to group
        add_to_first: tuple[Host, ...]
        add_to_second: tuple[Host, ...]
        # candidates
        at_start: tuple[Host, ...]
        after_one_added: tuple[Host, ...]
        after_second_added: tuple[Host, ...]

    @staticmethod
    def extract_ids(source: Response | Iterable[WithID]) -> list[int]:
        if isinstance(source, Response):
            data = source.json()
            getter = itemgetter
        else:
            data = source
            getter = attrgetter

        return list(map(getter("id"), data))

    def create_group_and_add_hosts_via_api(
        self, object_: ObjectWithCHG, name: str, hosts: Iterable[Host]
    ) -> ConfigHostGroup:
        response = self.client.v2[object_, CONFIG_GROUPS].post(data={"name": name, "description": ""})
        self.assertEqual(response.status_code, HTTP_201_CREATED)
        group_id = response.json()["id"]

        for host in hosts:
            self.assertEqual(
                self.client.v2[object_, CONFIG_GROUPS, group_id, "hosts"].post(data={"hostId": host.id}).status_code,
                HTTP_201_CREATED,
            )

        return ConfigHostGroup.objects.get(id=group_id)

    def check_host_candidates_of_object(self, object_: ObjectWithCHG, hosts: Iterable[Host]) -> None:
        response = self.client.v2[object_, CONFIG_GROUPS, HOST_CANDIDATES].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(self.extract_ids(response), self.extract_ids(hosts))

    def check_host_candidates_of_group(self, group: ConfigHostGroup, hosts: Iterable[Host]) -> None:
        response = self.client.v2[group, HOST_CANDIDATES].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(self.extract_ids(response), self.extract_ids(hosts))

    def test_host_candidates(self) -> None:
        # prepare
        host_1, host_2, host_3, host_4 = self.hosts
        for host in self.hosts:
            self.add_host_to_cluster(cluster=self.cluster, host=host)
        self.uc.set_hostcomponent(
            cluster=self.cluster,
            entries=[
                (host_1, self.component_1),
                (host_2, self.component_1),
                (host_3, self.component_1),
                (host_2, self.component_2),
                (host_4, self.component_2),
            ],
        )

        # cases
        cases = (
            self.Case(
                target=self.cluster,
                at_start=self.hosts,
                add_to_first=(host_1,),
                after_one_added=(host_2, host_3, host_4),
                add_to_second=(host_2, host_3),
                after_second_added=(host_4,),
            ),
            self.Case(
                target=self.service,
                at_start=self.hosts,
                add_to_first=(host_2, host_4),
                after_one_added=(host_1, host_3),
                add_to_second=(host_1, host_3),
                after_second_added=(),
            ),
            self.Case(
                target=self.component_1,
                at_start=(host_1, host_2, host_3),
                add_to_first=(),
                after_one_added=(host_1, host_2, host_3),
                add_to_second=(host_2,),
                after_second_added=(host_1, host_3),
            ),
            self.Case(
                target=self.provider,
                at_start=self.hosts,
                add_to_first=(host_1, host_3, host_4),
                after_one_added=(host_2,),
                add_to_second=(),
                after_second_added=(host_2,),
            ),
        )

        # test
        for case in cases:
            target_desc = orm_object_to_core_type(case.target).name
            with self.subTest(f"[{target_desc}] No Groups"):
                self.check_host_candidates_of_object(object_=case.target, hosts=case.at_start)

            group_1 = self.create_group_and_add_hosts_via_api(
                object_=case.target, name=f"{target_desc} 1", hosts=case.add_to_first
            )

            with self.subTest(
                f"[{target_desc}] One Group | {len(case.add_to_first)} Hosts | {len(case.after_one_added)} Candidates"
            ):
                self.check_host_candidates_of_object(object_=case.target, hosts=case.after_one_added)
                self.check_host_candidates_of_group(group=group_1, hosts=case.after_one_added)

            group_2 = self.create_group_and_add_hosts_via_api(
                object_=case.target, name=f"{target_desc} 2", hosts=case.add_to_second
            )

            with self.subTest(
                f"[{target_desc}] One Group | {len(case.add_to_first)} Hosts | {len(case.after_one_added)} Candidates"
            ):
                self.check_host_candidates_of_object(object_=case.target, hosts=case.after_second_added)
                self.check_host_candidates_of_group(group=group_1, hosts=case.after_second_added)
                self.check_host_candidates_of_group(group=group_2, hosts=case.after_second_added)
