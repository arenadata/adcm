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

from dataclasses import asdict
from logging import getLogger
from urllib.parse import urlsplit, urlunsplit
import os
import shutil
import socket

from application.di.containers import get_main_providers
from application.types import SecretsSource
from audit.alt.background import audit_background_operation
from audit.models import AuditLogOperationType
from core.action import TaskRunnerEnvironment
from core.types import ADCMCoreType, CoreObjectDescriptor
from django.conf import settings
from django.core.management import BaseCommand
from django.db.models import Q
from django.utils import timezone
from integrations.consul import ClientSettings as ConsulClientSettings
from jobs.scheduler.settings import SchedulerSettings
import core
import dishka

from cm.collect_statistics.collectors import ADCMEntities, BundleCollector, RBACCollector
from cm.collect_statistics.encoders import TarFileEncoder
from cm.collect_statistics.senders import SenderSettings, StatisticSender
from cm.collect_statistics.storages import JSONFile, TarFileWithJSONFileStorage
from cm.collect_statistics.types import ADCMStatisticsDTO
from cm.models import ADCM

SENDER_REQUEST_TIMEOUT = 15.0
DATE_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"
STATISTICS_FORMAT_VERSION = 0.4
CELERY_WORKERS_COUNT_TIMEOUT = 1.0
STATISTIC_DIR = settings.TMP_DIR / "statistics"
STATISTIC_DIR.mkdir(exist_ok=True)

logger = getLogger("background-tasks")

collect_not_enterprise = BundleCollector(date_format=DATE_TIME_FORMAT, filters=[~Q(edition="enterprise")])
collect_all = BundleCollector(date_format=DATE_TIME_FORMAT, filters=[])


def is_internal() -> bool:
    try:
        with socket.create_connection(("adsw.io", 80), timeout=1):
            return True
    except TimeoutError:
        logger.exception(msg="Timeout error")
        return False
    except socket.gaierror:
        logger.exception(msg="Address-related error")
        return False


def get_statistics_url(adcm_configuration: core.config.Configuration) -> str:
    url_path = "/api/v1/statistic/adcm"

    source_url = (os.getenv("STATISTICS_URL") or "").strip()
    if not source_url:
        source_url = adcm_configuration.values["statistics_collection"]["url"]

    parsed = urlsplit(source_url if "://" in source_url else f"https://{source_url}")
    path = f"{parsed.path.rstrip('/')}{url_path}"

    # Replace any configured scheme with HTTPS, keeping the configured host and port.
    return urlunsplit(("https", parsed.netloc, path, "", ""))


def get_enabled(adcm_configuration: core.config.Configuration) -> bool:
    if os.getenv("STATISTICS_ENABLED") is not None:
        return os.environ["STATISTICS_ENABLED"].upper() in {"1", "TRUE"}

    return bool(adcm_configuration.attributes["/statistics_collection"].is_active)


