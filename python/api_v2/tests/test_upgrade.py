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

from copy import deepcopy

from cm.models import (
    Action,
    Bundle,
    Cluster,
    Component,
    ConfigHostGroup,
    ConfigLog,
    Host,
    MaintenanceMode,
    ObjectType,
    Prototype,
    Provider,
    Service,
    TaskLog,
    Upgrade,
)
from cm.transition.ansible import ansible_decrypt
from core.types import TaskID
from django.contrib.contenttypes.models import ContentType
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
    HTTP_404_NOT_FOUND,
    HTTP_409_CONFLICT,
)
from tests.suites import TEST_API_V2_BUNDLES_DIR, ADCMDjangoAPISuite, ADCMDjangoAPISuiteNoBundles
from tests.utils import assert_no_task_launched
from unittest_parametrize import parametrize

ANSIBLE_VAULT_HEADER = "$ANSIBLE_VAULT;1.1;AES256"


class TestUpgrade(ADCMDjangoAPISuite):
    maxDiff = None

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.service_1, *_ = cls.uc.add_services_to_cluster(names=["service_1"], cluster=cls.cluster_1)

        cluster_bundle_1_upgrade_path = cls.test_bundles_dir / "cluster_one_upgrade"
        cluster_bundle_1_upgrade_other_constraints_path = cls.test_bundles_dir / "cluster_one_upgrade_other_constraints"
        provider_bundle_upgrade_path = cls.test_bundles_dir / "provider_upgrade"
        cluster_bundle_upgrade = cls.uc.upload_bundle(src=cluster_bundle_1_upgrade_path)
        cluster_bundle_upgrade_2 = cls.uc.upload_bundle(src=cluster_bundle_1_upgrade_other_constraints_path)
        provider_bundle_upgrade = cls.uc.upload_bundle(src=provider_bundle_upgrade_path)
        cls.uc.upload_bundle(src=cls.test_bundles_dir / "cluster_two_upgrade_from_any")

        cls.cluster_upgrade = Upgrade.objects.get(
            name="upgrade",
            bundle=cluster_bundle_upgrade,
        )
        cls.cluster_upgrade_2 = Upgrade.objects.get(
            name="upgrade",
            bundle=cluster_bundle_upgrade_2,
        )
        cls.provider_upgrade = Upgrade.objects.get(
            name="upgrade",
            bundle=provider_bundle_upgrade,
        )
        cls.upgrade_cluster_via_action_simple = Upgrade.objects.get(
            name="upgrade_via_action_simple", bundle=cluster_bundle_upgrade
        )
        cls.upgrade_host_via_action_simple = Upgrade.objects.get(
            name="upgrade_via_action_simple", bundle=provider_bundle_upgrade
        )
        cls.upgrade_cluster_via_action_complex = Upgrade.objects.get(
            name="upgrade_via_action_complex", bundle=cluster_bundle_upgrade
        )
        cls.upgrade_host_via_action_complex = Upgrade.objects.get(
            name="upgrade_via_action_complex", bundle=provider_bundle_upgrade
        )

        cls.user = cls.uc.create_user()

        cls.unsupported_contract_version = "0.999"

    def setUp(self) -> None:
        super().setUp()

        self.unauthorized_client = self.client_class()
        self.unauthorized_client.login(username="test_user_username", password="test_user_password")

    def accept_license_of_first_service(self):
        prototype = Prototype.objects.filter(
            bundle=self.upgrade_cluster_via_action_simple.bundle,
            type=ObjectType.SERVICE,
            name="service_1",
            version=self.upgrade_cluster_via_action_simple.bundle.version,
        ).get()
        self.uc.accept_license(prototype=prototype)

    def assert_task_status_is(self, task_id: TaskID, status: str):
        task_status = TaskLog.objects.values_list("status", flat=True).get(id=task_id)
        self.assertEqual(task_status, status)

    @staticmethod
    def create_upgrade_with_unsupported_bundle_row(
        name: str,
        prototype_type: str,
        prototype_version: str,
        contract_version: str,
    ) -> tuple[Bundle, Prototype]:
        bundle = Bundle.objects.create(
            name=name,
            version="99.0",
            hash="hash",
            contract_version=contract_version,
        )
        _ = Prototype.objects.create(
            bundle=bundle,
            type=prototype_type,
            name=name,
            display_name=f"Unsupported {name}",
            version=prototype_version,
        )

        return Upgrade.objects.create(
            bundle=bundle,
            name="unsupported_upgrade",
            min_version="0.0",
            max_version=prototype_version,
            state_available="any",
        )

    def test_cluster_list_upgrades_success(self):
        response = self.client.v2[self.cluster_1, "upgrades"].get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.json()), 9)

        for upgrade in response.json():
            self.assertIn("bundle", upgrade)
            self.assertIn("description", upgrade)

    def test_upgrade_visibility_from_edition_any_success(self):
        response = self.client.v2[self.cluster_2, "upgrades"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)

        response_upgrades = [upgrade["name"] for upgrade in response.json()]
        self.assertListEqual(response_upgrades, ["Upgrade 99.0"])

    def test_cluster_upgrade_retrieve_success(self):
        response = self.client.v2[self.cluster_1, "upgrades", self.cluster_upgrade].get()
        self.assertEqual(response.status_code, HTTP_200_OK)

        upgrade_data = response.json()
        self.assertTrue(
            set(upgrade_data.keys()).issuperset(
                {
                    "id",
                    "name",
                    "displayName",
                    "hostComponentMapRules",
                    "configuration",
                    "isAllowToTerminate",
                    "disclaimer",
                    "bundle",
                    "description",
                }
            )
        )

        self.assertEqual(upgrade_data["id"], self.cluster_upgrade.pk)
        self.assertEqual(len(upgrade_data["hostComponentMapRules"]), 0)
        self.assertIsNone(upgrade_data["configuration"])
        self.assertEqual(upgrade_data["disclaimer"], "")
        self.assertFalse(upgrade_data["isAllowToTerminate"])
        self.assertEqual(upgrade_data["description"], "This is upgrade!")

        service_prototype = Prototype.objects.get(
            bundle=self.cluster_upgrade.bundle, type=ObjectType.SERVICE, name=self.service_1.prototype.name
        )
        self.assertDictEqual(
            upgrade_data["bundle"],
            {
                "id": self.cluster_upgrade.bundle.pk,
                "prototypeId": self.cluster_upgrade.bundle.prototype_set.filter(type="cluster").first().pk,
                "licenseStatus": "accepted",
                "unacceptedServicesPrototypes": [
                    {
                        "id": service_prototype.pk,
                        "name": service_prototype.name,
                        "displayName": service_prototype.display_name,
                        "version": service_prototype.version,
                        "license": {
                            "status": "unaccepted",
                            "text": "License\n",
                        },
                    }
                ],
            },
        )

    def test_cluster_upgrade_run_success(self):
        self.accept_license_of_first_service()

        response = self.client.v2[self.cluster_1, "upgrades", self.upgrade_cluster_via_action_simple, "run"].post()

        self.assertEqual(response.status_code, HTTP_200_OK)
        data = response.json()
        self.assertTrue(set(data.keys()).issuperset({"id", "childJobs", "startTime"}))

        launched_task = data["id"]

        self.task_runner().launch_task(launched_task)
        self.assert_task_status_is(task_id=launched_task, status="success")
        self.cluster_1.refresh_from_db()
        self.assertEqual(
            self.cluster_1.prototype.version, self.upgrade_cluster_via_action_simple.action.prototype.version
        )

    def test_run_options_parsed_to_action(self):
        action = self.upgrade_cluster_via_action_simple.action
        self.assertEqual(action.run_options, {"inventory_rules": {"exclude": ["whatever/can/be"]}})

    def test_provider_list_upgrades_success(self):
        response = self.client.v2[self.provider, "upgrades"].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.json()), 3)

        for upgrade in response.json():
            self.assertIn("bundle", upgrade)

    def test_provider_upgrade_retrieve_success(self):
        response = self.client.v2[self.provider, "upgrades", self.provider_upgrade].get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        upgrade_data = response.json()
        self.assertTrue(
            set(upgrade_data.keys()).issuperset(
                {"id", "hostComponentMapRules", "configuration", "isAllowToTerminate", "disclaimer"}
            )
        )
        self.assertEqual(upgrade_data["id"], self.provider_upgrade.pk)
        self.assertEqual(len(upgrade_data["hostComponentMapRules"]), 0)
        self.assertIsNone(upgrade_data["configuration"])
        self.assertEqual(upgrade_data["disclaimer"], "")
        self.assertFalse(upgrade_data["isAllowToTerminate"])

    def test_provider_upgrade_retrieve_complex_success(self):
        response = self.client.v2[self.provider, "upgrades", self.upgrade_host_via_action_complex].get()
        self.assertEqual(response.status_code, HTTP_200_OK)

        upgrade_data = response.json()
        self.assertTrue(
            set(upgrade_data.keys()).issuperset(
                {"id", "hostComponentMapRules", "configuration", "isAllowToTerminate", "disclaimer"}
            )
        )

        self.assertEqual(upgrade_data["id"], self.upgrade_host_via_action_complex.pk)
        self.assertEqual(upgrade_data["disclaimer"], "Cool upgrade")
        self.assertTrue(upgrade_data["isAllowToTerminate"])

        self.assertEqual(len(upgrade_data["hostComponentMapRules"]), 0)

    def test_provider_upgrade_run_success(self):
        response = self.client.v2[self.provider, "upgrades", self.upgrade_host_via_action_simple, "run"].post()

        self.assertEqual(response.status_code, HTTP_200_OK)
        data = response.json()
        self.assertTrue(set(data.keys()).issuperset({"id", "childJobs", "startTime"}))
        launched_task = data["id"]

        self.task_runner().launch_task(launched_task)
        self.assert_task_status_is(launched_task, "success")
        self.provider.refresh_from_db()
        self.assertEqual(self.provider.prototype.version, self.upgrade_host_via_action_simple.action.prototype.version)

    def test_retrieve_upgrades_without_unsupported_bundles(self):
        for parent, prototype_type in ((self.cluster_1, "cluster"), (self.provider, "provider")):
            unsupported_upgrade = self.create_upgrade_with_unsupported_bundle_row(
                name=parent.prototype.bundle.name,
                prototype_type=prototype_type,
                prototype_version=parent.prototype.version,
                contract_version=self.unsupported_contract_version,
            )

            with self.subTest(retrieve_many=f"{prototype_type}s"):
                response = self.client.v2[parent, "upgrades"].get()
                self.assertEqual(response.status_code, HTTP_200_OK)

                result_bundle_ids = {result["bundle"]["id"] for result in response.json()}
                self.assertNotIn(unsupported_upgrade.bundle_id, result_bundle_ids)

            with self.subTest(retrieve=prototype_type):
                response = self.client.v2[parent, "upgrades", unsupported_upgrade].get()
                self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

            with self.subTest(action="upgrade/run"):
                response = self.client.v2[parent, "upgrades", unsupported_upgrade, "run"].post()

                self.assertEqual(response.status_code, HTTP_409_CONFLICT)
                self.assertEqual(response.json()["desc"], "Can't upgrade to unsupported bundle")

    def test_provider_upgrade_run_violate_constraint_fail(self):
        response = self.client.v2[self.provider, "upgrades", self.cluster_upgrade, "run"].post()
        expected_response = {
            "code": "UPGRADE_NOT_FOUND",
            "desc": "upgrade is not found",
            "level": "error",
        }

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)
        self.assertDictEqual(response.json(), expected_response)

    def test_cluster_upgrade_run_violate_constraint_fail(self):
        response = self.client.v2[self.cluster_1, "upgrades", self.provider_upgrade, "run"].post()
        expected_response = {
            "code": "UPGRADE_NOT_FOUND",
            "desc": "upgrade is not found",
            "level": "error",
        }

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)
        self.assertDictEqual(response.json(), expected_response)

    def test_provider_upgrade_run_not_found_fail(self):
        response = self.client.v2[self.provider, "upgrades", self.get_non_existent_pk(Upgrade), "run"].post()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_cluster_upgrade_run_not_found_fail(self):
        response = self.client.v2[self.cluster_1, "upgrades", self.get_non_existent_pk(Upgrade), "run"].post()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_cluster_upgrade_retrieve_not_found_fail(self):
        response = self.client.v2[self.cluster_1, "upgrades", self.get_non_existent_pk(Upgrade)].get()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_provider_upgrade_retrieve_not_found_fail(self):
        response = self.client.v2[self.provider, "upgrades", self.get_non_existent_pk(Upgrade)].get()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_cluster_list_unauthorized_fail(self) -> None:
        response = self.unauthorized_client.v2[self.cluster_1, "upgrades"].get()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_cluster_retrieve_unauthorized_fail(self):
        response = self.unauthorized_client.v2[self.cluster_1, "upgrades", self.cluster_upgrade].get()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_provider_list_unauthorized_fail(self) -> None:
        response = self.unauthorized_client.v2[self.provider, "upgrades"].get()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_provider_retrieve_unauthorized_fail(self):
        response = self.unauthorized_client.v2[self.provider, "upgrades", self.provider_upgrade].get()

        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_adcm_4703_retrieve_upgrade_with_variant_without_cluster_config_500(self) -> None:
        old_bundle = self.uc.upload_bundle(
            self.test_bundles_dir / "various_upgrades" / "no_config_upgrade_with_variant_old"
        )
        new_bundle = self.uc.upload_bundle(
            self.test_bundles_dir / "various_upgrades" / "no_config_upgrade_with_variant_new"
        )

        upgrade = Upgrade.objects.get(bundle=new_bundle, name="upgrade_via_action_complex")

        cluster = self.uc.add_cluster(bundle=old_bundle, name="Cluster For Upgrade")
        self.assertIsNone(cluster.config)

        self.uc.add_host_to_cluster(cluster=cluster, host=self.uc.add_host(provider=self.provider, fqdn="first_host"))
        self.uc.add_host_to_cluster(cluster=cluster, host=self.uc.add_host(provider=self.provider, fqdn="second_host"))

        response = self.client.v2[cluster, "upgrades", upgrade].get()

        self.assertEqual(response.status_code, HTTP_200_OK)
        schema = response.json()["configuration"]["configSchema"]
        self.assertEqual(schema["properties"]["pick_host"]["oneOf"][0]["enum"], ["first_host", "second_host"])
        self.assertEqual(schema["properties"]["pick_host"]["oneOf"][1], {"type": "null"})
        self.assertEqual(
            schema["properties"]["grouped"]["properties"]["pick_host"]["oneOf"][0]["enum"],
            ["first_host", "second_host"],
        )
        self.assertEqual(schema["properties"]["grouped"]["properties"]["pick_host"]["oneOf"][1], {"type": "null"})

    def test_start_impossible_reason(self):
        host_1 = self.uc.add_host(provider=self.provider, fqdn="first_host", cluster=self.cluster_1)
        host_2 = self.uc.add_host(provider=self.provider, fqdn="second_host", cluster=self.cluster_1)
        component_2 = Component.objects.get(service=self.service_1, prototype__name="component_2")
        self.uc.set_hostcomponent(cluster=self.cluster_1, entries=((host_1, component_2), (host_2, component_2)))

        # list
        mm_response = self.client.v2[self.cluster_1, "hosts", host_1, "maintenance-mode"].post(
            data={"maintenance_mode": MaintenanceMode.ON}
        )
        self.assertEqual(mm_response.status_code, HTTP_200_OK)

        response = self.client.v2[self.cluster_1, "upgrades"].get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertSetEqual(
            {r["startImpossibleReason"] for r in response.json()},
            {'The Upgrade is not available. One or more hosts in "Maintenance mode"'},
        )

        mm_response = self.client.v2[self.cluster_1, "hosts", host_1, "maintenance-mode"].post(
            data={"maintenance_mode": MaintenanceMode.OFF}
        )
        self.assertEqual(mm_response.status_code, HTTP_200_OK)

        response = self.client.v2[self.cluster_1, "upgrades"].get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertSetEqual({r["startImpossibleReason"] for r in response.json()}, {None})

        # retrieve
        mm_response = self.client.v2[component_2, "maintenance-mode"].post(
            data={"maintenance_mode": MaintenanceMode.ON}
        )
        self.assertEqual(mm_response.status_code, HTTP_200_OK)

        response = self.client.v2[self.cluster_1, "upgrades", self.cluster_upgrade].get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(
            response.json()["startImpossibleReason"],
            'The Upgrade is not available. One or more components in "Maintenance mode"',
        )

        mm_response = self.client.v2[component_2, "maintenance-mode"].post(
            data={"maintenance_mode": MaintenanceMode.OFF}
        )
        self.assertEqual(mm_response.status_code, HTTP_200_OK)

        response = self.client.v2[self.cluster_1, "upgrades", self.cluster_upgrade].get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.json()["startImpossibleReason"], None)

        # run
        mm_response = self.client.v2[self.service_1, "maintenance-mode"].post(
            data={"maintenance_mode": MaintenanceMode.ON}
        )
        self.assertEqual(mm_response.status_code, HTTP_200_OK)

        expected_response = {
            "code": "UPGRADE_ERROR",
            "desc": 'The Upgrade is not available. One or more services in "Maintenance mode"',
            "level": "error",
        }
        response = self.client.v2[self.cluster_1, "upgrades", self.upgrade_cluster_via_action_simple, "run"].post()
        self.assertEqual(response.status_code, HTTP_409_CONFLICT)
        self.assertDictEqual(response.json(), expected_response)

        mm_response = self.client.v2[self.service_1, "maintenance-mode"].post(
            data={"maintenance_mode": MaintenanceMode.OFF}
        )
        self.assertEqual(mm_response.status_code, HTTP_200_OK)

        response = self.client.v2[self.cluster_1, "upgrades", self.upgrade_cluster_via_action_simple, "run"].post()
        self.assertEqual(response.status_code, HTTP_200_OK)

        # list provider upgrades
        response = self.client.v2[self.provider, "upgrades"].get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertSetEqual({r["startImpossibleReason"] for r in response.json()}, {None})

        host = Host.objects.filter(provider=self.provider).first()
        mm_response = self.client.v2[host, "maintenance-mode"].post(data={"maintenance_mode": MaintenanceMode.ON})
        self.assertEqual(mm_response.status_code, HTTP_200_OK)

        response = self.client.v2[self.provider, "upgrades"].get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertSetEqual(
            {r["startImpossibleReason"] for r in response.json()},
            {'The Upgrade is not available. One or more hosts in "Maintenance mode"'},
        )

    def test_list_upgrades_permission_success(self):
        permission_cases = (
            (self.cluster_1, self.cluster_1, "Upgrade cluster bundle", 9),
            (self.cluster_1, [], "ADCM User", 9),
            (self.provider, [], "ADCM User", 3),
            (self.provider, self.provider, "Upgrade provider bundle", 3),
        )

        for api_object, role_object, role, upgrades_count in permission_cases:
            with self.subTest(msg=f"list upgrades on {role_object} with role {role}"):
                with self.grant_permissions(to=self.user, on=role_object, role_name=role):
                    response = self.unauthorized_client.v2[api_object, "upgrades"].get()
                    self.assertEqual(response.status_code, HTTP_200_OK)
                    self.assertEqual(len(response.json()), upgrades_count)

    def test_upgrade_adcm_3899_success(self):
        prototype = Prototype.objects.filter(
            bundle=self.upgrade_cluster_via_action_simple.bundle,
            type=ObjectType.SERVICE,
            name="service_1",
            version=self.upgrade_cluster_via_action_simple.bundle.version,
        ).first()
        self.uc.accept_license(prototype=prototype)
        self.client.login(username="test_user_username", password="test_user_password")
        with self.grant_permissions(to=self.user, on=self.cluster_1, role_name="Cluster Administrator"):
            response = self.client.v2[self.cluster_1, "upgrades", self.upgrade_cluster_via_action_simple, "run"].post()
            self.assertEqual(response.status_code, HTTP_200_OK)

            task_id = response.json()["id"]
            self.task_runner().launch_task(task_id)
            self.assert_task_status_is(task_id, "success")

            response = (self.client.v2 / "jobs").get()
            self.assertEqual(response.status_code, HTTP_200_OK)
            self.assertEqual(len(response.json()), 4)

        response = (self.client.v2 / "jobs").get()
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.json()), 4)

    @parametrize("config_type_strict", ["incorrect value", ""], ids=["incorrect_value", "empty_value"])
    def test_upgrade_retrieve_complex_invalid_config_variant_value_fail(self, config_type_strict):
        checked_configuration = "variant_config_type_strict"
        with assert_no_task_launched():
            response = self.client.v2[self.cluster_1, "upgrades", self.upgrade_cluster_via_action_complex, "run"].post(
                data={
                    "configuration": {
                        "config": {
                            "simple": "val",
                            "file": "content",
                            "grouped": {
                                "simple": 5,
                                "second": 4.3,
                                "structure": {
                                    "nested": {"attr": "foo", "op": "bar", "tech": "false"},
                                    "quantity": 122,
                                },
                            },
                            "after": ["x", "y"],
                            checked_configuration: config_type_strict,
                        },
                        "adcmMeta": {},
                    },
                },
            )

        self.assertEqual(response.status_code, HTTP_409_CONFLICT)
        data = response.json()
        self.assertEqual(data["code"], "UPGRADE_OPERATION_ERROR")
        self.assertIn(f"/{checked_configuration}", data["desc"])
        self.assertIn("not in variant list", data["desc"])

    def test_adcm_7535_encrypt_secrets_from_new_defaults(self):
        old_bundle = self.uc.upload_bundle(self.test_bundles_dir / "adcm_7535_old")
        new_bundle = self.uc.upload_bundle(self.test_bundles_dir / "adcm_7535_new")
        cluster = self.uc.add_cluster(bundle=old_bundle, name="nice")
        upgrade = Upgrade.objects.get(bundle_id=new_bundle.pk)

        response = self.client.v2[cluster, "upgrades", upgrade, "run"].post(data={})
        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

        cluster.refresh_from_db()
        config = ConfigLog.objects.get(id=cluster.config.current)
        self.assertTrue(config.config["new"].startswith(ANSIBLE_VAULT_HEADER))
        self.assertTrue(config.config["exists"].startswith(ANSIBLE_VAULT_HEADER))

    def test_adcm_7676_create_config_host_group_without_config_correct_error(self):
        self.accept_license_of_first_service()

        service, *_ = self.uc.add_services_to_cluster(["service_with_miss_config_service"], cluster=self.cluster_1)
        response = self.client.v2[self.cluster_1, "upgrades", self.cluster_upgrade, "run"].post()
        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)
        component = Component.objects.get(service=service, prototype__name="will_miss_config")

        # have to give name, because absence of config will be known after serialization
        response = self.client.v2[component, "config-groups"].post(data={"name": "yoo"})

        self.assertEqual(response.status_code, HTTP_409_CONFLICT)
        self.assertEqual(response.json()["code"], "GROUP_CONFIG_NO_CONFIG_ERROR")

    def test_apply_config_in_script(self):
        cluster = self.cluster_1
        self.accept_license_of_first_service()
        service = self.uc.add_services_to_cluster(["adcm_7807"], cluster=cluster)[0]
        upgrade = Upgrade.objects.get(name="with_scripts_adcm_7807")

        # upgrade
        response = self.client.v2[cluster, "upgrades", upgrade, "run"].post()
        self.assertEqual(response.status_code, HTTP_200_OK)
        # run upgrade action
        launched_task = response.json()["id"]
        self.task_runner().launch_task(launched_task)

        task_status = TaskLog.objects.values_list("status", flat=True).get(id=launched_task)
        self.assertEqual(task_status, "success")
        # config migrated
        config = ConfigLog.objects.get(id=service.config.current)
        expected_config = {"pick_me": {"b": {"b1": 100}}, "with_default": {"a": {"a1": "wow"}}}
        self.assertEqual(config.config, expected_config)

    def test_adcm_8527_apply_config_from_before_upgrade_with_ansible_json_values(self):
        cluster = self.cluster_1
        self.accept_license_of_first_service()
        service = self.uc.add_services_to_cluster(["adcm_8527"], cluster=cluster)[0]
        upgrade = Upgrade.objects.get(name="with_scripts_adcm_8527", bundle=self.cluster_upgrade.bundle)

        response = self.client.v2[cluster, "upgrades", upgrade, "run"].post()
        self.assertEqual(response.status_code, HTTP_200_OK, response.json())

        launched_task = response.json()["id"]
        self.task_runner().launch_task(launched_task)

        task_status = TaskLog.objects.values_list("status", flat=True).get(id=launched_task)
        self.assertEqual(task_status, "success")

        service.refresh_from_db(fields=["config"])
        config = ConfigLog.objects.get(id=service.config.current)
        check_cluster = config.config["check_cluster"]
        common_auth = check_cluster["common_auth"]

        self.assertEqual(check_cluster["check_config_path"], "/etc/check/check.yml")
        self.assertEqual(check_cluster["binary_folder"], "/usr/bin")
        self.assertEqual(common_auth["username"], "superman")
        self.assertEqual(ansible_decrypt(common_auth["password"]), "!234567Qwer")
        self.assertTrue(config.attr["check_cluster/common_auth"]["active"])

    def test_adcm_8031_template_error_throws_500(self):
        upgrade = Upgrade.objects.get(name="adcm_8031_upgrade")
        response = self.client.v2[self.cluster_1, "upgrades", upgrade, "run"].post()

        expected_error = {
            "code": "BUNDLE_DEFINITION_ERROR",
            "level": "error",
            "desc": (
                "Rendering result is expected to be list of dicts: adcm_8031_scripts_template_irrelevant_condition.j2"
            ),
        }

        self.assertEqual(response.status_code, HTTP_409_CONFLICT)
        self.assertDictEqual(response.json(), expected_error)

    def test_adcm_8315_revert_upgrade_after_removing_service_and_component(self):
        self.accept_license_of_first_service()
        # removed_service - a service that exists in the cluster_1 but doesn't exist in cluster_upgrade
        # and will remove after upgrade, so it should be restored on revert;
        # service_1 exists in both clusters. It sets in cluster_1 yet and will be removed after upgrade by api,
        # such removal is a deliberate user's action, so service_1 shouldn't be restored on revert;
        removed_service, *_ = self.uc.add_services_to_cluster(
            names=["service_4_save_config_without_required_field"], cluster=self.cluster_1
        )

        response = self.client.v2[self.cluster_1, "upgrades", self.cluster_upgrade, "run"].post()
        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

        self.cluster_1.refresh_from_db(fields=["prototype"])
        self.assertEqual(self.cluster_1.prototype.version, self.cluster_upgrade.bundle.version)

        response = self.client.v2[self.service_1].delete()
        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

        revert_action = Action.objects.get(prototype=self.cluster_1.prototype, name="revert_upgrade")
        response = self.client.v2[self.cluster_1, "actions", revert_action, "run"].post()
        self.assertEqual(response.status_code, HTTP_200_OK)

        launched_task = response.json()["id"]
        self.task_runner().launch_task(launched_task)
        self.assert_task_status_is(task_id=launched_task, status="success")

        # check revert is success
        self.cluster_1.refresh_from_db(fields=["prototype"])
        self.assertEqual(self.cluster_1.prototype.version, self.bundle_1.version)
        # check service removed by upgrade is restored, service removed by user isn't
        self.assertFalse(self.cluster_1.services.filter(prototype__name=self.service_1.prototype.name).exists())
        self.assertTrue(self.cluster_1.services.filter(prototype__name=removed_service.prototype.name).exists())


