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

from pathlib import Path
from typing import Any, Final

from cm.legacy.services.job.run.target_factories import prepare_ansible_inventory
from cm.models import Action, Component, TaskLog
from core.action.job import JobRepoI, JobShortFilter
from core.action.operations import to_rich_jobs
from core.cluster import ClusterService
from core.config import ConfigService
from core.tools import get_nested
from unittest_parametrize import ParametrizedTestCase, param, parametrize
from use_cases.dto import RunActionDTO

from tests.suites import GenericTestCase

BUNDLES_DIR: Final = Path(__file__).parent / "bundles" / "context"


class TestContextGeneration(ParametrizedTestCase, GenericTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls._initialize_roles_and_adcm()

        cls.cluster_bundle = cls.uc.upload_bundle(BUNDLES_DIR / "cluster")
        cls.cluster_1 = cls.uc.add_cluster(cls.cluster_bundle)
        cls.uc.add_services_to_cluster(["heretostand", "worst"], cluster=cls.cluster_1)

        provider_bundle = cls.uc.upload_bundle(BUNDLES_DIR / "provider")
        provider = cls.uc.add_provider(provider_bundle)
        cls.host_1 = cls.uc.add_host(provider, name="h1", cluster=cls.cluster_1)

        cls.uc.set_hostcomponent(
            cls.cluster_1, [(cls.host_1, c) for c in Component.objects.filter(cluster=cls.cluster_1)]
        )

        cls.action = Action.objects.get(name="magic", prototype__bundle=cls.cluster_bundle)
        cls.task_c1 = cls.uc.schedule_task(cls.action, cls.cluster_1, RunActionDTO())

        cls.action_dynamic = Action.objects.get(name="dynamic", prototype__bundle=cls.cluster_bundle)
        cls.task_dynamic_c1 = cls.uc.schedule_task(cls.action_dynamic, cls.cluster_1, RunActionDTO())

        cls.job_repo = cls.container.get(JobRepoI)
        cls.cluster_service = cls.container.get(ClusterService)
        cls.config_service = cls.container.get(ConfigService)

    def build_inventory(self, task_orm: TaskLog, job_name: str):
        task = self.job_repo.get_task(task_orm.pk)
        jobs = self.job_repo.find_jobs_short(JobShortFilter(task_ids=[task.id]))
        spec = self.job_repo.get_execution_plan(task.id)
        rich = to_rich_jobs(spec, jobs).values()
        job = next(r for r in rich if r.spec.names.internal == job_name)

        topology = self.cluster_service.retrieve_topology(task.owner.id)

        return prepare_ansible_inventory(
            task=task,
            job=job,
            topology=topology,
            cluster_service=self.cluster_service,
            config_service=self.config_service,
        )

    def safe_get(self, *path: str, source: dict, default: Any):
        try:
            return get_nested(source, path)
        except KeyError:
            return default

    def test_exclude_set_on_action(self):
        expected = {"inventory_rules": {"exclude": ["cluster", "services/worst/config/nice"]}}
        self.assertDictEqual(self.action.run_options, expected)
        self.assertDictEqual(self.action_dynamic.run_options, expected)

    def test_inventory_exclude_propagation(self):
        expected = {
            # from action itself
            "/0-grandkid": ["cluster", "services/worst/config/nice"],
            # override to empty
            "/1-own_empty": [],
            # override to its own stuff
            "/2-own_override": ["services/heretostand/keepgoing/config"],
        }
        spec = self.job_repo.get_job_specs(self.task_c1.action_id)
        actual = {
            script_name: script.details.run_options.inventory_rules.exclude
            for script_name, script in spec.scripts.items()
        }

        self.assertDictEqual(actual, expected)

    @parametrize(
        "task_var_name",
        [
            param("task_c1", id="static"),
            param("task_dynamic_c1", id="dynamic"),
        ],
    )
    def test_inventory_generation_exclusion(self, task_var_name: str):
        absent = object()
        task = getattr(self, task_var_name)

        no_exclusion = self.build_inventory(task, "own_empty")
        two_excluded = self.build_inventory(task, "grandkid")
        one_excluded = self.build_inventory(task, "own_override")

        expected_exclusions = (
            (two_excluded, ["cluster"]),
            (two_excluded, ["services", "worst", "config", "nice"]),
            (one_excluded, ["services", "heretostand", "keepgoing", "config"]),
        )

        self.assertNotEqual(no_exclusion, two_excluded)
        self.assertNotEqual(no_exclusion, one_excluded)
        self.assertNotEqual(one_excluded, two_excluded)

        # those nodes are untouched
        self.assertDictEqual(no_exclusion["all"]["hosts"], two_excluded["all"]["hosts"])
        self.assertDictEqual(one_excluded["all"]["hosts"], two_excluded["all"]["hosts"])
        self.assertDictEqual(no_exclusion["all"]["children"], two_excluded["all"]["children"])
        self.assertDictEqual(one_excluded["all"]["children"], two_excluded["all"]["children"])

        # check missing parts
        for source, exclusion_path in expected_exclusions:
            with self.subTest("/".join(exclusion_path)):
                full_path = ("all", "vars", *exclusion_path)
                self.assertIs(self.safe_get(*full_path, source=source, default=absent), absent)
                self.assertIsInstance(self.safe_get(*full_path[:-1], source=source, default=absent), dict)

                from_no_exclusion = self.safe_get(*full_path, source=no_exclusion, default=absent)
                self.assertIsNot(from_no_exclusion, absent)
                self.assertIsInstance(from_no_exclusion, dict)