class Command(BaseCommand):
    help = "Collect data and send to Statistic Server"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def add_arguments(self, parser):
        parser.add_argument(
            "--mode",
            choices=["send", "archive-all"],
            help=(
                "'send' - collect archive with only community bundles and send to Statistic Server, "
                "'archive-all' - collect community and enterprise bundles to archive and return path to file"
            ),
            default="archive-all",
        )

    @audit_background_operation(name='"Statistics collection on schedule" job', type_=AuditLogOperationType.UPDATE)
    def handle(self, *_, mode: str, **__):
        logger.debug(msg="Statistics collector: started")
        logger.debug(msg="Statistics collector: RBAC data preparation")
        rbac_entries_data: dict = RBACCollector(date_format=DATE_TIME_FORMAT)().model_dump()
        storage = TarFileWithJSONFileStorage(date_format=DATE_FORMAT)

        container = dishka.make_container(*get_main_providers())
        with container() as request_container:
            match mode:
                case "send":
                    logger.debug(msg="Statistics collector: 'send' mode is used")
                    config_service = request_container.get(core.config.ConfigService)
                    adcm_id = ADCM.objects.values_list("id", flat=True).get()
                    adcm_configuration = config_service.retrieve_current_configuration(
                        owner=CoreObjectDescriptor(id=adcm_id, type=ADCMCoreType.ADCM)
                    )

                    if not get_enabled(adcm_configuration):
                        logger.debug(msg="Statistics collector: disabled")
                        return

                    # Shouldn't try to detect internal status (or write errors)
                    # until needed to.
                    # See ADCM-6359 for more info.
                    statistics_data = self._get_statistics_data(request_container=request_container)

                    logger.debug(
                        msg="Statistics collector: bundles data preparation, "
                        "collect everything except 'enterprise' edition"
                    )
                    bundle_data: ADCMEntities = collect_not_enterprise()
                    storage.add(
                        JSONFile(
                            filename=f"{timezone.now().strftime(DATE_FORMAT)}_statistics.json",
                            data={**statistics_data, "data": {**rbac_entries_data, **bundle_data.model_dump()}},
                        )
                    )
                    logger.debug(msg="Statistics collector: archive preparation")
                    archive = storage.gather()
                    sender_settings = SenderSettings(
                        url=get_statistics_url(adcm_configuration),
                        adcm_uuid=statistics_data["adcm"]["uuid"],
                        retries_limit=int(os.getenv("STATISTICS_RETRIES", 10)),
                        retries_frequency=int(os.getenv("STATISTICS_FREQUENCY", 1 * 60 * 60)),  # in seconds
                        request_timeout=SENDER_REQUEST_TIMEOUT,
                    )
                    logger.debug(msg="Statistics collector: sender preparation")
                    sender = StatisticSender(settings=sender_settings)
                    logger.debug(msg="Statistics collector: statistics sending has started")
                    sender.send([archive])
                    logger.debug(msg="Statistics collector: sending statistics completed")

                case "archive-all":
                    logger.debug(msg="Statistics collector: 'archive-all' mode is used")
                    logger.debug(msg="Statistics collector: bundles data preparation, collect everything")
                    # Shouldn't try to detect internal status (or write errors)
                    # until needed to.
                    # See ADCM-6359 for more info.
                    statistics_data = self._get_statistics_data(request_container=request_container)
                    bundle_data: ADCMEntities = collect_all()
                    storage.add(
                        JSONFile(
                            filename=f"{timezone.now().strftime(DATE_FORMAT)}_statistics.json",
                            data={**statistics_data, "data": {**rbac_entries_data, **bundle_data.model_dump()}},
                        )
                    )
                    logger.debug(msg="Statistics collector: archive preparation")
                    archive = storage.gather()

                    logger.debug(msg="Statistics collector: archive encoding")
                    encoder = TarFileEncoder(suffix=".enc")
                    encoded_file = encoder.encode(path_file=archive)
                    # We use shutil here instead of Path.rename,
                    # because of possible cross-device link problem (e.g. -v /adcm/data):
                    # `OSError: [Errno 18] Cross-device link:`
                    encoded_file = shutil.move(str(encoded_file), str(STATISTIC_DIR / encoded_file.name))

                    self.stdout.write(f"Data saved in: {encoded_file}")
                case _:
                    pass

        logger.debug(msg="Statistics collector: finished")

    def _get_statistics_data(self, request_container: dishka.Container) -> dict:
        celery_used = request_container.get(SchedulerSettings).job_execution_environment == TaskRunnerEnvironment.CELERY

        celery_workers_count: int | None = None
        if celery_used:
            try:
                from celery import Celery

                replies = request_container.get(Celery).control.inspect(timeout=CELERY_WORKERS_COUNT_TIMEOUT).ping()
                celery_workers_count = len(replies) if replies is not None else None
            except Exception:  # noqa: BLE001
                # Statistics collection must not fail because the optional worker count is unavailable.
                logger.exception("Statistics collector: failed to count Celery workers")

        adcm_data = ADCMStatisticsDTO(
            uuid=str(ADCM.objects.values_list("uuid", flat=True).get()),
            version=settings.ADCM_VERSION,
            is_internal=is_internal(),
            is_celery_used=celery_used,
            celery_workers_count=celery_workers_count,
            is_vault_used=request_container.get(SecretsSource) is SecretsSource.VAULT,
            is_consul_used=request_container.get(ConsulClientSettings | None) is not None,
        )

        return {
            "adcm": asdict(adcm_data),
            "format_version": STATISTICS_FORMAT_VERSION,
        }