class TestUpgradeActivatableGroup(ADCMDjangoAPISuiteNoBundles):
    """
    ADCM-8370: activation flag of activatable group inside selection group is lost on upgrade
    ADCM-8421: CHG's configs is lost on bundle_revert
    """

    maxDiff = None

    ACTIVATABLE_GROUP = "/tiered_storage/hdfs_tiered_storage/custom_site"

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        bundles_dir = TEST_API_V2_BUNDLES_DIR / "bugs"
        cls.bundle_v1 = cls.uc.upload_bundle(src=bundles_dir / "ADCM-8370" / "v1")
        cls.bundle_v2 = cls.uc.upload_bundle(src=bundles_dir / "ADCM-8370" / "v2")

        cls.upgrade = Upgrade.objects.get(name="v2", bundle=cls.bundle_v2)
        cls.cluster = cls.uc.add_cluster(bundle=cls.bundle_v1, name="Dev tools cluster")

        bundles_8421 = bundles_dir / "ADCM-8421"
        cls.cluster_bundle_8421 = cls.uc.upload_bundle(src=bundles_8421 / "cluster")
        cls.cluster_upgrade_bundle_8421 = cls.uc.upload_bundle(src=bundles_8421 / "cluster_upgrade")
        cls.provider_bundle_8421 = cls.uc.upload_bundle(src=bundles_8421 / "provider")
        cls.provider_upgrade_bundle_8421 = cls.uc.upload_bundle(src=bundles_8421 / "provider_upgrade")

        cls.cluster_8421 = cls.uc.add_cluster(bundle=cls.cluster_bundle_8421, name="Test cluster")
        cls.provider_8421 = cls.uc.add_provider(bundle=cls.provider_bundle_8421, name="Test provider")
        cls.cluster_upgrade_8421 = Upgrade.objects.get(name="Upgrade", bundle=cls.cluster_upgrade_bundle_8421)
        cls.provider_upgrade_8421 = Upgrade.objects.get(name="Upgrade", bundle=cls.provider_upgrade_bundle_8421)

    def _adcm_8421_get_chg_owner_upgrade_target_upgrade(
        self, chg_owner_type: str
    ) -> tuple[Cluster | Service | Component | Provider, Cluster | Provider, Upgrade]:
        if chg_owner_type == "provider":
            return self.provider_8421, self.provider_8421, self.provider_upgrade_8421

        if chg_owner_type == "cluster":
            return self.cluster_8421, self.cluster_8421, self.cluster_upgrade_8421

        service, *_ = self.uc.add_services_to_cluster(names=["test_service"], cluster=self.cluster_8421)
        if chg_owner_type == "service":
            return service, self.cluster_8421, self.cluster_upgrade_8421

        if chg_owner_type == "component":
            component = Component.objects.get(
                cluster=self.cluster_8421, service=service, prototype__name="test_component"
            )
            return component, self.cluster_8421, self.cluster_upgrade_8421

        raise ValueError(f"Unknown CHG owner type: {chg_owner_type}")

    def _adcm_8421_break_before_upgrade_chg_state(
        self,
        chg_owner: Cluster | Service | Component | Provider,
        chg_id: int,
        before_upgrade_config_state: str,
    ) -> None:
        """
        Simulates partial loss of CHG data between the upgrade and the revert, as described by
        `before_upgrade_config_state`: the CHG config captured in `before_upgrade` and/or the CHG
        itself get removed.
        """
        delete_configlog = before_upgrade_config_state in ("configlog_deleted", "configlog_deleted_and_chg_deleted")
        delete_chg = before_upgrade_config_state in ("chg_deleted", "configlog_deleted_and_chg_deleted")

        if delete_configlog:
            chg_owner.refresh_from_db(fields=["before_upgrade"])
            before_upgrade_config_id = chg_owner.before_upgrade["config_host_groups"]["chg"]["config_id"]
            self.assertIsNotNone(before_upgrade_config_id)
            ConfigLog.objects.filter(id=before_upgrade_config_id).delete()

        if delete_chg:
            response = self.client.v2[chg_owner, "config-groups", str(chg_id)].delete()
            self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

    def _get_current_chg_config(self, obj: Cluster | Service | Component | Provider, chg_id: int) -> dict:
        target_response_fields = {"config", "adcmMeta"}
        endpoint = self.client.v2[obj, "config-groups", str(chg_id), "configs"]

        response = endpoint.get()
        self.assertEqual(response.status_code, HTTP_200_OK)

        current_id = None
        for cfg in response.json()["results"]:
            if cfg["isCurrent"]:
                current_id = cfg["id"]
                break
        else:
            raise RuntimeError(f"Can't find current CHG's config in\n{response.json()}")

        response = (endpoint / str(current_id)).get()
        self.assertEqual(response.status_code, HTTP_200_OK)

        return {k: v for k, v in response.json().items() if k in target_response_fields}

    def test_adcm_8370_activation_of_group_in_selection_group_kept_after_upgrade(self):
        activated_config = {
            "tiered_storage": {
                "hdfs_tiered_storage": {
                    "fetch.chunk.cache.retention.ms": 600000,
                    "custom_site": {"custom_core_site": "core", "custom_hdfs_site": "hdfs"},
                },
                "_selection": "hdfs_tiered_storage",
            }
        }
        activated_meta = {self.ACTIVATABLE_GROUP: {"isActive": True}}

        response = self.client.v2[self.cluster, "configs"].post(
            data={"config": activated_config, "adcmMeta": activated_meta, "description": "activate custom_site"}
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED, response.json())
        self.assertDictEqual(response.json()["adcmMeta"], activated_meta)

        response = self.client.v2[self.cluster, "upgrades", self.upgrade, "run"].post()
        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

        self.cluster.refresh_from_db()
        self.assertEqual(self.cluster.prototype.version, "2")

        response = self.client.v2[self.cluster, "configs", self.cluster.config.current].get()
        self.assertEqual(response.status_code, HTTP_200_OK)

        config_after_upgrade = response.json()
        self.assertDictEqual(config_after_upgrade["adcmMeta"], activated_meta)
        self.assertDictEqual(config_after_upgrade["config"], activated_config)

    @parametrize(
        ("chg_owner_type", "before_upgrade_config_state"),
        [
            ("cluster", "kept"),
            ("service", "kept"),
            ("component", "kept"),
            ("provider", "kept"),
            # CHG data is partially lost between the upgrade and the revert.
            # `chg_deleted` keeps the `before_upgrade` ConfigLog, so the CHG is recreated with the
            # old config; `configlog_deleted*` lose it, so a fresh default config is expected.
            ("cluster", "chg_deleted"),
            ("cluster", "configlog_deleted"),
            ("cluster", "configlog_deleted_and_chg_deleted"),
        ],
        ids=[
            "cluster",
            "service",
            "component",
            "provider",
            "cluster_chg_deleted",
            "cluster_before_upgrade_configlog_deleted",
            "cluster_before_upgrade_configlog_deleted_and_chg_deleted",
        ],
    )
    def test_adcm_8421_revert_upgrade_and_activation_in_chgs(self, chg_owner_type, before_upgrade_config_state):
        # `chg_owner` owns the config host group, `upgrade_target` is the object the upgrade runs on
        # (the cluster for cluster / service / component owners, the provider for a provider owner)
        chg_owner, upgrade_target, upgrade = self._adcm_8421_get_chg_owner_upgrade_target_upgrade(
            chg_owner_type=chg_owner_type
        )

        # create CHG
        response = self.client.v2[chg_owner, "config-groups"].post(data={"name": "chg"})
        self.assertEqual(response.status_code, HTTP_201_CREATED)
        chg_id = response.json()["id"]

        initial_chg_config = self._get_current_chg_config(obj=chg_owner, chg_id=chg_id)

        # set CHG config
        edited_config = deepcopy(initial_chg_config)

        # desync and activate /group;
        # after upgrade: is not activatable
        edited_config["adcmMeta"]["/group"]["isSynchronized"] = False
        edited_config["adcmMeta"]["/group"]["isActive"] = True

        # desync and activate /nested_group, /nested_group/g1/g2;
        # desync and set /nested_group/g1/g2/g3/password
        # after upgrade:
        #   /nested_group/g1 - becomes activatable and active
        #   /nested_group/g1/g2/g3 - not exists
        edited_config["adcmMeta"]["/nested_group"]["isSynchronized"] = False
        edited_config["adcmMeta"]["/nested_group"]["isActive"] = True
        edited_config["adcmMeta"]["/nested_group/g1/g2"]["isSynchronized"] = False
        edited_config["adcmMeta"]["/nested_group/g1/g2"]["isActive"] = True

        edited_config["adcmMeta"]["/nested_group/g1/g2/g3/password"]["isSynchronized"] = False
        edited_config["config"]["nested_group"]["g1"]["g2"]["g3"]["password"] = "secret_password"

        response = self.client.v2[chg_owner, "config-groups", str(chg_id), "configs"].post(data=edited_config)
        self.assertEqual(response.status_code, HTTP_201_CREATED)

        # config-group's representation keeps secret values ansible-encrypted,
        # so compare against what's actually stored right after the edit
        edited_config = self._get_current_chg_config(obj=chg_owner, chg_id=chg_id)

        # upgrade
        response = self.client.v2[upgrade_target, "upgrades", upgrade, "run"].post()
        self.assertEqual(response.status_code, HTTP_200_OK)

        launched_task_id = response.json()["id"]
        self.task_runner().launch_task(launched_task_id)
        task_status = TaskLog.objects.values_list("status", flat=True).get(id=launched_task_id)
        self.assertEqual(task_status, "success")

        upgrade_target.refresh_from_db(fields=["prototype"])
        self.assertEqual(upgrade_target.prototype.version, "2.0")

        self._adcm_8421_break_before_upgrade_chg_state(
            chg_owner=chg_owner, chg_id=chg_id, before_upgrade_config_state=before_upgrade_config_state
        )

        # revert
        revert_action = Action.objects.get(name="revert_upgrade", prototype=upgrade_target.prototype)
        response = self.client.v2[upgrade_target, "actions", revert_action, "run"].post()

        self.assertEqual(response.status_code, HTTP_200_OK)
        launched_task_id = response.json()["id"]
        self.task_runner().launch_task(launched_task_id)
        task_status = TaskLog.objects.values_list("status", flat=True).get(id=launched_task_id)
        self.assertEqual(task_status, "success")

        upgrade_target.refresh_from_db(fields=["prototype"])
        self.assertEqual(upgrade_target.prototype.version, "1.0")

        if before_upgrade_config_state in ("chg_deleted", "configlog_deleted_and_chg_deleted"):
            # revert recreates the CHG, so it gets a new id
            chg_owner_ct = ContentType.objects.get_for_model(chg_owner)
            recreated_chg = ConfigHostGroup.objects.get(name="chg", object_type=chg_owner_ct, object_id=chg_owner.id)
            self.assertNotEqual(recreated_chg.id, chg_id)
            chg_id = recreated_chg.id

        after_revert_chg_config = self._get_current_chg_config(obj=chg_owner, chg_id=chg_id)

        if before_upgrade_config_state in ("configlog_deleted", "configlog_deleted_and_chg_deleted"):
            # the pre-upgrade ConfigLog is gone: revert falls back to a fresh, fully synced
            # default config-group config built against the reverted specification
            self.assertDictEqual(initial_chg_config, after_revert_chg_config)
        else:
            # revert must restore the exact pre-upgrade config-group state (including
            # `isSynchronized` / `isActive` and desynced values), recreating the CHG if needed
            self.assertDictEqual(edited_config, after_revert_chg_config)
